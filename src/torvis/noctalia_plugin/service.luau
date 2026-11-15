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
local ANSWER_LIMIT = 800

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

-- Estado del correo: conectado, caducado o sin conectar, y la cuenta. Nunca
-- el token: --correo-status no lo devuelve.
local function refreshMail()
  if command == nil then return end
  noctalia.runAsync(argv({ "--correo-status" }), function(result)
    local values = decode(result.stdout)
    noctalia.state.set("torvis.mail", result.exitCode == 0 and values or { error = true })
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
    snap.microphone = event.microphone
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
  elseif kind == "conversation" then
    snap.conversation = event.active == true
  elseif kind == "paused" then
    snap.paused = event.paused == true
  elseif kind == "heard" then
    snap.heard = event.text or ""
    snap.answer = ""
    snap.error = nil
  elseif kind == "say" then
    local text = event.text or ""
    snap.answer = snap.answer == "" and text or (snap.answer .. " " .. text)
    snap.answer = answerTail(snap.answer)
  elseif kind == "approval" then
    snap.approval = { id = event.id, summary = event.summary, tool = event.tool }
    noctalia.notify(noctalia.tr("notify.approval"), event.summary or "")
  elseif kind == "approval_done" then
    if snap.approval and snap.approval.id == event.id then
      snap.approval = nil
    end
  elseif kind == "error" then
    snap.error = event.text
  elseif kind == "session_reset" then
    snap.reset_pending = false
    if event.ok then
      snap.heard, snap.answer, snap.error = "", "", nil
    end
    noctalia.state.set("torvis.result", { action = "session_reset", ok = event.ok, error = event.error })
  elseif kind == "disconnected" or kind == "unavailable" then
    streaming = false
    snap.connected = false
    snap.conversation = false
    snap.state = "offline"
    snap.approval = nil
    snap.reset_pending = false
    snap.microphone = nil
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
  noctalia.state.set("torvis.result", { action = action, ok = ok, error = (not ok) and message or nil,
    reply = reply })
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

-- Mismas reglas que policy.CONNECTOR_NAME y credentials.SECRET_NAME: el
-- núcleo vuelve a comprobarlas, pero nada raro llega a lanzarse.
local function connectorName(name)
  return type(name) == "string" and #name <= 31 and string.match(name, "^[a-z0-9][a-z0-9-]*$") ~= nil
end

local function secretName(name)
  return type(name) == "string" and #name <= 64 and string.match(name, "^[a-z0-9][a-z0-9_.-]*$") ~= nil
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
  elseif action == "pause" then
    run(argv({ "--toggle-pause" }), function(result)
      report(action, result)
    end)
  elseif action == "enroll" then
    run(argv({ "--enroll", request.mode == "add" and "add" or "new" }), function(result)
      report(action, result)
    end)
  elseif action == "refresh" then
    refreshHistory()
    refreshConfig()
    refreshOptions()
    refreshMail()
  elseif action == "mail_status" then
    refreshMail()
  elseif action == "mail_login" then
    -- Vuelve en seguida y deja el inicio de sesión abierto en el navegador:
    -- runAsync corta las órdenes a los ~5 s.
    run(argv({ "--correo-login", "--segundo-plano" }), function(result)
      report(action, result)
      refreshMail()
    end)
  elseif action == "mail_logout" then
    run(argv({ "--correo-logout" }), function(result)
      report(action, result)
      refreshMail()
    end)
  elseif action == "connector_import" and type(request.text) == "string" then
    -- El texto va por un archivo privado (0600) y no como argumento, porque
    -- puede traer un token y los argumentos se ven en /proc/*/cmdline.
    -- Torvis descarta los tokens del texto y el archivo se borra al acabar.
    local dir = noctalia.pluginDataDir()
    local path = dir and (dir .. "/conector-importar.json")
    if not path or not noctalia.writeFile(path, request.text) then
      report(action, { exitCode = 1, stderr = noctalia.tr("notify.failed") })
      return
    end
    run(argv({ "--conector-importar", path }), function(result)
      noctalia.removeFile(path)
      report(action, result)
      refreshConfig()
    end)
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
  elseif action == "connector_active" and connectorName(request.name) then
    run(argv({ "--conector-activar", request.name, request.active == true and "si" or "no" }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "connector_remove" and connectorName(request.name) then
    run(argv({ "--conector-quitar", request.name }), function(result)
      report(action, result)
      refreshConfig()
    end)
  elseif action == "connector_secret" and secretName(request.name) then
    -- El token se escribe en una terminal, oculto: nunca pasa por el panel.
    -- runInTerminal usa el shell, así que cada argumento va entre comillas.
    local parts = {}
    for _, arg in ipairs(argv({ "--guardar-secreto", request.name, "--esperar" })) do
      table.insert(parts, quote(arg))
    end
    local called, started = pcall(noctalia.runInTerminal, table.concat(parts, " "))
    local ok = called and started ~= false
    noctalia.state.set("torvis.result", { action = action, ok = ok, error = (not ok) and noctalia.tr("notify.failed") or nil })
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
  elseif event == "refresh" then
    refreshHistory()
    refreshConfig()
  end
end
