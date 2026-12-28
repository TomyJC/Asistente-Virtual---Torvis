-- Ejecuta las interacciones del panel con un árbol de UI en memoria, sin
-- procesos, micrófono ni una instancia de Noctalia. Lua y este Luau comparten
-- el subconjunto utilizado aquí; el lint oficial comprueba el plugin real.
local plugin, configFile = arg[1], arg[2]
local cfg = dofile(configFile)
local tree, requests, watchers = nil, {}, {}
clipboard, clipboardWorks = {}, true
local detected = {
  browsers = { status = "ok", items = {
    { value = "rare.desktop", label = "Navegador poco común", default = true },
  } },
  voiceprint = { available = true, configured = false },
  microphones = { status = "ok", items = {
    { value = "USB, Audio", label = "USB", index = "1", default = true },
  } },
  piper = { { value = "/tmp/voz.onnx", label = "voz" } },
  azure_voices = { { value = "es-MX-DaliaNeural", label = "Dalia", locale = "es-MX" } },
}
local state = { ["torvis.config"] = cfg, ["torvis.options"] = detected }
local inputText = {}
local used = {}
local function clone(t)
  local copy = {}
  for k, v in pairs(t) do copy[k] = v end
  return copy
end
table.clone = clone
ui = {}
widgetConfig, robotFiles = {}, false
for _, kind in ipairs({ "column", "row", "label", "button", "glyph", "image", "input", "select", "toggle", "scroll", "slider", "separator", "progress" }) do
  ui[kind] = function(props, children)
    if kind == "input" then
      -- Noctalia conserva el texto de un input mientras no cambie su key.
      if inputText[props.key] == nil then inputText[props.key] = props.value end
      props.value = inputText[props.key]
      local callback = props.onChange
      props.onChange = function(value) inputText[props.key] = value; callback(value) end
    end
    if props.glyph ~= nil then assert(type(props.glyph) == "string", "glifo inválido") end
    return { type = kind, kind = kind, props = props, children = children or {} }
  end
end
-- Como Noctalia: un control se reutiliza si coinciden su tipo y su clave, y las
-- propiedades que ya no vienen se quedan puestas. Ninguna puede quedarse.
local function reused(before, after, where)
  local old, seen = {}, {}
  for _, child in ipairs(before and before.children or {}) do
    old[child.kind .. child.fullKey] = old[child.kind .. child.fullKey] or child
  end
  for _, child in ipairs(after.children) do
    local id = child.kind .. child.fullKey
    local twin = old[id]
    if child.fullKey ~= "~drawn" then assert(not seen[id], "clave repetida: " .. where .. "/" .. id) end
    seen[id] = true
    if twin and child.kind ~= "input" then
      for name in pairs(twin.props) do
        assert(child.props[name] ~= nil, "hereda «" .. name .. "» en " .. where .. "/" .. id)
      end
    end
    reused(twin, child, where .. "/" .. id)
  end
end
-- El panel añade a la clave la forma de cada control; las pruebas usan la suya.
local function unmark(node)
  for _, child in ipairs(node.children) do
    if not child.fullKey then
      child.fullKey = assert(child.props.key, "control sin clave")
      local own = string.gsub(child.fullKey, "~.*$", "")
      child.props.key = own ~= "" and own or nil
      unmark(child)
    end
  end
end
panel = { render = function(t)
  unmark(t)
  if not skipReuse then reused(tree, t, "") end
  tree = t
end, close = function() end, setNeedsFrameTick = function() end }
fakeFolders = {
  ["~"] = { "Proyectos", ".oculto", "notas.txt" },
  ["~/Proyectos"] = { "apuntes-mcp", "leeme.md" },
  ["/usr/bin"] = {},
}
listed = {}
noctalia = {
  isDarkMode = function() return true end,
  copyToClipboard = function(value, mime)
    assert(mime == "text/plain")
    table.insert(clipboard, value)
    return clipboardWorks
  end,
  togglePanel = function(id) state.openPanel = id end,
  tr = function(key, _subst) used[key] = true; return key end,
  getConfig = function(key) return widgetConfig[key] end,
  expandPath = function(path) return path end,
  string = { trim = function(value) return (string.gsub(value, "^%s*(.-)%s*$", "%1")) end },
  fileExists = function(path)
    if fakeFolders[path] then return true end
    return robotFiles
  end,
  -- Un sistema de archivos de mentira para el explorador del panel.
  listDir = function(path)
    local names = fakeFolders[path]
    if not names then return nil, "no existe" end
    listed[path] = (listed[path] or 0) + 1
    return names
  end,
  fileInfo = function(path)
    if fakeFolders[path] then return { size = 0, mtime = 0, isDir = true } end
    return { size = 10, mtime = 0, isDir = false }
  end,
  setUpdateInterval = function() end,
  state = {
    get = function(key) return state[key] end,
    set = function(key, payload)
      assert(key == "torvis.request")
      table.insert(requests, payload)
    end,
    watch = function(key, callback) watchers[key] = callback end,
  },
}
local function find(predicate, root)
  root = root or tree
  if predicate(root) then return root end
  for _, child in ipairs(root.children) do
    local result = find(predicate, child)
    if result then return result end
  end
end
local function text(value)
  return find(function(node) return node.props.text == value end)
end
local function click(value)
  local node = assert(text(value) or find(function(n) return n.props.tooltip == value end), "no existe: " .. value)
  assert(node.props.enabled ~= false, "botón deshabilitado: " .. value)
  node.props.onClick()
end
-- Elegir una voz en el desplegable de Ajustes → Voz por el principio de su
-- nombre («Dalia» → «Dalia · Azure»).
local function voiceOptions(key)
  return assert(find(function(n) return n.props.key == "select-" .. (key or "voice") end), "sin desplegable")
end
local function useVoice(name, key)
  local select = voiceOptions(key)
  for i, label in ipairs(select.props.options) do
    if string.sub(label, 1, #name + 1) == name .. " " then
      select.props.onChange(tostring(i - 1))
      return
    end
  end
  error("no hay voz: " .. name)
end
local function hasVoice(name)
  for _, label in ipairs(voiceOptions().props.options) do
    if string.sub(label, 1, #name + 1) == name .. " " then return true end
  end
  return false
end
-- Con las claves de Azure y ElevenLabs guardadas, y las voces de la cuenta.
local function paidVoices(on)
  cfg.azure_key_set, cfg.elevenlabs_key_set = on, on
  watchers["torvis.config"](cfg)
  if on then
    watchers["torvis.result"]({ action = "elevenlabs_voices", ok = true, data = { ok = true,
      voces = { { value = "abc123XYZ", label = "Rachel", detalle = "american" } },
      uso = { usados = 1200, limite = 10000 } } })
  end
end
local function edit(key, value)
  local node = assert(find(function(n) return string.find(n.props.key or "", "in-" .. key .. "-", 1, true) == 1 end), key)
  node.props.onChange(value)
end
local function category(index)
  onIpc("tab", "settings")
  local names = { "personal", "voice", "listen", "agent", "connectors", "privacy" }
  local node = assert(find(function(n) return n.props.key == "section-" .. names[index + 1] end))
  node.props.onClick()
end
local function press(key)
  local node = assert(find(function(n) return n.props.key == key end), "no existe: " .. key)
  node.props.onClick()
end
local function choose(key, index)
  local node = assert(find(function(n) return n.props.key == "select-" .. key end), key)
  node.props.onChange(index)
end
local function selected(key)
  return assert(find(function(n) return n.props.key == "select-" .. key end))
end
local function send(snapshot) watchers["torvis.snap"](snapshot) end
local function result(action, ok)
  watchers["torvis.result"]({ action = action, ok = ok, error = not ok and "fallo simulado" or nil })
end
local function last() return requests[#requests] end

dofile(plugin .. "/panel.luau")
onOpen()
assert(last().action == "refresh")

-- Bienvenida: la primera vez, pasos guiados sin pestañas. Escriben en el
-- borrador y solo «Guardar y empezar» guarda, y reinicia para usarlo.
assert(text("welcome.hello_title") and text("welcome.step") and not text("tab.home"))
edit("name", "Ana")
click("welcome.next")
do
  -- Con qué cuenta: un botón y el modelo lo elige Torvis.
  local function hasKey(key) return find(function(n) return n.props.key == key end) ~= nil end
  cfg.engine_programs, cfg.engine_key_codex_set, cfg.engine_key_chatgpt_set, cfg.engine_login = {}, nil, nil, nil
  watchers["torvis.config"](cfg)
  assert(text("welcome.ia_title") and text("engine.guided_missing"))
  assert(not hasKey("guide-claude-menu"), "sin Claude Code no se puede elegir")
  for _, id in ipairs({ "claude-menu", "openai-menu", "gemini-menu", "copilot", "grok-menu", "openrouter-menu", "groq", "mistral", "deepseek", "compatible" }) do
    assert(hasKey("guide-in-" .. id), "la bienvenida ofrece todos los servicios: " .. id)
  end
  -- Claude: sin Claude Code, sus dos cuentas lo instalan y entran; la clave, como siempre.
  press("guide-in-claude-menu")
  assert(hasKey("connect-anthropic") and text("engine.guided_claude_missing") and text("engine.install_claude"))
  press("connect-claude")
  assert(last().action == "engine_connect" and last().id == "claude", "sin Claude Code, el botón lo instala")
  cfg.engine_programs, cfg.engine_claude_session = { claude = true }, false
  watchers["torvis.config"](cfg)
  assert(not text("engine.install_claude") and text("engine.sign_in"), "instalado sin entrar: ofrece entrar")
  press("connect-claude-consola")
  assert(last().action == "engine_connect" and last().id == "claude-consola")
  assert(hasKey("connect-claude") and not hasKey("disconnect-claude"), "entra Claude Code, en su terminal")
  press("engine-back")
  assert(not hasKey("guide-claude-menu"), "sin entrar en la cuenta no se puede elegir")
  cfg.engine_programs, cfg.engine_claude_session = {}, nil
  watchers["torvis.config"](cfg)
  -- Cada servicio enseña todas sus formas de entrar.
  press("guide-in-openai-menu")
  for _, way in ipairs({ "chatgpt", "codex", "codex-codigo", "openai" }) do assert(hasKey("connect-" .. way), way) end
  press("engine-back")
  assert(hasKey("guide-in-gemini-menu") and text("welcome.ia_title"), "volver sigue en la bienvenida")
  press("guide-in-openrouter-menu")
  assert(hasKey("connect-openrouter"))
  press("connect-openrouter-cuenta")
  assert(last().action == "engine_connect" and last().id == "openrouter-cuenta" and text("engine.openrouter_connecting"))
  press("engine-back")
  assert(last().action == "engine_cancel")
  press("engine-back")
  press("guide-in-grok-menu")
  assert(hasKey("connect-grok") and hasKey("connect-xai"), "con la cuenta o con clave")
  press("connect-grok")
  assert(last().action == "engine_connect" and last().id == "grok" and text("engine.program_connecting"))
  press("engine-back")
  press("engine-back")
  press("guide-in-copilot")
  assert(last().id == "copilot" and text("engine.program_privacy"))
  press("engine-back")
  press("guide-in-gemini-menu")
  assert(hasKey("connect-gemini"))
  press("connect-antigravity")
  assert(last().id == "antigravity" and text("engine.google_connecting") and text("engine.google_privacy"))
  assert(not text("engine.downloads_first"))
  cfg.engine_programs = { agy = false }
  watchers["torvis.config"](cfg)
  assert(text("engine.downloads_first"), "si falta el programa, avisa de la descarga")
  cfg.engine_programs = {}
  watchers["torvis.config"](cfg)
  watchers["torvis.result"]({ action = "engine_connect", ok = true, id = "antigravity" })
  cfg.engine_login = { antigravity = { estado = "error", error = "No se pudo." } }
  watchers["torvis.config"](cfg)
  assert(text("No se pudo.") and hasKey("connect-antigravity") and hasKey("connect-gemini"), "si falla, las otras formas")
  press("connect-antigravity")
  watchers["torvis.result"]({ action = "engine_connect", ok = true, id = "antigravity" })
  cfg.engine_login, cfg.engine_key_antigravity_set = { antigravity = { estado = "conectado" } }, true
  watchers["torvis.config"](cfg)
  assert(last().action == "engine_models" and text("welcome.ia_title") and not text("engine.pick_from"))
  watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true, grupos = {
    { id = "antigravity", modelos = { { value = "g-a", label = "A" }, { value = "g-b", label = "B", recomendado = true } } },
  } } })
  assert(text("g-b") and text("engine.guided_chosen") and not hasKey("guide-gemini-menu"), "el recomendado")
  -- Con una clave también se elige solo.
  press("guide-in-groq")
  assert(last().id == "groq" and text("engine.connecting_body"))
  cfg.engine_key_groq_set = true
  watchers["torvis.config"](cfg)
  assert(last().action == "engine_models")
  watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true, grupos = {
    { id = "groq", modelos = { { value = "rapido", label = "R" } } } } } })
  assert(text("rapido") and hasKey("guide-gemini-menu"), "el de antes queda a un toque")
  cfg.engine_programs = { claude = true, codex = true, ollama = true }
  watchers["torvis.config"](cfg)
  press("guide-claude-menu")
  assert(text("Claude Sonnet") and not hasKey("guide-claude-menu"))
  cfg.engine_login, cfg.engine_key_antigravity_set, cfg.engine_key_groq_set, cfg.engine_programs = nil, nil, nil, nil
  watchers["torvis.config"](cfg)
  click("welcome.back")
  click("welcome.next")
  click("welcome.skip")   -- saltar descarta lo elegido
end
assert(text("welcome.mic_title") and text("welcome.mic_offline"), "sin servicio no hay medidor")
choose("audio.device", 1)
click("welcome.skip")
assert(text("welcome.voice_title") and text("voice.test"))
click("welcome.back")
assert(text("welcome.mic_title"))
click("welcome.next")
click("welcome.next")
assert(text("welcome.voiceprint_title") and text("welcome.service_needed"))
click("welcome.next")
assert(text("welcome.connect_title") and text("connectors.group.estudios"), "la bienvenida muestra las tarjetas de Integraciones")
click("welcome.next")
assert(text("welcome.use_title") and text("welcome.use_ex1") and text("welcome.use_permission"), "enseña a hablarle")
onFrameTick("33")
assert(last().action == "welcome" and last().open and last().mode == "practica", "en este paso se puede probar")
assert(not text("welcome.try_hint"), "sin Torvis en marcha no hay prueba")
send({ connected = true, state = "listening", tasks = {} })
assert(text("welcome.try_hint"))
watchers["torvis.tried"]({ text = "baja el volumen", named = false })
assert(text("welcome.try_name") and not text("welcome.try_hint"))
watchers["torvis.tried"]({ text = "Torvis, baja el volumen", named = true })
assert(text("welcome.try_ok"))
send({ connected = false, state = "offline", tasks = {} })
click("welcome.next")
assert(text("welcome.done_title") and text("welcome.done_pending") and not text("welcome.skip"))
assert(text("settings.web_buttons"), "se dice antes de terminar")
click("welcome.finish")
local saved = {}
for _, change in ipairs(last().changes) do saved[change.key] = change.value end
assert(last().action == "save" and saved["panel.bienvenida"] == "true" and saved["name"] == "Ana")
assert(saved["desktop.botones_web"] == "true", "ya lo vio: no hace falta avisarlo al arrancar")
assert(saved["motor.tipo"] == nil and saved["model"] == nil)
assert(saved["audio.device"] == nil, "«Saltar» descarta lo tocado en ese paso")
result("save", true)
assert(last().action == "systemd" and last().verb == "start", "arranca Torvis para usar lo elegido")
result("systemd", true)
assert(text("home.title") and text("tab.home"))
-- Lo que habría guardado el núcleo: desde aquí la bienvenida ya se vio.
cfg["panel.bienvenida"] = true
watchers["torvis.config"](cfg)
click("action.start")
assert(last().action == "systemd" and last().verb == "start")
result("systemd", true)
for _, status in ipairs({ "offline", "starting", "listening", "paused", "thinking", "speaking", "approval", "stopped" }) do
  send({ connected = status ~= "offline", state = status })
end
send({ connected = true, state = "starting", paused = true })
assert(text("state.paused"))
click("action.resume")
assert(last().action == "pause")

-- «Parar» solo aparece mientras hay algo que parar.
send({ connected = true, state = "listening" })
assert(not text("action.interrupt"))
for _, busyState in ipairs({ "thinking", "speaking", "approval" }) do
  send({ connected = true, state = busyState })
  click("action.interrupt")
  assert(last().action == "interrupt")
end

-- Espera pasiva y conversación usan los mismos estados y las mismas caras.
send({ connected = true, state = "listening", conversation = false })
assert(text("state.listening"))
send({ connected = true, state = "listening", conversation = true })
assert(text("state.hearing") and text("home.hint.conversation"))
send({ connected = true, state = "listening", conversation = true, wake = true })
assert(text("home.hint.wake") and not text("home.hint.conversation"), "tras «Torvis» a secas no es conversación")
send({ connected = true, state = "thinking", conversation = true })
assert(text("state.thinking") and not text("state.hearing"))
send({ connected = true, state = "speaking", conversation = true })
assert(text("state.speaking"))
send({ connected = true, state = "listening", conversation = true, paused = true })
assert(text("state.paused") and not text("state.hearing"))

-- En curso: la orden de ahora y las tareas, cada una con su botón para cancelarla.
send({ connected = true, state = "listening" })
assert(not text("tasks.title"), "sin nada en marcha no hay tarjeta")
send({ connected = true, state = "thinking", order = "abre un vídeo", tasks = {
  { id = 4, texto = "descarga Moodle", minutos = 3, espera = false },
  { id = 5, texto = "ordena descargas", minutos = 0, espera = true },
} })
assert(text("tasks.title") and text("abre un vídeo") and text("tasks.now"))
assert(text("descarga Moodle") and text("tasks.minutes") and text("tasks.waiting"))
local cancels = {}
local function collectCancels(node)
  if node.props.tooltip == "tasks.cancel" then table.insert(cancels, node) end
  for _, child in ipairs(node.children) do collectCancels(child) end
end
collectCancels(tree)
assert(#cancels == 2, "la orden de ahora se para con «Parar», no aquí")
cancels[1].props.onClick()
assert(last().action == "cancel_task" and last().id == 4)
assert(text("tasks.cancelling"))
cancels = {}
collectCancels(tree)
assert(cancels[1].props.enabled == false, "no se pide dos veces")
result("cancel_task", false)
assert(not text("tasks.cancelling"), "si falla, se puede volver a intentar")
send({ connected = true, state = "listening", tasks = {} })
assert(not text("tasks.title"))

-- Oír el equipo: un botón y, mientras escucha o queda texto, las últimas frases.
assert(text("hear.start") and not text("hear.clear"))
click("hear.start")
assert(last().action == "listen" and last().verb == "empezar")
send({ connected = true, state = "listening", listening = { active = true, since = "11:50", lines = {} } })
assert(text("hear.waiting") and not text("hear.start"))
click("hear.stop")
assert(last().verb == "parar")
send({ connected = true, state = "listening", listening = { active = false, since = "11:50",
  lines = { { texto = "uno" }, { texto = "dos" }, { texto = "tres" }, { texto = "cuatro" } } } })
assert(text("hear.stopped") and text("hear.ask") and text("cuatro") and not text("uno"))
click("hear.clear")
assert(last().verb == "borrar")
send({ connected = true, state = "listening", listening = { active = false, lines = {}, error = "sin sonido" } })
assert(text("sin sonido"))
send({ connected = true, state = "listening" })

-- Una respuesta de varios párrafos se resume en uno: no desborda la tarjeta.
send({ connected = true, state = "listening", answer = "Primer párrafo.\n\n¿Segundo   párrafo?\nFin." })
assert(text("Primer párrafo. ¿Segundo párrafo? Fin.").props.maxLines == 4)

-- Medidor del micrófono: nombre, nivel con la marca del umbral y aviso sin micrófono.
local function meter() return find(function(n) return n.kind == "progress" end) end
send({ connected = true, state = "listening", microphone = "Micrófono USB" })
assert(text("mic.label") and not text("Micrófono USB") and meter().props.progress == 0)
assert(find(function(n) return type(n.props.tooltip) == "string" and string.find(n.props.tooltip, "mic.device", 1, true) end),
  "el nombre real queda en el tooltip")
-- La barra se anima en onFrameTick: sube rápido y baja despacio.
watchers["torvis.level"]({ rms = 0.1, threshold = 0.005 })
assert(meter().props.progress == 0, "el evento solo fija el objetivo")
onFrameTick("33")
local rising = meter().props.progress
assert(rising > 0.3, "sube casi de golpe")
onFrameTick("1000")
assert(meter().props.progress > meter().props.marker, "la voz supera el umbral")
local top = meter().props.progress
watchers["torvis.level"]({ rms = 0.001, threshold = 0.005 })
onFrameTick("33")
assert(meter().props.progress < top and top - meter().props.progress < 0.1, "baja despacio")
onFrameTick("1000")
onFrameTick("1000")
assert(meter().props.progress < meter().props.marker, "el silencio queda por debajo")
send({ connected = true, state = "listening", microphone = nil })
assert(text("mic.none"))
send({ connected = true, state = "listening", paused = true })
assert(not meter(), "en pausa el micrófono está cerrado: sin medidor")
watchers["torvis.level"](nil)

-- Cada preferencia pública aparece en alguna categoría; ningún secreto.
local inputs = {}
for i = 0, 5 do
  category(i)
  if text("settings.advanced") then click("settings.advanced") end
  local function collect(node)
    if node.props.key then
      local key = string.match(node.props.key, "^in%-(.-)%-%d+$")
        or string.match(node.props.key, "^select%-(.+)$") or string.match(node.props.key, "^slider%-(.+)$")
      if key then inputs[key] = true end
    end
    for _, child in ipairs(node.children) do collect(child) end
  end
  collect(tree)
  if i == 1 then
    -- Los ajustes de cada servicio de pago aparecen al usar una de sus voces.
    paidVoices(true)
    useVoice("Dalia")
    if text("settings.advanced") then click("settings.advanced") end
    collect(tree)
    click("action.discard")
    useVoice("Rachel")
    if text("settings.advanced") then click("settings.advanced") end
    collect(tree)
    click("action.discard")
    paidVoices(false)
  end
  if i == 3 then
    -- Los ajustes de Ollama aparecen al usar uno de sus modelos.
    press("engine-change")
    watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true, grupos = {
      { id = "ollama", modelos = { { value = "qwen3.5:4b", label = "qwen3.5:4b" } } } } } })
    press("model-ollama/qwen3.5:4b")
    if text("settings.advanced") then click("settings.advanced") end
    collect(tree)
    -- El modo automático es un interruptor, apagado al empezar.
    local function automatic() return find(function(n) return n.props.key == "engine-automatic" end) end
    assert(automatic().props.checked == false)
    automatic().props.onChange(true)
    assert(automatic().props.checked == true and text("action.save").props.enabled)
    assert(find(function(n) return string.find(tostring(n.props.text), "engine.automatic_hint", 1, true) end))
    -- «No preguntar nunca» lo sustituye; al apagarlo, vuelve al automático.
    local function never() return find(function(n) return n.props.key == "engine-never-ask" end) end
    never().props.onChange(true)
    assert(never().props.checked == true and automatic() == nil)
    assert(find(function(n) return string.find(tostring(n.props.text), "engine.never_ask_hint", 1, true) end))
    never().props.onChange(false)
    assert(never().props.checked == false and automatic().props.checked == true)
    inputs["motor.permisos"] = true
    click("action.discard")
  end
  if i == 4 then
    -- El navegador: la primera tarjeta, que se prepara con un botón.
    cfg = clone(cfg)   -- sin depender de si este equipo ya la tiene
    cfg.navegador = { preparada = false, conectada = false }
    watchers["torvis.config"](cfg)
    click("integ.connect")
    press("browser-prepare")
    assert(last().action == "browser_connect")
    -- Ya preparada: el mismo diálogo enseña los pasos; y, al conectar, lo dice.
    local ready = clone(cfg)
    ready.navegador = { preparada = true, conectada = false, carpeta = "/datos/extension", archivo = "/datos/torvis.xpi" }
    watchers["torvis.config"](ready)
    assert(text("browser.waiting") and text("browser.chrome_steps") and text("browser.firefox_steps"))
    assert(not text("browser.prepare"))
    click("browser.copy_file")
    assert(clipboard[#clipboard] == "/datos/torvis.xpi")
    -- Firmada: un botón en vez de los pasos a mano.
    ready = clone(ready)
    ready.navegador.firmada, ready.navegador.firefox = true, "Zen"
    watchers["torvis.config"](ready)
    assert(text("browser.firefox_install") and not text("browser.firefox_steps") and not text("browser.copy_file"))
    press("browser-install")
    assert(last().action == "browser_install")
    ready = clone(ready)
    ready.navegador.firefox = ""
    watchers["torvis.config"](ready)
    assert(text("browser.firefox_open") and text("browser.copy_file"))
    ready = clone(ready)
    ready.navegador.conectada = true
    watchers["torvis.config"](ready)
    assert(text("browser.connected") and not text("browser.firefox_steps"))
    click("browser.remove")
    assert(last().action == "browser_disconnect")
    watchers["torvis.config"](cfg)
    click("integ.close")
    -- Moodle guarda sus ajustes en su tarjeta: se abre su diálogo.
    click(text("integ.configure") and "integ.configure" or "integ.manage")
    if text("settings.advanced") then click("settings.advanced") end
    collect(tree)
    click("integ.close")
  end
end
for key in pairs(cfg) do
  if key ~= "azure_key_set" and key ~= "elevenlabs_key_set" and key ~= "voice.engine"
      -- Las voces se eligen en la lista, no con un campo.
      and key ~= "voice.piper_model" and key ~= "azure.voice" and key ~= "elevenlabs.voice" and key ~= "whisper.device" and key ~= "history.enabled"
      and key ~= "audio.echo_cancel" and key ~= "audio.interrupt" and key ~= "moodle.auto" and key ~= "moodle.unzip"
      and key ~= "audio.vad" and key ~= "audio.voiceprint"
      and key ~= "audio.duck" and key ~= "audio.escuchar_equipo" and key ~= "importables" and key ~= "importar.usar"
      and key ~= "pantalla.vision" and key ~= "pantalla.control" and key ~= "resumen.activado" and key ~= "resumen.correo"
      -- El catálogo tendrá sus tarjetas en Ajustes → Conectores (fase 5 del plan).
      and key ~= "catalogo.activos" and key ~= "catalogo.google.nivel" and key ~= "catalogo"
      and key ~= "panel.bienvenida" and key ~= "navegador"
      -- El inicio de sesión de Moodle desde la ventana; en este panel va en una terminal.
      and key ~= "moodle_sesion" and key ~= "moodle_login"
      -- La ventana propia es para quien no tiene Noctalia: no va en su panel.
      and key ~= "desktop.interfaz" and key ~= "desktop.flotante" and key ~= "desktop.letra"
      and key ~= "desktop.botones_web"     -- un interruptor: se prueba aparte
      -- Solo en config.toml: el sistema se detecta y la lista es del modo --manual.
      and key ~= "desktop.system" and key ~= "desktop.apps"
      -- Las letras de los atajos que pone Torvis (KDE, GNOME, Windows): con Noctalia van en el compositor.
      and not string.match(key, "^shortcuts%.")
      -- La IA se elige en su selector, que fija las cuatro; la clave y la
      -- dirección de un servicio se escriben en una terminal.
      and key ~= "motor.tipo" and key ~= "motor.proveedor" and key ~= "motor.modelo" and key ~= "model"
      and key ~= "engine_login" and key ~= "motor.direccion" and not string.match(key, "^engine_key_%l+_set$") then
    assert(inputs[key], "preferencia ausente: " .. key)
  end
end
assert(not inputs["azure.key"])

-- El de los botones de las aplicaciones web se guarda sin pedir reinicio.
category(0)
assert(text("settings.web_buttons"))
local webSwitch = find(function(n) return n.kind == "toggle" end)
assert(webSwitch.props.checked == true, "encendido de serie")
webSwitch.props.onChange(false)
click("action.save")
assert(#last().changes == 1 and last().changes[1].key == "desktop.botones_web" and last().changes[1].value == "false")
result("save", true)
assert(not text("settings.restart_hint"), "se aplica al guardar")

-- Editar, volver al valor original y descartar funcionan entre categorías.
category(0)
edit("name", "Nombre de prueba")
assert(text("action.save").props.enabled)
edit("name", cfg.name)
assert(not text("action.save").props.enabled)
edit("name", "Nombre de prueba")
category(3)
edit("workdir", "/tmp/prueba")
click("action.discard")
assert(not text("action.save").props.enabled)
assert(find(function(n) return n.kind == "input" and n.props.value == cfg.workdir end),
  "descartar debe restaurar también el texto visible")

-- La detección no modifica el borrador ni elimina los valores personalizados.
category(0)
choose("desktop.browser", 1)
assert(text("action.save").props.enabled)
local beforeRefresh = #requests
watchers["torvis.options"]({ browsers = { status = "unavailable", items = {} } })
assert(#requests == beforeRefresh)
local browser = selected("desktop.browser")
assert(browser.props.selectedIndex == 1, "la elección desaparecida permanece seleccionada")
assert(text("discovery.unavailable"))
choose("desktop.browser", #browser.props.options - 1)
edit("desktop.browser", "navegador-personalizado")
click("action.save")
assert(last().changes[1].value == "navegador-personalizado")
result("save", false)
click("action.discard")
watchers["torvis.options"](detected)
choose("desktop.browser", 1)
choose("desktop.browser", 0)
assert(not text("action.save").props.enabled, "predeterminado original no es un cambio")

category(2)
choose("audio.device", 1)
click("action.save")
assert(last().changes[1].key == "audio.device" and last().changes[1].value == "USB, Audio")
result("save", false)
click("action.discard")
choose("whisper.model", 1)
click("action.save")
assert(last().changes[1].key == "whisper.model" and last().changes[1].value == "base")
result("save", false)
click("action.discard")

-- La muestra recibe el borrador de voz; no puede guardar ni incluir la clave.
category(1)
paidVoices(true)
useVoice("Dalia")
local slider = assert(find(function(n) return n.props.key == "slider-azure.rate" end))
slider.props.onChange("-8")
click("voice.test")
assert(last().action == "preview")
assert(last().changes["azure.voice"] == "es-MX-DaliaNeural")
assert(last().changes["azure.rate"] == "-8%")
assert(last().changes["azure.key"] == nil and last().changes["model"] == nil)
assert(text("voice.testing").props.enabled == false)
result("preview", false)
assert(text("voice.test").props.enabled)
assert(text("action.save").props.enabled, "la muestra no guarda el borrador")
click("voice.test")
result("preview", true)
assert(text("voice.test_done"))
click("action.discard")
assert(hasVoice("es-ES-AlvaroNeural"), "conservar la voz guardada fuera de catálogo")
paidVoices(false)

-- Ajustes → Asistente: un solo selector con los modelos de todos los
-- servicios conectados, y otra pantalla para conectar uno.
do
  local function pending(key)
    click("action.save")
    local found
    for _, item in ipairs(last().changes) do if item.key == key then found = item.value end end
    result("save", false)
    return found
  end
  local function hasKey(key) return find(function(n) return n.props.key == key end) ~= nil end
  local function count(prefix, root)
    local total = string.sub(tostring((root or tree).props.key or ""), 1, #prefix) == prefix and 1 or 0
    for _, child in ipairs((root or tree).children) do total = total + count(prefix, child) end
    return total
  end
  local function searchModel(query)
    assert(find(function(n) return n.kind == "input" and n.props.key == "engine-search" end)).props.onChange(query)
  end
  local openrouter = { { value = "qwen/coder:free", label = "Qwen Coder", gratis = true } }
  for i = 1, 30 do table.insert(openrouter, { value = "vendor/modelo-" .. i, label = "Modelo " .. i }) end
  local function models()
    watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true,
      favoritos = { "openrouter/vendor/modelo-30", "groq/ya-no-esta" }, recientes = { "ollama/qwen3.5:4b" },
      grupos = {
        { id = "claude", modelos = { { value = "sonnet", label = "Claude Sonnet" },
          { value = "opus", label = "Claude Opus" } } },
        { id = "ollama", modelos = { { value = "qwen3.5:4b", label = "qwen3.5:4b", detalle = "3,3 GB" } } },
        { id = "openrouter", modelos = openrouter },
        { id = "groq", modelos = {}, error = "Groq rechazó la clave." },
      } } })
  end
  category(3)
  assert(text("Claude") and hasKey("engine-change") and not hasKey("engine-search"), "el modelo en uso y un botón")
  press("engine-change")
  assert(last().action == "engine_models" and last().id == nil and text("discovery.loading"))
  models()
  -- Favoritos, recientes y los grupos; lo ya mostrado arriba no se repite.
  assert(text("engine.favorites") and hasKey("fav-openrouter/vendor/modelo-30"))
  assert(text("engine.recent") and hasKey("recent-ollama/qwen3.5:4b") and not hasKey("model-ollama/qwen3.5:4b"))
  assert(hasKey("model-claude/opus") and text("engine.free") and text("Groq rechazó la clave."))
  assert(count("model-openrouter/") == 5, "unos pocos de cada servicio")
  press("engine-more-openrouter")
  assert(count("model-openrouter/") == 20)
  -- Buscar mezcla servicios: por nombre, por servicio y por «gratis».
  searchModel("modelo 29")
  assert(hasKey("found-openrouter/vendor/modelo-29") and count("found-") == 1 and not text("engine.favorites"))
  searchModel("openrouter engine.free")
  assert(hasKey("found-openrouter/qwen/coder:free") and count("found-") == 1)
  searchModel("modelo")
  assert(count("found-") == 15 and text("engine.more_results"))
  searchModel("claude-nuevo-9")
  assert(text("engine.no_match"))
  press("engine-use-claude")
  assert(pending("model") == "claude-nuevo-9" and not hasKey("engine-search"), "un nombre a mano, con Claude")
  click("action.discard")
  -- La estrella no cambia el modelo ni cierra la lista.
  press("engine-change")
  models()
  press("star-model-claude/opus")
  assert(last().action == "engine_favorite" and last().id == "claude/opus" and hasKey("engine-search"))
  watchers["torvis.result"]({ action = "engine_favorite", ok = true, data = { ok = true,
    favoritos = { "claude/opus" }, recientes = {} } })
  assert(hasKey("fav-claude/opus") and not hasKey("model-claude/opus"))
  -- Elegir vuelve a Ajustes con el cambio sin guardar.
  press("model-openrouter/qwen/coder:free")
  assert(not hasKey("engine-search") and text("engine.cloud_hint"), "avisar de que los datos salen del equipo")
  assert(pending("motor.tipo") == "abierto" and pending("motor.proveedor") == "openrouter"
    and pending("motor.modelo") == "qwen/coder:free")
  click("action.discard")
  -- Conectar: se abre una terminal, el panel espera y enseña sus modelos.
  press("engine-change")
  models()
  press("engine-connect")
  assert(hasKey("connect-groq") and not hasKey("disconnect-groq"))
  press("connect-groq")
  assert(last().action == "engine_connect" and last().id == "groq" and text("engine.connecting_body"))
  onFrameTick(1000)
  onFrameTick(1000)
  assert(last().action == "config", "mirar si la clave ya está")
  watchers["torvis.config"](cfg)
  assert(text("engine.connecting_body"), "todavía no")
  cfg.engine_key_groq_set = true
  watchers["torvis.config"](cfg)
  assert(last().action == "engine_models" and text("engine.pick_from"))
  models()
  assert(text("Groq rechazó la clave.") and not hasKey("model-claude/sonnet"), "solo los de ese servicio")
  -- Sin terminal que abrir: se dice y no se queda esperando.
  press("engine-connect")
  press("connect-openai-menu")
  press("connect-openai")
  watchers["torvis.result"]({ action = "engine_connect", ok = false, error = "Sin terminal." })
  assert(text("Sin terminal.") and not text("engine.connecting_body"))
  -- Desconectar pide confirmarlo.
  press("engine-back")
  local before = #requests
  press("disconnect-groq")
  assert(#requests == before and text("engine.disconnect_sure"))
  press("disconnect-groq")
  assert(last().action == "engine_disconnect" and last().id == "groq")
  cfg.engine_key_groq_set = nil
  watchers["torvis.config"](cfg)
  watchers["torvis.result"]({ action = "engine_disconnect", ok = true, id = "groq", active = false })
  assert(not hasKey("disconnect-groq"))
  press("engine-close")
  assert(hasKey("engine-change"))
  -- Entrar con ChatGPT: en el navegador, sin terminal ni clave.
  press("engine-change")
  models()
  press("engine-connect")
  press("connect-openai-menu")
  assert(text("engine.connect_to") and hasKey("connect-codex") and hasKey("connect-codex-codigo"))
  press("connect-chatgpt")
  assert(last().action == "engine_connect" and last().id == "chatgpt" and text("engine.chatgpt_connecting"))
  -- El estado de un intento anterior no cuenta hasta que este empieza.
  cfg.engine_login = { chatgpt = { estado = "denegado", error = "Intento viejo." } }
  watchers["torvis.config"](cfg)
  assert(text("engine.chatgpt_connecting") and not text("Intento viejo."))
  watchers["torvis.result"]({ action = "engine_connect", ok = true, id = "chatgpt" })
  cfg.engine_login = { chatgpt = { estado = "en curso" } }
  watchers["torvis.config"](cfg)
  assert(text("engine.chatgpt_connecting"))
  press("engine-back")
  local cancelled = false
  for _, sent in ipairs(requests) do cancelled = cancelled or sent.action == "engine_cancel" end
  assert(cancelled, "volver deja de esperar al navegador")
  models()
  press("engine-connect")
  press("connect-openai-menu")
  press("connect-chatgpt")
  watchers["torvis.result"]({ action = "engine_connect", ok = true, id = "chatgpt" })
  cfg.engine_login = { chatgpt = { estado = "denegado", error = "No concediste el acceso." } }
  watchers["torvis.config"](cfg)
  assert(text("No concediste el acceso.") and hasKey("connect-chatgpt"))
  press("connect-chatgpt")
  watchers["torvis.result"]({ action = "engine_connect", ok = true, id = "chatgpt" })
  cfg.engine_login, cfg.engine_key_chatgpt_set = { chatgpt = { estado = "conectado" } }, true
  watchers["torvis.config"](cfg)
  assert(last().action == "engine_models" and text("engine.pick_from") and text("engine.plan"))
  watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true, grupos = {
    { id = "chatgpt", modelos = { { value = "gpt-x", label = "GPT X" } } } } } })
  press("model-chatgpt/gpt-x")
  assert(hasKey("engine-plan") and text("engine.cloud_hint"))
  assert(text("engine.search_native") and not hasKey("engine-web"), "trae buscador: sin Tavily")
  press("engine-usage")
  assert(last().action == "engine_usage")
  assert(pending("motor.proveedor") == "chatgpt")
  click("action.discard")
  watchers["torvis.result"]({ action = "engine_disconnect", ok = true, id = "chatgpt", active = false,
    notice = "OpenAI no confirmó el cierre." })
  assert(text("OpenAI no confirmó el cierre."))
  cfg.engine_login, cfg.engine_key_chatgpt_set = nil, nil
  watchers["torvis.config"](cfg)
  -- Codex con un código: se enseña mientras se espera y lleva a sus modelos.
  press("engine-change")
  models()
  press("engine-connect")
  press("connect-openai-menu")
  press("connect-codex-codigo")
  assert(last().action == "engine_connect" and last().id == "codex-codigo" and text("engine.codex_code"))
  watchers["torvis.result"]({ action = "engine_connect", ok = true, id = "codex-codigo" })
  cfg.engine_login = { codex = { estado = "en curso", codigo = "ABCD-1234", direccion = "https://auth.openai.com/codex/device" } }
  watchers["torvis.config"](cfg)
  assert(text("ABCD-1234"))
  cfg.engine_login, cfg.engine_key_codex_set = { codex = { estado = "conectado" } }, true
  watchers["torvis.config"](cfg)
  assert(last().action == "engine_models" and not text("ABCD-1234") and text("engine.plan"))
  watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true, grupos = {
    { id = "codex", modelos = { { value = "gpt-x", label = "GPT X" } } } } } })
  press("model-codex/gpt-x")
  assert(pending("motor.proveedor") == "codex" and hasKey("engine-plan"))
  click("action.discard")
  cfg.engine_login, cfg.engine_key_codex_set = nil, nil
  watchers["torvis.config"](cfg)
  -- Buscar en internet: solo con una IA que no sea Claude, que trae el suyo.
  assert(not hasKey("engine-web"))
  press("engine-change")
  models()
  press("recent-ollama/qwen3.5:4b")
  press("connect-tavily")
  assert(last().action == "engine_connect" and last().id == "tavily" and text("engine.search_connecting"))
  watchers["torvis.result"]({ action = "engine_connect", ok = false, error = "Sin terminal." })
  assert(hasKey("connect-tavily") and text("Sin terminal."), "un fallo vuelve a los ajustes")
  press("connect-tavily")
  cfg.engine_key_tavily_set = true
  watchers["torvis.config"](cfg)
  assert(last().action == "engine_apply" and text("engine.changing"), "el buscador nuevo, sin reiniciar")
  watchers["torvis.result"]({ action = "engine_apply", ok = true, running = true })
  watchers["torvis.result"]({ action = "engine_changed", ok = true, name = "Groq" })
  assert(text("engine.changed") and not text("engine.changing"))
  watchers["torvis.result"]({ action = "engine_changed", ok = false, error = "No está conectado." })
  assert(text("engine.change_failed") and not text("engine.changed"))
  assert(hasKey("disconnect-tavily") and text("engine.search_on") and not hasKey("engine-search"))
  press("disconnect-tavily")
  assert(last().action ~= "engine_disconnect")
  press("disconnect-tavily")
  assert(last().action == "engine_disconnect" and last().id == "tavily")
  cfg.engine_key_tavily_set = nil
  watchers["torvis.config"](cfg)
  -- Guardar otra IA la aplica; si Torvis no puede, queda el aviso de reiniciar.
  click("action.save")
  assert(last().action == "save")
  watchers["torvis.result"]({ action = "save", ok = true })
  assert(last().action == "engine_apply" and text("engine.changing"))
  watchers["torvis.result"]({ action = "engine_apply", ok = false })
  assert(text("settings.restart_hint") and not text("engine.changing"))
end

-- Se acepta tanto el booleano como el texto que puede enviar Noctalia.
category(5)
local toggle = find(function(n) return n.kind == "toggle" end)
toggle.props.onChange(false)
click("action.save")
assert(last().action == "save" and last().changes[1].key == "history.enabled" and last().changes[1].value == "false")
-- Guardando, la pantalla sigue a la vista, pero no se puede editar.
assert(text("settings.history") and text("settings.saving"))
find(function(n) return n.kind == "toggle" end).props.onChange(true)
assert(text("settings.pending"), "no editar durante el guardado")
result("save", false)
assert(text("action.save").props.enabled, "conservar el borrador tras fallo")
click("action.save")
cfg["history.enabled"] = false
watchers["torvis.config"](cfg)
result("save", true)
assert(not text("action.save").props.enabled)
assert(text("action.restart"))
click("action.restart")
result("systemd", false)
assert(text("action.restart"), "no ocultar reinicio si falla")
click("action.restart")
result("systemd", true)
assert(not text("action.restart"))
toggle = find(function(n) return n.kind == "toggle" end)
toggle.props.onChange("true")
assert(text("action.save").props.enabled)
click("action.discard")

-- Escucha: una lista sencilla (menos es más). Las explicaciones van en el
-- tooltip y los deslizadores no pueden dar un valor que impida arrancar.
category(2)
assert(not find(function(n) return n.kind == "label" and n.props.text == "settings.interrupt_hint" end),
  "la explicación no ocupa una línea")
assert(find(function(n) return n.props.tooltip == "settings.interrupt_hint" end), "va en el tooltip")
local function sliderOf(key) return assert(find(function(n) return n.props.key == "slider-" .. key end), key) end
sliderOf("audio.threshold").props.onChange("0")
sliderOf("audio.silence").props.onChange("12")
sliderOf("audio.conversation").props.onChange("0")
assert(text("listen.off"), "0 s de conversación se lee «Desactivado»")
assert(text("1,2 s"))
local before = #requests
click("action.save")
local savedNow = {}
for _, item in ipairs(last().changes) do savedNow[item.key] = item.value end
assert(#requests == before + 1 and savedNow["audio.silence"] == "1.2" and savedNow["audio.conversation"] == "0")
local threshold = tonumber(savedNow["audio.threshold"])
assert(threshold and threshold > 0 and threshold < 0.01, "el deslizador se queda dentro de su rango")
result("save", false)
click("action.discard")
-- Con Torvis escuchando, el medidor va junto a la sensibilidad.
send({ connected = true, state = "listening" })
watchers["torvis.level"]({ rms = 0.05, threshold = 0.008 })
onFrameTick("200")
assert(find(function(n) return n.kind == "progress" and n.props.height == 8 end), "medidor junto a la sensibilidad")
assert(text("listen.hearing_you"), "la voz pasa la línea")
watchers["torvis.level"](nil)

-- Voz: una sola lista. Sin claves, solo las gratuitas; añadir un servicio de
-- pago es copiar su orden para la terminal (la clave nunca pasa por el panel).
category(1)
assert(hasVoice("voz") and not hasVoice("Dalia") and not hasVoice("Rachel"), "sin claves, solo las gratuitas")
assert(not find(function(n) return n.props.key == "select-voice-backup" end), "sin servicio de pago no hay respaldo")
assert(not find(function(n) return n.kind == "input" and string.find(n.props.key or "", "key", 1, true) end))
click("voices.add_paid")
assert(text("torvis --set azure.key -") and text("torvis --set elevenlabs.key -"))
click("torvis --set elevenlabs.key -")
assert(clipboard[#clipboard] == "torvis --set elevenlabs.key -")
click("voices.add_paid")
-- Con las claves, sus voces salen en la misma lista.
paidVoices(true)
assert(hasVoice("Dalia") and hasVoice("Rachel"), "sus voces, en el mismo desplegable")
assert(voiceOptions().props.options[voiceOptions().props.selectedIndex + 1] == "es-ES-AlvaroNeural · Azure",
  "la guardada está elegida")
local function voiceRow() return find(function(n) return n.kind == "row" and n.children[2]
  and n.children[2].children and n.children[2].children[1] and n.children[2].children[1].props.key == "select-voice" end) end
assert(string.find(voiceRow().props.tooltip, "voices.privacy", 1, true), "el aviso de privacidad, en el tooltip")
local withDefault = clone(detected)
withDefault.voces = { { id = "es_ES-sharvard-medium", nombre = "Sharvard", pais = "España", calidad = "media",
  mb = 77, estado = "instalada", ruta = "/datos/es_ES-sharvard-medium.onnx" } }
watchers["torvis.options"](withDefault)
useVoice("Rachel")
assert(string.find(voiceRow().props.tooltip, "voices.characters", 1, true), "los caracteres usados de ElevenLabs")
local backup = voiceOptions("voice-backup")
assert(backup.props.options[backup.props.selectedIndex + 1] == "Sharvard (España) · voices.tag_free",
  "la gratuita de serie queda de respaldo")
for _, label in ipairs(backup.props.options) do assert(not string.find(label, "Azure", 1, true)) end
assert(not find(function(n) return n.props.key == "slider-azure.rate" end), "sin ritmo ni tono de Azure")
click("action.save")
local picked = {}
for _, item in ipairs(last().changes) do picked[item.key] = item.value end
assert(picked["voice.engine"] == "elevenlabs" and picked["elevenlabs.voice"] == "abc123XYZ")
result("save", false)
click("action.discard")
-- Volver a una voz gratuita también cambia el servicio.
useVoice("voz")
click("action.save")
picked = {}
for _, item in ipairs(last().changes) do picked[item.key] = item.value end
assert(picked["voice.engine"] == "piper" and picked["voice.piper_model"] == "/tmp/voz.onnx")
result("save", false)
click("action.discard")
-- Si ElevenLabs falla, se ve por qué y se puede reintentar.
watchers["torvis.result"]({ action = "elevenlabs_voices", ok = false,
  data = { ok = false, error = "ElevenLabs no aceptó la clave." } })
assert(text("ElevenLabs no aceptó la clave."))
assert(not hasVoice("Rachel"))
before = #requests
click("voices.retry")
assert(last().action == "elevenlabs_voices" and #requests == before + 1)
paidVoices(false)
watchers["torvis.options"](detected)

-- Voces gratuitas: una lista con la que está en uso, las que se pueden usar y
-- las que hay que descargar, con su progreso.
local withVoices = clone(detected)
withVoices.voces = {
  { id = "es_ES-sharvard-medium", nombre = "Sharvard", pais = "España", calidad = "media", mb = 77,
    estado = "instalada", ruta = "/datos/es_ES-sharvard-medium.onnx" },
  { id = "es_MX-claude-high", nombre = "Claude", pais = "México", calidad = "alta", mb = 63,
    estado = "instalada", ruta = "/datos/es_MX-claude-high.onnx" },
  { id = "es_AR-daniela-high", nombre = "Daniela", pais = "Argentina", calidad = "alta", mb = 114,
    estado = "disponible" },
}
watchers["torvis.options"](withVoices)
local select = voiceOptions()
assert(select.props.options[select.props.selectedIndex + 1] == "Sharvard (España) · voices.tag_free",
  "sin elegir, la de serie está en uso")
assert(hasVoice("voz"), "también las que el usuario puso a mano")
assert(not hasVoice("Daniela"), "las que faltan no están en el desplegable")
assert(not text("voices.download"), "las descargas van plegadas")
useVoice("Claude")
click("action.save")
assert(last().changes[1].key == "voice.piper_model" and last().changes[1].value == "/datos/es_MX-claude-high.onnx")
result("save", false)
click("action.discard")
click("voices.more_free")
assert(text("Daniela · Argentina") and not text("Claude · México"), "solo las que faltan")
before = #requests
click("voices.download")
assert(#requests == before + 1 and last().action == "voice_download" and last().id == "es_AR-daniela-high")
assert(text("voices.downloading"), "se ve en marcha antes de que llegue el progreso")
for _ = 1, 3 do onFrameTick("1000") end
assert(last().action == "options", "pregunta por el progreso mientras descarga")
withVoices.voces[3] = { id = "es_AR-daniela-high", nombre = "Daniela", pais = "Argentina", mb = 114,
  estado = "error", error = "No se pudo descargar; revisa la conexión." }
watchers["torvis.options"](withVoices)
assert(text("voices.retry").props.tooltip == "No se pudo descargar; revisa la conexión.")
before = #requests
for _ = 1, 3 do onFrameTick("1000") end
assert(#requests == before, "sin descargas, no pregunta")
watchers["torvis.options"](detected)

-- No guardar valores que impedirían arrancar.
category(3)
edit("timeout", "1")
before = #requests
click("action.save")
assert(#requests == before)
assert(text("settings.timeout_hint"))
click("action.discard")

-- El sistema se detecta solo y la lista de aplicaciones es del modo --manual: solo en config.toml.
category(0)
assert(not find(function(n) return string.find(n.props.key or "", "in-desktop.apps-", 1, true) == 1 end))
assert(not find(function(n) return string.find(n.props.key or "", "in-desktop.system-", 1, true) == 1 end))
assert(text("welcome.reopen") and not text("settings.advanced"))

-- Autorización visible incluso en ajustes, doble clic bloqueado y reintento.
-- La tarjeta enseña la operación recortada y avisa; la entera, en Conversación.
send({ connected = true, state = "approval", approval = { id = "a0", tool = "Bash", summary = "Ordenar",
  detail = "rm a\nrm b", preview = "rm a ⏎ …", more = true } })
assert(text("rm a ⏎ …") and text("approval.more") and not text("rm a\nrm b"))
click("approval.details")
assert(text("rm a\nrm b"))
click("tab.home")
send({ connected = true, state = "approval", approval = { id = "a1", tool = "Read", summary = "detalle completo" } })
assert(not text("approval.more"))
assert(text("approval.title"))
click("approval.yes")
assert(last().action == "approve" and last().id == "a1" and last().answer == true)
assert(not text("approval.yes").props.enabled)
result("approve", false)
assert(text("approval.yes").props.enabled)
click("approval.no")
assert(last().answer == false)
click("approval.details")
assert(text("detalle completo"))
before = #requests
onIpc("approve", "a1")
assert(#requests == before)

-- El buscador trata el texto como literal, incluidos los caracteres de patrón.
send({ connected = false, state = "offline" })
watchers["torvis.history"]({
  { time = 10, you = "archivos [x]", torvis = "respuesta uno", ok = true },
  { time = 20, you = "correo", torvis = "respuesta dos", ok = false },
})
local search = find(function(n) return n.props.key == "history-search" end)
search.props.onChange("[x]")
-- Una respuesta se dibuja palabra a palabra: se reúnen para compararla.
local function spell(node)
  if node.kind == "label" then return node.props.text end
  local parts = {}
  for _, child in ipairs(node.children) do table.insert(parts, spell(child)) end
  return table.concat(parts, node.kind == "row" and node.props.gap == 0 and "" or node.kind == "column" and "\n" or " ")
end
local function shown(value)
  return text(value) or find(function(n) return n.ready and spell(n) == value end)
end
assert(shown("respuesta uno") and not shown("respuesta dos"))
search = find(function(n) return n.props.key == "history-search" end)
search.props.onChange("no existe")
assert(text("history.no_results"))
search = find(function(n) return n.props.key == "history-search" end)
search.props.onChange("")

-- Copiar: el mensaje entero, cada bloque de código y cada orden en línea.
local answer = "Ejecuta `torvis --catalogo` y luego esto:\n```sh\nsudo pacman -S grim\nsystemctl --user restart torvis\n```\nListo."
watchers["torvis.history"]({ { time = 30, you = "¿cómo instalo grim?", torvis = answer, ok = true } })
assert(shown("Ejecuta torvis --catalogo y luego esto:") and shown("Listo."), "el texto rodea al bloque")
local code = assert(shown("sudo pacman -S grim\nsystemctl --user restart torvis"), "el bloque va aparte")
assert(text("sh"), "con su lenguaje a la vista")
-- Cada trozo con su color; la orden, distinta de sus opciones.
local function color(root, value)
  local node = assert(find(function(n) return n.kind == "label" and string.find(n.props.text, value, 1, true) end, root), value)
  assert(node.props.fontFamily == "monospace")
  return node.props.color
end
assert(color(code, "pacman") ~= color(code, "-S") and color(code, "pacman") == color(code, "systemctl"))
click("copy.code")
assert(clipboard[#clipboard] == "sudo pacman -S grim\nsystemctl --user restart torvis")
assert(text("copy.code").props.glyph == "check", "marca lo copiado")
click("torvis --catalogo")
assert(clipboard[#clipboard] == "torvis --catalogo")
local wholes = {}
local function gatherCopies(node)
  if node.kind == "button" and node.props.tooltip == "copy.message" then table.insert(wholes, node) end
  for _, child in ipairs(node.children) do gatherCopies(child) end
end
gatherCopies(tree)
assert(#wholes == 1, "solo la respuesta: tu mensaje ya lo tienes")
wholes[1].props.onClick()
assert(clipboard[#clipboard] == answer, "la respuesta entera, tal cual")
clipboardWorks = false
wholes[1].props.onClick()
assert(text("copy.failed"))
clipboardWorks = true

-- Código de varios lenguajes: ni una letra cambia y cada cosa lleva su color.
local function respond(body)
  watchers["torvis.history"]({ { time = 30, you = "dime", torvis = body, ok = true } })
end
local python = 'def suma(a, b):\n    # dos "números"\n\n    return f(a, "ñ\\"x") + 10'
respond("```python\n" .. python .. "\n```")
code = assert(shown((string.gsub(python, "\n\n", "\n \n"))), "el código, tal cual")
local tones = { color(code, "def"), color(code, "suma"), color(code, "# dos"), color(code, '"ñ'), color(code, "10") }
for i = 1, #tones do for j = i + 1, #tones do assert(tones[i] ~= tones[j], i .. "=" .. j) end end
for lang, sample in pairs({ json = '{"a": [1, true, null], "b": "c"}', html = '<!-- x --><a href="y">z</a>',
    lua = "local x = 'a' -- fin", sql = "select * from t where a = 'b'", yaml = "nombre: 1 # x", css = "a { color: red; }",
    js = "const a = `x\ny`; /* sin cerrar", rust = "fn main() { let s = 'a'; }", raro = "¿qué? 'es' 5", [""] = "a \"sin cerrar" }) do
  respond("```" .. lang .. "\n" .. sample .. "\n```")
  assert(shown(sample), "cambia el código de " .. lang)
end
local long = string.rep("ñ", 100)
respond("```\n" .. long .. "\n```")
assert(shown(string.rep("ñ", 86) .. "\n" .. string.rep("ñ", 14)), "una línea larga se parte sin romper letras")

-- La última orden sale una sola vez: en «Ahora», no también en el historial.
watchers["torvis.history"]({ { time = 10, you = "antes", torvis = "uno", ok = true },
  { time = 30, you = "hola", torvis = "buenas", ok = true } })
local function times(value)
  local n = 0
  local function walk(node)
    if node.props.text == value then n = n + 1 end
    for _, child in ipairs(node.children) do walk(child) end
  end
  walk(tree)
  return n
end
send({ connected = true, state = "listening", heard = "hola", answer = "buenas" })
assert(times("hola") == 1 and times("buenas") == 1 and times("antes") == 1)
send({ connected = true, state = "thinking", heard = "hola", answer = "" })
assert(times("hola") == 2, "repetir una orden no esconde la anterior")
send({ connected = false, state = "offline" })
assert(times("hola") == 1)

-- Mientras se escribe, un bloque sin cerrar ya se ve como código.
respond("Toma:\n```python\ndef f():\n    return 1")
assert(shown("def f():\n    return 1") and text("copy.code"), "bloque a medias")

-- El texto va justificado: las líneas llenas se reparten de borde a borde y la
-- última de cada párrafo, no.
respond(string.rep("palabra de prueba ", 30) .. "\n\n## Título\n- uno **dos**, `tres`\n2. cuatro")
local spread, loose = 0, 0
local function count(n)
  if n.kind == "row" and n.props.width then
    if n.props.justify == "space_between" then spread = spread + 1 else loose = loose + 1 end
  end
  for _, child in ipairs(n.children) do count(child) end
end
count(tree)
assert(spread >= 3 and loose == 4, spread .. " y " .. loose)
assert(text("Título").props.fontWeight == "bold" and text("dos").props.fontWeight == "bold" and text("•") and text("2."))
assert(text("tres").props.fontFamily == "monospace")
assert(text("dime").props.maxWidth, "tu mensaje es una sola etiqueta")

-- Seleccionar: un campo sin marco, solo en la respuesta que se pida.
watchers["torvis.history"]({
  { time = 40, you = "vieja", torvis = "respuesta vieja", ok = true },
  { time = 50, you = "nueva", torvis = "respuesta nueva", ok = true },
})
local function inputs()
  local found = {}
  local function walk(n)
    if n.kind == "input" and n.props.multiline then table.insert(found, n.props.value) end
    for _, c in ipairs(n.children) do walk(c) end
  end
  walk(tree)
  return found
end
assert(#inputs() == 0 and shown("respuesta nueva") and shown("respuesta vieja"))
click("copy.select")
assert(#inputs() == 1 and inputs()[1] == "respuesta nueva" and not shown("respuesta nueva"), "la elegida pasa a campo")
click("copy.select_done")
assert(#inputs() == 0 and shown("respuesta nueva"))

-- Rendimiento: con el historial lleno de respuestas largas, redibujar (el
-- panel lo hace en cada fotograma) no puede volver a analizar cada mensaje.
-- Noctalia corta una llamada que se pasa de su presupuesto de CPU.
local big = {}
for i = 1, 40 do
  big[i] = { time = 100 + i, you = "pregunta " .. i, ok = true,
    torvis = string.rep("palabra con espacios ", 150) .. "`orden " .. i .. "`" }
end
watchers["torvis.history"](big)
-- Solo se dibujan las 15 más recientes; «Mostrar más» suma otras 15.
assert(text("pregunta 40") and text("pregunta 26") and not text("pregunta 25"))
click("history.more")
assert(text("pregunta 11") and not text("pregunta 10"))
local searchBox = find(function(n) return n.props.key == "history-search" end)
searchBox.props.onChange("pregunta 3")
assert(text("pregunta 3"), "al buscar se busca en todas")
searchBox = find(function(n) return n.props.key == "history-search" end)
searchBox.props.onChange("")
skipReuse = true
local started = os.clock()
for _ = 1, 30 do send({ connected = false, state = "offline" }) end
-- Medido el 17 de noviembre de 2026 en Lua 5.4: 3,5 ms por redibujo antes
-- de guardar el análisis (Noctalia desactivó el panel), 0,4 ms después.
local perFrame = (os.clock() - started) * 1000 / 30
skipReuse = false
assert(perFrame < 2, string.format("redibujar con 40 respuestas largas tarda %.2f ms", perFrame))

-- Integraciones · Explorar: tarjetas por grupo, una acción cada una; Google
-- va una sola vez, en Cuentas y calendario; Moodle, en Estudios.
local withMail = clone(cfg)
withMail.catalogo = {
  { id = "google", categoria = "cuentas", nombre = "Google", descripcion = "Gmail", activo = false, falta = {}, panel = true,
    terminal = "torvis --conectar google", niveles = { "leer", "organizar", "borradores", "enviar" }, nivel = "leer",
    sesion = { connected = false } },
}
watchers["torvis.config"](withMail)
category(4)
assert(text("integ.title") and text("connectors.group.cuentas") and text("integ.not_connected"))
assert(text("connectors.group.estudios") and text("integ.sub.moodle"))
assert(not text("connectors.group.trabajo"), "un grupo vacío no se muestra")
assert(not text("action.save"), "en Integraciones no hay Guardar si no hay nada que guardar")
-- Conectar abre el diálogo con los permisos reales del nivel; nada se pide aún.
local before = #requests
-- La primera tarjeta es la del navegador; la siguiente, Google.
local connects = {}
local function collectConnects(node)
  if node.props.text == "integ.connect" then table.insert(connects, node) end
  for _, child in ipairs(node.children) do collectConnects(child) end
end
collectConnects(tree)
connects[2].props.onClick()
assert(text("integ.connect_title") and text("integ.cap.read") and text("integ.readonly"))
assert(not text("integ.cap.send"), "solo lectura no promete enviar")
assert(#requests == before, "abrir el diálogo no conecta nada")
choose("catalog-google", 3)
assert(text("integ.cap.send") and text("catalog.send_hint"))
choose("catalog-google", 0)
click("integ.continue")
assert(last().action == "catalog_connect" and last().id == "google" and last().level == "leer")
watchers["torvis.result"]({ action = "catalog_connect", ok = true })
-- Esperando al navegador: el estado viene del núcleo, nunca de un temporizador.
withMail.catalogo[1].login = { estado = "en curso" }
watchers["torvis.config"](withMail)
assert(text("integ.waiting_title") and not text("integ.done_title"))
withMail.catalogo[1].login = { estado = "error", error = "Faltan permisos" }
watchers["torvis.config"](withMail)
assert(text("Faltan permisos") and text("integ.retry"))
click("integ.retry")
assert(last().action == "catalog_connect")
watchers["torvis.result"]({ action = "catalog_connect", ok = true })
withMail.catalogo[1].login = nil
withMail.catalogo[1].sesion = { connected = true, account = "ana@universidad.edu", level = "leer" }
watchers["torvis.config"](withMail)
assert(text("integ.done_title"), "conectado solo cuando el núcleo lo confirma")
click("integ.done")
assert(text("integ.title") and text("integ.manage"))
-- Conectadas · N y Gestionar: cuenta, permisos y Desconectar.
click("integ.connected")
assert(text("integ.connected_title") and text("ana@universidad.edu · catalog.level_leer"))
click("integ.manage")
assert(text("integ.manage_title") and text("integ.use") and text("integ.disconnect_note"))
click("catalog.disconnect")
assert(last().action == "catalog_disconnect" and last().id == "google")
watchers["torvis.result"]({ action = "catalog_disconnect", ok = true })
assert(text("integ.connected_title"), "tras desconectar vuelve a la lista")
withMail.catalogo = {}
watchers["torvis.config"](withMail)
assert(text("integ.none_connected"))
click("integ.explore")
watchers["torvis.config"](cfg)

-- De tus otras herramientas: los MCP de Claude Code, Codex…, con un
-- interruptor que se aplica al momento, sin borrador.
local withConnectors = clone(cfg)
withConnectors["importar.usar"] = { "codex.otro" }
withConnectors.catalogo = {}
withConnectors.importables = {
  { id = "claude-code.packet-tracer", fuente = "claude-code", fuente_nombre = "Claude Code", nombre = "packet-tracer",
    detalle = "uvx packet-tracer-mcp --stdio", usar = false, variables = 1 },
  { id = "claude-code.remoto", fuente = "claude-code", fuente_nombre = "Claude Code", nombre = "remoto",
    detalle = "https://x.ejemplo/mcp", usar = false, variables = 0, motivo = "Necesita cabeceras" },
  { id = "codex.otro", fuente = "codex", fuente_nombre = "Codex", nombre = "otro", detalle = "otro-mcp",
    usar = true, variables = 0 },
}
watchers["torvis.config"](withConnectors)
category(4)
assert(text("connectors.import_title") and text("Claude Code") and text("Codex") and text("packet-tracer"))
assert(text("Necesita cabeceras"))
local switches = {}
local function gatherSwitches(node)
  if node.kind == "toggle" then table.insert(switches, node) end
  for _, child in ipairs(node.children) do gatherSwitches(child) end
end
local importCard = assert(find(function(n)
  for _, child in ipairs(n.children) do
    if child.props.text == "connectors.import_title" then return true end
  end
end))
gatherSwitches(importCard)
assert(switches[1].props.checked == false and switches[2].props.enabled == false and switches[3].props.checked == true)
switches[1].props.onChange("true")
assert(last().action == "connector_use" and #last().ids == 2 and last().ids[1] == "codex.otro"
  and last().ids[2] == "claude-code.packet-tracer")
watchers["torvis.result"]({ action = "connector_use", ok = true })
switches[3].props.onChange(false)
assert(last().action == "connector_use" and #last().ids == 0, "apagar lo quita de la lista")
watchers["torvis.result"]({ action = "connector_use", ok = true })
assert(text("settings.restart_hint"), "los conectores se leen al arrancar")
assert(text("connectors.add_hint"))
withConnectors.importables = {}
watchers["torvis.config"](withConnectors)
assert(text("connectors.import_none"))
watchers["torvis.config"](cfg)

-- MCP propio: Añadir → En este equipo → elegir el programa con el
-- explorador → Comprobar → Guardar. El panel nunca ve un secreto.
category(4)
click("mcp.add")
assert(text("mcp.add_title") and text("mcp.remote") and text("integ.back"))
-- «Elegir» sale dos veces: 1, remoto; 2, en este equipo.
local function chooseKind(index)
  local found = {}
  local function walk(node)
    if node.props.text == "mcp.choose" then table.insert(found, node) end
    for _, child in ipairs(node.children) do walk(child) end
  end
  walk(tree)
  assert(#found == 2, "las dos formas de añadir")
  found[index].props.onClick()
end
chooseKind(2)
assert(text("mcp.local_title") and text("mcp.pick") and text("mcp.warning"))
local function mcpInput(key)
  local prefix = "mcp-" .. key .. "-"
  return find(function(n) return n.kind == "input" and string.sub(tostring(n.props.key), 1, #prefix) == prefix end)
end
assert(not mcpInput("comando") and not mcpInput("args") and not mcpInput("variables"),
  "lo avanzado va plegado: a la vista solo el programa y el nombre")
assert(text("mcp.check").props.enabled == false, "sin programa no hay nada que comprobar")
-- Volver lleva a elegir el tipo.
click("integ.back")
assert(text("mcp.add_title"))
chooseKind(2)
-- El explorador: sin archivos ocultos, carpetas y archivos, y subir.
click("mcp.pick")
assert(text("mcp.browse_title") and text("Proyectos") and text("notas.txt") and not text(".oculto"))
click("Proyectos")
assert(text("apuntes-mcp") and text("~/Proyectos"))
click("mcp.browse_up")
assert(text("notas.txt"), "subir vuelve a la carpeta de arriba")
click("Proyectos")
local filter = assert(mcpInput("browse-filter"))
filter.props.onChange("apun")
assert(text("apuntes-mcp") and not text("leeme.md"), "buscar filtra la carpeta")
click("apuntes-mcp")
assert(text("mcp.local_title") and text("~/Proyectos/apuntes-mcp") and text("mcp.change"))
assert(text("mcp.check").props.enabled ~= false)
-- Volver desde el explorador deja el formulario como estaba.
click("mcp.change")
click("integ.back")
assert(text("mcp.local_title") and text("~/Proyectos/apuntes-mcp"))
-- Más opciones: argumentos y variables.
click("mcp.more")
mcpInput("args").props.onChange("--carpeta\n/home/ana/Notas\n")
mcpInput("variables").props.onChange("API_KEY")
assert(text("mcp.save").props.enabled == false, "primero se comprueba")
click("mcp.check")
local def = last().definition
assert(last().action == "mcp_check" and def.comando == "~/Proyectos/apuntes-mcp" and def.args[2] == "/home/ana/Notas"
  and #def.args == 2 and def.variables[1] == "API_KEY" and def.nombre == "apuntes-mcp",
  "sin nombre, el del programa")
watchers["torvis.result"]({ action = "mcp_check", ok = true })
watchers["torvis.result"]({ action = "mcp_check", ok = true,
  herramientas = { { nombre = "buscar", descripcion = "Busca" }, { nombre = "borrar", descripcion = "Borra" } } })
assert(text("mcp.tools") and text("buscar") and text("borrar"))
local mcpToggles = {}
local function gatherMcp(node)
  if node.kind == "toggle" then table.insert(mcpToggles, node) end
  for _, child in ipairs(node.children) do gatherMcp(child) end
end
gatherMcp(tree)
mcpToggles[#mcpToggles].props.onChange(false)   -- apagar «borrar»
click("mcp.save")
assert(last().action == "mcp_save" and last().definition.desactivadas[1] == "borrar")
watchers["torvis.result"]({ action = "mcp_save", ok = true })
watchers["torvis.result"]({ action = "mcp_save", ok = true, id = "apuntes-mcp" })
assert(last().action == "connector_use" and last().ids[#last().ids] == "torvis.apuntes-mcp", "se activa al guardar")
watchers["torvis.result"]({ action = "connector_use", ok = true })
assert(text("mcp.saved_secret") and text("integ.title"))
-- Un fallo al comprobar se muestra en el formulario, sin cerrarlo.
click("mcp.add")
chooseKind(2)
click("mcp.pick")
click("notas.txt")
click("mcp.check")
watchers["torvis.result"]({ action = "mcp_check", ok = false, error = "No encuentro un programa" })
assert(text("No encuentro un programa") and text("mcp.local_title"))
click("integ.close")

-- MCP remoto: la dirección y, si pide clave, un interruptor. Sin clave se
-- comprueba antes de guardar; con clave se guarda y la clave va por terminal.
click("mcp.add")
chooseKind(1)
assert(text("mcp.remote_title") and text("mcp.remote_warning") and text("mcp.check_first_remote"))
assert(not text("mcp.warning") and not mcpInput("cabeceras"), "la cabecera va en Más opciones")
assert(text("mcp.check").props.enabled == false, "sin dirección no hay nada que comprobar")
mcpInput("url").props.onChange(" https://www.docs.ejemplo.com/mcp ")
assert(text("mcp.check").props.enabled ~= false, "escribir la dirección activa Comprobar")
assert(text("mcp.save").props.enabled == false, "sin clave, primero se comprueba")
click("mcp.check")
def = last().definition
assert(last().action == "mcp_check" and def.transporte == "remoto" and def.url == "https://www.docs.ejemplo.com/mcp"
  and #def.cabeceras == 0 and def.comando == nil and def.nombre == "docs.ejemplo.com")
watchers["torvis.result"]({ action = "mcp_check", ok = false, error = "El servidor pide una clave (HTTP 401)." })
assert(text("El servidor pide una clave (HTTP 401).") and text("mcp.remote_title"))
local keyToggle = assert(find(function(n) return n.kind == "toggle" end))
keyToggle.props.onChange(true)
assert(text("mcp.check_or_save") and text("mcp.save").props.enabled ~= false, "con clave se guarda sin comprobar")
click("mcp.save")
assert(last().action == "mcp_save" and last().definition.cabeceras[1] == "Authorization", "la cabecera habitual")
watchers["torvis.result"]({ action = "mcp_save", ok = true, id = "docs-ejemplo-com" })
watchers["torvis.result"]({ action = "connector_use", ok = true })
assert(text("mcp.saved_secret"), "dice la orden para escribir la clave en la terminal")
-- Otra cabecera, en Más opciones.
click("mcp.add")
chooseKind(1)
mcpInput("url").props.onChange("https://api.ejemplo.com/mcp")
find(function(n) return n.kind == "toggle" end).props.onChange(true)
click("mcp.more")
mcpInput("cabeceras").props.onChange("X-Api-Key")
click("mcp.save")
assert(last().definition.cabeceras[1] == "X-Api-Key")
click("integ.close")
watchers["torvis.config"](cfg)

-- MCP remoto con inicio de sesión (OAuth): Comprobar lo detecta, el
-- formulario cambia solo, Guardar abre el navegador y el panel espera.
click("mcp.add")
chooseKind(1)
mcpInput("url").props.onChange("https://notas.ejemplo.com/mcp")
click("mcp.check")
watchers["torvis.result"]({ action = "mcp_check", ok = false, oauth = true, error = "Pide iniciar sesión" })
assert(text("mcp.login_title") and text("mcp.save_login") and not text("mcp.needs_key"), "sin interruptor de clave")
assert(not text("Pide iniciar sesión"), "no es un error: el formulario cambia a iniciar sesión")
click("mcp.save_login")
assert(last().action == "mcp_save" and last().definition.acceso == "oauth" and #last().definition.cabeceras == 0)
watchers["torvis.result"]({ action = "mcp_save", ok = true, id = "notas-ejemplo-com" })
assert(last().action == "mcp_login" and last().id == "notas-ejemplo-com", "al guardar, abre el navegador")
assert(requests[#requests - 1].action == "connector_use", "y lo activa")
watchers["torvis.result"]({ action = "connector_use", ok = true })
assert(text("mcp.login_waiting") and text("mcp.login_cancel") and text("mcp.remote_edit_title"),
  "el diálogo sigue abierto esperando")
-- Mientras espera, pide la configuración cada dos segundos.
local beforePoll = #requests
onFrameTick("1000")
onFrameTick("1000")
assert(#requests == beforePoll + 1 and last().action == "config")
local function withLogin(login, sesion)
  local next = clone(cfg)
  next.importables = { { id = "torvis.notas-ejemplo-com", fuente = "torvis", fuente_nombre = "Torvis",
    nombre = "notas.ejemplo.com", detalle = "https://notas.ejemplo.com/mcp", usar = true, variables = 0,
    sesion = sesion, login = login, propio = { id = "notas-ejemplo-com", nombre = "notas.ejemplo.com",
      transporte = "remoto", url = "https://notas.ejemplo.com/mcp", cabeceras = {}, acceso = "oauth", desactivadas = {} } } }
  watchers["torvis.config"](next)
end
withLogin({ estado = "cancelado" }, false)
assert(text("mcp.login_waiting"), "el estado del intento anterior no cuenta hasta ver el nuevo")
withLogin({ estado = "en curso" }, false)
assert(text("mcp.login_waiting"))
withLogin({ estado = "conectado", herramientas = { { nombre = "leer", descripcion = "Lee" } } }, true)
assert(text("mcp.login_done") and text("mcp.login_again") and text("leer"), "al conectar, sus herramientas")
beforePoll = #requests
onFrameTick("1000")
onFrameTick("1000")
assert(#requests == beforePoll, "ya no espera: no pide nada más")
-- Cancelar un intento.
click("mcp.login_again")
assert(last().action == "mcp_login")
withLogin({ estado = "en curso" }, true)
click("mcp.login_cancel")
assert(last().action == "mcp_login_cancel" and last().id == "notas-ejemplo-com")
withLogin({ estado = "cancelado" }, false)
assert(text("mcp.login_needed") and text("mcp.login_start"))
-- Gestionar desde la lista abre el mismo formulario con su sesión.
click("integ.close")
withLogin({ estado = "denegado", error = "No concediste el acceso." }, false)
category(4)
click("integ.manage")
assert(text("mcp.remote_edit_title") and text("No concediste el acceso.") and text("mcp.login_start"))
click("integ.close")
watchers["torvis.config"](cfg)

-- Gestionar un Google conectado: activarlo, cambiar de nivel (reautoriza) y
-- desconectar. Spotify se conecta en la terminal: su secreto no pasa por aquí.
local withCatalog = clone(cfg)
withCatalog.catalogo = {
  { id = "google", categoria = "cuentas", nombre = "Google", descripcion = "Gmail y Drive", activo = true, falta = {}, panel = true,
    terminal = "torvis --conectar google", niveles = { "leer", "organizar", "borradores", "enviar" }, nivel = "leer",
    sesion = { connected = true, account = "ana@ejemplo.com", level = "leer" } },
  { id = "spotify", categoria = "musica", nombre = "Spotify", descripcion = "Listas", activo = false, falta = {}, panel = false,
    terminal = "torvis --conectar spotify", sesion = { connected = false } },
}
withCatalog.importables = {}
watchers["torvis.config"](withCatalog)
category(4)
assert(text("connectors.group.musica") and text("integ.connected"))
connects = {}
collectConnects(tree)
assert(#connects == 2)
connects[2].props.onClick()   -- tras el navegador, la única sin conectar: Spotify
assert(text("integ.terminal_title") and text("catalog.terminal"))
click("integ.close")
click("integ.manage")
assert(text("integ.manage_title"))
local toggles = {}
local function gatherToggles(node)
  if node.kind == "toggle" then table.insert(toggles, node) end
  for _, child in ipairs(node.children) do gatherToggles(child) end
end
gatherToggles(tree)
assert(toggles[1].props.checked == true)
toggles[1].props.onChange(false)
assert(last().action == "catalog_use" and #last().ids == 0)
watchers["torvis.result"]({ action = "catalog_use", ok = true })
choose("catalog-google", 3)
assert(text("catalog.send_hint") and text("catalog.reconnect"))
click("catalog.reconnect")
assert(last().action == "catalog_connect" and last().id == "google" and last().level == "enviar")
watchers["torvis.result"]({ action = "catalog_connect", ok = false, error = "cancelado" })
assert(text("integ.connect_title"), "un fallo no da por conectado")
click("integ.close")
watchers["torvis.config"](cfg)

-- La bienvenida se vuelve a abrir desde Ajustes → Personal; «Ahora no» solo
-- marca que ya se vio.
category(0)
if not text("welcome.reopen") then click("settings.advanced") end
click("welcome.reopen")
assert(text("welcome.hello_title"))
-- Sin Ollama, su tarjeta lo instala en una terminal.
cfg.engine_programs = {}
watchers["torvis.config"](cfg)
click("welcome.next")
press("guide-in-ollama")
assert(last().action == "engine_connect" and last().id == "ollama", "sin Ollama, el botón lo instala")
click("welcome.back")
-- Lo elegido en «¿Con qué cuenta me usas?» se guarda al terminar.
cfg.engine_programs = { ollama = true }
watchers["torvis.config"](cfg)
click("welcome.next")
press("guide-ollama")
watchers["torvis.result"]({ action = "engine_models", ok = true, data = { ok = true, grupos = {
  { id = "ollama", modelos = { { value = "qwen-x", label = "Qwen" } } } } } })
for _ = 1, 6 do click("welcome.next") end
click("welcome.finish")
do
  local kept = {}
  for _, change in ipairs(last().changes) do kept[change.key] = change.value end
  assert(kept["motor.tipo"] == "abierto" and kept["motor.modelo"] == "qwen-x")
end
result("save", false)
category(0)
click("action.discard")
if not text("welcome.reopen") then click("settings.advanced") end
click("welcome.reopen")
click("welcome.later")
assert(last().action == "save" and #last().changes == 1 and last().changes[1].key == "panel.bienvenida")
result("save", true)
assert(not text("welcome.hello_title") and text("home.title"))

-- Nueva conversación: petición real y confirmación solo tras el evento del núcleo.
onIpc("tab", "chat")
send({ connected = true, state = "listening" })
click("chat.new")
assert(last().action == "reset_conversation")
result("reset_conversation", true)
assert(not text("chat.reset_done"))
result("session_reset", true)
assert(text("chat.reset_done"))
send({ connected = true, state = "thinking" })
assert(not text("chat.new").props.enabled)
send({ connected = true, state = "listening", paused = true })
assert(not text("chat.new").props.enabled)
send({ connected = false })
assert(not text("chat.new").props.enabled)
-- Escribir a Torvis: solo en reposo (también en pausa), Enter o el botón
-- envían, y el campo se vacía solo cuando el núcleo acepta la orden.
local function askInput() return find(function(n) return n.kind == "input" and string.sub(tostring(n.props.key), 1, 4) == "ask-" end) end
local function sendButton() return find(function(n) return n.props.tooltip == "chat.send" end) end
assert(text("chat.ask_offline") and sendButton().props.enabled == false)
send({ connected = true, state = "thinking" })
assert(text("chat.ask_busy") and sendButton().props.enabled == false)
send({ connected = true, state = "listening", paused = true })
assert(text("chat.ask_hint") and sendButton().props.enabled ~= false)
local before = #requests
askInput().props.onChange("   ")
click("chat.send")
assert(#requests == before, "una orden vacía no se envía")
askInput().props.onChange("  abre Zen  ")
click("chat.send")
assert(last().action == "ask" and last().text == "abre Zen")
assert(sendButton().props.enabled == false, "no se envía otra mientras espera")
result("ask", false)
assert(text("fallo simulado") and askInput().props.value == "  abre Zen  ", "el texto se conserva")
askInput().props.onSubmit("qué tengo mañana")
assert(last().action == "ask" and last().text == "qué tengo mañana")
local oldKey = askInput().props.key
result("ask", true)
assert(askInput().props.key ~= oldKey and askInput().props.value == "", "aceptada: el campo se vacía")
send({ connected = true, state = "listening", approval = { id = "a1", summary = "x" } })
assert(sendButton().props.enabled == false)

-- Una sección de Ajustes por IPC; una desconocida no hace nada.
onIpc("section", "connectors")
assert(text("connectors.import_title"))
onIpc("section", "otra-cosa")
assert(text("connectors.import_title"))

-- Tu día: la tarjeta del resumen sustituye a los ejemplos de Inicio.
onIpc("tab", "home")
send({ connected = true, state = "listening", day = {
  items = { { dia = "mañana", hora = "15:00", tipo = "examen", texto = "examen de Redes" } },
  correos = { { de = "Marina Vega", asunto = "Cambio de aula" } } } })
assert(text("home.day") and text("examen de Redes") and text("mañana · 15:00") and text("Cambio de aula"))
assert(not text("home.example.desktop"))
local function homeScrolls() return find(function(n) return n.kind == "scroll" end) ~= nil end
assert(homeScrolls(), "con Tu día, Inicio se desplaza en vez de desbordar")
send({ connected = true, state = "listening", day = { items = {}, correos = {} } })
assert(not text("home.day") and text("home.example.desktop"))
assert(not homeScrolls(), "sin Tu día, Inicio sigue centrado")

-- Panel con las imágenes del robot: la cara del estado en la cabecera.
robotFiles = true
dofile(plugin .. "/panel.luau")
send({ connected = true, state = "hearing" })
assert(find(function(n) return n.kind == "image" and n.props.path == "assets/cuerpo/torvis-escucha-1.png" end))
send({ connected = true, state = "speaking" })
assert(find(function(n) return n.kind == "image" and n.props.path == "assets/cuerpo/torvis-habla-1.png" end))
onFrameTick("200")
assert(find(function(n) return n.kind == "image" and n.props.path == "assets/cuerpo/torvis-habla-2.png" end))
send({ connected = true, state = "listening", error = "fallo real" })
assert(text("state.error") and text("fallo real"))
onIpc("tab", "home")
send({ connected = true, state = "listening", answer = "respuesta del núcleo" })
assert(text("respuesta del núcleo"))
click("service.stop")
assert(last().action == "systemd" and last().verb == "stop")
result("systemd", false)
assert(text("fallo simulado"))
click("action.compact")
assert(state.openPanel == "tomyjc/torvis:compact")

-- La superficie compacta mantiene visibles las decisiones y permite reintentos.
panel.render = function(t) tree = t end
dofile(plugin .. "/compact.luau")
onOpen()
send({ connected = true, state = "approval", approval = { id = "compact-a", summary = "operación",
  preview = "rm a …", more = true } })
assert(text("rm a …") and text("approval.more"))
assert(text("approval.title"))
click("approval.no")
assert(last().answer == false and last().id == "compact-a")
assert(not text("approval.yes").props.enabled)
result("approve", false)
assert(text("approval.yes").props.enabled)
send({ connected = true, state = "listening", paused = true })
click("action.resume")
assert(last().action == "pause")
click("action.expand")
assert(state.openPanel == "tomyjc/torvis:panel")
robotFiles = false

-- Widget de la barra: sin las imágenes del robot, los iconos de siempre.
local bar
barWidget = {
  render = function(t) bar = t end,
  isVertical = function() return false end,
  setTooltip = function(rows) barTooltip = rows end,
}
local function inBar(kind, predicate)
  return find(function(n) return n.kind == kind and (predicate == nil or predicate(n)) end, bar)
end
local function face() local n = inBar("image"); return n and n.props.path end
dofile(plugin .. "/widget.luau")
assert(inBar("glyph") and not inBar("image"))
assert(not inBar("label"))   -- sin etiqueta salvo en una autorización
send({ connected = true, state = "approval", approval = { id = "a2" } })
assert(inBar("glyph", function(n) return n.props.name == "alert-triangle" end))
assert(inBar("label", function(n) return n.props.text == "state.approval" end))
send({ connected = true, state = "starting", paused = true })
assert(inBar("glyph", function(n) return n.props.name == "microphone-off" end))

-- Oyendo el equipo: la oreja se ve siempre.
send({ connected = true, state = "listening", listening = { active = true, since = "11:50" } })
assert(inBar("glyph", function(n) return n.props.name == "ear" end))
send({ connected = true, state = "listening", listening = { active = false } })
assert(not inBar("glyph", function(n) return n.props.name == "ear" end))

-- Tareas en segundo plano: un círculo con su número sobre el icono.
send({ connected = true, state = "listening" })
assert(not inBar("label"), "sin tareas no hay círculo")
send({ connected = true, state = "listening", tasks = { { texto = "descarga Moodle" }, { texto = "ordena" } } })
local circle = inBar("row", function(n) return n.props.radius == n.props.width and n.props.fill == "primary" end)
assert(circle and circle.props.translateX, "el círculo se pinta sobre la esquina")
assert(inBar("label", function(n) return n.props.text == "2" end))
local listed = false
for _, row in ipairs(barTooltip) do
  if row[1] == "tooltip.tasks" and string.find(row[2], "descarga Moodle", 1, true) then listed = true end
end
assert(listed, "el tooltip dice cuáles son")
local many = {}
for i = 1, 12 do many[i] = { texto = "t" .. i } end
send({ connected = true, state = "listening", tasks = many })
assert(inBar("label", function(n) return n.props.text == "9+" end))
send({ connected = true, state = "listening", tasks = {} })
assert(not inBar("label"))
-- La orden de ahora también cuenta.
send({ connected = true, state = "thinking", order = "pon una canción", tasks = {} })
assert(inBar("label", function(n) return n.props.text == "1" end), "una orden normal sale como 1")
send({ connected = true, state = "thinking", order = "abre un vídeo", tasks = { { texto = "a" }, { texto = "b" } } })
assert(inBar("label", function(n) return n.props.text == "3" end))
local now = false
for _, row in ipairs(barTooltip) do
  if row[1] == "tooltip.tasks" and string.find(row[2], "tooltip.now", 1, true) then now = true end
end
assert(now, "el tooltip distingue la orden de ahora")
send({ connected = true, state = "listening", tasks = {} })
assert(not inBar("label"), "al terminar, el círculo desaparece")

-- Con las imágenes instaladas: el robot, animado por fotogramas según el estado.
robotFiles = true
local interval
noctalia.setUpdateInterval = function(ms) interval = ms end
dofile(plugin .. "/widget.luau")
send({ connected = true, state = "listening" })
assert(face() == "assets/cabeza/torvis-reposo.png")
assert(interval == 3600)                       -- quieto hasta el parpadeo
update(); assert(face() == "assets/cabeza/torvis-parpadeo.png" and interval == 140)
update(); assert(face() == "assets/cabeza/torvis-reposo.png")
send({ connected = true, state = "hearing" })  -- estado nuevo: su secuencia empieza de cero
assert(face() == "assets/cabeza/torvis-escucha-1.png" and interval == 230)
update(); assert(face() == "assets/cabeza/torvis-escucha-2.png")
update(); assert(face() == "assets/cabeza/torvis-escucha-1.png")   -- y se repite
send({ connected = true, state = "speaking" })
local seen = {}
for _ = 1, 4 do update(); seen[face()] = true end
assert(seen["assets/cabeza/torvis-habla-1.png"] and seen["assets/cabeza/torvis-habla-2.png"])
send({ connected = true, state = "thinking" })
assert(face() == "assets/cabeza/torvis-pensando-1.png")
send({ connected = false })
assert(face() == "assets/cabeza/torvis-dormido.png" and interval == 5000)   -- fijo: pocos repasos
send({ connected = true, state = "approval", approval = { id = "a5" } })
assert(face() == "assets/cabeza/torvis-duda.png")
assert(inBar("row", function(n) return n.props.border == "error" end))     -- aro rojo: te pide permiso
-- Desactivado en los ajustes del widget: vuelven los iconos.
widgetConfig.robot = false
send({ connected = true, state = "listening" })
assert(inBar("glyph") and not inBar("image"))
for key in pairs(used) do print(key) end

