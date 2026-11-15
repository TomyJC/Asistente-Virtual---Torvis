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
local files, terminals = {}, {}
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
  pluginDataDir = function() return "/datos" end,
  writeFile = function(path, content) files[path] = content; return true end,
  removeFile = function(path) files[path] = nil; return true end,
  runInTerminal = function(cmd) table.insert(terminals, cmd); return true end,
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
incoming.window.active = false
streamed("window")
assert(not state["torvis.snap"].conversation)
incoming.snapshot.conversation = true
streamed("snapshot")
assert(state["torvis.snap"].conversation)
incoming.offline = { event = "disconnected" }
streamed("offline")
assert(not state["torvis.snap"].conversation)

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

-- Las respuestas largas nunca parten tildes ni emojis, tampoco al reconectar.
for _, letter in ipairs({ "á", "€", "🤖" }) do
  for suffix = 0, 4 do
    incoming.snapshot.answer = string.rep(letter, 900) .. string.rep("x", suffix)
    streamed("snapshot")
    assert(utf8.len(state["torvis.snap"].answer), "snapshot UTF-8 válido")
    assert(#state["torvis.snap"].answer <= 800)
    for _ = 1, 3 do
      incoming.long = { event = "say", text = incoming.snapshot.answer }
      streamed("long")
      assert(utf8.len(state["torvis.snap"].answer), "stream UTF-8 válido")
      assert(#state["torvis.snap"].answer <= 800)
    end
  end
end
incoming.ready = { event = "state", state = "listening" }
streamed("ready")
assert(state["torvis.snap"].state == "listening")

-- Conectores externos. El JSON pegado puede traer un token: va por un archivo
-- privado que se borra al terminar, nunca como argumento.
local count = #jobs
handle({ action = "connector_import", text = '{"mcpServers":{"g":{"env":{"TOKEN":"ghp_secreto"}}}}' })
local job = jobs[#jobs]
assert(#jobs == count + 1 and job.args[4] == "--conector-importar" and job.args[5] == "/datos/conector-importar.json")
for _, arg in ipairs(job.args) do assert(not string.find(arg, "ghp_secreto", 1, true), "el texto no va en argumentos") end
assert(string.find(files["/datos/conector-importar.json"], "ghp_secreto", 1, true))
incoming.imported = { ok = true, added = { "g" }, secrets = {} }
job.callback({ exitCode = 0, stdout = "imported" })
assert(files["/datos/conector-importar.json"] == nil, "el archivo se borra al acabar")
assert(state["torvis.result"].action == "connector_import" and state["torvis.result"].reply.added[1] == "g")
assert(jobs[#jobs].args[4] == "--get-config", "la lista se refresca")

handle({ action = "connector_active", name = "github", active = false })
assert(jobs[#jobs].args[4] == "--conector-activar" and jobs[#jobs].args[5] == "github" and jobs[#jobs].args[6] == "no")
handle({ action = "connector_use", ids = { "claude-code.packet-tracer", "codex.x" } })
assert(jobs[#jobs].args[4] == "--set" and jobs[#jobs].args[5] == "importar.usar"
  and jobs[#jobs].args[6] == "claude-code.packet-tracer,codex.x")
count = #jobs
handle({ action = "connector_use", ids = { "bien.x", "mal; rm" } })
assert(#jobs == count, "un identificador raro no lanza nada")
handle({ action = "connector_remove", name = "github" })
assert(jobs[#jobs].args[4] == "--conector-quitar" and jobs[#jobs].args[5] == "github")
count = #jobs
for _, bad in ipairs({ "GitHub", "-x", "a b", "x;rm -rf ~", "", string.rep("a", 70) }) do
  handle({ action = "connector_active", name = bad, active = true })
  handle({ action = "connector_remove", name = bad })
  handle({ action = "connector_secret", name = bad })
end
assert(#jobs == count and #terminals == 0, "un nombre raro no lanza nada")

handle({ action = "connector_secret", name = "github" })
assert(#terminals == 1)
assert(terminals[1] == "'python' '-m' 'torvis' '--guardar-secreto' 'github' '--esperar'", terminals[1])
assert(state["torvis.result"].action == "connector_secret" and state["torvis.result"].ok)
