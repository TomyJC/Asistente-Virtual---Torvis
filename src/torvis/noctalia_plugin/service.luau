--!nonstrict
-- Servicio del plugin: la única pieza que habla con Torvis.
--
-- `torvis --subscribe` escribe un evento JSON por línea mientras Torvis está en
-- marcha. runStream no avisa cuando el proceso termina, así que la orden añade
-- una línea {"event":"disconnected"} al acabar y update() vuelve a conectar.
--
-- El widget y el panel no ejecutan nada: publican una petición en
-- "torvis.request" y este servicio la atiende. Así hay un solo sitio que lanza
-- procesos, siempre con argumentos separados (sin pasar por el shell).
--
-- La aprobación con clic NO se expone por onIpc: si se pudiera aprobar con
-- `noctalia msg plugin …`, cualquier proceso podría hacerlo. Torvis además
-- comprueba que quien aprueba desciende de Noctalia y no de Claude.

local RETRY_MS = 2000
local ANSWER_LIMIT = 12000   -- entera: recortada, el código perdía su principio

local function answerTail(text)
  if #text <= ANSWER_LIMIT then
    return text
  end
  local first = #text - ANSWER_LIMIT + 4 -- reservar los tres bytes de «…»
  -- string.sub cuenta bytes: saltar la continuación de un carácter UTF-8.
  while first <= #text do
    local byte = string.byte(text, first)
    if byte < 128 or byte >= 192 then
      break
    end
    first = first + 1
  end
  return "…" .. string.sub(text, first)
end

local command = nil -- prefijo de la orden: { python, "-m", "torvis" }
local streaming = false
local discovering = false
local previewing = false
local snap = {
  connected = false,
  state = "offline",
  paused = false,
  heard = "",
  answer = "",
  approval = nil,
  error = nil,
}

local function loadCommand()
  local raw = noctalia.readFile("torvis-command.json")
  if raw then
    local value = noctalia.json.decode(raw)
    if type(value) == "table" and #value > 0 then
      return value
    end
  end
  if noctalia.commandExists("torvis") then
    return { "torvis" }
  end
  return nil
end

-- Los niveles de Google que acepta --nivel (catalogo.GOOGLE.niveles).
local CATALOG_LEVELS = { leer = true, organizar = true, borradores = true, enviar = true }

local function argv(extra)
  local out = table.clone(command)
  for _, arg in ipairs(extra) do
    table.insert(out, arg)
  end
  return out
end

local function quote(text)
  return "'" .. (string.gsub(text, "'", "'\\''")) .. "'"
end

local function publish()
  noctalia.state.set("torvis.snap", snap)
end

local function decode(text)
  local first = string.match(text or "", "[^\n]+")
  if first == nil then
    return nil
  end
  local value = noctalia.json.decode(first)
  return type(value) == "table" and value or nil
end

local function refreshHistory()
  if command == nil then
    return
  end
  noctalia.runAsync(argv({ "--history", "40" }), function(result)
    local list = noctalia.json.decode(result.stdout or "")
    if result.exitCode == 0 and type(list) == "table" then
      noctalia.state.set("torvis.history", list)
      noctalia.state.set("torvis.history_error", false)
    else
      noctalia.state.set("torvis.history_error", true)
    end
  end)
end

local function refreshConfig()
  if command == nil then
    return
  end
  noctalia.runAsync(argv({ "--get-config" }), function(result)
    local values = decode(result.stdout)
    if result.exitCode == 0 and values then
      noctalia.state.set("torvis.config", values)
    else
      noctalia.state.set("torvis.config", { error = noctalia.string.trim(result.stderr or "") })
    end
  end)
end

-- Lanza un proceso y dice si arrancó. Noctalia no documenta qué devuelve
-- runAsync y puede no devolver nada al arrancar bien: solo un error al
-- llamarla o un false explícito cuentan como fallo. Tratar nil como fallo
-- avisaba de un error mientras la orden se ejecutaba con normalidad.
local function launch(args, callback)
  local called, started = pcall(noctalia.runAsync, args, callback)
  return called and started ~= false
end

local function refreshOptions()
  if command == nil or discovering then return end
  discovering = true
  local started = launch(argv({ "--get-options" }), function(result)
    discovering = false
    local values = decode(result.stdout)
    noctalia.state.set("torvis.options", result.exitCode == 0 and values or { error = true })
  end)
  if not started then
    discovering = false
    noctalia.state.set("torvis.options", { error = true })
  end
end

local function onLine(line)
  local event = noctalia.json.decode(line)
  if type(event) ~= "table" then
    return
  end
  local kind = event.event
  if kind == "level" then
    -- Llega unas once veces por segundo: va aparte y no republica el estado.
    noctalia.state.set("torvis.level", { rms = event.rms, threshold = event.threshold })
    return
  end
  if kind == "tried" then
    noctalia.state.set("torvis.tried", { text = event.text or "", named = event.named == true })
    return
  end
  if kind == "snapshot" then
    snap.connected = true
    snap.state = event.state or "listening"
    snap.paused = event.paused == true
    snap.heard = event.heard or ""
    snap.answer = answerTail(event.answer or "")
    snap.approval = event.approval
    snap.error = event.error
    snap.reset_pending = event.reset_pending == true
    snap.conversation = event.conversation == true
    snap.wake = event.wake == true
    snap.tasks = type(event.tasks) == "table" and event.tasks or {}
    snap.order = type(event.order) == "string" and event.order or nil
    snap.microphone = event.microphone
    snap.day = event.day
    snap.listening = type(event.listening) == "table" and event.listening or nil
    refreshHistory()
  elseif kind == "state" then
    local finished = (snap.state == "speaking" or snap.state == "thinking") and event.state == "listening"
    snap.state = event.state
    if event.state ~= "listening" then
      noctalia.state.set("torvis.level", nil) -- el micrófono deja de medirse
    end
    if finished then
      refreshHistory() -- una orden terminó: ya está en el historial
    end
  elseif kind == "microphone" then
    snap.microphone = event.name
  elseif kind == "tasks" then
    snap.tasks = type(event.tasks) == "table" and event.tasks or {}
    snap.order = type(event.order) == "string" and event.order or nil
  elseif kind == "day" then
    snap.day = { items = event.items or {}, correos = event.correos or {} }
  elseif kind == "conversation" then
    snap.conversation = event.active == true
    snap.wake = event.wake == true
  elseif kind == "paused" then
    snap.paused = event.paused == true
  elseif kind == "heard" then
    snap.heard = event.text or ""
    snap.answer = ""
    snap.error = nil
  elseif kind == "say" then
    local text = event.text or ""
    snap.answer = snap.answer == "" and text or (snap.answer .. (event.gap or " ") .. text)
    snap.answer = answerTail(snap.answer)
  elseif kind == "approval" then
    snap.approval = { id = event.id, summary = event.summary, tool = event.tool,
      detail = event.detail, preview = event.preview, more = event.more }
    noctalia.notify(noctalia.tr("notify.approval"), event.summary or "")
  elseif kind == "approval_done" then
    if snap.approval and snap.approval.id == event.id then
      snap.approval = nil
    end
  elseif kind == "listening" then
    snap.listening = event
  elseif kind == "error" then
    snap.error = event.text
  elseif kind == "session_reset" then
    snap.reset_pending = false
    if event.ok then
      snap.heard, snap.answer, snap.error = "", "", nil
    end
    noctalia.state.set("torvis.result", { action = "session_reset", ok = event.ok, error = event.error })
  elseif kind == "engine" then
    noctalia.state.set("torvis.result", { action = "engine_changed", ok = event.ok == true, name = event.name,
      error = event.error })
    return
  elseif kind == "disconnected" or kind == "unavailable" then
    streaming = false
    snap.connected = false
    snap.conversation = false
    snap.wake = false
    snap.tasks = {}
    snap.order = nil
    snap.state = "offline"
    snap.approval = nil
    snap.reset_pending = false
    snap.microphone = nil
    snap.listening = nil
    noctalia.state.set("torvis.level", nil)
  end
  publish()
end

local function startStream()
  if streaming or command == nil then
    return
  end
  local parts = {}
  for _, arg in ipairs(argv({ "--subscribe" })) do
    table.insert(parts, quote(arg))
  end
  local cmd = table.concat(parts, " ") .. [[ 2>/dev/null; printf '\n{"event":"disconnected"}\n']]
  streaming = noctalia.runStream(cmd, onLine)
end

local function report(action, result)
  local reply = decode(result.stdout)
  local ok = result.exitCode == 0 and not result.timedOut and not (reply and reply.ok == false)
  local message = (reply and reply.error) or noctalia.string.trim(result.stderr or "")
  if result.timedOut then
    -- Noctalia corta las órdenes largas: decirlo, no un «falló» sin motivo.
    message = noctalia.tr("notify.timeout")
  end
  noctalia.state.set("torvis.result", { action = action, ok = ok, error = (not ok) and message or nil })
  if not ok and action ~= "save" then
    noctalia.notifyError("Torvis", message ~= "" and message or noctalia.tr("notify.failed"))
  end
end

-- Si el proceso no puede arrancar, resolver también la espera del panel.
local function run(args, callback)
  if not launch(args, callback) then
    callback({ exitCode = 1, stderr = noctalia.tr("notify.failed") })
  end
end

local function handle(request)
  if type(request) ~= "table" then
    return
  end
  local action = request.action
  if action == "systemd" and request.verb == "stop" then
    run({ "systemctl", "--user", "stop", "torvis" }, function(result)
      report(action, result)
    end)
    return
  end
  if action == "systemd" and (request.verb == "start" or request.verb == "restart") then
    -- reset-failed antes: systemd cuenta también los reinicios manuales para
    -- StartLimitBurst, y varios «Reiniciar» seguidos lo dejarían bloqueado
    -- («start of the service was attempted too often»). Los fallos en bucle
    -- siguen limitados, porque esos reinicios no pasan por aquí.
    local function systemctl()
      run({ "systemctl", "--user", "reset-failed", "torvis" }, function(_)
        run({ "systemctl", "--user", request.verb, "torvis" }, function(result)
          report(action, result)
        end)
      end)
    end
    -- Sin el servicio instalado, se instala primero: el botón «Arrancar»
    -- no debe fallar con «Unit torvis.service not found».
    local unit = noctalia.expandPath("~/.config/systemd/user/torvis.service")
    if not noctalia.fileExists(unit) and command ~= nil then
      run(argv({ "--install-service" }), function(result)
        if result.exitCode ~= 0 then
          report(action, result)
          return
        end
        run({ "systemctl", "--user", "enable", "torvis" }, function(_)
          systemctl()
        end)
      end)
    else
      systemctl()
    end
    return
  end
  if command == nil then
    noctalia.notifyError("Torvis", noctalia.tr("notify.not_installed"))
    noctalia.state.set("torvis.result", { action = action, ok = false, error = noctalia.tr("notify.not_installed") })
    return
  end
  if action == "approve" and type(request.id) == "string" then
    run(argv({ "--approve", request.id, request.answer == true and "si" or "no" }), function(result)
      report(action, result)
    end)
  elseif action == "reset_conversation" then
    snap.reset_pending = true
    publish()
    run(argv({ "--reset-conversation" }), function(result)
      report(action, result)
      local reply = decode(result.stdout)
      if result.exitCode ~= 0 or result.timedOut or not reply or not reply.ok then
        snap.reset_pending = false
        publish()
      end
    end)
  elseif action == "ask" and type(request.text) == "string" then
    -- Un solo argumento con «=»: un texto que empiece por «-» no se toma por
    -- otra opción de la línea de órdenes.
    run(argv({ "--ask=" .. request.text }), function(result)
      report(action, result)
    end)
  elseif action == "interrupt" then
    run(argv({ "--interrupt" }), function(result)
      report(action, result)
    end)
  elseif action == "elevenlabs_voices" then
    -- Sin argumentos del panel: la clave la lee Torvis del llavero y nunca
    -- vuelve; solo llegan los nombres de las voces y el uso.
    run(argv({ "--voces-elevenlabs" }), function(result)
      local reply = decode(result.stdout)
      local ok = result.exitCode == 0 and reply ~= nil and reply.ok == true
      noctalia.state.set("torvis.result", { action = action, ok = ok,
        data = ok and reply or { ok = false, error = reply and reply.error or noctalia.tr("notify.failed") } })
    end)
  elseif action == "engine_models" or action == "engine_favorite" then
    -- La lista de modelos no lleva nada del panel: las claves las lee Torvis
    -- del llavero y aquí solo llegan nombres. Un favorito es «servicio/modelo».
    local args = { "--modelos-motor" }
    if action == "engine_favorite" then
      local id = request.id
      if type(id) ~= "string" or #id > 140 or not string.match(id, "^%l+/[%w._:/@-]+$") then
        noctalia.state.set("torvis.result", { action = action, ok = false, error = noctalia.tr("notify.failed") })
        return
      end
      args = { "--modelo-favorito", id }
    end
    run(argv(args), function(result)
      local reply = decode(result.stdout)
      local ok = result.exitCode == 0 and reply ~= nil and reply.ok == true
      noctalia.state.set("torvis.result", { action = action, ok = ok,
        data = ok and reply or { ok = false, error = reply and reply.error or noctalia.tr("notify.failed") } })
    end)
  elseif action == "engine_apply" then
    -- Sin datos del panel: Torvis lee lo que se acaba de guardar.
    run(argv({ "--aplicar-ia" }), function(result)
      local reply = decode(result.stdout)
      local ok = result.exitCode == 0 and reply ~= nil and reply.ok == true
      noctalia.state.set("torvis.result", { action = action, ok = ok, running = ok and reply.running == true })
    end)
  elseif action == "engine_cancel" then
    run(argv({ "--cancelar-ia" }), function() refreshConfig() end)
  elseif action == "engine_usage" then
    -- Siempre esta página: el panel no elige qué se abre.
    run({ "xdg-open", "https://chatgpt.com/settings/usage" }, function() end)
  elseif action == "engine_connect" or action == "engine_disconnect" then
    -- Solo un servicio de esta lista. La clave se escribe en la terminal que
    -- abre Torvis: nunca pasa por el panel ni por los argumentos.
    local services = { chatgpt = true, codex = true, ["codex-codigo"] = action == "engine_connect", openrouter = true,
      antigravity = true, copilot = true, grok = true, ["openrouter-cuenta"] = action == "engine_connect",
      claude = action == "engine_connect", ["claude-consola"] = action == "engine_connect",
      groq = true, openai = true, anthropic = true, gemini = true, mistral = true, deepseek = true, xai = true, compatible = true,
      tavily = true, ollama = action == "engine_connect" }
    if type(request.id) ~= "string" or not services[request.id] then
      noctalia.state.set("torvis.result", { action = action, ok = false, error = noctalia.tr("notify.failed") })
      return
    end
    local arguments = { action == "engine_connect" and "--conectar-ia" or "--desconectar-ia", request.id }
    -- «tavily» no es una IA: es el buscador de internet.
    if request.id == "tavily" then
      arguments = { action == "engine_connect" and "--conectar-busqueda" or "--desconectar-busqueda" }
    end
    run(argv(arguments), function(result)
      local reply = decode(result.stdout)
      local ok = result.exitCode == 0 and reply ~= nil and reply.ok == true
      noctalia.state.set("torvis.result", { action = action, ok = ok, id = request.id,
        active = ok and reply.activo == true, notice = ok and reply.aviso or nil, error = not ok and (reply and reply.error or noctalia.tr("notify.failed"))
          or nil })
      if action == "engine_disconnect" then refreshConfig() end
    end)
  elseif action == "voice_download" then
    -- Solo un id del catálogo (es_ES-nombre-calidad): es lo único que llega
    -- como argumento; el núcleo lo comprueba otra vez contra su lista.
    local id = request.id
    if type(id) ~= "string" or #id > 60 or not string.match(id, "^es_%u%u%-[%l%d_]+%-[%l_]+$") then
      noctalia.state.set("torvis.result", { action = action, ok = false, error = noctalia.tr("notify.failed") })
      return
    end
    run(argv({ "--voz-descargar", id }), function(result)
      report(action, result)
      refreshOptions()
    end)
  elseif action == "cancel_task" then
    -- Solo un número entero: es lo único que llega como argumento.
    local id = request.id
    if type(id) ~= "number" or id ~= math.floor(id) or id < 1 or id > 100000 then
      noctalia.state.set("torvis.result", { action = action, ok = false, error = noctalia.tr("notify.failed") })
      return
    end
    run(argv({ "--cancel-task", tostring(math.floor(id)) }), function(result)
      report(action, result)
    end)
  elseif action == "listen" and (request.verb == "empezar" or request.verb == "parar" or request.verb == "borrar") then
    run(argv({ "--escuchar-equipo", request.verb }), function(result)
      report(action, result)
    end)
  elseif action == "pause" then
    run(argv({ "--toggle-pause" }), function(result)
      report(action, result)
    end)
  elseif action == "welcome" then
    -- Va por debajo, cada 30 s: sin avisos ni resultado que pise el de otra acción.
    run(argv({ "--bienvenida", request.open ~= true and "cerrada" or request.listen and "escucha" or "abierta" }),
      function() end)
  elseif action == "enroll" then
    run(argv({ "--enroll", request.mode == "add" and "add" or "new" }), function(result)
      report(action, result)
    end)
  elseif action == "refresh" then
    refreshHistory()
    refreshConfig()
    refreshOptions()
  elseif action == "connector_use" and type(request.ids) == "table" then
    -- La lista de importar.usar entera, como un ajuste más.
    local ids = {}
    for _, id in ipairs(request.ids) do
      if type(id) ~= "string" or #id > 64 or not string.match(id, "^[a-z0-9-]+%.[a-z0-9][a-z0-9-]*$") then return end
      table.insert(ids, id)
    end
    run(argv({ "--set", "importar.usar", table.concat(ids, ",") }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif (action == "mcp_check" or action == "mcp_save") and type(request.definition) == "table" then
    -- Un MCP propio: la definición va como un solo argumento JSON (sin
    -- secretos: esos se escriben en la terminal). Torvis la valida y la sella.
    local flag = action == "mcp_check" and "--mcp-comprobar" or "--mcp-guardar"
    run(argv({ flag, noctalia.json.encode(request.definition) }), function(result)
      local reply = decode(result.stdout)
      if reply and reply.oauth == true then
        -- No es un fallo: el servicio pide iniciar sesión. El panel cambia el
        -- formulario a «Iniciar sesión», sin aviso de error.
        noctalia.state.set("torvis.result", { action = action, ok = false, oauth = true, error = reply.error })
        return
      end
      report(action, result)
      if reply and reply.ok and result.exitCode == 0 then
        noctalia.state.set("torvis.result", { action = action, ok = true, id = reply.id,
          herramientas = reply.herramientas })
      end
      if action == "mcp_save" then refreshConfig() end
    end)
  elseif (action == "mcp_login" or action == "mcp_login_cancel") and type(request.id) == "string"
      and #request.id <= 31 and string.match(request.id, "^[a-z0-9][a-z0-9-]*$") then
    -- Iniciar sesión vuelve en seguida: el navegador sigue en segundo plano y
    -- el estado llega con la configuración (Torvis nunca envía un token aquí).
    run(argv({ action == "mcp_login" and "--mcp-login" or "--mcp-login-cancelar", request.id }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "browser_install" then
    run(argv({ "--instalar-navegador" }), function(result) report(action, result) end)
  elseif action == "browser_connect" or action == "browser_disconnect" then
    run(argv({ action == "browser_connect" and "--conectar-navegador" or "--desconectar-navegador" }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "mcp_remove" and type(request.id) == "string" and string.match(request.id, "^[a-z0-9][a-z0-9-]*$") then
    run(argv({ "--mcp-borrar", request.id }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "catalog_use" and type(request.ids) == "table" then
    -- La lista de catalogo.activos entera. Torvis descarta un id que no esté
    -- en su catálogo, pero aquí ya no pasa nada que no sea un id.
    local ids = {}
    for _, id in ipairs(request.ids) do
      if type(id) ~= "string" or #id > 31 or not string.match(id, "^[a-z][a-z0-9-]*$") then return end
      table.insert(ids, id)
    end
    run(argv({ "--set", "catalogo.activos", table.concat(ids, ",") }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "catalog_connect" and request.id == "google" then
    -- Vuelve en seguida: el inicio de sesión sigue en segundo plano.
    local args = { "--conectar", "google", "--segundo-plano" }
    if CATALOG_LEVELS[request.level] then
      table.insert(args, "--nivel")
      table.insert(args, request.level)
    end
    run(argv(args), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "catalog_disconnect" and (request.id == "google" or request.id == "spotify") then
    run(argv({ "--desconectar", request.id }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "history" then
    refreshHistory()
  elseif action == "config" then
    refreshConfig()
  elseif action == "options" then
    refreshOptions()
  elseif action == "preview" and type(request.changes) == "table" and not previewing then
    previewing = true
    local started = launch(argv({ "--preview-voice", noctalia.json.encode(request.changes) }), function(result)
      previewing = false
      report(action, result)
    end)
    if not started then
      previewing = false
      report(action, { exitCode = 1, stderr = noctalia.tr("notify.failed") })
    end
  elseif action == "save" and type(request.changes) == "table" then
    local args = {}
    for _, change in ipairs(request.changes) do
      table.insert(args, "--set")
      table.insert(args, tostring(change.key))
      table.insert(args, tostring(change.value))
    end
    if #args == 0 then
      return
    end
    run(argv(args), function(result)
      report(action, result)
      refreshConfig()
    end)
  end
end

-- Cada petición lleva un `n` distinto para que dos iguales seguidas (dos
-- pausas) cuenten como cambios del valor.
noctalia.state.watch("torvis.request", handle)

command = loadCommand()
publish()
startStream()

function update()
  noctalia.setUpdateInterval(RETRY_MS)
  if command == nil then
    command = loadCommand()
  end
  startStream()
end

function onIpc(event, _payload)
  -- Solo acciones inofensivas. Aprobar no está aquí a propósito.
  if event == "pause" then
    handle({ action = "pause" })
  elseif event == "interrupt" then
    handle({ action = "interrupt" })
  elseif event == "refresh" then
    refreshHistory()
    refreshConfig()
  end
end
