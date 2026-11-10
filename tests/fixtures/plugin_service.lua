-- El servicio envía el catálogo y la muestra por argumentos, sin shell ni IPC.
local plugin = arg[1]
local watchers, state, jobs = {}, {}, {}
local launch = true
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
    if launch then table.insert(jobs, { args = args, callback = callback }) end
    return launch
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
