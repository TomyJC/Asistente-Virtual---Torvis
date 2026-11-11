-- El servicio envía el catálogo y la muestra por argumentos, sin shell ni IPC.
local plugin = arg[1]
local watchers, state, jobs = {}, {}, {}
local launch = true
-- Lo que devuelve runAsync al arrancar bien: Noctalia no lo documenta y puede
-- no devolver nada (nil). "throw" simula que la llamada falla.
local returns = true
local payload = nil
table.clone = function(t)
  local out = {}
  for k, v in pairs(t) do out[k] = v end
  return out
end
noctalia = {
  readFile = function() return "command" end,
  commandExists = function() return true end,
  runStream = function() return true end,
  tr = function(key) return key end,
  notifyError = function() end,
  string = { trim = function(s) return s end },
  json = {
    decode = function(text)
      if text == "command" then return { "python", "-m", "torvis" } end
      if text == "options" then return { browsers = { items = {} } } end
      if text == "ok" then return { ok = true } end
      return nil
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
