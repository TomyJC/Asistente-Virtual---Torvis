-- El servicio envía el catálogo y la muestra por argumentos, sin shell ni IPC.
local plugin = arg[1]
local watchers, state, jobs = {}, {}, {}
local launch = true
-- Lo que devuelve runAsync al arrancar bien: Noctalia no lo documenta y puede
-- no devolver nada (nil). "throw" simula que la llamada falla.
local returns = true
local payload = nil
local streamed
local incoming = {}
table.clone = function(t)
  local out = {}
  for k, v in pairs(t) do out[k] = v end
  return out
end
noctalia = {
  readFile = function() return "command" end,
  commandExists = function() return true end,
  runStream = function(_, callback) streamed = callback; return true end,
  expandPath = function(path) return path end,
  fileExists = function() return true end,
  notify = function() end,
  tr = function(key) return key end,
  notifyError = function() end,
  string = { trim = function(s) return s end },
  json = {
    decode = function(text)
      if text == "command" then return { "python", "-m", "torvis" } end
      if text == "options" then return { browsers = { items = {} } } end
      if text == "ok" then return { ok = true } end
      return incoming[text]
    end,
    encode = function(value) payload = value; return "json-as-one-argument" end,
  },
  state = {
    set = function(key, value) state[key] = value end,
    watch = function(key, fn) watchers[key] = fn end,
  },
  runAsync = function(args, callback)
    assert(type(args) == "table", "toda ejecución nueva usa argumentos separados")
    if returns == "throw" then error("no se pudo lanzar") end
    if launch then table.insert(jobs, { args = args, callback = callback }) end
    if not launch then return false end
    return returns
  end,
}
dofile(plugin .. "/service.luau")
local handle = watchers["torvis.request"]
handle({ action = "options" })
assert(jobs[1].args[4] == "--get-options")
handle({ action = "options" })
assert(#jobs == 1, "una sola enumeración simultánea")
jobs[1].callback({ exitCode = 0, stdout = "options" })
assert(state["torvis.options"].browsers)
launch = false
handle({ action = "options" })
assert(state["torvis.options"].error)
launch = true
handle({ action = "options" })
assert(#jobs == 2, "reintento tras un fallo de arranque")
jobs[2].callback({ exitCode = 0, stdout = "options" })

local changes = { ["azure.voice"] = "voz; texto con espacios", ["azure.rate"] = "-8%" }
handle({ action = "preview", changes = changes })
assert(jobs[3].args[4] == "--preview-voice")
assert(jobs[3].args[5] == "json-as-one-argument" and #jobs[3].args == 5)
assert(payload == changes)
handle({ action = "preview", changes = changes })
assert(#jobs == 3, "no superponer muestras")
jobs[3].callback({ exitCode = 0, stdout = "ok" })
assert(state["torvis.result"].ok and state["torvis.result"].action == "preview")
launch = false
handle({ action = "preview", changes = changes })
assert(not state["torvis.result"].ok)
launch = true
handle({ action = "preview", changes = changes })
assert(#jobs == 4)
local before = #jobs
onIpc("preview", "{}")
assert(#jobs == before, "la muestra no se expone por IPC")
jobs[4].callback({ exitCode = 0, stdout = "ok" })

-- Un runAsync que no devuelve nada arrancó bien: no es un fallo ni avisa.
returns = nil
state["torvis.result"] = nil
handle({ action = "preview", changes = changes })
assert(#jobs == 5, "la muestra se lanza")
assert(state["torvis.result"] == nil, "nil no se trata como fallo de arranque")
handle({ action = "preview", changes = changes })
assert(#jobs == 5, "sigue en curso: no se superpone otra muestra")
jobs[5].callback({ exitCode = 0, stdout = "ok" })
assert(state["torvis.result"].ok)
state["torvis.options"] = nil
handle({ action = "options" })
assert(state["torvis.options"] == nil, "la detección tampoco se da por fallida")
jobs[6].callback({ exitCode = 0, stdout = "options" })
assert(state["torvis.options"].browsers)

-- Si la llamada misma falla, sí es un fallo, y se puede reintentar.
returns = "throw"
handle({ action = "preview", changes = changes })
assert(not state["torvis.result"].ok)
returns = true
handle({ action = "preview", changes = changes })
assert(#jobs == 7, "reintento tras un error al lanzar")

-- Una orden que Noctalia corta por tiempo no cuenta como éxito y lo dice.
jobs[7].callback({ exitCode = 0, timedOut = true, stdout = "" })
assert(not state["torvis.result"].ok, "timedOut no es un éxito")
assert(state["torvis.result"].error == "notify.timeout", "se explica que tardó demasiado")

-- Detener no instala ni activa el servicio, y no se expone por IPC.
handle({ action = "systemd", verb = "stop" })
local stopJob = jobs[#jobs]
assert(table.concat(stopJob.args, " ") == "systemctl --user stop torvis")
stopJob.callback({ exitCode = 1, stderr = "fallo de servicio" })
assert(not state["torvis.result"].ok)
local beforeStopIpc = #jobs
onIpc("systemd", "stop")
assert(#jobs == beforeStopIpc)

-- Un fallo al lanzar también resuelve la espera y permite repetir.
launch = false
handle({ action = "systemd", verb = "stop" })
assert(not state["torvis.result"].ok)
launch = true

-- Parar: inofensivo, también por IPC (para una tecla de Niri).
handle({ action = "interrupt" })
assert(jobs[#jobs].args[4] == "--interrupt")
local beforeInterruptIpc = #jobs
onIpc("interrupt", "")
assert(#jobs == beforeInterruptIpc + 1 and jobs[#jobs].args[4] == "--interrupt")

-- Cancelar una tarea: solo un número entero llega como argumento.
handle({ action = "cancel_task", id = 3 })
assert(jobs[#jobs].args[4] == "--cancel-task" and jobs[#jobs].args[5] == "3" and jobs[#jobs].args[6] == nil)
local beforeCancel = #jobs
for _, bad in ipairs({ "3; rm -rf ~", 2.5, -1, 0, 100001 }) do
  handle({ action = "cancel_task", id = bad })
end
handle({ action = "cancel_task" })
assert(#jobs == beforeCancel, "un id raro no lanza nada")
assert(state["torvis.result"].action == "cancel_task" and not state["torvis.result"].ok)

-- Voces de ElevenLabs: una orden fija, sin nada del panel; la clave la lee
-- Torvis del llavero y solo vuelven los nombres.
handle({ action = "elevenlabs_voices", key = "no debe pasar", args = { "--set", "x" } })
assert(jobs[#jobs].args[4] == "--voces-elevenlabs" and jobs[#jobs].args[5] == nil)
jobs[#jobs].callback({ exitCode = 0, stdout = "ok" })
assert(state["torvis.result"].action == "elevenlabs_voices" and state["torvis.result"].ok
  and state["torvis.result"].data.ok)
handle({ action = "elevenlabs_voices" })
jobs[#jobs].callback({ exitCode = 1, stdout = "" })
assert(not state["torvis.result"].ok and state["torvis.result"].data.error)

-- Modelos del motor abierto: igual, una orden fija y sin nada del panel.
handle({ action = "engine_models", key = "no debe pasar", model = "--set" })
assert(jobs[#jobs].args[4] == "--modelos-motor" and jobs[#jobs].args[5] == nil)
jobs[#jobs].callback({ exitCode = 0, stdout = "ok" })
assert(state["torvis.result"].action == "engine_models" and state["torvis.result"].ok)
handle({ action = "engine_models" })
jobs[#jobs].callback({ exitCode = 1, stdout = "" })
assert(not state["torvis.result"].ok and state["torvis.result"].data.error)

-- Favoritos, conectar y desconectar: solo un modelo o un servicio conocidos.
handle({ action = "engine_favorite", id = "openrouter/qwen/coder:free" })
assert(jobs[#jobs].args[4] == "--modelo-favorito" and jobs[#jobs].args[5] == "openrouter/qwen/coder:free")
handle({ action = "engine_connect", id = "groq", key = "no debe pasar" })
assert(jobs[#jobs].args[4] == "--conectar-ia" and jobs[#jobs].args[5] == "groq" and jobs[#jobs].args[6] == nil)
handle({ action = "engine_connect", id = "gemini" })
assert(jobs[#jobs].args[5] == "gemini")
handle({ action = "engine_disconnect", id = "groq" })
assert(jobs[#jobs].args[4] == "--desconectar-ia" and jobs[#jobs].args[5] == "groq")
handle({ action = "engine_connect", id = "chatgpt" })
assert(jobs[#jobs].args[4] == "--conectar-ia" and jobs[#jobs].args[5] == "chatgpt")
handle({ action = "engine_connect", id = "codex-codigo" })
assert(jobs[#jobs].args[4] == "--conectar-ia" and jobs[#jobs].args[5] == "codex-codigo")
handle({ action = "engine_cancel", id = "otro" })
assert(jobs[#jobs].args[4] == "--cancelar-ia" and jobs[#jobs].args[5] == nil)
handle({ action = "engine_usage", url = "https://otra.example" })
assert(jobs[#jobs].args[1] == "xdg-open" and jobs[#jobs].args[2] == "https://chatgpt.com/settings/usage"
  and jobs[#jobs].args[3] == nil)
handle({ action = "engine_connect", id = "tavily", key = "no debe pasar" })
assert(jobs[#jobs].args[4] == "--conectar-busqueda" and jobs[#jobs].args[5] == nil)
handle({ action = "engine_disconnect", id = "tavily" })
assert(jobs[#jobs].args[4] == "--desconectar-busqueda" and jobs[#jobs].args[5] == nil)
local beforeEngine = #jobs
for _, bad in ipairs({ "--set", "groq; ls", "GROQ", 3 }) do
  handle({ action = "engine_connect", id = bad })
  handle({ action = "engine_disconnect", id = bad })
  handle({ action = "engine_favorite", id = bad })
end
-- Ollama se instala desde aquí, pero no tiene cuenta que quitar ni es un modelo.
handle({ action = "engine_disconnect", id = "ollama" })
handle({ action = "engine_favorite", id = "ollama" })
assert(#jobs == beforeEngine, "nada fuera de la lista llega a una orden")
handle({ action = "engine_connect", id = "ollama" })
assert(#jobs == beforeEngine + 1 and jobs[#jobs].args[4] == "--conectar-ia" and jobs[#jobs].args[5] == "ollama")

-- Descargar una voz: solo un nombre del catálogo llega como argumento.
handle({ action = "voice_download", id = "es_AR-daniela-high" })
assert(jobs[#jobs].args[4] == "--voz-descargar" and jobs[#jobs].args[5] == "es_AR-daniela-high"
  and jobs[#jobs].args[6] == nil)
local beforeVoice = #jobs
for _, bad in ipairs({ "../../etc/passwd", "es_AR-daniela-high; rm -rf ~", "--help", "es_AR-Daniela-high", 3,
    string.rep("a", 80) }) do
  handle({ action = "voice_download", id = bad })
end
handle({ action = "voice_download" })
assert(#jobs == beforeVoice, "un nombre raro no lanza nada")
assert(state["torvis.result"].action == "voice_download" and not state["torvis.result"].ok)
onIpc("voice_download", "es_AR-daniela-high")
assert(#jobs == beforeVoice, "descargar no se expone por IPC")

-- Orden escrita: un único argumento «--ask=…», aunque empiece por «-», y
-- nunca por IPC (solo el panel escribe a Torvis).
handle({ action = "ask", text = "--help; rm -rf ~" })
assert(jobs[#jobs].args[4] == "--ask=--help; rm -rf ~" and jobs[#jobs].args[5] == nil)
local beforeAskIpc = #jobs
onIpc("ask", "abre Zen")
assert(#jobs == beforeAskIpc, "escribir a Torvis no se expone por IPC")
handle({ action = "ask", text = 42 })
assert(#jobs == beforeAskIpc, "solo texto")

-- MCP propio: la definición va como un único argumento JSON; un id raro no lanza nada.
handle({ action = "mcp_save", definition = { nombre = "x", comando = "/usr/bin/x", args = {} } })
assert(jobs[#jobs].args[4] == "--mcp-guardar" and type(jobs[#jobs].args[5]) == "string" and jobs[#jobs].args[6] == nil)
local beforeMcp = #jobs
handle({ action = "mcp_remove", id = "../../etc" })
handle({ action = "mcp_check", definition = "no es una tabla" })
assert(#jobs == beforeMcp)
handle({ action = "mcp_remove", id = "mis-apuntes" })
assert(jobs[#jobs].args[4] == "--mcp-borrar" and jobs[#jobs].args[5] == "mis-apuntes")
-- Iniciar sesión (OAuth) y cancelar: solo un id limpio, y nunca por IPC.
local beforeLogin = #jobs
handle({ action = "mcp_login", id = "--help" })
handle({ action = "mcp_login_cancel", id = "a/b" })
onIpc("mcp_login", "docs")
assert(#jobs == beforeLogin)
handle({ action = "mcp_login", id = "docs-ejemplo" })
assert(jobs[#jobs].args[4] == "--mcp-login" and jobs[#jobs].args[5] == "docs-ejemplo" and jobs[#jobs].args[6] == nil)
handle({ action = "mcp_login_cancel", id = "docs-ejemplo" })
assert(jobs[#jobs].args[4] == "--mcp-login-cancelar" and jobs[#jobs].args[5] == "docs-ejemplo")

-- Nueva conversación: aceptar la cola nunca borra antes el turno visible.
incoming.snapshot = { event = "snapshot", state = "listening", answer = "respuesta anterior", error = "error anterior" }
streamed("snapshot")
assert(state["torvis.snap"].error == "error anterior")
handle({ action = "reset_conversation" })
local resetJob = jobs[#jobs]
assert(resetJob.args[4] == "--reset-conversation")
assert(state["torvis.snap"].reset_pending and state["torvis.snap"].answer == "respuesta anterior")
resetJob.callback({ exitCode = 0, stdout = "ok" })
assert(state["torvis.snap"].reset_pending)
incoming.reset = { event = "session_reset", ok = true }
streamed("reset")
assert(not state["torvis.snap"].reset_pending and state["torvis.snap"].answer == "")
assert(state["torvis.result"].action == "session_reset")
handle({ action = "reset_conversation" })
incoming.refused = { ok = false, error = "ocupado" }
jobs[#jobs].callback({ exitCode = 0, stdout = "refused" })
assert(not state["torvis.result"].ok and not state["torvis.snap"].reset_pending)
local beforeResetIpc = #jobs
onIpc("reset_conversation", "")
assert(#jobs == beforeResetIpc)

-- El historial fallido se señala sin reemplazar los datos por una lista vacía.
handle({ action = "history" })
jobs[#jobs].callback({ exitCode = 1, stderr = "fallo" })
assert(state["torvis.history_error"])

-- El modo conversación llega del núcleo, también al reconectar.
incoming.window = { event = "conversation", active = true }
streamed("window")
assert(state["torvis.snap"].conversation)
incoming.window = { event = "conversation", active = true, wake = true }
streamed("window")
assert(state["torvis.snap"].conversation and state["torvis.snap"].wake, "ventana de un «Torvis» a secas")
incoming.window = { event = "conversation", active = false }
streamed("window")
assert(not state["torvis.snap"].conversation and not state["torvis.snap"].wake)
incoming.snapshot.conversation = true
streamed("snapshot")
assert(state["torvis.snap"].conversation)
incoming.offline = { event = "disconnected" }
streamed("offline")
assert(not state["torvis.snap"].conversation)

-- Las tareas en segundo plano llegan del núcleo y se vacían al desconectar.
incoming.jobs = { event = "tasks", tasks = { { texto = "descarga" } } }
streamed("jobs")
assert(#state["torvis.snap"].tasks == 1)
incoming.jobs = { event = "tasks", tasks = "basura" }
streamed("jobs")
assert(#state["torvis.snap"].tasks == 0, "un valor raro no rompe la barra")
incoming.jobs = { event = "tasks", tasks = { { texto = "descarga" } }, order = "pon música" }
streamed("jobs")
assert(state["torvis.snap"].order == "pon música")
streamed("offline")
assert(#state["torvis.snap"].tasks == 0 and state["torvis.snap"].order == nil)

-- Medidor del micrófono: el nivel va aparte, sin republicar el estado; el
-- nombre del micrófono sí forma parte del estado y se borra al desconectar.
incoming.snapshot = { event = "snapshot", state = "listening", microphone = "Micrófono USB" }
streamed("snapshot")
assert(state["torvis.snap"].microphone == "Micrófono USB")
local snapBefore = state["torvis.snap"]
state["torvis.snap"] = nil
incoming.level = { event = "level", rms = 0.02, threshold = 0.005 }
streamed("level")
assert(state["torvis.level"].rms == 0.02 and state["torvis.level"].threshold == 0.005)
assert(state["torvis.snap"] == nil, "el nivel no republica el estado")
state["torvis.snap"] = snapBefore
incoming.mic = { event = "microphone", name = nil }
streamed("mic")
assert(state["torvis.snap"].microphone == nil)
incoming.thinking = { event = "state", state = "thinking" }
streamed("thinking")
assert(state["torvis.level"] == nil, "fuera de la escucha no hay nivel")
streamed("level")
streamed("offline")
assert(state["torvis.level"] == nil and state["torvis.snap"].microphone == nil)

-- El código conserva sus saltos y su sangría al llegar frase a frase.
incoming.heard = { event = "heard", text = "código" }
streamed("heard")
for _, piece in ipairs({ { "Toma:", "" }, { "```python", "\n\n" }, { "def f():", "\n" }, { "return 1", "\n    " }, { "```", "\n" } }) do
  incoming.piece = { event = "say", text = piece[1], gap = piece[2] }
  streamed("piece")
end
assert(state["torvis.snap"].answer == "Toma:\n\n```python\ndef f():\n    return 1\n```", state["torvis.snap"].answer)

-- Las respuestas largas nunca parten tildes ni emojis, tampoco al reconectar.
for _, letter in ipairs({ "á", "€", "🤖" }) do
  for suffix = 0, 4 do
    incoming.snapshot.answer = string.rep(letter, 7000) .. string.rep("x", suffix)
    streamed("snapshot")
    assert(utf8.len(state["torvis.snap"].answer), "snapshot UTF-8 válido")
    assert(#state["torvis.snap"].answer <= 12000)
    for _ = 1, 3 do
      incoming.long = { event = "say", text = incoming.snapshot.answer }
      streamed("long")
      assert(utf8.len(state["torvis.snap"].answer), "stream UTF-8 válido")
      assert(#state["torvis.snap"].answer <= 12000)
    end
  end
end
incoming.ready = { event = "state", state = "listening" }
streamed("ready")
assert(state["torvis.snap"].state == "listening")

-- Conectores: la lista de importar.usar entera, como un ajuste más.
handle({ action = "connector_use", ids = { "claude-code.packet-tracer", "codex.x" } })
assert(jobs[#jobs].args[4] == "--set" and jobs[#jobs].args[5] == "importar.usar"
  and jobs[#jobs].args[6] == "claude-code.packet-tracer,codex.x")
local count = #jobs
handle({ action = "connector_use", ids = { "bien.x", "mal; rm" } })
handle({ action = "connector_use", ids = "claude-code.x" })
assert(#jobs == count, "un identificador raro no lanza nada")

-- Catálogo: activar, conectar Google en segundo plano y desconectar.
handle({ action = "catalog_use", ids = { "google", "spotify" } })
assert(jobs[#jobs].args[4] == "--set" and jobs[#jobs].args[5] == "catalogo.activos"
  and jobs[#jobs].args[6] == "google,spotify")
count = #jobs
handle({ action = "catalog_use", ids = { "google", "mal; rm" } })
handle({ action = "catalog_use", ids = "google" })
handle({ action = "catalog_connect", id = "spotify" })
handle({ action = "catalog_disconnect", id = "otro" })
assert(#jobs == count, "ni un id raro ni Spotify (pide su secreto) se lanzan desde el panel")
handle({ action = "catalog_connect", id = "google", level = "enviar" })
local connect = jobs[#jobs].args
assert(connect[4] == "--conectar" and connect[5] == "google" and connect[6] == "--segundo-plano"
  and connect[7] == "--nivel" and connect[8] == "enviar")
handle({ action = "catalog_connect", id = "google", level = "todo; rm" })
assert(#jobs[#jobs].args == 6, "un nivel desconocido no se pasa")
handle({ action = "catalog_disconnect", id = "spotify" })
assert(jobs[#jobs].args[4] == "--desconectar" and jobs[#jobs].args[5] == "spotify")
