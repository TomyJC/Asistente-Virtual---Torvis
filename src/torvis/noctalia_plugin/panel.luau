--!nonstrict
-- Interfaz de Noctalia. La configuración y las acciones pertenecen al núcleo
-- de Torvis; este panel solo presenta datos y envía peticiones al servicio.

local DEVICES = { "auto", "cuda", "cpu" }
-- config.admin_terminal: las terminales que sabe abrir Torvis (admin.TERMINALS).
local ADMIN_TERMINALS = { "auto", "alacritty", "kitty", "foot", "ghostty", "wezterm", "konsole", "gnome-terminal",
  "ptyxis", "kgx", "xfce4-terminal", "mate-terminal", "qterminal", "lxterminal", "terminator", "cosmic-term", "xterm" }
local SECTIONS = { "personal", "voice", "listen", "agent", "connectors", "privacy" }
local TEXT_WIDTH = 448
local tab = "home"
local section = "personal"
local search = ""
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }
local historyError = false
local history = noctalia.state.get("torvis.history") or {}
local cfg = noctalia.state.get("torvis.config")
local draft = {}
local options = noctalia.state.get("torvis.options")
local custom = {}
local advanced = {}
local inputRevision = 0 -- ui.input solo aplica `value` cuando se crea.
local previewing = false
local previewResult = nil
local saving = false
local saveResult = nil
local needsRestart = false
local answeredId = nil
local actionError = nil
local sessionNotice = nil
local serviceBusy = false
-- Orden escrita: el texto se conserva si Torvis la rechaza, para no perderlo.
local askDraft = ""
local askRevision = 0
local asking = false
-- Conectores: si hay un cambio de la lista en curso.
local connectorBusy = false
local integTab = "explore"   -- Integraciones: «explore» o «connected»
local dialog = nil           -- { kind = "connect"|"manage"|"moodle"|"add"|"local", id, started, editing }
-- MCP propio en edición: el formulario, las herramientas que anunció al
-- comprobarlo y lo que está en curso. Sin secretos: esos van por terminal.
local mcpForm = {}
local mcpRevision = 0
local mcpTools = nil
local mcpBusy = false
local mcpNotice = nil
local mcpMore = false    -- «Más opciones» desplegado
local mcpLoginSince = 0  -- ms desde la última consulta del inicio de sesión en curso
local mcpBrowse = nil    -- el explorador de archivos: { dir, entries, filter } o nil
local integNotice = nil   -- lo que queda por hacer tras guardar (escribir un secreto, reiniciar)
local catalogLevel = {}   -- el nivel elegido en el panel antes de conectar
local copiedId = nil      -- lo último que se copió del chat
local cancelling = {}     -- tareas cuya cancelación ya se pidió (por número)
-- Voces gratuitas: pending, las descargas recién pedidas; since, ms desde la
-- última consulta del progreso. Una tabla para no pasar del límite de locales.
local voices = { pending = {}, since = 0, default = "es_ES-sharvard-medium" }
-- Qué IA hace las tareas (motor.*): Claude Code o el motor abierto. cloud
-- guarda los modelos que devolvió el proveedor en la nube.
local motor = { view = nil, data = nil, query = "", only = nil, shown = {}, waiting = nil, since = 0 }
-- La respuesta que se dibuja como campo seleccionable: la que se pida con su
-- botón. Un campo no puede ir justificado ni con colores, y pesa mucho más.
local selectingId = nil

-- Cuántas entradas del historial se dibujan: cada una cuesta en cada
-- fotograma. «Mostrar más» suma otras tantas; al buscar, se buscan todas.
local HISTORY_PAGE = 15
local historyShown = HISTORY_PAGE
-- Bienvenida: el paso en curso, si se abrió a mano desde Ajustes y si ya se
-- cerró en esta sesión (el archivo lo sabe después de guardar).
local welcomeStep = 1
local welcomeForced = false
local welcomeClosed = false
local welcomeFinishing = false
-- Mientras se ve la bienvenida, Torvis calla: se le renueva cada 30 s y, si el panel
-- se oculta (no avisa), a los 60 s vuelve a atender solo.
local welcomeQuietSince = 30000
-- En estos pasos Torvis enseña lo que oye, sin hacerlo. heard: lo último; told: si ya se le dijo.
local welcomeTry = { steps = { mic = "escucha", use = "practica" } }
local level = noctalia.state.get("torvis.level")
-- El medidor se anima como un vúmetro: cada evento fija el objetivo y
-- onFrameTick acerca a él lo que se muestra (sube rápido, baja despacio).
local shownLevel = 0
local meterSince = 0
local METER_RISE_MS, METER_FALL_MS, METER_FRAME_MS = 40, 250, 33
local frame, elapsed, playing = 1, 0, nil
-- La identidad azul/turquesa solicitada se limita al panel; los controles
-- conservan el tema nativo y el modo claro tiene contraste propio.
local function accent() return noctalia.isDarkMode() and "#58e0d2" or "#006b65" end
local function backdrop() return noctalia.isDarkMode() and "#111c28" or "#edf5f8" end
local render

-- Noctalia reutiliza cada control por su tipo y su clave (o su posición) y no
-- borra las propiedades que dejan de venir: una fila de Asistente heredaba el
-- fondo de una de Integraciones, y un botón, el icono de otro. Con los nombres
-- de sus propiedades en la clave, un control solo se reutiliza para otro con
-- las mismas, y todas se vuelven a poner. Los campos de texto conservan su
-- clave: al recrearlos se pierde el cursor.
motor.shapes, motor.kinds, motor.seed = {}, {}, 1
function motor.shape(props)
  local sum = 0
  for name in pairs(props) do
    if name ~= "key" then
      local number = motor.shapes[name]
      if not number then
        motor.seed = motor.seed * 48271 % 2147483647
        number = motor.seed
        motor.shapes[name] = number
      end
      sum = sum + number
    end
  end
  local kind = motor.kinds[sum]
  if not kind then
    kind = { name = "~" .. string.format("%d", sum) }
    motor.kinds[sum] = kind
  end
  return kind
end

function motor.tidy(node)
  if #node.children == 0 then return end
  local counts = {}
  for _, child in ipairs(node.children) do
    local props, kind = child.props, nil
    if not child.ready then
      if props.key == nil then
        kind = motor.shape(props)
        local n = (counts[kind] or 0) + 1
        counts[kind] = n
        kind[n] = kind[n] or kind.name .. ":" .. n
        props.key = kind[n]
      elseif child.type ~= "input" then
        props.key = props.key .. motor.shape(props).name
      end
      motor.tidy(child)
    elseif not child.placed then
      -- Un árbol guardado (chat.draw): su clave se pone una vez.
      child.placed = true
      props.key = "~drawn"
    end
  end
end

local function request(payload)
  payload.n = os.clock() .. ":" .. math.random()
  noctalia.state.set("torvis.request", payload)
end

local function tr(key, subst)
  return noctalia.tr(key, subst)
end

-- Apariencia por estado: glifo, color (rol de la paleta) y clave de texto.
local LOOKS = {
  offline = { glyph = "plug-connected-x", color = "on_surface_variant", text = "state.offline", anim = "offline" },
  starting = { glyph = "loader-2", color = "on_surface_variant", text = "state.starting", anim = "starting" },
  listening = { glyph = "microphone", color = "on_surface", text = "state.listening", anim = "listening" },
  hearing = { glyph = "wave-sine", color = "primary", text = "state.hearing", anim = "hearing" },
  paused = { glyph = "microphone-off", color = "on_surface_variant", text = "state.paused", anim = "paused" },
  thinking = { glyph = "brain", color = "primary", text = "state.thinking", anim = "thinking" },
  speaking = { glyph = "volume", color = "primary", text = "state.speaking", anim = "speaking" },
  approval = { glyph = "alert-triangle", color = "error", text = "state.approval", anim = "approval" },
  enrolling = { glyph = "fingerprint", color = "primary", text = "state.enrolling", anim = "enrolling" },
  error = { glyph = "alert-circle", color = "error", text = "state.error", anim = "error" },
  stopped = { glyph = "plug-connected-x", color = "on_surface_variant", text = "state.offline", anim = "stopped" },
}

local function current()
  if snap.connected and snap.approval then
    return LOOKS.approval
  end
  if snap.error then return LOOKS.error end
  if not snap.connected then return LOOKS.offline end
  if snap.paused and (snap.state == "listening" or snap.state == "starting") then
    return LOOKS.paused
  end
  if snap.state == "listening" and snap.conversation then return LOOKS.hearing end
  return LOOKS[snap.state] or LOOKS.listening
end

local function value(key)
  if draft[key] ~= nil then return draft[key] end
  return cfg and cfg[key]
end

local function textValue(item)
  if type(item) == "table" then return table.concat(item, ", ") end
  if item == nil then return "" end
  return tostring(item)
end

local function change(key, item)
  if saving then return end   -- el borrador que se está guardando no cambia
  -- Volver al valor original deja de contar como cambio pendiente.
  if textValue(item) == textValue(cfg and cfg[key]) then
    draft[key] = nil
  else
    draft[key] = item
  end
  saveResult = nil
  render()
end

local function indexOf(list, item)
  for i, candidate in ipairs(list) do
    if candidate == item then return i - 1 end
  end
  return 0
end

-- Superficies propias: los roles del tema (surface_container…) siguen el color
-- del sistema, que puede ser morado y no casar con el turquesa de Torvis.
local function surface() return noctalia.isDarkMode() and "#172636" or "#ffffff" end
local function surfaceAccent() return noctalia.isDarkMode() and "#152a33" or "#e0f2ef" end

local function card(props, children)
  props.gap = props.gap or 8
  props.padding = props.padding or 12
  props.radius = props.radius or 12
  props.fill = props.fill or surface()
  return ui.column(props, children)
end

-- ui.button y ui.input toman el color del tema del sistema y no admiten otro.
-- Los botones con relleno o borde se dibujan como «ghost» dentro de un
-- contenedor con los colores de Torvis; los campos, sin su marco y dentro
-- del nuestro. Los desplegables (ui.select) no se pueden colorear.
local function button(props)
  local variant = props.variant
  if variant ~= "primary" and variant ~= "outline" then return ui.button(props) end
  local grow = props.flexGrow
  props.variant = "ghost"
  props.flexGrow = nil
  return ui.column({ radius = 10, border = accent(), borderWidth = 1, flexGrow = grow, align = "stretch",
    fill = variant == "primary" and (noctalia.isDarkMode() and "#1d4f4c" or "#b5e3dc") or nil,
    opacity = props.enabled == false and 0.45 or 1 }, { ui.button(props) })
end

local function textInput(props)
  props.frameVisible = false
  return ui.column({ radius = 10, border = "outline_variant", borderWidth = 1, paddingH = 4, align = "stretch",
    fill = surface() }, { ui.input(props) })
end

local function note(text)
  return ui.label({ text = text, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH })
end

local function openSettings(id)
  tab = "settings"
  section = id
  if not cfg then request({ action = "config" }) end
  render()
end

-- El robot de Torvis (robot/robot.json) con la cara del estado: el primer
-- fotograma de su secuencia. Sin las imágenes instaladas, el icono de siempre.
local robotFiles = noctalia.fileExists(noctalia.expandPath(
  "~/.local/share/noctalia/plugins/torvis/assets/cabeza/torvis-reposo.png"))

-- Generada de robot.json con service.robot_lua(); la prueba test_robot la vigila.
local ROBOT = {
  offline = { loop = { { "dormido", 0 } } },
  starting = { loop = { { "parpadeo", 0 } } },
  listening = { loop = { { "reposo", 3600 }, { "parpadeo", 140 }, { "reposo", 2600 }, { "mira-izq", 520 }, { "reposo", 320 }, { "mira-der", 520 }, { "reposo", 3000 }, { "parpadeo", 140 } } },
  hearing = { loop = { { "escucha-1", 230 }, { "escucha-2", 230 } } },
  paused = { loop = { { "dormido", 0 } } },
  thinking = { loop = { { "pensando-1", 520 }, { "pensando-2", 520 } } },
  speaking = { loop = { { "habla-1", 170 }, { "habla-2", 190 } } },
  approval = { ring = "error", loop = { { "duda", 0 } } },
  enrolling = { loop = { { "escucha-1", 230 }, { "escucha-2", 230 } } },
  error = { ring = "error", loop = { { "duda", 0 } } },
  stopped = { loop = { { "dormido", 0 } } },
}

local function avatar(look, size, body)
  size = size or 38
  if playing ~= look.anim then playing, frame, elapsed = look.anim, 1, 0 end
  if not robotFiles then
    return ui.glyph({ name = look.glyph, size = size, color = look.color })
  end
  local anim = ROBOT[look.anim] or ROBOT.listening
  local name = anim.loop[frame][1]
  return ui.image({ key = body and "robot-body" or "robot-head",
    path = "assets/" .. (body and "cuerpo" or "cabeza") .. "/torvis-" .. name .. ".png",
    width = size, height = size, fit = "contain" })
end

local function serviceAction(verb)
  serviceBusy = true
  actionError = nil
  request({ action = "systemd", verb = verb })
  render()
end

local function pauseButton(small)
  return button({ text = not small and tr(snap.paused and "action.resume" or "action.pause") or nil,
    glyph = snap.paused and "player-play" or "player-pause", variant = "outline",
    enabled = snap.connected and not serviceBusy,
    tooltip = tr(snap.paused and "action.resume" or "action.pause"),
    onClick = function() request({ action = "pause" }) end })
end

-- Mientras Torvis trabaja, habla o pregunta, «Parar» lo corta (lo mismo
-- que decir «Torvis, para»).
local function stopButton()
  local busyNow = snap.connected and (snap.state == "thinking" or snap.state == "speaking"
    or snap.state == "approval")
  if not busyNow then return nil end
  return button({ text = tr("action.interrupt"), glyph = "player-stop", variant = "primary",
    tooltip = tr("action.interrupt_hint"), onClick = function() request({ action = "interrupt" }) end })
end

local function header()
  return ui.row({ gap = 8, align = "center" }, {
    ui.label({ text = tr("brand.name"), fontSize = 24, fontWeight = "bold", color = accent(), flexGrow = 1 }),
    ui.label({ text = tr("brand.platform"), fontSize = 11, color = "on_surface_variant" }),
    ui.button({ glyph = "arrows-minimize", variant = "ghost", tooltip = tr("action.compact"),
      onClick = function() panel.close(); noctalia.togglePanel("tomyjc/torvis:compact") end }),
    ui.button({ glyph = "x", variant = "ghost", tooltip = tr("action.close"),
      onClick = function() panel.close() end }),
  })
end

local function serviceFooter()
  -- En Inicio el estado ya está bajo el robot: el pie no lo repite.
  local showState = tab ~= "home" or serviceBusy
  local look = current()
  return ui.row({ gap = 6, align = "center" }, {
    ui.glyph({ name = look.glyph, color = showState and look.color or backdrop(), size = 15 }),
    ui.label({ text = showState and tr(serviceBusy and "service.pending" or look.text) or "",
      fontSize = 11, flexGrow = 1 }),
    ui.button({ text = tr(snap.connected and "service.restart" or "service.start"), variant = "ghost", controlSize = "sm",
      enabled = not serviceBusy and not snap.approval,
      onClick = function() serviceAction(snap.connected and "restart" or "start") end }),
    ui.button({ text = tr("service.stop"), variant = "ghost", controlSize = "sm",
      enabled = snap.connected and not serviceBusy,
      onClick = function() serviceAction("stop") end }),
  })
end

local function tabs()
  local buttons = {}
  for _, item in ipairs({ { "home", "robot" }, { "chat", "message-circle" }, { "settings", "settings" } }) do
    local id = item[1]
    table.insert(buttons, ui.column({ flexGrow = 1, radius = 10,
      fill = tab == id and (noctalia.isDarkMode() and "#203d40" or "#ccece7") or backdrop() }, {
      ui.button({ text = tr("tab." .. id), glyph = item[2], variant = "ghost",
      controlSize = "sm", onClick = function()
        tab = id
        if id == "settings" then request({ action = "config" }) end
        render()
      end }),
    }))
  end
  return ui.row({ gap = 4 }, buttons)
end

-- La operación exacta: el resumen lo escribe la IA, esto no.
local function operation(text)
  return ui.label({ text = text, fontFamily = "monospace", fontSize = 12, maxWidth = TEXT_WIDTH })
end

local function approvalCard()
  local approval = snap.approval
  local answered = answeredId == approval.id
  local function answer(yes)
    answeredId = approval.id
    request({ action = "approve", id = approval.id, answer = yes })
    render()
  end
  local rows = {
    ui.label({ text = tr("approval.title"), fontWeight = "bold", color = "error" }),
    note(tr("approval.tool", { tool = approval.tool or tr("app.name") })),
    ui.label({ text = approval.summary or "", maxWidth = TEXT_WIDTH, maxLines = 3 }),
  }
  if (approval.preview or "") ~= "" then table.insert(rows, operation(approval.preview)) end
  if approval.more then table.insert(rows, note(tr("approval.more"))) end
  table.insert(rows, ui.row({ gap = 8 }, {
      button({ text = tr("approval.no"), variant = "outline", flexGrow = 1,
        enabled = not answered, onClick = function() answer(false) end }),
      button({ text = tr("approval.yes"), variant = "primary", flexGrow = 1,
        enabled = not answered, onClick = function() answer(true) end }),
      ui.button({ glyph = "message-circle", variant = "ghost", tooltip = tr("approval.details"),
        onClick = function() tab = "chat"; render() end }),
    }))
  return card({ border = "error", borderWidth = 1 }, rows)
end

-- Medidor del micrófono en decibelios: de -60 dB (silencio) a 0 dB. La marca es
-- el umbral de voz; por encima, la barra se pinta con el acento.
local function decibels(rms)
  if type(rms) ~= "number" or rms <= 0 then return 0 end
  return math.max(0, math.min(1, (20 * math.log(rms, 10) + 60) / 60))
end

local function micMeter(track)
  if not snap.connected or snap.paused then return nil end
  local name = snap.microphone
  local threshold = level and level.threshold
  local loud = threshold ~= nil and shownLevel >= decibels(threshold)
  -- Un rótulo general; el nombre real (a veces ilegible, como el de algunos
  -- micrófonos USB) queda en el tooltip.
  local tooltip = name and (tr("mic.device", { name = name }) .. "\n" .. tr("mic.tooltip")) or tr("mic.tooltip")
  local present = name or snap.state == "starting"   -- al arrancar todavía no lo ha abierto: no es que falte
  return ui.column({ gap = 5, width = 176, tooltip = tooltip }, {
    ui.row({ gap = 6, align = "center" }, {
      ui.glyph({ name = present and "microphone" or "microphone-off", size = 13,
        color = present and "on_surface_variant" or "error" }),
      ui.label({ text = tr(present and "mic.label" or "mic.none"), fontSize = 11, maxWidth = 156, maxLines = 2,
        color = present and "on_surface_variant" or "error" }),
    }),
    ui.progress({ progress = shownLevel, marker = threshold and decibels(threshold) or nil,
      fill = loud and accent() or "on_surface_variant", track = track or surface(), markerColor = "on_surface",
      width = 176, height = 6, radius = 3 }),
  })
end

-- En curso: la orden de ahora y las tareas en segundo plano, con el
-- estilo de Integraciones. Cada tarea se cancela por separado; la orden de
-- ahora se para con el botón «Parar» de la izquierda.
local function tasksCard()
  local tasks = snap.connected and type(snap.tasks) == "table" and snap.tasks or {}
  local order = snap.connected and type(snap.order) == "string" and snap.order ~= "" and snap.order or nil
  if #tasks == 0 and not order then
    cancelling = {}
    return nil
  end
  -- Una línea por cosa: qué es, cuánto lleva y, si es una tarea, su ✕.
  local rows = { ui.label({ text = tr("tasks.title"), fontSize = 11, color = accent() }) }
  local function row(glyph, color, text, detail, action)
    local children = {
      ui.glyph({ name = glyph, size = 16, color = color }),
      ui.label({ text = text, fontSize = 13, flexGrow = 1, maxWidth = TEXT_WIDTH - 170, maxLines = 1 }),
      ui.label({ text = detail, fontSize = 11, color = color == "error" and "error" or "on_surface_variant" }),
    }
    if action then table.insert(children, action) end
    table.insert(rows, ui.row({ gap = 10, align = "center", tooltip = text }, children))
  end
  if order then
    row("player-play", accent(), order, tr("tasks.now"))
  end
  local alive = {}
  for _, task in ipairs(tasks) do
    local id = tonumber(task.id)
    if id then alive[id] = true end
    local minutes = tonumber(task.minutos) or 0
    local detail = task.espera and tr("tasks.waiting")
      or (minutes < 1 and tr("tasks.just_now") or tr("tasks.minutes", { count = tostring(minutes) }))
    local busy = id and cancelling[id]
    row(task.espera and "hand-stop" or "loader-2", task.espera and "error" or accent(),
      tostring(task.texto or ""), busy and tr("tasks.cancelling") or detail,
      id and ui.button({ glyph = "x", variant = "ghost", controlSize = "sm", tooltip = tr("tasks.cancel"),
        enabled = not busy, onClick = function()
          cancelling[id] = true
          request({ action = "cancel_task", id = id })
          render()
        end }) or nil)
  end
  for id in pairs(cancelling) do
    if not alive[id] then cancelling[id] = nil end
  end
  return card({ border = "outline_variant", borderWidth = 1, padding = 14, gap = 8 }, rows)
end

-- Oír lo que suena en el equipo: botón bajo el robot y, mientras escucha o
-- queda texto, una tarjeta con las últimas frases.
function motor.hearing()
  local state = snap.connected and type(snap.listening) == "table" and snap.listening or nil
  return state, state ~= nil and state.active == true
end

function motor.hearButton()
  local _, active = motor.hearing()
  return ui.button({ text = tr(active and "hear.stop" or "hear.start"), glyph = active and "ear-off" or "ear",
    variant = "ghost", controlSize = "sm", enabled = snap.connected, tooltip = tr("hear.hint"),
    onClick = function() request({ action = "listen", verb = active and "parar" or "empezar" }) end })
end

function motor.hearCard()
  local state, active = motor.hearing()
  local lines = state and type(state.lines) == "table" and state.lines or {}
  local failure = state and type(state.error) == "string" and state.error or nil
  if not state or not (active or #lines > 0 or failure) then return nil end
  local rows = { ui.row({ gap = 8, align = "center" }, {
    ui.glyph({ name = active and "ear" or "ear-off", size = 16, color = accent() }),
    ui.label({ text = active and tr("hear.since", { time = tostring(state.since or "") }) or tr("hear.stopped"),
      fontSize = 11, color = accent(), flexGrow = 1 }),
    ui.button({ text = tr("hear.clear"), variant = "ghost", controlSize = "sm", enabled = #lines > 0,
      onClick = function() request({ action = "listen", verb = "borrar" }) end }),
  }) }
  if failure then
    table.insert(rows, ui.label({ text = failure, fontSize = 12, color = "error", maxWidth = TEXT_WIDTH - 28 }))
  end
  for i = math.max(1, #lines - 2), #lines do
    table.insert(rows, ui.label({ text = tostring(lines[i].texto or ""), fontSize = 13, maxWidth = TEXT_WIDTH - 28, maxLines = 3 }))
  end
  table.insert(rows, ui.label({ text = tr(#lines > 0 and "hear.ask" or "hear.waiting"), fontSize = 11,
    color = "on_surface_variant", maxWidth = TEXT_WIDTH - 28 }))
  return card({ border = "outline_variant", borderWidth = 1, padding = 14, gap = 8 }, rows)
end

local function homeTab()
  local look = current()
  local last = snap.answer
  if not last or last == "" then
    for i = #history, 1, -1 do
      if history[i].torvis and history[i].torvis ~= "" then last = history[i].torvis; break end
    end
  end
  local hints = {
    offline = "home.hint.offline", stopped = "home.hint.offline", paused = "home.hint.paused",
    hearing = "home.hint.hearing", thinking = "home.hint.thinking", speaking = "home.hint.speaking",
    error = "home.hint.error", approval = "approval.hint", starting = "home.hint.starting",
    enrolling = "home.hint.enrolling", listening = "home.hint.ready",
  }
  local intro = {
    ui.label({ text = tr("home.eyebrow"), fontSize = 12, color = accent() }),
    ui.label({ text = tr("home.title"), fontSize = 24, fontWeight = "bold", maxWidth = TEXT_WIDTH }),
    note(tr("home.body")),
  }
  local working = tasksCard()
  if working then table.insert(intro, working) end
  local heard = motor.hearCard()
  if heard then table.insert(intro, heard) end
  local day = snap.connected and type(snap.day) == "table" and snap.day or nil
  local hasDay = day and ((#(day.items or {}) > 0) or (#(day.correos or {}) > 0))
  if hasDay then
    -- Tu día: lo que dijo el resumen al arrancar, más lo que no cupo en voz alta.
    local rows = { ui.label({ text = tr("home.day"), fontSize = 11, color = accent() }) }
    local glyphs = { examen = "school", laboratorio = "flask", entrega = "clock", clase = "book" }
    for _, item in ipairs(day.items or {}) do
      local when = tostring(item.dia or "") .. ((item.hora and item.hora ~= "") and (" · " .. item.hora) or "")
      table.insert(rows, ui.row({ gap = 10, align = "center" }, {
        ui.glyph({ name = glyphs[item.tipo] or "calendar", color = accent(), size = 18 }),
        ui.column({ gap = 1, flexGrow = 1 }, {
          ui.label({ text = tostring(item.texto or ""), fontSize = 13, maxWidth = TEXT_WIDTH - 60, maxLines = 2 }),
          ui.label({ text = when, fontSize = 11, color = "on_surface_variant" }),
        }),
      }))
    end
    for _, mail in ipairs(day.correos or {}) do
      table.insert(rows, ui.row({ gap = 10, align = "center" }, {
        ui.glyph({ name = "mail", color = accent(), size = 18 }),
        ui.column({ gap = 1, flexGrow = 1 }, {
          ui.label({ text = tostring(mail.asunto or ""), fontSize = 13, maxWidth = TEXT_WIDTH - 60, maxLines = 2 }),
          ui.label({ text = tostring(mail.de or ""), fontSize = 11, color = "on_surface_variant" }),
        }),
      }))
    end
    table.insert(intro, card({ border = "outline_variant", borderWidth = 1, padding = 14, gap = 8 }, rows))
  end
  for _, example in ipairs(hasDay and {} or { { "layout", "desktop" }, { "music", "music" }, { "mail", "mail" } }) do
    table.insert(intro, ui.separator({ color = "outline_variant" }))
    table.insert(intro, ui.row({ gap = 10, align = "center" }, {
      ui.glyph({ name = example[1], color = accent(), size = 20 }),
      ui.label({ text = tr("home.example." .. example[2]), fontSize = 13, maxWidth = TEXT_WIDTH - 38 }),
    }))
  end
  table.insert(intro, card({ border = accent(), borderWidth = 1, padding = 14, gap = 6,
    fill = surfaceAccent() }, {
    ui.label({ text = tr("home.last_answer"), fontSize = 11, color = accent() }),
    -- Vista previa: maxLines cuenta cada párrafo por separado, así que una
    -- respuesta con saltos de línea desbordaba la tarjeta y tapaba el pie.
    -- Se une en un solo párrafo; la respuesta completa está en Conversación.
    ui.label({ text = last and (string.gsub(last, "%s+", " ")) or tr("home.no_answer"),
      maxWidth = TEXT_WIDTH - 28, maxLines = 4 }),
    ui.row({ justify = "end" }, {
      ui.button({ text = tr("home.open_chat"), glyph = "message-circle", variant = "ghost", controlSize = "sm",
        onClick = function() tab = "chat"; render() end }),
    }),
  }))
  local content = ui.row({ gap = 22 }, {
      ui.column({ width = 190, gap = 12, align = "center" }, {
        avatar(look, 168, true),
        ui.label({ text = tr(look.text), fontSize = 18, fontWeight = "bold", color = look.color }),
        ui.label({ text = (look == LOOKS.hearing and snap.conversation)
          and tr(snap.wake and "home.hint.wake" or "home.hint.conversation") or tr(hints[look.anim]), fontSize = 12, maxWidth = 184, textAlign = "center", color = "on_surface_variant" }),
        micMeter() or ui.label({ text = "", fontSize = 1 }),
        not snap.connected and button({ text = tr("action.start"), glyph = "player-play", variant = "primary",
          enabled = not serviceBusy, onClick = function() serviceAction("start") end }) or pauseButton(false),
        stopButton() or ui.label({ text = "", fontSize = 1 }),
        motor.hearButton(),
        ui.button({ text = tr("home.privacy"), variant = "ghost", controlSize = "sm",
          onClick = function() openSettings("privacy") end }),
      }),
      ui.separator({ orientation = "vertical", color = "outline_variant" }),
      ui.column({ flexGrow = 1, gap = 14 }, intro),
  })
  -- Con una autorización arriba o la tarjeta de Tu día puede no caber: centrado,
  -- el contenido se salía por arriba y por abajo y tapaba el pie. Se desplaza.
  if (snap.connected and snap.approval) or hasDay or working or heard then
    return ui.scroll({ flexGrow = 1, gap = 12 }, { content })
  end
  return ui.column({ flexGrow = 1, justify = "center" }, { content })
end

-- Copiar: el mensaje entero, cada bloque de código (```…```) y cada orden en
-- línea (`…`), con el portapapeles de Noctalia (copyToClipboard, sin lanzar
-- procesos). El botón pasa a «check» hasta la siguiente copia.
local MAX_INLINE = 4

local function copyButton(id, content, label, tooltip)
  local done = copiedId == id
  return ui.button({ text = label, glyph = done and "check" or "copy", variant = "ghost", height = 26,
    tooltip = tr(done and "copy.done" or tooltip), contentAlign = "start",
    onClick = function()
      local ok = noctalia.copyToClipboard(content, "text/plain")
      copiedId = ok ~= false and id or nil
      actionError = ok == false and tr("copy.failed") or nil
      render()
    end })
end

-- El trim nativo de Noctalia: un patrón «^%s*(.-)%s*$» es cuadrático y, con
-- el historial entero, el panel pasaba el límite de CPU de cada fotograma.
local function trim(text)
  return noctalia.string.trim(text)
end

-- Cada mensaje se analiza una vez: el panel se redibuja en cada fotograma.
local parsed, parsedCount = {}, 0

-- Las partes de un mensaje: texto y bloques de código, en orden.
local function splitSegments(text)
  local parts, pos = {}, 1
  while true do
    local first, last, lang, code = string.find(text, "```([%w_%+%-]*)[ \t]*\r?\n(.-)\r?\n?```", pos)
    if not first then break end
    local before = trim(string.sub(text, pos, first - 1))
    if before ~= "" then table.insert(parts, { kind = "text", text = before }) end
    if trim(code) ~= "" then table.insert(parts, { kind = "code", text = code, lang = lang }) end
    pos = last + 1
  end
  -- Mientras se escribe, el último bloque aún no se ha cerrado.
  local tail = string.sub(text, pos)
  local first, last, lang = string.find(tail, "```([%w_%+%-]*)[ \t]*\r?\n")
  if first then
    local before, code = trim(string.sub(tail, 1, first - 1)), string.sub(tail, last + 1)
    if before ~= "" then table.insert(parts, { kind = "text", text = before }) end
    if trim(code) ~= "" then table.insert(parts, { kind = "code", text = code, lang = lang }) end
    return parts
  end
  local rest = trim(tail)
  if rest ~= "" then table.insert(parts, { kind = "text", text = rest }) end
  return parts
end

local function segments(text)
  local cached = parsed[text]
  if cached then return cached end
  if parsedCount >= 200 then parsed, parsedCount = {}, 0 end
  cached = { parts = splitSegments(text) }
  parsed[text] = cached
  parsedCount = parsedCount + 1
  return cached
end

local function inlineCode(parts)
  local found, seen = {}, {}
  for _, part in ipairs(parts) do
    if part.kind == "text" then
      for raw in string.gmatch(part.text, "`([^`\n]+)`") do
        local span = trim(raw)
        if #span > 1 and not seen[span] and #found < MAX_INLINE then
          seen[span] = true
          table.insert(found, span)
        end
      end
    end
  end
  return found
end

local function shorten(text, limit)
  if utf8.len(text) and utf8.len(text) > limit then
    return string.sub(text, 1, utf8.offset(text, limit) - 1) .. "…"
  end
  return text
end

-- Alto de un campo de texto para que quepa sin barra: Noctalia no lo ajusta
-- solo. Unos 62 caracteres por línea en el ancho del chat y 20 px por línea.
local CHARS_PER_LINE, LINE_HEIGHT = 88, 20

local function textHeight(text)
  local lines = 0
  for line in string.gmatch(text .. "\n", "([^\n]*)\n") do
    lines = lines + math.max(1, math.ceil((utf8.len(line) or #line) / CHARS_PER_LINE))
  end
  return math.min(480, lines * LINE_HEIGHT + 12)
end

-- Cómo se ve una respuesta: texto justificado y código con colores. Noctalia
-- no justifica etiquetas (textAlign solo es start, center o end) ni colorea
-- código (ui.markdown lo pinta de un color), así que cada línea es una fila de
-- palabras repartidas de borde a borde, y cada línea de código, una fila de
-- trozos con su color. Se calcula una vez por respuesta y se reutiliza.
local chat = {
  WIDTH = 648,       -- ancho del texto de un mensaje
  SIZE = 14,
  GAP = 4,           -- separación mínima entre palabras
  LOOSE = 11,        -- con huecos mayores la línea queda mejor sin justificar
  COLUMNS = 86,      -- caracteres de código por línea (monoespaciada de 12)
  PIECES = 1200,     -- palabras y trozos por pantalla; lo que pase va como etiqueta
  left = 0,
}

-- Anchos aproximados de cada letra (en emes): el panel no puede medir texto.
-- El reparto de la fila cuadra el borde derecho; esto solo decide dónde cortar.
chat.advance = {}
for width, letters in pairs({ [0.27] = "'ijlI!,.:;J·¡`", [0.31] = "()-", [0.35] = "[]ft/\\{}", [0.42] = "r\"?¿_",
  [0.49] = "zcsí", [0.54] = "vykxFLeaáé*S|«»", [0.58] = "ETYZXP0123456789+=<>$^~", [0.63] = "bdgpqnuhoóúñüKRVBCA#",
  [0.77] = "DGUHNOQ&", [0.94] = "mwMW@%—…" }) do
  for letter in string.gmatch(letters, "[%z\1-\127\194-\244][\128-\191]*") do chat.advance[letter] = width end
end

function chat.measure(text)
  local total = 0
  for letter in string.gmatch(text, "[%z\1-\127\194-\244][\128-\191]*") do
    total = total + (chat.advance[letter] or #letter > 2 and 1.3 or 0.63)
  end
  return total * chat.SIZE * 1.04     -- con margen: una letra algo más ancha no se sale
end

-- Una línea de texto en palabras. Una palabra son sus trozos: «**hola**,»
-- lleva uno en negrita y otro normal, sin espacio entre ellos.
function chat.words(text, bold)
  local words, word = {}, nil
  local function add(piece, style)
    for space, body in string.gmatch(piece, "(%s*)(%S*)") do
      if space ~= "" then word = nil end
      -- Una dirección más larga que la línea se parte para que quepa.
      while body ~= "" do
        local part, rest = body, ""
        if #body > 60 then
          local cut = 60
          while cut < #body and string.find(string.sub(body, cut + 1, cut + 1), "[\128-\191]") do cut = cut + 1 end
          part, rest = string.sub(body, 1, cut), string.sub(body, cut + 1)
        end
        if not word then
          word = { width = 0 }
          table.insert(words, word)
        end
        table.insert(word, { text = part, style = style })
        word.width = word.width + (style == "code" and utf8.len(part) or 0) * chat.SIZE * 0.6
          + (style == "code" and 0 or chat.measure(part) * (style and 1.1 or 1))
        body = rest
        if rest ~= "" then word = nil end
      end
    end
  end
  local pos, plain = 1, bold and "bold" or nil
  while pos <= #text do
    local first, last, mark = string.find(text, "([`*])", pos)
    local closing, body, style
    if first and mark == "`" then
      _, closing, body = string.find(text, "^`([^`]+)`", first)
      style = "code"
    elseif first then
      _, closing, body = string.find(text, "^%*%*([^%s*][^*]*)%*%*", first)
      style = "bold"
    end
    if not first then
      add(string.sub(text, pos), plain)
      break
    elseif closing then
      add(string.sub(text, pos, first - 1), plain)
      add(body, style)
      pos = closing + 1
    else
      add(string.sub(text, pos, last), plain)
      pos = last + 1
    end
  end
  return words
end

function chat.lines(words, width)
  local lines, line, used = {}, nil, 0
  for _, word in ipairs(words) do
    if not line or used + chat.GAP + word.width > width then
      line, used = { last = false }, 0
      table.insert(lines, line)
    end
    used = used + (#line > 0 and chat.GAP or 0) + word.width
    table.insert(line, word)
    line.slack = width - used
  end
  if line then line.last = true end
  return lines
end

function chat.piece(piece, color)
  if piece.style == "code" then
    return ui.label({ text = piece.text, fontFamily = "monospace", fontSize = chat.SIZE - 1, color = accent() })
  elseif piece.style == "bold" then
    return ui.label({ text = piece.text, fontSize = chat.SIZE, fontWeight = "bold", color = color })
  end
  return ui.label({ text = piece.text, fontSize = chat.SIZE, color = color })
end

-- El texto de una respuesta (sin sus bloques de código): párrafos, listas y
-- títulos. Devuelve la columna y cuántas piezas tiene.
function chat.text(text)
  local rows, count = {}, 0
  for raw in string.gmatch(text .. "\n", "([^\n]*)\n") do
    local line = noctalia.string.trim(raw)
    if line == "" then
      if #rows > 0 then table.insert(rows, ui.column({ height = 4 }, {})) end
    else
      local heading, title = string.match(line, "^(#+)%s+(.+)$")
      local bullet, item = string.match(line, "^([-*•])%s+(.+)$")
      if not bullet then bullet, item = string.match(line, "^(%d+[.)])%s+(.+)$") end
      local indent = math.min(3, math.floor(#string.match(raw, "^[ ]*") / 2)) * 14
      local mark = item and 24 or 0
      local width = chat.WIDTH - (item and indent + mark or 0)
      local color = heading and accent() or "on_surface"
      local body = {}
      for _, entry in ipairs(chat.lines(chat.words(title or item or line, heading ~= nil), width)) do
        local labels = {}
        for _, word in ipairs(entry) do
          count = count + #word
          if #word == 1 then
            table.insert(labels, chat.piece(word[1], color))
          else
            local pieces = {}
            for _, piece in ipairs(word) do table.insert(pieces, chat.piece(piece, color)) end
            table.insert(labels, ui.row({ gap = 0, align = "center" }, pieces))
          end
        end
        local justified = not entry.last and #entry > 1 and entry.slack / (#entry - 1) <= chat.LOOSE
        table.insert(body, ui.row({ gap = chat.GAP, width = width, align = "center",
          justify = justified and "space_between" or "start" }, labels))
      end
      local block = ui.column({ gap = 0 }, body)
      if item then
        block = ui.row({ gap = 0, align = "start" }, { ui.column({ width = indent + mark, align = "end", paddingH = 7 }, {
          ui.label({ text = (bullet == "-" or bullet == "*") and "•" or bullet, fontSize = chat.SIZE, color = accent() }),
        }), block })
      end
      table.insert(rows, block)
    end
  end
  return ui.column({ gap = 2 }, rows), count
end

-- Colores del código: los de los bloques de Claude, en claro y en oscuro. No
-- son roles de la paleta porque cada uno significa una cosa.
function chat.palette()
  return noctalia.isDarkMode()
    and { text = "#d7dce5", keyword = "#c792ea", string = "#a5d48a", comment = "#7f8b9b", number = "#e5a66b",
      call = "#7ab6f5", name = "#e8c97a" }
    or { text = "#2f3440", keyword = "#9b2393", string = "#3c7a33", comment = "#7a818c", number = "#9a5b00",
      call = "#2a62c9", name = "#8a6100" }
end

chat.WORDS = {
  python = "and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield match case",
  js = "as async await break case catch class const continue default delete do else enum export extends finally for from function if implements import in instanceof interface let new of return static switch throw try type typeof var void while yield public private",
  c = "auto break case catch char class const continue default delete do double else enum extern final float fn for func go if impl implements import include int interface let long match mod mut namespace new override package private protected pub public return short signed sizeof static string struct switch template this throw throws trait try type typedef unsigned use using val var virtual void while defer range chan map fun when bool boolean byte",
  lua = "and break do else elseif end for function goto if in local not or repeat return then until while continue",
  sh = "if then else elif fi for in do done while until case esac function return export local source alias set unset",
  sql = "select from where insert into values update set delete create table drop alter add join left right inner outer full on group by order having limit offset as and or not null primary key foreign references distinct union all case when then else end index view in is like between exists default unique",
}
chat.CONSTANTS = "true false null nil none undefined self this nan yes no"
-- Lenguaje → familia y cómo empieza un comentario.
chat.KINDS = {
  python = { "python", "#" }, js = { "js", "//" }, c = { "c", "//" }, lua = { "lua", "--" }, sh = { "sh", "#" },
  sql = { "sql", "--" }, data = { nil, "#" }, json = { nil, "//" }, css = { nil, nil }, html = { nil, nil },
}
chat.ALIAS = { py = "python", python3 = "python", javascript = "js", jsx = "js", ts = "js", tsx = "js",
  typescript = "js", node = "js", cpp = "c", ["c++"] = "c", h = "c", java = "c", go = "c", golang = "c", rust = "c",
  rs = "c", csharp = "c", cs = "c", kotlin = "c", swift = "c", php = "c", dart = "c", luau = "lua", bash = "sh",
  shell = "sh", zsh = "sh", fish = "sh", console = "sh", terminal = "sh", yaml = "data", yml = "data", toml = "data",
  ini = "data", conf = "data", r = "python", ruby = "python", rb = "python", scss = "css", xml = "html", svg = "html",
  vue = "html", jsonc = "json", mysql = "sql", postgresql = "sql" }

function chat.set(words)
  local found = {}
  for word in string.gmatch(words, "%S+") do found[word] = true end
  return found
end
for family, words in pairs(chat.WORDS) do chat.WORDS[family] = chat.set(words) end
chat.CONSTANTS = chat.set(chat.CONSTANTS)

-- Sin lenguaje escrito, uno probable por lo que se ve.
function chat.kind(lang, code)
  lang = string.lower(lang or "")
  lang = chat.ALIAS[lang] or lang
  if chat.KINDS[lang] then return lang end
  if lang ~= "" then return nil end
  if string.find(code, "^%s*<[%a!]") then return "html" end
  if string.find(code, "^%s*[{%[]%s*[\"{%[]") then return "json" end
  if string.find(code, "def [%w_]+%(") or string.find(code, "^%s*import [%w_.]+") or string.find(code, "print%(") then
    return "python"
  end
  if string.find(code, "const [%w_]+ =") or string.find(code, "console%.") then return "js" end
  if string.find(code, "^%s*#!") or string.find(code, "^%s*%$ ") or string.find(code, "^%s*sudo ")
      or string.find(code, "^%l[%w_-]* %-%-?%w") then return "sh" end
  if string.find(code, "^%s*SELECT ") then return "sql" end
end

-- El código en líneas de trozos { texto, color }. Un repaso de izquierda a
-- derecha que reconoce comentarios, cadenas, números, palabras clave y llamadas.
function chat.tokens(code, kind)
  local lines, line, pos, size = { {} }, nil, 1, #code
  line = lines[1]
  local spec = chat.KINDS[kind or ""] or {}
  local keywords, remark = chat.WORDS[spec[1] or ""] or {}, spec[2]
  local start, command = true, true      -- principio de línea y, en la terminal, de orden
  local function push(text, color)
    for piece, jump in string.gmatch(text .. "\0", "([^\n%z]*)([\n%z])") do
      if piece ~= "" then
        local last = line[#line]
        if last and (last.color == color or not string.find(piece, "%S")) then
          last.text = last.text .. piece
        elseif last and not string.find(last.text, "%S") then
          last.text, last.color = last.text .. piece, color      -- la sangría va con lo que sigue
        else
          table.insert(line, { text = piece, color = color })
        end
      end
      if jump == "\n" then
        line = {}
        table.insert(lines, line)
      end
    end
  end
  -- Hasta donde llega algo que se abre y se cierra (o el final).
  local function upto(close, from)
    local _, last = string.find(code, close, from, true)
    return last or size
  end
  local function quoted(quote)
    local at = pos + 1
    while at <= size do
      local letter = string.sub(code, at, at)
      if letter == "\\" then at = at + 1
      elseif letter == quote then return at
      elseif letter == "\n" and quote ~= "`" then return at - 1 end
      at = at + 1
    end
    return size
  end
  while pos <= size do
    local letter = string.sub(code, pos, pos)
    local last, color = nil, "text"
    if letter == "\n" then
      push("\n", "text")
      pos, start, command = pos + 1, true, true
    elseif string.find(letter, "%s") then
      _, last = string.find(code, "^[ \t\r]+", pos)
      push(string.sub(code, pos, last or pos), "text")
      pos = (last or pos) + 1
    else
      local after = string.sub(code, pos, pos + 3)
      if kind == "html" and after == "<!--" then
        last, color = upto("-->", pos), "comment"
      elseif kind == "lua" and after == "--[[" then
        last, color = upto("]]", pos), "comment"
      elseif (remark == "//" or kind == "css" or kind == "sql") and string.sub(after, 1, 2) == "/*" then
        last, color = upto("*/", pos + 2), "comment"
      elseif remark and string.sub(code, pos, pos + #remark - 1) == remark
          and (remark ~= "#" or pos == 1 or string.find(string.sub(code, pos - 1, pos - 1), "%s")) then
        last, color = (string.find(code, "\n", pos, true) or size + 1) - 1, "comment"
      elseif kind == "python" and (string.sub(after, 1, 3) == '"""' or string.sub(after, 1, 3) == "'''") then
        last, color = upto(string.sub(after, 1, 3), pos + 3), "string"
      elseif (letter == '"' or letter == "'" or letter == "`") and kind ~= nil or letter == '"' then
        last, color = quoted(letter), "string"
        if kind == "json" and string.find(code, "^%s*:", last + 1) then color = "name" end
      elseif kind == "html" and string.find(code, "^</?[%a!]", pos) then
        _, last = string.find(code, "^</?!?[%w:-]+", pos)
        color = "keyword"
      elseif kind == "sh" and letter == "$" and string.find(code, "^%$[%w_{]", pos) then
        _, last = string.find(code, "^%${?[%w_]+}?", pos)
        color = "name"
      elseif kind == "sh" and string.find(code, "^%-%-?%w", pos) then
        _, last = string.find(code, "^%-%-?[%w-]+", pos)
        color = "number"
      elseif string.find(letter, "%d") then
        _, last = string.find(code, "^[%w_.%%]+", pos)
        color = "number"
      elseif string.find(letter, "[%a_@\128-\255]") then
        local pattern = (kind == "sh" or kind == "css" or kind == "html" or kind == "data") and "^[%w_@.\128-\255-]+"
          or "^[%w_@\128-\255]+"
        _, last = string.find(code, pattern, pos)
        local word = string.sub(code, pos, last)
        local lower = string.lower(word)
        if keywords[kind == "sql" and lower or word] then color = "keyword"
        elseif chat.CONSTANTS[lower] and kind ~= "sh" then color = "number"
        elseif kind == "data" and start and string.find(code, "^%s*[:=]", last + 1) then color = "name"
        elseif kind == "css" and string.find(code, "^%s*:", last + 1) then color = "name"
        elseif kind == "html" and string.find(code, "^=", last + 1) then color = "name"
        elseif kind == "sh" and command then color = "call"
        elseif string.sub(word, 1, 1) == "@" then color = "name"
        elseif kind and string.find(code, "^%(", last + 1) then color = "call" end
        command = kind == "sh" and (color == "keyword" or word == "sudo")
      end
      last = last or pos
      push(string.sub(code, pos, last), color)
      if string.find(letter, "[|;&]") then command = true
      elseif not string.find(letter, "[%a_$]") then command = false end
      if letter ~= "-" then start = false end
      pos = last + 1
    end
  end
  return lines
end

-- Las líneas largas se parten por columnas: la fila no las dobla sola.
function chat.wrap(lines)
  local rows, count = {}, 0
  for _, line in ipairs(lines) do
    local row, used = {}, 0
    table.insert(rows, row)
    for _, token in ipairs(line) do
      local text = token.text
      while text ~= "" do
        local length, room = utf8.len(text) or #text, chat.COLUMNS - used
        local cut = length > room and (utf8.offset(text, room + 1) or room + 1) - 1 or #text
        if cut > 0 then
          table.insert(row, { text = string.sub(text, 1, cut), color = token.color })
          count = count + 1
        end
        used = used + math.min(length, room)
        text = string.sub(text, cut + 1)
        if text ~= "" then
          row, used = {}, 0
          table.insert(rows, row)
        end
      end
    end
  end
  return rows, count
end

function chat.code(code, lang)
  code = string.gsub(string.gsub(code, "\r", ""), "\t", "    ")
  local lines, count = chat.wrap(chat.tokens(code, chat.kind(lang, code)))
  if #lines > 200 then return nil, 0 end       -- un nodo admite 256 hijos
  local colors, rows = chat.palette(), {}
  for _, line in ipairs(lines) do
    local labels = {}
    for _, token in ipairs(line) do
      table.insert(labels, ui.label({ text = token.text, fontFamily = "monospace", fontSize = 12,
        color = colors[token.color] }))
    end
    if #labels == 0 then labels[1] = ui.label({ text = " ", fontFamily = "monospace", fontSize = 12 }) end
    table.insert(rows, ui.row({ gap = 0 }, labels))
  end
  return ui.column({ gap = 0 }, rows), count
end

-- La parte ya dibujada, guardada con ella: no lleva botones, así que el mismo
-- árbol sirve en cada fotograma mientras no cambie el tema.
function chat.draw(part)
  local dark = noctalia.isDarkMode()
  if part.dark ~= dark then
    part.dark, part.node, part.count = dark, nil, 0
    if #part.text <= 12000 and utf8.len(part.text) then
      if part.kind == "code" then
        part.node, part.count = chat.code(part.text, part.lang)
      else
        part.node, part.count = chat.text(part.text)
      end
    end
    if part.node then
      motor.tidy(part.node)
      part.node.ready = true
    end
  end
  if not part.node or part.count > chat.left then return nil end
  chat.left = chat.left - part.count
  return part.node
end

local function message(who, text, own, failed, id)
  local entry = segments(text)
  local parts = entry.parts
  -- Sin huecos: un nil en medio de una lista corta todo lo que va detrás.
  local head = { ui.label({ text = who, fontSize = 11, fontWeight = "bold", flexGrow = 1,
    color = own and "on_surface_variant" or accent() }) }
  -- Solo las respuestas: tu mensaje ya lo tienes, y cada botón cuesta en
  -- cada fotograma.
  if id and not own and text ~= "" then
    table.insert(head, ui.button({ glyph = "cursor-text", variant = "ghost", height = 26,
      selected = selectingId == id, tooltip = tr(selectingId == id and "copy.select_done" or "copy.select"),
      onClick = function()
        selectingId = selectingId ~= id and id or nil
        render()
      end }))
    table.insert(head, copyButton(id, text, nil, "copy.message"))
  end
  local children = { ui.row({ gap = 6, align = "center" }, head) }
  local selectable = id and not own and not failed and id == selectingId
  for index, part in ipairs(parts) do
    if part.kind == "code" then
      local bar = { ui.label({ text = part.lang ~= "" and part.lang or tr("chat.code"), fontSize = 11, flexGrow = 1,
        color = "on_surface_variant" }) }
      if id then table.insert(bar, copyButton(id .. ":" .. index, part.text, tr("copy.code"), "copy.code_hint")) end
      table.insert(children, ui.column({ gap = 2, paddingV = 6, paddingH = 10, radius = 8, fill = backdrop() }, {
        ui.row({ gap = 6, align = "center" }, bar),
        chat.draw(part) or ui.label({ text = part.text, fontFamily = "monospace", fontSize = 12,
          maxWidth = chat.WIDTH - 20, color = "on_surface" }),
      }))
    elseif selectable then
      -- Las etiquetas de Noctalia no dejan seleccionar: un campo de texto sin
      -- marco sí, con el ratón y Ctrl+C. Lo que se escriba no cambia el historial.
      table.insert(children, ui.input({ key = "msg-" .. id .. ":" .. index, value = part.text, multiline = true,
        frameVisible = false, height = textHeight(part.text), onChange = function() end }))
    else
      local drawn = not own and not failed and chat.draw(part)
      table.insert(children, drawn or ui.label({ text = part.text, maxWidth = chat.WIDTH,
        color = failed and "error" or "on_surface" }))
    end
  end
  if id and not own then
    entry.inline = entry.inline or inlineCode(parts)
    for index, span in ipairs(entry.inline) do
      table.insert(children, copyButton(id .. ":`" .. index, span, shorten(span, 48), "copy.inline_hint"))
    end
  end
  local bubble = card({ gap = 4, paddingV = 8, paddingH = 12, fill = own and surface() or surfaceAccent(),
    border = failed and "error" or "outline_variant", borderWidth = failed and 1 or 0 }, children)
  -- Lo tuyo, a la derecha y tan ancho como el texto; las respuestas, a todo el ancho.
  return own and ui.row({ justify = "end" }, { bubble }) or bubble
end

-- Escribir a Torvis: solo en reposo, igual que el núcleo, que rechaza el
-- resto. En pausa sí: la pausa cierra el micrófono, no el asistente.
local function canAsk()
  return snap.connected and snap.state == "listening" and not snap.approval and not snap.reset_pending
    and not asking
end

local function sendAsk()
  local text = noctalia.string.trim(askDraft)
  if text == "" or not canAsk() then return end
  asking = true
  actionError = nil
  request({ action = "ask", text = text })
  render()
end

local function askBox()
  local ready = canAsk()
  local hint = not snap.connected and "chat.ask_offline" or (ready or asking) and "chat.ask_hint" or "chat.ask_busy"
  return ui.column({ gap = 4 }, {
    ui.row({ gap = 8, align = "center" }, {
      ui.column({ flexGrow = 1, align = "stretch" }, {
        textInput({ key = "ask-" .. askRevision, value = askDraft, placeholder = tr("chat.ask"),
          submitOnEnter = true,
          onChange = function(text) askDraft = text end,
          onSubmit = function(text)
            if type(text) == "string" then askDraft = text end
            sendAsk()
          end }),
      }),
      button({ glyph = asking and "loader-2" or "send", variant = "primary", tooltip = tr("chat.send"),
        enabled = ready, onClick = sendAsk }),
    }),
    note(tr(hint)),
  })
end

local function chatTab()
  local rows = {}
  chat.left = chat.PIECES      -- las más recientes se dibujan primero
  if historyError then table.insert(rows, note(tr("history.failed"))) end
  if snap.approval then
    table.insert(rows, card({ border = "error", borderWidth = 1 }, {
      ui.label({ text = tr("approval.details"), fontWeight = "bold" }),
      ui.label({ text = snap.approval.summary or "", maxWidth = TEXT_WIDTH }),
      (snap.approval.detail or "") ~= "" and operation(snap.approval.detail)
        or note(tr("approval.tool", { tool = snap.approval.tool or tr("app.name") })),
      note(tr("approval.hint")),
    }))
  end
  if snap.connected and snap.heard and snap.heard ~= "" then
    table.insert(rows, ui.label({ text = tr("chat.current"), fontWeight = "bold" }))
    table.insert(rows, message(tr("chat.you"), snap.heard, true, false, "now-you"))
    if snap.answer and snap.answer ~= "" then
      table.insert(rows, message(tr("app.name"), snap.answer, false, false, "now-torvis"))
    elseif snap.state == "thinking" then
      table.insert(rows, message(tr("app.name"), tr("state.thinking"), false, false))
    end
  end
  if snap.error then table.insert(rows, message(tr("chat.error"), snap.error, false, true)) end
  table.insert(rows, ui.row({ gap = 8, align = "center" }, {
    ui.label({ text = tr("history.title"), fontWeight = "bold", flexGrow = 1 }),
    ui.button({ glyph = "refresh", variant = "ghost", controlSize = "sm", tooltip = tr("action.refresh"),
      onClick = function() request({ action = "history" }) end }),
  }))
  local count = 0
  local hidden = 0
  local lastDay = nil
  -- La última orden ya está arriba, en «Ahora»: no se repite aquí. Al buscar sí.
  local newest = history[#history]
  local repeated = search == "" and snap.connected and snap.state ~= "thinking" and (snap.answer or "") ~= ""
    and type(newest) == "table" and newest.you == snap.heard
  for i = repeated and #history - 1 or #history, 1, -1 do
    local entry = history[i]
    if type(entry) == "table" then
      local content = tostring(entry.you or "") .. " " .. tostring(entry.torvis or "")
      local matches = search == "" or string.find(string.lower(content), string.lower(search), 1, true)
      if matches and search == "" and count >= historyShown then
        hidden = hidden + 1
      elseif matches then
        count = count + 1
        local day = os.date("%d/%m/%Y", entry.time or 0)
        if lastDay ~= day then
          table.insert(rows, note(day))
          lastDay = day
        end
        local id = tostring(entry.time or i) .. "-" .. i
        table.insert(rows, message(tr("chat.you") .. " · " .. os.date("%H:%M", entry.time or 0),
          tostring(entry.you or ""), true, false, id .. "-you"))
        table.insert(rows, message(tr("app.name"), tostring(entry.torvis or ""), false, entry.ok == false,
          id .. "-torvis"))
      end
    end
  end
  if count == 0 and not repeated then table.insert(rows, note(tr(search == "" and "history.empty" or "history.no_results"))) end
  if hidden > 0 then
    table.insert(rows, ui.button({ text = tr("history.more", { count = tostring(hidden) }), glyph = "chevron-down",
      variant = "ghost", onClick = function() historyShown = historyShown + HISTORY_PAGE; render() end }))
  end
  return ui.column({ gap = 8, flexGrow = 1 }, {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("tab.chat"), fontSize = 18, fontWeight = "bold", flexGrow = 1 }),
      button({ text = tr(snap.reset_pending and "chat.reset_pending" or "chat.new"), glyph = "plus", variant = "outline",
        enabled = snap.connected and snap.state == "listening" and not snap.paused and not snap.approval and not snap.reset_pending,
        tooltip = tr("chat.new_hint"), onClick = function()
          sessionNotice = nil
          request({ action = "reset_conversation" })
        end }),
    }),
    sessionNotice and note(sessionNotice) or ui.separator({ color = "outline_variant" }),
    textInput({ key = "history-search", value = search, placeholder = tr("history.search"),
      onChange = function(text) search = text; render() end }),
    ui.scroll({ flexGrow = 1, gap = 6 }, rows),
    askBox(),
  })
end

-- Ajustes: reutilizan las claves públicas del núcleo, sin duplicar su esquema.
local function field(key, label, control)
  return ui.column({ gap = 5 }, {
    ui.label({ text = tr(label) .. (draft[key] ~= nil and tr("settings.modified") or ""),
      fontSize = 12, fontWeight = "medium", color = "on_surface_variant" }), control,
  })
end

local function input(key, label, placeholder)
  return field(key, label, textInput({ key = "in-" .. key .. "-" .. inputRevision, value = textValue(value(key)),
    placeholder = placeholder or "", onChange = function(text) change(key, text) end }))
end

local function selectField(key, label, options, labels)
  return field(key, label, ui.select({ key = "select-" .. key, options = labels or options, selectedIndex = indexOf(options, value(key)),
    onChange = function(index) change(key, options[(tonumber(index) or 0) + 1]) end }))
end

local function adminTerminalLabels()
  local labels = {}
  for _, name in ipairs(ADMIN_TERMINALS) do
    table.insert(labels, name == "auto" and tr("settings.admin_terminal_auto") or name)
  end
  return labels
end

-- Siempre se conserva el valor guardado, aunque haya desaparecido un
-- dispositivo o una aplicación. Descubrir opciones nunca escribe el borrador.
local function choiceField(key, label, entries, defaultLabel)
  local current = textValue(value(key))
  local values, labels = { "" }, { tr(defaultLabel or "choice.default") }
  local selected = current == "" and 0 or nil
  for _, item in ipairs(entries or {}) do
    table.insert(values, item.value)
    local name = item.label .. (item.locale and (" · " .. item.locale) or "")
    table.insert(labels, name .. (item.default and tr("choice.system_default") or ""))
    if current == item.value or current == item.index then selected = #values - 1 end
  end
  if selected == nil then
    table.insert(values, current)
    table.insert(labels, tr("choice.current", { value = current }))
    selected = #values - 1
  end
  table.insert(labels, tr("choice.custom"))
  local children = { field(key, label, ui.select({ key = "select-" .. key,
    options = labels, selectedIndex = custom[key] and (#labels - 1) or selected,
    onChange = function(index)
      local at = (tonumber(index) or 0) + 1
      custom[key] = at == #labels
      if custom[key] then render() else change(key, values[at]) end
    end })) }
  if custom[key] then table.insert(children, input(key, "choice.custom_value")) end
  return ui.column({ gap = 6 }, children)
end

local function percentSlider(key, label)
  local number = tonumber(string.match(textValue(value(key)), "^([+-]?%d+)%%$")) or 0
  return field(key, label, ui.column({ gap = 3 }, {
    ui.row({ align = "center", gap = 8 }, {
      ui.label({ text = tostring(number) .. "%", flexGrow = 1 }),
      ui.button({ text = tr("action.reset"), variant = "ghost", controlSize = "sm",
        onClick = function() change(key, "0%") end }),
    }),
    ui.slider({ key = "slider-" .. key, min = -99, max = 99, step = 1, value = number,
      onChange = function(raw)
        local n = math.floor((tonumber(raw) or 0) + 0.5)
        change(key, (n > 0 and "+" or "") .. tostring(n) .. "%")
      end }),
  }))
end

-- El nombre de un ajuste, marcado si tiene un cambio sin guardar.
local function modified(key, label)
  return tr(label) .. (draft[key] ~= nil and tr("settings.modified") or "")
end

-- Huella de voz: usarla, configurarla y cuánto se exige. Sin explicaciones
-- largas: van en el tooltip.
local function voiceprintRows()
  local status = options and options.voiceprint or {}
  if not status.available then
    return { ui.row({ gap = 10, align = "center", tooltip = tr("settings.voiceprint_missing") }, {
      ui.label({ text = tr("settings.voiceprint"), flexGrow = 1 }),
      ui.label({ text = tr("settings.voiceprint_unavailable"), fontSize = 12, color = "on_surface_variant" }),
    }) }
  end
  local ready = snap.connected and snap.state == "listening" and not snap.paused and not snap.approval
  local rows = {
    ui.row({ gap = 10, align = "center",
      tooltip = tr(status.configured and "settings.voiceprint_ready" or "settings.voiceprint_none") }, {
      ui.label({ text = modified("audio.voiceprint", "settings.voiceprint_use"), flexGrow = 1 }),
      ui.toggle({ checked = value("audio.voiceprint") ~= false, onChange = function(checked)
        change("audio.voiceprint", checked == true or checked == "true")
      end }),
    }),
    ui.row({ gap = 8 }, {
      button({ text = tr(status.configured and "action.voiceprint_redo" or "action.voiceprint_setup"),
        glyph = "fingerprint", variant = "outline", controlSize = "sm", enabled = ready,
        tooltip = tr("settings.voiceprint_how"), onClick = function() request({ action = "enroll" }) end }),
      status.configured and ui.button({ text = tr("action.voiceprint_add"), glyph = "map-pin", variant = "ghost",
        controlSize = "sm", enabled = ready, tooltip = tr("settings.voiceprint_positions"),
        onClick = function() request({ action = "enroll", mode = "add" }) end }) or ui.label({ text = "", fontSize = 1 }),
    }),
  }
  table.insert(rows, ui.column({ tooltip = tr("settings.voiceprint_strictness_hint") }, {
    selectField("audio.voiceprint_strictness", "settings.voiceprint_strictness",
      { "baja", "media", "alta" }, { tr("strictness.low"), tr("strictness.medium"), tr("strictness.high") }),
  }))
  return rows
end

-- Catálogo de Torvis: paquetes revisados (Google, Spotify) con su sesión. El
-- interruptor cambia catalogo.activos al momento, sin borrador. Google se
-- conecta desde aquí (el navegador lo abre un proceso en segundo plano);
-- Spotify pide su Client Secret, que nunca pasa por el panel, y se conecta en
-- la terminal.
local CATALOG_LEVELS = { "leer", "organizar", "borradores", "enviar" }

local function levelText(name)
  local texts = { leer = tr("catalog.level_leer"), organizar = tr("catalog.level_organizar"),
    borradores = tr("catalog.level_borradores"), enviar = tr("catalog.level_enviar") }
  return texts[name] or tostring(name)
end

local function moreFields(rows, fields)
  table.insert(rows, ui.button({ text = tr(advanced[section] and "settings.less" or "settings.advanced"),
    variant = "ghost", controlSize = "sm", onClick = function()
      advanced[section] = not advanced[section]
      render()
    end }))
  if advanced[section] then
    for _, item in ipairs(fields) do table.insert(rows, item) end
  end
  return rows
end

-- Gestionar un MCP propio: su definición en el formulario, para revisarla,
-- comprobarla y volver a sellarla, o borrarlo.
local openOwn
local function useOwn(id, on)
  local ids = {}
  for _, other in ipairs(type(cfg["importar.usar"]) == "table" and cfg["importar.usar"] or {}) do
    if other ~= id then table.insert(ids, other) end
  end
  if on then table.insert(ids, id) end
  connectorBusy = true
  request({ action = "connector_use", ids = ids })
end

-- Conectores: los MCP de otras herramientas (Claude Code, Codex, Gemini…).
-- Torvis los usa tal como están allí; el interruptor se aplica al momento,
-- sin borrador, y solo cambia la lista importar.usar.
local function importedCard()
  local list = type(cfg.importables) == "table" and cfg.importables or {}
  local chosen = type(cfg["importar.usar"]) == "table" and cfg["importar.usar"] or {}
  local children = {
    ui.label({ text = tr("connectors.import_title"), fontWeight = "bold" }),
    note(tr("connectors.import_hint")),
  }
  if #list == 0 then
    table.insert(children, note(tr("connectors.import_none")))
    return card({}, children)
  end
  local lastSource = nil
  for _, item in ipairs(list) do
    if type(item) == "table" then
      if item.fuente_nombre ~= lastSource then
        lastSource = item.fuente_nombre
        table.insert(children, ui.label({ text = tostring(lastSource or ""), fontSize = 11, color = accent() }))
      end
      local usable = item.motivo == nil
      local info = {
        ui.label({ text = tostring(item.nombre or ""), fontWeight = "medium",
          color = usable and "on_surface" or "on_surface_variant" }),
        ui.label({ text = tostring(item.detalle or ""), fontSize = 11, color = "on_surface_variant",
          maxWidth = TEXT_WIDTH - 90, maxLines = 1 }),
      }
      if not usable then
        table.insert(info, ui.label({ text = tostring(item.motivo), fontSize = 11, color = "error",
          maxWidth = TEXT_WIDTH - 90 }))
      end
      table.insert(children, ui.row({ gap = 8, align = "center" }, {
        ui.glyph({ name = usable and "plug" or "plug-connected-x", size = 16,
          color = item.usar and accent() or "on_surface_variant" }),
        ui.column({ gap = 2, flexGrow = 1 }, info),
        item.fuente == "torvis" and type(item.propio) == "table" and button({ text = tr("integ.manage"),
          variant = "outline", controlSize = "sm", onClick = function() openOwn(item) end }) or ui.column({}, {}),
        ui.toggle({ checked = item.usar == true, enabled = usable and not connectorBusy, onChange = function(checked)
          local on = checked == true or checked == "true"
          local ids = {}
          for _, id in ipairs(chosen) do
            if id ~= item.id then table.insert(ids, id) end
          end
          if on then table.insert(ids, item.id) end
          connectorBusy = true
          request({ action = "connector_use", ids = ids })
          render()
        end }),
      }))
    end
  end
  return card({}, children)
end


-- Integraciones (Ajustes → Integraciones, id «connectors»): Explorar y
-- Conectadas, y un «diálogo» que ocupa el panel para conectar o gestionar.
-- Noctalia no tiene ventanas emergentes y Escape cierra el panel entero, así
-- que se vuelve con ✕. Todo lo que se muestra sale del núcleo: una cuenta
-- solo aparece conectada cuando el núcleo lo confirma.
local BRAND = { google = "brand-google", spotify = "brand-spotify", github = "brand-github", moodle = "school",
  navegador = "world" }
-- Lo que podrá hacer Torvis según el nivel de Google (catalogo.GOOGLE.niveles).
local CAPABILITIES = {
  google = { leer = { "read" }, organizar = { "read", "organize" }, borradores = { "read", "organize", "drafts" },
             enviar = { "read", "organize", "drafts", "send" } },
  spotify = { "music" },
}

local function logo(id, size)
  return ui.column({ radius = 12, border = "outline_variant", borderWidth = 1, fill = surface(), padding = 9,
    align = "center", justify = "center" }, {
    ui.glyph({ name = BRAND[id] or "plug", size = size or 22, color = accent() }),
  })
end

local function eyebrow(text)
  return ui.label({ text = text, fontSize = 11, color = "on_surface_variant" })
end

local function pageTitle(top, title, subtitle)
  return ui.column({ gap = 4 }, {
    eyebrow(top),
    ui.label({ text = title, fontSize = 24, fontWeight = "bold", maxWidth = TEXT_WIDTH }),
    note(subtitle),
  })
end

local function catalogList()
  return type(cfg.catalogo) == "table" and cfg.catalogo or {}
end

local function catalogItem(id)
  for _, row in ipairs(catalogList()) do
    if type(row) == "table" and row.id == id then return row end
  end
end

local function activeIds()
  local ids = {}
  for _, row in ipairs(catalogList()) do
    if type(row) == "table" and row.activo then table.insert(ids, row.id) end
  end
  return ids
end

local function sessionOf(row)
  return type(row.sesion) == "table" and row.sesion or {}
end

local function loginOf(row)
  return type(row.login) == "table" and row.login or {}
end

local function moodleConfigured()
  return textValue(value("moodle.url")) ~= ""
end

local function accountDetail(row)
  local sesion = sessionOf(row)
  local detail = sesion.level and levelText(sesion.level)
    or (sesion.product == "premium" and "Premium" or tostring(sesion.product or ""))
  return tostring(sesion.account or "") .. (detail ~= "" and (" · " .. detail) or "")
end

local function openDialog(kind, id)
  dialog = { kind = kind, id = id }
  render()
end

local function closeDialog()
  dialog = nil
  render()
end

local function capabilityRows(row, level)
  local keys = CAPABILITIES[row.id]
  if type(keys) == "table" and keys[level] then keys = keys[level] end
  local rows = {}
  for _, key in ipairs(type(keys) == "table" and keys or {}) do
    table.insert(rows, ui.row({ gap = 10, align = "start" }, {
      ui.glyph({ name = "check", size = 16, color = accent() }),
      ui.column({ gap = 2, flexGrow = 1 }, {
        ui.label({ text = tr("integ.cap." .. key), fontWeight = "bold" }),
        ui.label({ text = tr("integ.cap." .. key .. "_hint"), fontSize = 12, color = "on_surface_variant",
          maxWidth = TEXT_WIDTH - 40 }),
      }),
    }))
    table.insert(rows, ui.separator({ color = "outline_variant" }))
  end
  table.insert(rows, ui.row({ gap = 10, align = "start" }, {
    ui.glyph({ name = "check", size = 16, color = accent() }),
    ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = tr("integ.cap.identify"), fontWeight = "bold" }),
      ui.label({ text = tr("integ.cap.identify_hint"), fontSize = 12, color = "on_surface_variant" }),
    }),
  }))
  return rows
end

-- Un aviso con la barra lateral del mockup.
local function callout(text, color)
  return ui.row({ gap = 10, fill = surface(), radius = 6 }, {
    ui.column({ width = 3, fill = color or accent() }, {}),
    ui.label({ text = text, fontSize = 13, maxWidth = TEXT_WIDTH - 30 }),
  })
end

-- onBack: con él, «Volver» arriba a la izquierda (además de la ✕ que cierra).
local function dialogFrame(id, title, subtitle, body, actions, onBack)
  local children = {
    ui.row({ align = "center", gap = 8 }, {
      onBack and ui.button({ text = tr("integ.back"), glyph = "arrow-left", variant = "ghost", controlSize = "sm",
        onClick = onBack }) or logo(id, 26),
      ui.column({ flexGrow = 1 }, {}),
      ui.button({ glyph = "x", variant = "ghost", controlSize = "sm", tooltip = tr("integ.close"),
        onClick = closeDialog }),
    }),
    ui.label({ text = title, fontSize = 22, fontWeight = "bold", maxWidth = TEXT_WIDTH }),
    note(subtitle),
  }
  for _, item in ipairs(body) do table.insert(children, item) end
  if #actions > 0 then table.insert(children, ui.row({ gap = 8, justify = "end", align = "center" }, actions)) end
  return card({ padding = 20, gap = 14 }, children)
end

local function connectDialog(row)
  local name = tostring(row.nombre or row.id)
  local sesion, login = sessionOf(row), loginOf(row)
  if not row.panel then
    -- Spotify: su secreto se escribe en la terminal y nunca pasa por el panel.
    return dialogFrame(row.id, tr("integ.terminal_title", { name = name }), tr("integ.terminal_body"),
      { callout(tr("catalog.terminal", { command = tostring(row.terminal or "") })) },
      { button({ text = tr("integ.close"), variant = "outline", onClick = closeDialog }) })
  end
  if dialog.started and sesion.connected then
    return dialogFrame(row.id, tr("integ.done_title"), tr("integ.done_body", { account = tostring(sesion.account or "") }),
      {}, { button({ text = tr("integ.done"), variant = "primary", onClick = closeDialog }) })
  end
  if login.estado == "en curso" then
    return dialogFrame(row.id, tr("integ.waiting_title"), tr("integ.waiting_body"), {
      card({ gap = 4 }, {
        ui.label({ text = tr("integ.waiting_box_title"), fontWeight = "bold" }),
        note(tr("integ.waiting_box", { name = name })),
      }),
      note(tr("integ.waiting_note")),
    }, { button({ text = tr("integ.close"), variant = "outline", onClick = closeDialog }) })
  end
  local level = catalogLevel[row.id] or tostring(row.nivel or "leer")
  local labels = {}
  for _, item in ipairs(CATALOG_LEVELS) do table.insert(labels, levelText(item)) end
  local body = capabilityRows(row, level)
  table.insert(body, ui.row({ gap = 8, align = "center" }, {
    ui.label({ text = tr("catalog.level"), fontSize = 12, color = "on_surface_variant", flexGrow = 1 }),
    ui.select({ key = "select-catalog-" .. tostring(row.id), options = labels,
      selectedIndex = indexOf(CATALOG_LEVELS, level),
      onChange = function(index)
        catalogLevel[row.id] = CATALOG_LEVELS[(tonumber(index) or 0) + 1]
        render()
      end }),
  }))
  table.insert(body, callout(tr(level == "leer" and "integ.readonly" or (level == "enviar" and "catalog.send_hint"
    or "integ.writes"))))
  local err = login.estado == "error" and login.error or sesion.error
  if err then table.insert(body, ui.label({ text = tostring(err), color = "error", maxWidth = TEXT_WIDTH })) end
  table.insert(body, note(tr("integ.provider_note", { name = name })))
  local missing = type(row.falta) == "table" and row.falta or {}
  if #missing > 0 then
    table.insert(body, ui.label({ text = tr("catalog.missing", { what = table.concat(missing, ", ") }),
      color = "error", maxWidth = TEXT_WIDTH }))
  end
  return dialogFrame(row.id, tr("integ.connect_title", { name = name }), tr("integ.connect_body", { name = name }),
    body, {
      button({ text = tr("integ.cancel"), variant = "outline", onClick = closeDialog }),
      button({ text = tr(err and "integ.retry" or "integ.continue", { name = name }), variant = "primary",
        enabled = not connectorBusy and #missing == 0, onClick = function()
          dialog.started = true
          connectorBusy = true
          request({ action = "catalog_connect", id = row.id, level = level })
          render()
        end }),
    })
end

local function manageDialog(row)
  local name = tostring(row.nombre or row.id)
  local sesion = sessionOf(row)
  local level = catalogLevel[row.id] or tostring(sesion.level or row.nivel or "leer")
  local body = {
    card({ gap = 4 }, {
      ui.label({ text = tostring(sesion.account or name), fontWeight = "bold" }),
      note(accountDetail(row) .. " · " .. tr("integ.badge_connected")),
    }),
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("integ.use"), flexGrow = 1 }),
      ui.toggle({ checked = row.activo == true, enabled = not connectorBusy, onChange = function(checked)
        local on = checked == true or checked == "true"
        local ids = {}
        for _, id in ipairs(activeIds()) do
          if id ~= row.id then table.insert(ids, id) end
        end
        if on then table.insert(ids, row.id) end
        connectorBusy = true
        request({ action = "catalog_use", ids = ids })
        render()
      end }),
    }),
  }
  for _, item in ipairs(capabilityRows(row, level)) do table.insert(body, item) end
  if row.panel then
    local labels = {}
    for _, item in ipairs(CATALOG_LEVELS) do table.insert(labels, levelText(item)) end
    table.insert(body, ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("catalog.level"), fontSize = 12, color = "on_surface_variant", flexGrow = 1 }),
      ui.select({ key = "select-catalog-" .. tostring(row.id), options = labels,
        selectedIndex = indexOf(CATALOG_LEVELS, level),
        onChange = function(index)
          catalogLevel[row.id] = CATALOG_LEVELS[(tonumber(index) or 0) + 1]
          render()
        end }),
    }))
    if level == "enviar" then table.insert(body, note(tr("catalog.send_hint"))) end
  end
  if sesion.error then table.insert(body, ui.label({ text = tostring(sesion.error), color = "error", maxWidth = TEXT_WIDTH })) end
  table.insert(body, note(tr("integ.disconnect_note")))
  local actions = {
    button({ text = tr("catalog.disconnect"), variant = "outline", enabled = not connectorBusy, onClick = function()
      connectorBusy = true
      request({ action = "catalog_disconnect", id = row.id })
      render()
    end }),
  }
  if row.panel and level ~= tostring(sesion.level or level) then
    table.insert(actions, button({ text = tr("catalog.reconnect"), variant = "primary", enabled = not connectorBusy,
      onClick = function()
        dialog = { kind = "connect", id = row.id, started = true }
        connectorBusy = true
        request({ action = "catalog_connect", id = row.id, level = level })
        render()
      end }))
  else
    table.insert(actions, button({ text = tr("integ.done"), variant = "primary", onClick = closeDialog }))
  end
  return dialogFrame(row.id, tr("integ.manage_title", { name = name }), tr("integ.manage_body"), body, actions)
end

local function moodleDialog()
  local rows = {
    input("moodle.url", "settings.moodle_url"),
    note(tr("settings.moodle_login_hint")),
  }
  moreFields(rows, {
    input("moodle.folder", "settings.moodle_folder"),
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("settings.moodle_auto"), flexGrow = 1 }),
      ui.toggle({ checked = value("moodle.auto") == true, onChange = function(checked)
        change("moodle.auto", checked == true or checked == "true")
      end }),
    }),
    note(tr("settings.moodle_auto_hint")),
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("settings.moodle_unzip"), flexGrow = 1 }),
      ui.toggle({ checked = value("moodle.unzip") == true, onChange = function(checked)
        change("moodle.unzip", checked == true or checked == "true")
      end }),
    }),
    note(tr("settings.moodle_unzip_hint")),
  })
  table.insert(rows, note(tr("integ.moodle_save")))
  return dialogFrame("moodle", tr("settings.moodle"), tr("settings.moodle_hint"), rows,
    { button({ text = tr("integ.done"), variant = "primary", onClick = closeDialog }) })
end

local function splitLines(text)
  local out = {}
  for line in string.gmatch(tostring(text or ""), "[^\n]+") do
    local item = noctalia.string.trim(line)
    if item ~= "" then table.insert(out, item) end
  end
  return out
end

local function splitWords(text)
  local out = {}
  for word in string.gmatch(tostring(text or ""), "[^,%s]+") do table.insert(out, word) end
  return out
end

-- El nombre si el usuario no puso uno: el del programa o el de la dirección.
local function mcpDefaultName()
  if mcpForm.transporte == "remoto" then
    local host = string.match(noctalia.string.trim(mcpForm.url or ""), "^%a+://([^/:?#]+)")
    return host and (string.gsub(host, "^www%.", "")) or ""
  end
  return string.match(noctalia.string.trim(mcpForm.comando or ""), "([^/]+)$") or ""
end

local function mcpDefinition()
  local off = {}
  for name, disabled in pairs(mcpForm.desactivadas or {}) do
    if disabled then table.insert(off, name) end
  end
  table.sort(off)
  local name = noctalia.string.trim(mcpForm.nombre or "")
  if name == "" then name = mcpDefaultName() end
  if mcpForm.transporte == "remoto" then
    local login = mcpForm.acceso == "oauth"
    local headers = (mcpForm.clave and not login)
      and splitWords(mcpForm.cabeceras ~= nil and mcpForm.cabeceras or "Authorization") or {}
    return { id = mcpForm.id, nombre = name, transporte = "remoto", acceso = login and "oauth" or nil,
      url = noctalia.string.trim(mcpForm.url or ""), cabeceras = headers, desactivadas = off }
  end
  return { id = mcpForm.id, nombre = name, comando = noctalia.string.trim(mcpForm.comando or ""),
    args = splitLines(mcpForm.args), variables = splitWords(mcpForm.variables), desactivadas = off }
end

-- Los nombres que van al llavero: variables (local) o cabeceras (remoto).
local function mcpSecretNames(def)
  return def.transporte == "remoto" and def.cabeceras or def.variables
end

local function startMcp(kind, form)
  -- Un formulario nuevo empieza libre: cerrar mientras se guardaba no lo deja ocupado.
  mcpForm, mcpTools, mcpNotice, mcpBrowse, mcpBusy = form, nil, nil, nil, false
  mcpMore = (form.args or "") ~= "" or (form.variables or "") ~= ""
    or (form.cabeceras ~= nil and form.cabeceras ~= "" and form.cabeceras ~= "Authorization")
  mcpRevision = mcpRevision + 1
  dialog = { kind = kind, editing = form.id, motivo = dialog and dialog.motivo }
end

-- Gestionar un MCP propio: abre su formulario con la definición guardada.
openOwn = function(item)
  local own = item.propio
  local off = {}
  for _, name in ipairs(own.desactivadas or {}) do off[name] = true end
  local remote = own.transporte == "remoto"
  dialog = { motivo = item.motivo }
  startMcp(remote and "remote" or "local", { id = own.id, nombre = own.nombre,
    transporte = remote and "remoto" or "local", comando = own.comando,
    args = table.concat(own.args or {}, "\n"), variables = table.concat(own.variables or {}, ", "),
    url = own.url, clave = #(own.cabeceras or {}) > 0, cabeceras = table.concat(own.cabeceras or {}, ", "),
    acceso = own.acceso, desactivadas = off })
  render()
end

-- Elegir cómo añadirlo: dos tarjetas, cada una con su acción.
-- La extensión del navegador: prepararla y los pasos para añadirla.
function motor.browserDialog()
  local now = type(cfg.navegador) == "table" and cfg.navegador or {}
  local body, actions = {}, {}
  if now.preparada then
    table.insert(body, callout(tr(now.conectada and "browser.connected" or "browser.waiting")))
    if not now.conectada then
      table.insert(body, ui.label({ text = "Chrome, Chromium, Brave, Edge, Vivaldi", fontWeight = "bold" }))
      table.insert(body, note(tr("browser.chrome_steps")))
      table.insert(body, copyButton("browser-folder", textValue(now.carpeta), tr("browser.copy_folder"),
        "browser.copy_folder"))
      table.insert(body, ui.label({ text = "Firefox, Zen, LibreWolf", fontWeight = "bold" }))
      if not (now.firmada and textValue(now.firefox) ~= "") then
        table.insert(body, note(tr(now.firmada and "browser.firefox_open" or "browser.firefox_steps")))
        table.insert(body, copyButton("browser-file", textValue(now.archivo), tr("browser.copy_file"),
          "browser.copy_file"))
      end
    end
    -- Firmada por Mozilla: se añade con un botón y se queda, también si ahora
    -- está cargada a mano (esa se pierde al cerrar el navegador).
    if now.firmada and textValue(now.firefox) ~= "" then
      table.insert(body, note(tr("browser.firefox_install", { name = now.firefox })))
      table.insert(body, ui.row({}, { button({ key = "browser-install", glyph = "download", variant = "outline",
        text = tr("browser.install", { name = now.firefox }),
        onClick = function() request({ action = "browser_install" }) end }) }))
    end
    table.insert(actions, button({ text = tr("browser.remove"), variant = "outline", onClick = function()
      request({ action = "browser_disconnect" })
    end }))
    table.insert(actions, button({ text = tr("browser.check"), variant = "primary", onClick = function()
      request({ action = "config" })
    end }))
  else
    table.insert(body, note(tr("browser.safety")))
    table.insert(actions, button({ key = "browser-prepare", text = tr("browser.prepare"), variant = "primary",
      onClick = function() request({ action = "browser_connect" }) end }))
  end
  return dialogFrame("navegador", tr("browser.title"), tr("browser.description"), body, actions)
end

local function addDialog()
  local function option(glyph, title, hint, onPick)
    return card({ padding = 16, gap = 10 }, {
      ui.row({ gap = 14, align = "center" }, {
        ui.column({ radius = 12, fill = surfaceAccent(), padding = 10 }, {
          ui.glyph({ name = glyph, size = 24, color = accent() }),
        }),
        ui.column({ gap = 2, flexGrow = 1 }, {
          ui.label({ text = title, fontSize = 15, fontWeight = "bold" }),
          ui.label({ text = hint, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 170 }),
        }),
        button({ text = tr("mcp.choose"), variant = "outline", controlSize = "sm", onClick = onPick }),
      }),
    })
  end
  return dialogFrame("add", tr("mcp.add_title"), tr("mcp.add_body"), {
    option("world", tr("mcp.remote"), tr("mcp.remote_hint"), function()
      startMcp("remote", { transporte = "remoto", desactivadas = {} })
      render()
    end),
    option("device-desktop", tr("mcp.local"), tr("mcp.local_hint"), function()
      startMcp("local", { transporte = "local", desactivadas = {} })
      render()
    end),
    note(tr("mcp.add_note")),
  }, {}, closeDialog)
end

-- Explorador de archivos dentro del panel: Noctalia no ofrece a los plugins un
-- selector de archivos, pero sí listDir y fileInfo (API oficial). Se lee la
-- carpeta una vez al entrar y el tipo (carpeta o archivo) solo de lo que se ve.
local BROWSE_LIMIT = 60

local function joinPath(dir, name)
  return (dir == "/" and "" or dir) .. "/" .. name
end

local function parentPath(dir)
  local parent = string.match(dir, "^(.*)/[^/]+/?$")
  return (parent == nil or parent == "") and "/" or parent
end

local function browseTo(dir)
  local names, err = noctalia.listDir(dir)
  local entries = {}
  for _, entry in ipairs(type(names) == "table" and names or {}) do
    local name = type(entry) == "table" and (entry.name or entry.filename) or entry
    name = string.match(tostring(name or ""), "([^/]+)$")
    if name and string.sub(name, 1, 1) ~= "." then table.insert(entries, { name = name }) end
  end
  table.sort(entries, function(a, b) return string.lower(a.name) < string.lower(b.name) end)
  mcpBrowse = { dir = dir, entries = entries, filter = "", error = names == nil and tostring(err or "") or nil,
    revision = (mcpBrowse and mcpBrowse.revision or 0) + 1 }
  render()
end

local function isFolder(entry, dir)
  if entry.folder == nil then
    local info = noctalia.fileInfo(joinPath(dir, entry.name))
    entry.folder = type(info) == "table" and info.isDir == true
  end
  return entry.folder
end

local function browseDialog()
  local dir = mcpBrowse.dir
  local home = noctalia.expandPath("~")
  local places = {}
  for _, place in ipairs({ { "mcp.place_home", home }, { "mcp.place_local_bin", home .. "/.local/bin" },
      { "mcp.place_usr_bin", "/usr/bin" }, { "mcp.place_usr_local", "/usr/local/bin" } }) do
    if noctalia.fileExists(place[2]) then
      local props = { text = tr(place[1]), controlSize = "sm", onClick = function() browseTo(place[2]) end }
      if place[2] == dir then props.variant = "outline" else props.variant = "ghost" end
      table.insert(places, place[2] == dir and button(props) or ui.button(props))
    end
  end
  local filter = string.lower(mcpBrowse.filter or "")
  local folders, files, hidden = {}, {}, 0
  for _, entry in ipairs(mcpBrowse.entries) do
    if filter == "" or string.find(string.lower(entry.name), filter, 1, true) then
      if #folders + #files >= BROWSE_LIMIT then
        hidden = hidden + 1
      elseif isFolder(entry, dir) then
        table.insert(folders, entry)
      else
        table.insert(files, entry)
      end
    end
  end
  local rows = {}
  local function row(entry, folder)
    table.insert(rows, ui.button({ text = entry.name, glyph = folder and "folder" or "file", variant = "ghost",
      controlSize = "sm", onClick = function()
        local path = joinPath(dir, entry.name)
        if folder then return browseTo(path) end
        mcpForm.comando = path
        mcpBrowse, mcpTools = nil, nil
        mcpRevision = mcpRevision + 1
        render()
      end }))
  end
  for _, entry in ipairs(folders) do row(entry, true) end
  for _, entry in ipairs(files) do row(entry, false) end
  local body = {
    ui.row({ gap = 4, align = "center" }, places),
    ui.row({ gap = 8, align = "center" }, {
      ui.button({ glyph = "folder-up", variant = "ghost", controlSize = "sm", tooltip = tr("mcp.browse_up"),
        enabled = dir ~= "/", onClick = function() browseTo(parentPath(dir)) end }),
      ui.label({ text = dir, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 60, maxLines = 1 }),
    }),
    textInput({ key = "mcp-browse-filter-" .. mcpBrowse.revision, value = "", placeholder = tr("mcp.browse_filter"),
      onChange = function(text) mcpBrowse.filter = text; render() end }),
  }
  if mcpBrowse.error then
    table.insert(body, note(tr("mcp.browse_error")))
  elseif #rows == 0 then
    table.insert(body, note(tr("mcp.browse_empty")))
  else
    table.insert(body, card({ gap = 0, padding = 6 }, rows))
  end
  if hidden > 0 then table.insert(body, note(tr("mcp.browse_more", { count = tostring(hidden) }))) end
  return dialogFrame("add", tr("mcp.browse_title"), tr("mcp.browse_body"), body, {},
    function() mcpBrowse = nil; render() end)
end

-- La fila de un MCP propio en la configuración (sesión y último intento).
local function ownRow(id)
  for _, item in ipairs(type(cfg) == "table" and type(cfg.importables) == "table" and cfg.importables or {}) do
    if item.id == "torvis." .. tostring(id) then return item end
  end
  return nil
end

local function mcpLogin(id)
  mcpNotice, mcpLoginSince = nil, 0
  -- seen: ya llegó el «en curso» de este intento; hasta entonces, el estado
  -- de la configuración puede ser el del intento anterior.
  dialog.waiting, dialog.seen = true, false
  request({ action = "mcp_login", id = id })
  render()
end

-- La tarjeta de inicio de sesión (OAuth): antes de guardar, al esperar al
-- navegador, con sesión o sin ella. Devuelve la tarjeta y las acciones.
local function loginCard()
  local row = dialog.editing and ownRow(dialog.editing) or nil
  local login = row and type(row.login) == "table" and row.login or {}
  local function box(glyph, title, hint, color)
    return card({ padding = 14 }, {
      ui.row({ gap = 12, align = "center" }, {
        ui.glyph({ name = glyph, size = 22, color = color or accent() }),
        ui.column({ gap = 2, flexGrow = 1 }, {
          ui.label({ text = title, fontWeight = "bold" }),
          ui.label({ text = hint, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 90 }),
        }),
      }),
    })
  end
  if not dialog.editing then
    return box("lock", tr("mcp.login_title"), tr("mcp.login_hint")), nil
  end
  if dialog.waiting and login.estado == "en curso" then dialog.seen = true end
  if dialog.waiting and dialog.seen and login.estado ~= "en curso" then
    dialog.waiting = false
    if login.estado == "conectado" and type(login.herramientas) == "table" then mcpTools = login.herramientas end
  end
  if login.estado == "en curso" or (dialog.waiting and not dialog.seen) then
    return box("loader-2", tr("mcp.login_waiting"), tr("mcp.login_waiting_hint")),
      button({ text = tr("mcp.login_cancel"), variant = "outline", onClick = function()
        request({ action = "mcp_login_cancel", id = dialog.editing })
        dialog.waiting = false
        render()
      end })
  end
  if row and row.sesion == true then
    return box("check", tr("mcp.login_done"), tr("mcp.login_done_hint")),
      button({ text = tr("mcp.login_again"), variant = "outline", onClick = function() mcpLogin(dialog.editing) end })
  end
  local fallback = login.estado == "cancelado" and tr("mcp.login_cancelled") or tr("mcp.login_failed")
  local problem = login.estado and login.estado ~= "conectado" and tostring(login.error or fallback)
    or tr("mcp.login_missing")
  return box("lock", tr("mcp.login_needed"), problem, login.estado and "error" or nil),
    button({ text = tr("mcp.login_start"), variant = "primary", onClick = function() mcpLogin(dialog.editing) end })
end

-- Una sección plegable («Más opciones»).
local function disclosure(open, label, onToggle)
  return ui.button({ text = tr(label), glyph = open and "chevron-down" or "chevron-right", variant = "ghost",
    controlSize = "sm", onClick = onToggle })
end

-- Añadir o gestionar un MCP propio, local o remoto: lo mínimo a la vista
-- (programa o dirección), el resto plegado; Comprobar lista sus herramientas
-- sin usarlas y Guardar lo sella en el llavero.
local function ownDialog()
  if mcpBrowse then return browseDialog() end
  local remote = dialog.kind == "remote"
  local function field(key, label, hint, multiline)
    return ui.column({ gap = 4 }, {
      ui.label({ text = tr(label), fontSize = 12, color = "on_surface_variant" }),
      textInput({ key = "mcp-" .. key .. "-" .. mcpRevision, value = mcpForm[key] or "", placeholder = hint,
        multiline = multiline, onChange = function(text)
          -- La dirección o el programa activan Comprobar: se redibuja solo
          -- cuando pasan de vacío a escrito (o al revés), sin perder el foco.
          local before = noctalia.string.trim(mcpForm[key] or "") ~= ""
          mcpForm[key] = text
          mcpTools = nil
          if (key == "url" or key == "comando") and before ~= (noctalia.string.trim(text) ~= "") then render() end
        end }),
    })
  end
  local nameHint = mcpDefaultName()
  local nameField = field("nombre", "mcp.name", nameHint ~= "" and tr("mcp.name_auto", { name = nameHint })
    or tr(remote and "mcp.remote_name_hint" or "mcp.name_hint"))
  local body = {}
  local loginAction = nil
  if remote and mcpForm.acceso == "oauth" then
    table.insert(body, field("url", "mcp.url", tr("mcp.url_hint")))
    local box
    box, loginAction = loginCard()
    table.insert(body, box)
    table.insert(body, nameField)
    table.insert(body, callout(tr("mcp.login_warning")))
  elseif remote then
    table.insert(body, field("url", "mcp.url", tr("mcp.url_hint")))
    table.insert(body, card({ padding = 12 }, {
      ui.row({ gap = 10, align = "center" }, {
        ui.glyph({ name = "key", size = 18, color = accent() }),
        ui.column({ gap = 2, flexGrow = 1 }, {
          ui.label({ text = tr("mcp.needs_key"), fontWeight = "bold" }),
          ui.label({ text = tr("mcp.needs_key_hint"), fontSize = 12, color = "on_surface_variant",
            maxWidth = TEXT_WIDTH - 110 }),
        }),
        ui.toggle({ checked = mcpForm.clave == true, onChange = function(checked)
          mcpForm.clave = checked == true or checked == "true"
          mcpTools = nil
          render()
        end }),
      }),
    }))
    table.insert(body, nameField)
    table.insert(body, disclosure(mcpMore, "mcp.more", function() mcpMore = not mcpMore; render() end))
    if mcpMore then
      table.insert(body, field("cabeceras", "mcp.headers", tr("mcp.headers_hint")))
    end
    table.insert(body, callout(tr("mcp.remote_warning")))
  else
    local program = noctalia.string.trim(mcpForm.comando or "")
    if program == "" then
      table.insert(body, card({ padding = 16, gap = 8, align = "center" }, {
        ui.glyph({ name = "file-code", size = 28, color = accent() }),
        note(tr("mcp.pick_hint")),
        button({ text = tr("mcp.pick"), glyph = "folder", variant = "primary",
          onClick = function() browseTo(noctalia.expandPath("~")) end }),
      }))
    else
      table.insert(body, card({ padding = 12 }, {
        ui.row({ gap = 10, align = "center" }, {
          ui.glyph({ name = "file-code", size = 20, color = accent() }),
          ui.column({ gap = 2, flexGrow = 1 }, {
            ui.label({ text = string.match(program, "([^/]+)$") or program, fontWeight = "bold" }),
            ui.label({ text = program, fontSize = 11, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 150,
              maxLines = 1 }),
          }),
          button({ text = tr("mcp.change"), variant = "outline", controlSize = "sm",
            onClick = function() browseTo(parentPath(program)) end }),
        }),
      }))
    end
    table.insert(body, nameField)
    table.insert(body, disclosure(mcpMore, "mcp.more", function() mcpMore = not mcpMore; render() end))
    if mcpMore then
      table.insert(body, field("comando", "mcp.program", tr("mcp.program_hint")))
      table.insert(body, field("args", "mcp.args", tr("mcp.args_hint"), true))
      table.insert(body, field("variables", "mcp.variables", tr("mcp.variables_hint")))
    end
    table.insert(body, callout(tr("mcp.warning"), "error"))
  end
  if dialog.motivo then table.insert(body, ui.label({ text = dialog.motivo, color = "error", maxWidth = TEXT_WIDTH })) end
  if mcpNotice then table.insert(body, ui.label({ text = mcpNotice, color = "error", maxWidth = TEXT_WIDTH })) end
  if type(mcpTools) == "table" then
    local tools = {}
    mcpForm.desactivadas = mcpForm.desactivadas or {}
    for i, tool in ipairs(mcpTools) do
      local name = tostring(tool.nombre or "")
      if i > 1 then table.insert(tools, ui.separator({ color = "outline_variant" })) end
      table.insert(tools, ui.row({ gap = 8, align = "center" }, {
        ui.column({ gap = 1, flexGrow = 1 }, {
          ui.label({ text = name, fontWeight = "medium" }),
          ui.label({ text = tostring(tool.descripcion or ""), fontSize = 11, color = "on_surface_variant",
            maxWidth = TEXT_WIDTH - 110, maxLines = 2 }),
        }),
        ui.toggle({ checked = not mcpForm.desactivadas[name], onChange = function(checked)
          mcpForm.desactivadas[name] = not (checked == true or checked == "true")
          render()
        end }),
      }))
    end
    table.insert(body, ui.label({ text = tr("mcp.tools", { count = tostring(#mcpTools) }), fontWeight = "bold" }))
    table.insert(body, card({ gap = 8 }, tools))
    table.insert(body, note(tr("mcp.tools_hint")))
  elseif not (remote and mcpForm.acceso == "oauth") then
    table.insert(body, note(tr(remote and mcpForm.clave and "mcp.check_or_save"
      or (remote and "mcp.check_first_remote" or "mcp.check_first"))))
  end
  local actions = {}
  if dialog.editing then
    table.insert(actions, button({ text = tr("mcp.remove"), variant = "outline", enabled = not mcpBusy, onClick = function()
      mcpBusy = true
      request({ action = "mcp_remove", id = dialog.editing })
      render()
    end }))
    table.insert(actions, ui.column({ flexGrow = 1 }, {}))
  end
  local ready = remote and noctalia.string.trim(mcpForm.url or "") ~= ""
    or (not remote and noctalia.string.trim(mcpForm.comando or "") ~= "")
  table.insert(actions, button({ text = tr(mcpBusy and "mcp.checking" or "mcp.check"), variant = "outline",
    enabled = not mcpBusy and ready, onClick = function()
      mcpBusy, mcpNotice = true, nil
      request({ action = "mcp_check", definition = mcpDefinition() })
      render()
    end }))
  local loginMode = remote and mcpForm.acceso == "oauth"
  if loginMode and not dialog.editing then
    -- Guardar y, al confirmarlo Torvis, abrir el navegador.
    table.insert(actions, button({ text = tr("mcp.save_login"), variant = "primary", enabled = not mcpBusy and ready,
      onClick = function()
        mcpBusy, mcpNotice = true, nil
        dialog.loginAfterSave = true
        request({ action = "mcp_save", definition = mcpDefinition() })
        render()
      end }))
    local title = "mcp.remote_title"
    return dialogFrame("add", tr(title), tr("mcp.remote_body"), body, actions, function()
      dialog = { kind = "add" }
      render()
    end)
  end
  if loginAction then table.insert(actions, loginAction) end
  local canSave = ready and (type(mcpTools) == "table" or (remote and mcpForm.clave == true) or loginMode)
  table.insert(actions, button({ text = tr("mcp.save"), variant = "primary", enabled = not mcpBusy and canSave,
    onClick = function()
      mcpBusy, mcpNotice = true, nil
      request({ action = "mcp_save", definition = mcpDefinition() })
      render()
    end }))
  local title = remote and (dialog.editing and "mcp.remote_edit_title" or "mcp.remote_title")
    or (dialog.editing and "mcp.edit_title" or "mcp.local_title")
  -- Volver: al elegir el tipo si se está añadiendo; a Integraciones si se gestiona.
  local back = dialog.editing and closeDialog or function()
    dialog = { kind = "add" }
    render()
  end
  return dialogFrame("add", tr(title), tr(remote and "mcp.remote_body" or "mcp.local_body"), body, actions, back)
end

local function dialogView()
  if dialog.kind == "moodle" then return moodleDialog() end
  if dialog.kind == "add" then return addDialog() end
  if dialog.kind == "browser" then return motor.browserDialog() end
  if dialog.kind == "local" or dialog.kind == "remote" then return ownDialog() end
  local row = catalogItem(dialog.id)
  if not row then
    dialog = nil
    return note(tr("catalog.none"))
  end
  return dialog.kind == "manage" and manageDialog(row) or connectDialog(row)
end

-- Una tarjeta de Explorar: logo, nombre, para qué sirve, estado y una acción.
local function exploreCard(id, name, subtitle, description, status, connected, action, onAction, primary)
  return card({ gap = 10, padding = 16 }, {
    ui.row({ gap = 12, align = "center" }, {
      logo(id),
      ui.column({ gap = 2, flexGrow = 1 }, {
        ui.label({ text = name, fontSize = 16, fontWeight = "bold" }),
        ui.label({ text = subtitle, fontSize = 12, color = "on_surface_variant" }),
      }),
    }),
    ui.label({ text = description, fontSize = 13, maxWidth = TEXT_WIDTH - 30 }),
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = status, fontSize = 12, color = connected and accent() or "on_surface_variant",
        flexGrow = 1, maxWidth = TEXT_WIDTH - 150, maxLines = 1 }),
      button({ text = action, variant = primary and "primary" or "outline", controlSize = "sm",
        enabled = not connectorBusy, onClick = onAction }),
    }),
  })
end

local function catalogExploreCard(row)
  local sesion, login = sessionOf(row), loginOf(row)
  local connected = sesion.connected == true
  local status = login.estado == "en curso" and tr("catalog.login_pending")
    or (connected and accountDetail(row) or tr("integ.not_connected"))
  return exploreCard(row.id, tostring(row.nombre or row.id), tr("integ.sub." .. tostring(row.id)),
    tostring(row.descripcion or ""), status, connected, tr(connected and "integ.manage" or "integ.connect"),
    function() openDialog(connected and "manage" or "connect", row.id) end, not connected)
end

local function moodleExploreCard()
  local ready = moodleConfigured()
  return exploreCard("moodle", "Moodle", tr("integ.sub.moodle"), tr("integ.moodle_description"),
    tr(ready and "integ.configured" or "integ.not_configured"), ready,
    tr(ready and "integ.manage" or "integ.configure"), function() openDialog("moodle") end, not ready)
end

function motor.browserCard()
  local now = type(cfg.navegador) == "table" and cfg.navegador or {}
  local status = now.conectada and "browser.on" or (now.preparada and "browser.pending" or "integ.not_connected")
  return exploreCard("navegador", tr("browser.title"), tr("browser.subtitle"), tr("browser.description"), tr(status),
    now.conectada == true, tr(now.preparada and "integ.manage" or "integ.connect"),
    function() openDialog("browser") end, not now.preparada)
end

-- Lo de Torvis que no necesita cuenta: filas compactas con su estado real.
local function includedRow(glyph, title, hint, on)
  return ui.row({ gap = 12, align = "center" }, {
    ui.column({ radius = 10, border = "outline_variant", borderWidth = 1, padding = 8 }, {
      ui.glyph({ name = glyph, size = 18, color = "on_surface_variant" }),
    }),
    ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = title, fontWeight = "bold" }),
      ui.label({ text = hint, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 120 }),
    }),
    ui.label({ text = "● " .. tr(on and "integ.active" or "integ.off"), fontSize = 12,
      color = on and accent() or "on_surface_variant" }),
  })
end

-- Por para qué sirven: Torvis es para estudiar, trabajar o llevar proyectos.
-- Un grupo sin nada no se muestra (no promete lo que no hay).
local CONNECTOR_GROUPS = { "cuentas", "musica", "estudios", "trabajo", "proyectos", "otros" }

local function knownGroup(id)
  for _, group in ipairs(CONNECTOR_GROUPS) do
    if group == id and group ~= "otros" then return true end
  end
  return false
end

local function exploreItems()
  local out = {}
  for _, group in ipairs(CONNECTOR_GROUPS) do
    local cards = {}
    for _, row in ipairs(catalogList()) do
      if type(row) == "table" and (row.categoria == group or (group == "otros" and not knownGroup(row.categoria))) then
        table.insert(cards, catalogExploreCard(row))
      end
    end
    if group == "estudios" then table.insert(cards, moodleExploreCard()) end
    if #cards > 0 then
      table.insert(out, eyebrow(tr("connectors.group." .. group)))
      for _, item in ipairs(cards) do table.insert(out, item) end
    end
  end
  return out
end

local function connectedCount()
  local count = moodleConfigured() and 1 or 0
  for _, row in ipairs(catalogList()) do
    if type(row) == "table" and sessionOf(row).connected then count = count + 1 end
  end
  for _, item in ipairs(type(cfg.importables) == "table" and cfg.importables or {}) do
    if type(item) == "table" and item.usar then count = count + 1 end
  end
  return count
end

local function connectedRow(id, name, detail, onManage)
  return card({ padding = 14 }, {
    ui.row({ gap = 12, align = "center" }, {
      logo(id, 20),
      ui.column({ gap = 2, flexGrow = 1 }, {
        ui.row({ gap = 8, align = "center" }, {
          ui.label({ text = name, fontSize = 15, fontWeight = "bold" }),
          ui.label({ text = tr("integ.badge_connected"), fontSize = 11, color = accent() }),
        }),
        ui.label({ text = detail, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 160,
          maxLines = 1 }),
      }),
      button({ text = tr("integ.manage"), variant = "outline", controlSize = "sm", onClick = onManage }),
    }),
  })
end

local function connectedItems()
  local out = {}
  for _, row in ipairs(catalogList()) do
    if type(row) == "table" and sessionOf(row).connected then
      table.insert(out, connectedRow(row.id, tostring(row.nombre or row.id), accountDetail(row),
        function() openDialog("manage", row.id) end))
    end
  end
  if moodleConfigured() then
    table.insert(out, connectedRow("moodle", "Moodle", textValue(value("moodle.url")),
      function() openDialog("moodle") end))
  end
  if #out == 0 then table.insert(out, note(tr("integ.none_connected"))) end
  return out
end

local function integrationTabs()
  local count = connectedCount()
  local function tabButton(id, text)
    return ui.column({ gap = 4 }, {
      ui.button({ key = "integ-" .. id, text = text, variant = "ghost", controlSize = "sm",
        onClick = function() integTab = id; render() end }),
      ui.column({ height = 2, radius = 1, fill = integTab == id and accent() or backdrop() }, {}),
    })
  end
  return ui.row({ gap = 8, align = "end" }, {
    tabButton("explore", tr("integ.explore")),
    tabButton("connected", tr("integ.connected", { count = tostring(count) })),
    ui.column({ flexGrow = 1 }, {}),
    button({ text = tr("mcp.add"), glyph = "plus", variant = "outline", controlSize = "sm",
      onClick = function() openDialog("add") end }),
    ui.button({ glyph = "refresh", variant = "ghost", controlSize = "sm", tooltip = tr("connectors.refresh"),
      onClick = function() request({ action = "config" }) end }),
  })
end

local function connectorFields()
  if dialog then return { dialogView() } end
  local explore = integTab ~= "connected"
  local rows = {
    pageTitle(tr("integ.eyebrow"), tr(explore and "integ.title" or "integ.connected_title"),
      tr(explore and "integ.subtitle" or "integ.connected_subtitle")),
    integrationTabs(),
  }
  if integNotice then table.insert(rows, callout(integNotice)) end
  if explore then
    table.insert(rows, motor.browserCard())
    for _, item in ipairs(exploreItems()) do table.insert(rows, item) end
    table.insert(rows, eyebrow(tr("integ.included")))
    table.insert(rows, ui.separator({ color = "outline_variant" }))
    table.insert(rows, includedRow("device-desktop", tr("integ.desktop"), tr("integ.desktop_hint"), true))
    table.insert(rows, includedRow("eye", tr("integ.screen"), tr("integ.screen_hint"), value("pantalla.vision") ~= false))
    table.insert(rows, includedRow("calendar", tr("integ.agenda"), tr("integ.agenda_hint"),
      moodleConfigured() or (catalogItem("google") and sessionOf(catalogItem("google")).connected) or false))
    table.insert(rows, importedCard())
    table.insert(rows, note(tr("connectors.add_hint")))
  else
    for _, item in ipairs(connectedItems()) do table.insert(rows, item) end
  end
  table.insert(rows, note(tr("integ.footnote")))
  return rows
end

-- Motor y voz, con la muestra: los usan Ajustes → Voz y la bienvenida.


local function detectionNote(group)
  if not options then return note(tr("discovery.loading")) end
  if options.error or not options[group] or options[group].status ~= "ok" then
    return note(tr("discovery.unavailable"))
  end
  if #options[group].items == 0 then return note(tr("discovery.empty")) end
  return note(tr(group == "browsers" and "settings.browser_hint" or "settings.microphone_hint"))
end

-- Escucha y Voz: una lista sencilla, menos es más. Una línea por ajuste y
-- su explicación en el tooltip; deslizadores en vez de números; lo técnico,
-- plegado en «Más opciones».

local function toggleRow(key, label, hint)
  return ui.row({ gap = 10, align = "center", tooltip = tr(hint) }, {
    ui.label({ text = modified(key, label), flexGrow = 1 }),
    ui.toggle({ checked = value(key) ~= false, onChange = function(checked)
      change(key, checked == true or checked == "true")
    end }),
  })
end

-- Un deslizador con su valor a la derecha. scale pasa del valor guardado al
-- del deslizador y back al revés.
local function sliderRow(key, label, hint, min, max, scale, back, shown)
  local current = scale(value(key))
  return ui.column({ gap = 4, tooltip = tr(hint) }, {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = modified(key, label), flexGrow = 1 }),
      ui.label({ text = shown(current), fontSize = 13, color = accent() }),
    }),
    ui.slider({ key = "slider-" .. key, min = min, max = max, step = 1, value = current,
      onChange = function(raw)
        local n = math.floor((tonumber(raw) or min) + 0.5)
        change(key, back(math.max(min, math.min(max, n))))
      end }),
  })
end

local function decimal(number)
  return (string.gsub(string.format("%.1f", number), "%.", ","))
end

-- Sensibilidad: el deslizador vive en la misma escala que el medidor (0 a 100
-- = de -60 dB a 0 dB), así la marca del umbral queda justo encima de él.
local function thresholdFromPosition(position)
  return 10 ^ ((position / 100 * 60 - 60) / 20)
end

local function sensitivityBlock()
  local stored = tonumber(textValue(value("audio.threshold"))) or 0.008
  local position = math.floor(decibels(stored) * 100 + 0.5)
  local live = snap.connected and not snap.paused and level ~= nil
  local loud = live and shownLevel >= position / 100
  local children = {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = modified("audio.threshold", "listen.sensitivity"), flexGrow = 1 }),
      live and ui.label({ text = tr(loud and "listen.hearing_you" or "listen.quiet"), fontSize = 12,
        color = loud and accent() or "on_surface_variant" }) or ui.label({ text = "", fontSize = 1 }),
    }),
  }
  if live then
    table.insert(children, ui.progress({ progress = shownLevel, marker = position / 100,
      fill = loud and accent() or "on_surface_variant", track = surface(), markerColor = "on_surface",
      height = 8, radius = 4 }))
  end
  table.insert(children, ui.slider({ key = "slider-audio.threshold", min = 5, max = 80, step = 1, value = position,
    onChange = function(raw)
      local n = math.max(5, math.min(80, math.floor((tonumber(raw) or position) + 0.5)))
      change("audio.threshold", string.format("%.4f", thresholdFromPosition(n)))
    end }))
  return ui.column({ gap = 6, tooltip = tr("listen.sensitivity_hint") }, children)
end

-- Solo se avisa si algo va mal al detectar los micrófonos.
local function micProblem()
  if not options then return nil end
  local group = options.microphones
  if options.error or not group or group.status ~= "ok" then return note(tr("discovery.unavailable")) end
  if #group.items == 0 then return note(tr("discovery.empty")) end
  return nil
end

-- «Más opciones» al pie de una sección, sin caja.
local function moreOptions(rows, children)
  table.insert(rows, ui.button({ text = tr(advanced[section] and "settings.less" or "settings.advanced"),
    glyph = advanced[section] and "chevron-down" or "chevron-right",
    variant = "ghost", controlSize = "sm", onClick = function()
      advanced[section] = not advanced[section]
      render()
    end }))
  if advanced[section] then
    for _, child in ipairs(children) do table.insert(rows, child) end
  end
  return rows
end

local function separator()
  return ui.separator({ color = "outline_variant" })
end

local function listenSection()
  local rows = {
    choiceField("audio.device", "settings.microphone", options and options.microphones and options.microphones.items,
      "choice.system"),
  }
  local problem = micProblem()
  if problem then table.insert(rows, problem) end
  table.insert(rows, sensitivityBlock())
  table.insert(rows, separator())
  table.insert(rows, sliderRow("audio.silence", "settings.silence", "listen.silence_hint", 3, 50,
    function(v) return math.floor((tonumber(textValue(v)) or 1) * 10 + 0.5) end,
    function(n) return tostring(n / 10) end,
    function(n) return decimal(n / 10) .. " s" end))
  table.insert(rows, sliderRow("audio.conversation", "settings.conversation", "listen.conversation_hint", 0, 60,
    function(v) return math.floor(tonumber(textValue(v)) or 8) end,
    function(n) return tostring(n) end,
    function(n) return n == 0 and tr("listen.off") or (tostring(n) .. " s") end))
  table.insert(rows, separator())
  table.insert(rows, toggleRow("audio.interrupt", "settings.interrupt", "settings.interrupt_hint"))
  table.insert(rows, toggleRow("audio.vad", "settings.vad", "settings.vad_hint"))
  table.insert(rows, toggleRow("audio.echo_cancel", "settings.echo", "settings.echo_hint"))
  table.insert(rows, toggleRow("audio.duck", "settings.duck", "settings.duck_hint"))
  table.insert(rows, toggleRow("audio.escuchar_equipo", "settings.hear", "settings.hear_hint"))
  table.insert(rows, separator())
  for _, item in ipairs(voiceprintRows()) do table.insert(rows, item) end
  return moreOptions(rows, {
    choiceField("whisper.model", "settings.whisper_model", {
      { value = "base", label = tr("whisper.light") },
      { value = "small", label = tr("whisper.balanced") },
      { value = "medium", label = tr("whisper.precise") },
    }),
    selectField("whisper.device", "settings.whisper", DEVICES, { tr("device.auto"), tr("device.cuda"), tr("device.cpu") }),
  })
end

-- Voz: una sola lista con todas las voces. Las gratuitas (Piper) siempre;
-- las de un servicio de pago (Azure, ElevenLabs), cuando el usuario guardó su
-- clave en una terminal. Elegir una voz elige también su servicio, y la voz
-- gratuita elegida queda de respaldo si el de pago falla.
local VOICE_KEYS = { "voice.engine", "voice.piper_model", "azure.voice", "azure.region", "azure.language",
  "azure.rate", "azure.pitch", "elevenlabs.voice", "elevenlabs.model" }

local function previewButton()
  return button({ text = tr(previewing and "voice.testing" or "voice.test"),
    glyph = "volume", variant = "outline", controlSize = "sm", tooltip = tr("voice.test_hint"),
    enabled = not previewing and not snap.approval and snap.state ~= "thinking" and snap.state ~= "speaking",
    onClick = function()
      local changes = {}
      for _, key in ipairs(VOICE_KEYS) do changes[key] = textValue(value(key)) end
      previewing = true
      previewResult = nil
      request({ action = "preview", changes = changes })
      render()
    end })
end

-- El servicio que habla de verdad: «automático» es Azure con clave y si no, Piper.
function voices.engine()
  local engine = textValue(value("voice.engine"))
  if engine == "" or engine == "auto" then return cfg.azure_key_set and "azure" or "piper" end
  return engine
end

-- Elegir una voz: su ajuste y, si cambia, el servicio.
function voices.pick(engine, key, chosen)
  change(key, chosen)
  if voices.engine() ~= engine then change("voice.engine", engine) end
end

-- Las voces que ya se pueden usar, en un desplegable: las gratuitas
-- instaladas, las de Azure y las de la cuenta de ElevenLabs (si hay clave).
-- Cada una dice de dónde viene.
function voices.choices()
  local entries = {}
  local seen = {}
  local function add(engine, key, choice, name, tag)
    if choice == nil or choice == "" or seen[engine .. choice] then return end
    seen[engine .. choice] = true
    table.insert(entries, { engine = engine, key = key, value = choice, label = name .. " · " .. tag })
  end
  local free = tr("voices.tag_free")
  for _, voice in ipairs(options and type(options.voces) == "table" and options.voces or {}) do
    if voice.estado == "instalada" and voice.ruta then
      add("piper", "voice.piper_model", tostring(voice.ruta),
        tostring(voice.nombre or voice.id) .. " (" .. tostring(voice.pais or "") .. ")", free)
    end
  end
  for _, item in ipairs(options and type(options.piper) == "table" and options.piper or {}) do
    add("piper", "voice.piper_model", tostring(item.value or ""), tostring(item.label or ""), free)
  end
  if cfg.azure_key_set then
    for _, item in ipairs(options and type(options.azure_voices) == "table" and options.azure_voices or {}) do
      add("azure", "azure.voice", tostring(item.value), tostring(item.label), "Azure")
    end
    add("azure", "azure.voice", textValue(value("azure.voice")), textValue(value("azure.voice")), "Azure")
  end
  local eleven = voices.eleven
  if cfg.elevenlabs_key_set and eleven and eleven.ok then
    for _, item in ipairs(type(eleven.voces) == "table" and eleven.voces or {}) do
      add("elevenlabs", "elevenlabs.voice", tostring(item.value), tostring(item.label), "ElevenLabs")
    end
  end
  return entries
end

-- La voz gratuita en uso (o de respaldo): la elegida o, sin elegir, la de serie.
function voices.freeChoice()
  local chosen = textValue(value("voice.piper_model"))
  if chosen ~= "" then return chosen end
  for _, voice in ipairs(options and type(options.voces) == "table" and options.voces or {}) do
    if voice.id == voices.default and voice.ruta then return tostring(voice.ruta) end
  end
  return ""
end

-- Una fila «etiqueta · desplegable». current dice qué entrada está elegida.
function voices.picker(id, label, entries, current, onPick, tooltip, extra)
  local labels, at = {}, nil
  for i, entry in ipairs(entries) do
    table.insert(labels, entry.label)
    if current(entry) then at = i - 1 end
  end
  if #labels == 0 then
    table.insert(labels, tr("discovery.loading"))
    at = 0
  end
  local children = {
    ui.column({ minWidth = 80 }, { ui.label({ text = label, fontSize = 13 }) }),
    ui.column({ flexGrow = 1 }, { ui.select({ key = "select-" .. id, options = labels, selectedIndex = at or 0,
      onChange = function(index)
        local entry = entries[(tonumber(index) or 0) + 1]
        if entry then onPick(entry) end
      end }) }),
  }
  if extra then table.insert(children, extra) end
  return ui.row({ gap = 10, align = "center", tooltip = tooltip }, children)
end

-- ¿Hay descargas en marcha? El panel pregunta por su progreso mientras tanto.
function voices.busy()
  if next(voices.pending) ~= nil then return true end
  for _, voice in ipairs(options and type(options.voces) == "table" and options.voces or {}) do
    if voice.estado == "descargando" then return true end
  end
  return false
end

-- Más voces gratuitas: solo las que faltan, para descargarlas.
function voices.downloads(rows)
  local missing = {}
  for _, voice in ipairs(options and type(options.voces) == "table" and options.voces or {}) do
    if voice.estado ~= "instalada" then table.insert(missing, voice) end
  end
  if #missing == 0 then return end
  table.insert(rows, ui.button({ text = tr("voices.more_free"),
    glyph = voices.more and "chevron-down" or "chevron-right", variant = "ghost", controlSize = "sm",
    onClick = function()
      voices.more = not voices.more
      render()
    end }))
  if not voices.more then return end
  for _, voice in ipairs(missing) do
    local id = tostring(voice.id or "")
    local action
    if voice.estado == "descargando" or voices.pending[id] then
      action = ui.label({ text = tr("voices.downloading", { percent = tostring(tonumber(voice.porcentaje) or 0) }),
        fontSize = 12, color = accent() })
    else
      action = button({ text = tr(voice.estado == "error" and "voices.retry" or "voices.download"),
        glyph = "download", variant = "outline", controlSize = "sm",
        tooltip = voice.estado == "error" and tostring(voice.error or "") or nil,
        onClick = function()
          voices.pending[id] = true
          request({ action = "voice_download", id = id })
          render()
        end })
    end
    table.insert(rows, ui.row({ gap = 10, align = "center",
      tooltip = tr(voice.calidad == "alta" and "voices.quality_high" or "voices.quality_medium") }, {
      ui.label({ text = tostring(voice.nombre or id) .. " · " .. tostring(voice.pais or ""), flexGrow = 1,
        maxWidth = TEXT_WIDTH - 200, maxLines = 1 }),
      ui.label({ text = tr("voices.size", { mb = tostring(tonumber(voice.mb) or 0) }), fontSize = 12,
        color = "on_surface_variant" }),
      action,
    }))
  end
end

-- Cómo añadir un servicio de pago: la clave se escribe en una terminal (nunca
-- en el panel) y va al llavero.
function voices.adding(rows)
  table.insert(rows, ui.button({ text = tr("voices.add_paid"), glyph = voices.open and "chevron-down" or "plus",
    variant = "ghost", controlSize = "sm", onClick = function()
      voices.open = not voices.open
      render()
    end }))
  if not voices.open then return end
  for _, service in ipairs({
    { id = "azure", name = "Azure", command = "torvis --set azure.key -", set = cfg.azure_key_set, hint = "voices.azure_hint" },
    { id = "elevenlabs", name = "ElevenLabs", command = "torvis --set elevenlabs.key -", set = cfg.elevenlabs_key_set,
      hint = "voices.elevenlabs_hint" },
  }) do
    table.insert(rows, ui.row({ gap = 8, align = "center", tooltip = tr(service.hint) }, {
      ui.label({ text = service.name, flexGrow = 1 }),
      service.set and ui.label({ text = tr("voices.connected"), fontSize = 12, color = accent() })
        or copyButton("voice-key-" .. service.id, service.command, service.command, "voices.copy_command"),
    }))
  end
  table.insert(rows, note(tr("voices.add_paid_hint")))
end

local function voiceSection()
  local engine = voices.engine()
  local paid = engine == "azure" or engine == "elevenlabs"
  -- ElevenLabs: sus voces se piden una vez por sesión del panel.
  if cfg.elevenlabs_key_set and voices.eleven == nil then
    voices.eleven = { loading = true }
    request({ action = "elevenlabs_voices" })
  end
  local free = voices.freeChoice()
  local current = { piper = free, azure = textValue(value("azure.voice")),
    elevenlabs = textValue(value("elevenlabs.voice")) }
  local entries = voices.choices()
  -- El aviso de privacidad y los caracteres usados, en el tooltip.
  local tip = nil
  if paid then
    tip = tr("voices.privacy", { service = engine == "azure" and "Azure" or "ElevenLabs" })
    local use = engine == "elevenlabs" and voices.eleven and type(voices.eleven.uso) == "table" and voices.eleven.uso
    if use and tonumber(use.usados) and tonumber(use.limite) then
      tip = tip .. "\n" .. tr("voices.characters", { used = tostring(use.usados), limit = tostring(use.limite) })
    end
  end
  local edited = draft["voice.engine"] ~= nil or draft["voice.piper_model"] ~= nil or draft["azure.voice"] ~= nil
    or draft["elevenlabs.voice"] ~= nil
  local rows = {
    voices.picker("voice", tr("voices.voice") .. (edited and tr("settings.modified") or ""), entries,
      function(entry) return entry.engine == engine and entry.value == current[engine] end,
      function(entry) voices.pick(entry.engine, entry.key, entry.value) end, tip, previewButton()),
  }
  if paid then
    local freeEntries = {}
    for _, entry in ipairs(entries) do
      if entry.engine == "piper" then table.insert(freeEntries, entry) end
    end
    table.insert(rows, voices.picker("voice-backup", tr("voices.backup"), freeEntries,
      function(entry) return entry.value == free end,
      function(entry) change("voice.piper_model", entry.value) end, tr("voices.backup_hint")))
  end
  if previewResult then
    table.insert(rows, ui.label({ text = previewResult.ok and tr("voice.test_done") or previewResult.error
      or tr("notify.failed"), fontSize = 12, color = previewResult.ok and accent() or "error",
      maxWidth = TEXT_WIDTH - 40 }))
  end
  local eleven = voices.eleven
  if cfg.elevenlabs_key_set and eleven and not eleven.loading and not eleven.ok then
    table.insert(rows, ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tostring(eleven.error or tr("notify.failed")), fontSize = 12, color = "error",
        flexGrow = 1, maxWidth = TEXT_WIDTH - 140 }),
      ui.button({ text = tr("voices.retry"), variant = "ghost", controlSize = "sm",
        onClick = function() voices.eleven = nil; render() end }),
    }))
  end
  local extra = {}
  if engine == "azure" then
    table.insert(rows, percentSlider("azure.rate", "settings.rate_label"))
    table.insert(rows, percentSlider("azure.pitch", "settings.pitch_label"))
    if textValue(value("azure.region")) == "" then
      table.insert(rows, input("azure.region", "settings.region"))
    else
      table.insert(extra, input("azure.region", "settings.region"))
    end
    table.insert(extra, input("azure.language", "settings.language"))
  elseif engine == "elevenlabs" then
    table.insert(extra, selectField("elevenlabs.model", "voices.model", { "eleven_flash_v2_5", "eleven_multilingual_v2" },
      { tr("voices.model_flash"), tr("voices.model_multilingual") }))
  end
  table.insert(rows, separator())
  voices.downloads(rows)
  voices.adding(rows)
  if #extra == 0 then return rows end
  return moreOptions(rows, extra)
end

-- Elegir la IA, como en opencode: un solo buscador con los modelos de todos
-- los servicios conectados (favoritos, recientes y un grupo por servicio) y,
-- aparte, conectar un servicio. motor.view es la pantalla abierta: nil (el
-- modelo en uso), "models" o "connect".
motor.CLOUD = { "claude-menu", "openai-menu", "gemini-menu", "copilot", "grok-menu", "openrouter-menu", "groq", "mistral", "deepseek", "compatible" }
-- Los servicios con varias formas de entrar, como en opencode: con la cuenta o
-- con una clave. La primera es la recomendada.
motor.MENUS = {
  ["claude-menu"] = { "claude", "claude-consola", "anthropic" },
  ["openai-menu"] = { "chatgpt", "codex", "codex-codigo", "openai" },
  ["gemini-menu"] = { "antigravity", "gemini" },
  ["grok-menu"] = { "grok", "xai" },
  ["openrouter-menu"] = { "openrouter-cuenta", "openrouter" },
}
-- Se entra en el navegador: forma de entrar → servicio que queda conectado.
motor.ACCOUNT = { chatgpt = "chatgpt", codex = "codex", ["codex-codigo"] = "codex", antigravity = "antigravity",
  copilot = "copilot", grok = "grok", ["openrouter-cuenta"] = "openrouter" }
motor.CHATGPT = { chatgpt = true, codex = true }                          -- gastan el plan de ChatGPT
motor.SEARCHES = { chatgpt = true, codex = true, antigravity = true, anthropic = true }   -- traen su buscador
motor.CLAUDE = { sonnet = "Claude Sonnet", opus = "Claude Opus", haiku = "Claude Haiku" }
motor.EXAMPLE = "ollama pull qwen3.5:4b"
motor.PAGE = 5      -- modelos de cada servicio a la vista; el resto, «ver más» o buscando
motor.RESULTS = 15

function motor.name(provider)
  return ({ claude = "Claude", ["claude-menu"] = "Claude", anthropic = "Claude (API)", ollama = "Ollama", openrouter = "OpenRouter", groq = "Groq", openai = "OpenAI",
    compatible = tr("engine.compatible"), tavily = "Tavily",
    chatgpt = "ChatGPT", codex = "ChatGPT (Codex)", ["codex-codigo"] = "ChatGPT (Codex)",
    ["openai-menu"] = "ChatGPT (OpenAI)", gemini = "Google Gemini", ["gemini-menu"] = "Google Gemini",
    antigravity = tr("engine.google_account"), ["openrouter-menu"] = "OpenRouter", ["openrouter-cuenta"] = "OpenRouter", mistral = "Mistral", deepseek = "DeepSeek",
    xai = "xAI (Grok)", copilot = "GitHub Copilot", grok = "Grok", ["grok-menu"] = "Grok (xAI)" })[provider] or tostring(provider)
end

function motor.current()
  if textValue(value("motor.tipo")) ~= "abierto" then return "claude", textValue(value("model")) end
  local provider = textValue(value("motor.proveedor"))
  return provider ~= "" and provider or "ollama", textValue(value("motor.modelo"))
end

function motor.programs()
  return cfg and type(cfg.engine_programs) == "table" and cfg.engine_programs or {}
end

-- El primer servicio conectado de un menú, o nil. La cuenta de OpenRouter crea
-- una clave: «openrouter» dice si hay una.
function motor.signed(menu)
  for _, way in ipairs(motor.MENUS[menu] or { menu }) do
    local provider = motor.ACCOUNT[way] or way
    if motor.connected(provider) then return provider end
  end
end

function motor.connected(provider)
  if not cfg then return false end
  if motor.MENUS[provider] then return motor.signed(provider) ~= nil end
  if provider == "compatible" then return textValue(cfg["motor.direccion"]) ~= "" end
  if provider == "claude" then
    return motor.programs().claude == true and cfg.engine_claude_session ~= false
  end
  return cfg["engine_key_" .. provider .. "_set"] == true
end

function motor.load()
  motor.data = { loading = true }
  request({ action = "engine_models" })
  render()
end

function motor.open(only)
  motor.guided = nil
  motor.view, motor.only, motor.query, motor.shown = "models", only, "", {}
  motor.load()
end

function motor.close()
  motor.view, motor.waiting, motor.removing = nil, nil, nil
  render()
end

function motor.pick(provider, model)
  motor.view, motor.changed = nil, nil
  if provider == "claude" then
    change("motor.tipo", "claude")
    change("model", model)
  else
    change("motor.tipo", "abierto")
    change("motor.proveedor", provider)
    change("motor.modelo", model)
  end
end

-- Usar ya la IA guardada. Si Torvis no puede (uno anterior a esta función),
-- queda el aviso de reiniciar de siempre.
function motor.apply()
  motor.changing, motor.changed = true, nil
  request({ action = "engine_apply" })
end

-- Volver a entrar en el servicio que ya se usa: Torvis toma la clave nueva.
function motor.renewed(provider)
  if cfg and cfg.engine == "abierto" and cfg.engine_provider == provider then motor.apply() end
end

-- Cómo va el inicio de sesión con una cuenta: {estado, error, codigo, direccion}.
function motor.login(account)
  local logins = cfg and type(cfg.engine_login) == "table" and cfg.engine_login or {}
  return type(logins[account]) == "table" and logins[account] or {}
end

-- La clave se escribió en la terminal: directo a los modelos de ese servicio.
function motor.arrived()
  local account = motor.ACCOUNT[motor.waiting or ""]
  if account then
    -- Se entra en el navegador: manda el estado de este intento, no si ya
    -- había una sesión guardada (puede estar caducada).
    local login = motor.login(account)
    if not motor.started or login.estado == "en curso" then return end
    motor.waiting, motor.started = nil, nil
    if login.estado == "conectado" then motor.renewed(account) end
    if login.estado == "conectado" and motor.guided then
      motor.choose(account)
    elseif login.estado == "conectado" then
      motor.open(account)
    elseif login.estado ~= "cancelado" then
      actionError = textValue(login.error) ~= "" and login.error or tr("notify.failed")
    end
    return
  end
  if motor.waiting and motor.connected(motor.waiting) then
    local provider = motor.waiting
    motor.waiting = nil
    motor.renewed(provider)
    if provider == "tavily" then
      motor.view = nil
      motor.apply()
    elseif motor.guided then
      motor.choose(provider)
    else
      motor.open(provider)
    end
  end
end

function motor.group(provider)
  for _, group in ipairs(motor.data and motor.data.grupos or {}) do
    if group.id == provider then return group end
  end
end

function motor.favorite(id)
  for _, item in ipairs(motor.data and motor.data.favoritos or {}) do if item == id then return true end end
  return false
end

-- Un modelo: su nombre, a la derecha su servicio (si no está en su grupo) y
-- «Gratis» o lo que ocupa, y la estrella de favorito.
function motor.row(provider, item, where, showProvider)
  local id = provider .. "/" .. item.value
  local used, model = motor.current()
  local detail = item.gratis and tr("engine.free") or item.detalle
  if showProvider then detail = motor.name(provider) .. (detail and " · " .. detail or "") end
  local children = {
    ui.button({ key = where .. "-" .. id, text = item.label or item.value, variant = "ghost", controlSize = "sm",
      glyph = used == provider and model == item.value and "check" or nil, contentAlign = "start", flexGrow = 1,
      tooltip = item.value, onClick = function() motor.pick(provider, item.value) end }),
  }
  if detail then
    table.insert(children, ui.label({ text = detail, fontSize = 12,
      color = item.gratis and accent() or "on_surface_variant" }))
  end
  local starred = motor.favorite(id)
  -- Claude admite nombres fuera de lo que Torvis guarda como favorito.
  if string.match(item.value, "^[%w._:/@-]+$") then
    table.insert(children, ui.button({ key = "star-" .. where .. "-" .. id, variant = "ghost", controlSize = "sm",
      glyph = starred and "star-filled" or "star",
      tooltip = starred and tr("engine.unfavorite") or tr("engine.favorite"),
      onClick = function() request({ action = "engine_favorite", id = id }) end }))
  end
  return ui.row({ key = "row-" .. where .. "-" .. id, gap = 6, align = "center" }, children)
end

function motor.heading(text)
  return ui.label({ text = text, fontSize = 12, fontWeight = "bold", color = accent() })
end

-- Los elegidos (favoritos o recientes) que siguen existiendo.
function motor.chosen(ids, skip)
  local found = {}
  for _, id in ipairs(ids or {}) do
    local provider, model = string.match(id, "^(%l+)/(.+)$")
    local group = provider and motor.group(provider)
    if group and not skip[id] then
      for _, item in ipairs(group.modelos or {}) do
        if item.value == model then
          table.insert(found, { provider = provider, item = item })
          skip[id] = true
          break
        end
      end
    end
  end
  return found
end

-- Todas las palabras, en cualquier orden, en el nombre o en el servicio.
function motor.search(query)
  local words, found = {}, {}
  for word in string.gmatch(string.lower(query), "%S+") do table.insert(words, word) end
  for _, group in ipairs(motor.data.grupos or {}) do
    if not motor.only or motor.only == group.id then
      for _, item in ipairs(group.modelos or {}) do
        local text = string.lower(motor.name(group.id) .. " " .. (item.label or "") .. " " .. item.value .. " "
          .. (item.gratis and tr("engine.free") or ""))
        local all = true
        for _, word in ipairs(words) do all = all and string.find(text, word, 1, true) ~= nil end
        if all then table.insert(found, { provider = group.id, item = item }) end
      end
    end
  end
  return found
end

function motor.header(title, onBack, actions)
  local children = {}
  if onBack then
    table.insert(children, ui.button({ key = "engine-back", glyph = "arrow-left", variant = "ghost",
      controlSize = "sm", tooltip = tr("integ.back"), onClick = onBack }))
  end
  table.insert(children, ui.label({ text = title, fontSize = 16, fontWeight = "bold", flexGrow = 1 }))
  for _, action in ipairs(actions or {}) do table.insert(children, action) end
  table.insert(children, ui.button({ key = "engine-close", glyph = "x", variant = "ghost", controlSize = "sm",
    tooltip = tr("integ.close"), onClick = motor.close }))
  return ui.row({ gap = 6, align = "center" }, children)
end

function motor.modelsView()
  local rows = {
    motor.header(motor.only and tr("engine.pick_from", { name = motor.name(motor.only) }) or tr("engine.pick"), nil, {
      ui.button({ key = "engine-reload", glyph = "refresh", variant = "ghost", controlSize = "sm",
        tooltip = tr("engine.reload"), onClick = motor.load }),
      button({ key = "engine-connect", text = tr("engine.connect"), glyph = "plus", variant = "outline",
        controlSize = "sm", onClick = function() motor.view = "connect"; render() end }),
    }),
    textInput({ key = "engine-search", value = motor.query, placeholder = tr("engine.search"),
      onChange = function(text) motor.query = text; render() end }),
  }
  if motor.CHATGPT[motor.only or ""] then table.insert(rows, motor.planRow()) end
  local data = motor.data or { loading = true }
  if data.loading then
    table.insert(rows, note(tr("discovery.loading")))
    return rows
  elseif not data.ok then
    table.insert(rows, ui.label({ text = tostring(data.error or tr("notify.failed")), fontSize = 12, color = "error",
      maxWidth = TEXT_WIDTH }))
    return rows
  end
  local query = noctalia.string.trim(motor.query or "")
  if query ~= "" then
    local found = motor.search(query)
    for i = 1, math.min(#found, motor.RESULTS) do
      table.insert(rows, motor.row(found[i].provider, found[i].item, "found", true))
    end
    if #found > motor.RESULTS then
      table.insert(rows, note(tr("engine.more_results", { count = tostring(#found - motor.RESULTS) })))
    elseif #found == 0 then
      table.insert(rows, note(tr("engine.no_match")))
      -- Claude Code y un servicio propio aceptan modelos que no están en la lista.
      for _, provider in ipairs({ "claude", "compatible" }) do
        local allowed = provider == "claude" and "^[%w._:/@%[%]-]+$" or "^[%w._:/@-]+$"
        if motor.group(provider) and (not motor.only or motor.only == provider) and string.match(query, allowed) then
          table.insert(rows, ui.button({ key = "engine-use-" .. provider, variant = "ghost", controlSize = "sm",
            text = tr("engine.use_anyway", { model = query, name = motor.name(provider) }), contentAlign = "start",
            onClick = function() motor.pick(provider, query) end }))
        end
      end
    end
    return rows
  end
  local skip = {}
  if not motor.only then
    for _, section in ipairs({
      { where = "fav", title = tr("engine.favorites"), items = motor.chosen(data.favoritos, skip) },
      { where = "recent", title = tr("engine.recent"), items = motor.chosen(data.recientes, skip) },
    }) do
      if #section.items > 0 then
        table.insert(rows, motor.heading(section.title))
        for _, entry in ipairs(section.items) do
          table.insert(rows, motor.row(entry.provider, entry.item, section.where, true))
        end
      end
    end
  end
  local used = motor.current()
  for _, group in ipairs(data.grupos or {}) do
    local rest = {}
    for _, item in ipairs(group.modelos or {}) do
      if not skip[group.id .. "/" .. item.value] then table.insert(rest, item) end
    end
    -- Ollama apagado o sin instalar no estorba, salvo que sea la IA en uso.
    local quiet = group.id == "ollama" and used ~= "ollama" and group.error
    if (not motor.only or motor.only == group.id) and (#rest > 0 or group.error or group.id == "ollama")
        and not quiet then
      table.insert(rows, motor.heading(motor.name(group.id)))
      if group.error then
        table.insert(rows, ui.label({ text = tostring(group.error), fontSize = 12, color = "error",
          maxWidth = TEXT_WIDTH }))
      elseif group.id == "ollama" and #(group.modelos or {}) == 0 then
        table.insert(rows, note(tr("engine.no_models")))
        table.insert(rows, copyButton("engine-pull", motor.EXAMPLE, motor.EXAMPLE, "voices.copy_command"))
      end
      local shown = motor.shown[group.id] or (motor.only and motor.RESULTS or motor.PAGE)
      for i = 1, math.min(#rest, shown) do table.insert(rows, motor.row(group.id, rest[i], "model", false)) end
      if #rest > shown then
        table.insert(rows, ui.button({ key = "engine-more-" .. group.id, glyph = "chevron-down", variant = "ghost",
          controlSize = "sm", contentAlign = "start", text = tr("engine.more", { count = tostring(#rest - shown) }),
          onClick = function() motor.shown[group.id] = shown + motor.RESULTS; render() end }))
      end
    end
  end
  return rows
end

function motor.way(id)
  return ({ claude = tr("engine.way_claude"), ["claude-consola"] = tr("engine.way_claude_console"),
    chatgpt = tr("engine.way_chatgpt"), codex = tr("engine.way_codex"),
    ["codex-codigo"] = tr("engine.way_codex_code"), antigravity = tr("engine.way_google"),
    grok = tr("engine.way_grok"),
    ["openrouter-cuenta"] = tr("engine.way_openrouter") })[id] or tr("engine.way_key")
end

function motor.connectView()
  local function back()
    local search = motor.waiting == "tavily"
    if motor.ACCOUNT[motor.waiting or ""] then request({ action = "engine_cancel" }) end
    motor.waiting, motor.removing = nil, nil
    if motor.guided then
      render()
    elseif search then motor.close() else motor.open() end
  end
  if motor.waiting then
    local name = motor.name(motor.waiting)
    local account = motor.ACCOUNT[motor.waiting]
    if account == "codex" then
      local login = motor.started and motor.login("codex") or {}
      local code = login.estado == "en curso" and textValue(login.codigo) or ""
      local rows = { motor.header(tr("engine.connecting", { name = name }), back),
        callout(motor.waiting == "codex" and tr("engine.codex_connecting") or tr("engine.codex_code")) }
      if motor.waiting == "codex-codigo" then
        table.insert(rows, ui.label({ key = "codex-code", text = code ~= "" and code or tr("discovery.loading"),
          fontSize = 22, fontWeight = "bold" }))
        if code ~= "" then table.insert(rows, note(textValue(login.direccion))) end
      end
      if motor.programs().codex == false then table.insert(rows, note(tr("engine.downloads_first", { name = "Codex" }))) end
      table.insert(rows, note(tr("engine.codex_privacy")))
      return rows
    end
    return {
      motor.header(tr("engine.connecting", { name = name }), back),
      callout(({ tavily = tr("engine.search_connecting"), chatgpt = tr("engine.chatgpt_connecting"),
        antigravity = tr("engine.google_connecting"),
        copilot = tr("engine.program_connecting", { name = name }), grok = tr("engine.program_connecting", { name = name }), ["openrouter-cuenta"] = tr("engine.openrouter_connecting"),
        })[motor.waiting] or tr("engine.connecting_body")),
      motor.waiting == "antigravity" and motor.programs().agy == false
        and note(tr("engine.downloads_first", { name = "Antigravity" })) or ui.column({}, {}),
      note(({ chatgpt = tr("engine.chatgpt_privacy"), antigravity = tr("engine.google_privacy"),
        copilot = tr("engine.program_privacy", { name = name }), grok = tr("engine.program_privacy", { name = name }),
        ["openrouter-cuenta"] = tr("engine.openrouter_privacy") })[motor.waiting] or tr("engine.key_hint")),
    }
  end
  local menu = motor.view == "ways" and motor.MENUS[motor.menu] or nil
  local rows = menu and { motor.header(tr("engine.connect_to", { name = motor.name(motor.menu) }), function()
      motor.view = not motor.guided and "connect" or nil
      render()
    end) }
    or { motor.header(tr("engine.connect"), back), note(tr("engine.connect_hint")) }
  local function item(id, hint, status, actions)
    local children = { ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = menu and motor.way(id) or motor.name(id), fontWeight = "bold" }),
      ui.label({ text = hint, fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 220 }),
    }) }
    if status then table.insert(children, ui.label({ text = status, fontSize = 12, color = accent() })) end
    for _, action in ipairs(actions or {}) do table.insert(children, action) end
    table.insert(rows, ui.row({ key = "provider-" .. id, gap = 8, align = "center" }, children))
  end
  local ollama = motor.group("ollama")
  if not menu then
    local missing, off = not motor.programs().ollama, ollama and ollama.error
    item("ollama", off and tr("engine.no_ollama") or tr("engine.about_ollama"),
      ollama and not off and tr("voices.connected") or nil, (missing or off) and {
        button({ key = "connect-ollama", controlSize = "sm", variant = "outline",
          text = tr(missing and "engine.install_ollama" or "engine.prepare_ollama"),
          onClick = function() request({ action = "engine_connect", id = "ollama" }) end }) } or nil)
  end
  local noClaude = motor.programs().claude ~= true
  local about = { ["claude-menu"] = tr("engine.about_claude_menu"), anthropic = tr("engine.about_anthropic"),
    claude = noClaude and tr("engine.guided_claude_missing") or tr("engine.about_claude"),
    ["claude-consola"] = noClaude and tr("engine.guided_claude_missing") or tr("engine.about_claude_console"),
    chatgpt = tr("engine.about_chatgpt"), codex = tr("engine.about_codex"),
    ["codex-codigo"] = tr("engine.about_codex_code"), ["openai-menu"] = tr("engine.about_openai_menu"),
    ["gemini-menu"] = tr("engine.about_gemini_menu"), ["openrouter-menu"] = tr("engine.about_openrouter"),
    copilot = tr("engine.about_copilot"), grok = tr("engine.about_grok"), ["grok-menu"] = tr("engine.about_grok_menu"),
    antigravity = tr("engine.about_google"), ["openrouter-cuenta"] = tr("engine.about_openrouter_account"),
    openrouter = menu and tr("engine.about_key") or tr("engine.about_openrouter"), groq = tr("engine.about_groq"),
    gemini = tr("engine.about_gemini"), mistral = tr("engine.about_key"), deepseek = tr("engine.about_key"),
    xai = tr("engine.about_key"),
    openai = tr("engine.about_openai"), compatible = tr("engine.about_compatible") }
  for _, id in ipairs(menu or motor.CLOUD) do
    local account = motor.ACCOUNT[id]
    -- Otra forma de entrar en un servicio que ya tiene su fila: ahí sale su estado.
    local connected = (not account or account == id) and motor.connected(id)
    local ownLogin = id == "claude" or id == "claude-consola"   -- entra Claude Code, en su terminal
    local actions = { button({ key = "connect-" .. id, controlSize = "sm", variant = connected and "ghost" or "outline",
      text = motor.MENUS[id] and tr("engine.openai_options")
        or ownLogin and (noClaude and tr("engine.install_claude")
          or connected and tr("engine.chatgpt_again") or tr("engine.sign_in"))
        or account and (connected and tr("engine.chatgpt_again")
          or id == "chatgpt" and tr("engine.chatgpt_button") or tr("engine.sign_in"))
        or connected and tr("engine.change_key") or tr("integ.connect"), onClick = function()
        if motor.MENUS[id] then
          motor.view, motor.menu = "ways", id
          render()
          return
        end
        -- Con clave guardada no hay cambio que esperar: se recarga a mano.
        if not ownLogin and (not connected or account) then motor.waiting, motor.since, motor.started = id, 0, nil end
        request({ action = "engine_connect", id = id })
        render()
      end }) }
    if connected and not ownLogin and not motor.MENUS[id] then
      local sure = motor.removing == id
      table.insert(actions, ui.button({ key = "disconnect-" .. id, variant = "ghost", controlSize = "sm",
        text = sure and tr("engine.disconnect_sure") or tr("engine.disconnect"), onClick = function()
          if sure then request({ action = "engine_disconnect", id = id }) end
          motor.removing = not sure and id or nil
          render()
        end }))
    end
    item(id, about[id], connected and tr("voices.connected") or nil, actions)
  end
  return rows
end

-- Con ChatGPT se gasta el plan del usuario: decirlo y llevar a sus límites.
function motor.planRow()
  return ui.row({ key = "engine-plan", gap = 8, align = "center" }, {
    ui.label({ text = tr("engine.plan"), flexGrow = 1, maxWidth = TEXT_WIDTH - 150 }),
    ui.button({ key = "engine-usage", text = tr("engine.usage"), variant = "outline", controlSize = "sm",
      onClick = function() request({ action = "engine_usage" }) end }),
  })
end

-- El buscador de internet de las IA que no son Claude, que trae el suyo.
function motor.searchRow()
  local connected, sure = motor.connected("tavily"), motor.removing == "tavily"
  local action
  if connected then
    action = ui.button({ key = "disconnect-tavily", variant = "ghost", controlSize = "sm",
      text = sure and tr("engine.disconnect_sure") or tr("engine.disconnect"), onClick = function()
        if sure then request({ action = "engine_disconnect", id = "tavily" }) end
        motor.removing = not sure and "tavily" or nil
        render()
      end })
  else
    action = button({ key = "connect-tavily", variant = "outline", controlSize = "sm", text = tr("integ.connect"),
      onClick = function()
        motor.view, motor.waiting, motor.since = "connect", "tavily", 0
        request({ action = "engine_connect", id = "tavily" })
        render()
      end })
  end
  return ui.row({ key = "engine-web", gap = 8, align = "center" }, {
    ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = tr("engine.search_title"), fontWeight = "bold" }),
      ui.label({ text = connected and tr("engine.search_on") or tr("engine.search_off"), fontSize = 12,
        color = "on_surface_variant", maxWidth = TEXT_WIDTH - 150 }),
    }),
    action,
  })
end

function motor.rows()
  local provider, model = motor.current()
  local label = provider == "claude" and motor.CLAUDE[model] or model
  local changed = draft["motor.tipo"] ~= nil or draft["motor.proveedor"] ~= nil or draft["motor.modelo"] ~= nil
    or draft.model ~= nil
  local rows = {
    ui.label({ text = tr("engine.title") .. (changed and tr("settings.modified") or ""), fontSize = 12,
      fontWeight = "medium", color = "on_surface_variant" }),
    ui.row({ gap = 10, align = "center", tooltip = tr("engine.hint") }, {
      ui.column({ gap = 2, flexGrow = 1 }, {
        ui.label({ text = label ~= "" and label or tr("engine.none"), fontSize = 15, fontWeight = "bold",
          maxWidth = TEXT_WIDTH - 150 }),
        ui.label({ text = motor.name(provider), fontSize = 12, color = "on_surface_variant" }),
      }),
      button({ key = "engine-change", text = tr("engine.change"), variant = "outline", controlSize = "sm",
        onClick = function() motor.open() end }),
    }),
  }
  if motor.changing or motor.changed then
    table.insert(rows, note(motor.changing and tr("engine.changing") or motor.changed))
  end
  local mode = textValue(value("motor.permisos"))
  local never, automatic = mode == "sin_preguntar", mode == "automatico"
  local function permission(key, label, checked, on, off)
    table.insert(rows, ui.row({ key = key .. "-row", gap = 8, align = "center" }, {
      ui.label({ text = tr(label), flexGrow = 1 }),
      ui.toggle({ key = key, checked = checked, onChange = function(now)
        change("motor.permisos", (now == true or now == "true") and on or off)
      end }),
    }))
  end
  permission("engine-never-ask", "engine.never_ask", never, "sin_preguntar",
    provider == "claude" and "normal" or "automatico")
  if provider == "claude" then
    if never then table.insert(rows, note(tr("engine.never_ask_hint"))) end
    return rows
  end
  if not never then permission("engine-automatic", "engine.automatic", automatic, "automatico", "normal") end
  local permissions = tr(never and "engine.never_ask_hint" or automatic and "engine.automatic_hint"
    or "engine.permissions_hint")
  if provider == "ollama" then
    table.insert(rows, note(tr("engine.local_hint") .. " " .. permissions))
    moreOptions(rows, { input("motor.contexto", "engine.context"), note(tr("engine.context_hint")),
      input("motor.ollama", "engine.address", "http://127.0.0.1:11434") })
  else
    if motor.CHATGPT[provider] then table.insert(rows, motor.planRow()) end
    table.insert(rows, callout(tr("engine.cloud_hint", { name = motor.name(provider) })))
    table.insert(rows, note(permissions))
  end
  if motor.SEARCHES[provider] then
    table.insert(rows, note(tr("engine.search_native")))   -- trae buscador: Tavily no hace falta
  else
    table.insert(rows, motor.searchRow())
  end
  return rows
end

-- La bienvenida: una cuenta por botón y el modelo lo elige Torvis. Al pulsar
-- «Usar» (o al terminar de entrar) se piden los modelos y se toma el
-- recomendado del servicio, o el primero.
function motor.choose(provider)
  motor.view = nil
  if provider == "claude" then
    motor.pick("claude", "sonnet")
    render()
    return
  end
  motor.auto = provider
  motor.load()
end

function motor.chooseReady()
  local provider = motor.auto
  motor.auto = nil
  local group = motor.group(provider)
  local best = group and group.modelos and group.modelos[1]
  for _, item in ipairs(group and group.modelos or {}) do
    if item.recomendado then best = item break end
  end
  if best then
    motor.pick(provider, best.value)
  else
    actionError = group and group.error or motor.data and motor.data.error or tr("engine.guided_empty")
  end
end

function motor.guide()
  if motor.waiting or motor.view == "ways" then return motor.connectView() end
  local programs = motor.programs()
  local current, model = motor.current()
  local rows = {}
  local function item(id, hint, missing)
    -- «ready»: el servicio conectado, para usarlo con un toque.
    local ready, chosen = nil, false
    if id == "ollama" then
      ready = not missing and id or nil
    else
      ready = motor.signed(id)
    end
    for _, way in ipairs(motor.MENUS[id] or { id }) do
      if (motor.ACCOUNT[way] or way) == current and not missing then chosen = true end
    end
    local children = { ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = id == "ollama" and tr("engine.guided_local") or motor.name(id), fontSize = 15,
        fontWeight = "bold" }),
      ui.label({ text = chosen and model ~= "" and (motor.CLAUDE[model] or model) or hint, fontSize = 12,
        color = "on_surface_variant", maxWidth = TEXT_WIDTH - 220 }),
    }) }
    if chosen then
      table.insert(children, ui.label({ text = tr("engine.guided_chosen"), fontWeight = "bold", color = accent() }))
    elseif missing then
      table.insert(children, ui.label({ text = tr("engine.guided_missing"), fontSize = 12,
        color = "on_surface_variant" }))
      -- Ollama se instala desde aquí, en una terminal: no hay nada que esperar.
      if id == "ollama" then
        table.insert(children, button({ key = "guide-in-ollama", variant = "outline", text = tr("engine.install_ollama"),
          onClick = function() request({ action = "engine_connect", id = "ollama" }) end }))
      end
    elseif ready then
      table.insert(children, button({ key = "guide-" .. id, variant = "outline", enabled = motor.auto == nil,
        text = motor.auto == ready and tr("discovery.loading") or tr("engine.guided_use"),
        onClick = function() motor.choose(ready) end }))
    end
    if id ~= "ollama" and (motor.MENUS[id] or not ready) then
      table.insert(children, button({ key = "guide-in-" .. id, variant = ready and "ghost" or "outline",
        text = ready and tr("engine.openai_options") or tr("engine.sign_in"), onClick = function()
          actionError, motor.guided = nil, true
          if motor.MENUS[id] then
            motor.view, motor.menu = "ways", id
          else
            motor.waiting, motor.since, motor.started = id, 0, nil
            request({ action = "engine_connect", id = id })
          end
          render()
        end }))
    end
    table.insert(rows, card({ key = "guide-card-" .. id }, { ui.row({ gap = 10, align = "center" }, children) }))
  end
  item("openai-menu", tr("engine.about_openai_menu"))
  item("claude-menu", tr("engine.about_claude_menu"))
  item("gemini-menu", tr("engine.about_gemini_menu"))
  item("copilot", tr("engine.about_copilot"))
  item("grok-menu", tr("engine.about_grok_menu"))
  item("openrouter-menu", tr("engine.about_openrouter"))
  item("ollama", tr("engine.guided_local_hint"), not programs.ollama)
  for _, id in ipairs({ "groq", "mistral", "deepseek" }) do
    item(id, id == "groq" and tr("engine.about_groq") or tr("engine.about_key"))
  end
  item("compatible", tr("engine.about_compatible"))
  return rows
end

-- Discord, Obsidian y similares se abren enseñando sus botones (menu_web.py). Lo usan Ajustes y la bienvenida.
function motor.webButtons()       -- en una tabla, por el límite de locales
  return ui.column({ gap = 4 }, {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("settings.web_buttons"), flexGrow = 1 }),
      ui.toggle({ checked = value("desktop.botones_web") ~= false, onChange = function(checked)
        change("desktop.botones_web", checked == true or checked == "true")
      end }),
    }),
    note(tr("settings.web_buttons_hint")),
  })
end

local function settingsFields()
  if section == "personal" then
    return {
      input("name", "settings.name"),
      choiceField("desktop.browser", "settings.browser", options and options.browsers and options.browsers.items,
        "choice.system"), detectionNote("browsers"),
      motor.webButtons(),
      ui.button({ text = tr("welcome.reopen"), glyph = "sparkles", variant = "ghost", onClick = function()
        welcomeForced = true
        welcomeClosed = false
        welcomeStep = 1
        render()
      end }),
    }
  elseif section == "voice" then
    return voiceSection()
  elseif section == "listen" then
    return listenSection()
  elseif section == "agent" then
    if motor.view == "models" then return motor.modelsView() end
    if motor.view == "connect" or motor.view == "ways" then return motor.connectView() end
    local rows = motor.rows()
    table.insert(rows, separator())
    for _, row in ipairs({
      input("workdir", "settings.workdir"), input("timeout", "settings.timeout"),
      ui.label({ text = tr("settings.screen"), fontWeight = "bold" }),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.screen_vision"), flexGrow = 1 }),
        ui.toggle({ checked = value("pantalla.vision") ~= false, onChange = function(checked)
          change("pantalla.vision", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.screen_vision_hint")),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.screen_control"), flexGrow = 1 }),
        ui.toggle({ checked = value("pantalla.control") ~= false, onChange = function(checked)
          change("pantalla.control", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.screen_control_hint")),
      ui.label({ text = tr("settings.briefing"), fontWeight = "bold" }),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.briefing_on"), flexGrow = 1 }),
        ui.toggle({ checked = value("resumen.activado") ~= false, onChange = function(checked)
          change("resumen.activado", checked == true or checked == "true")
        end }),
      }),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.briefing_mail"), flexGrow = 1 }),
        ui.toggle({ checked = value("resumen.correo") ~= false, onChange = function(checked)
          change("resumen.correo", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.briefing_hint")),
      ui.label({ text = tr("settings.admin"), fontWeight = "bold" }),
      selectField("admin.terminal", "settings.admin_terminal", ADMIN_TERMINALS, adminTerminalLabels()),
      note(tr("settings.admin_hint")),
    }) do table.insert(rows, row) end
    return rows
  elseif section == "connectors" then
    return connectorFields()
  end
  return {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("settings.history"), flexGrow = 1 }),
      ui.toggle({ checked = value("history.enabled") ~= false, onChange = function(checked)
        change("history.enabled", checked == true or checked == "true")
      end }),
    }),
    note(tr("settings.history_hint")), note(tr("settings.privacy_hint")),
    card({}, { ui.label({ text = tr("settings.memory"), fontWeight = "bold" }), note(tr("settings.memory_hint")) }),
  }
end

-- Bienvenida: pasos guiados la primera vez que se abre el panel. Cada paso
-- usa los mismos campos que Ajustes y escribe en el mismo borrador; nada se
-- guarda hasta «Guardar y empezar». «Saltar» descarta lo tocado en ese paso y
-- «Ahora no» solo marca que ya se vio (panel.bienvenida).
local WELCOME = {
  { id = "hello", keys = { "name", "desktop.browser" } },
  { id = "ia", keys = { "motor.tipo", "motor.proveedor", "motor.modelo", "model" } },
  { id = "mic", keys = { "audio.device" } },
  { id = "voice", keys = { "voice.engine", "voice.piper_model", "azure.voice", "azure.rate", "azure.pitch" } },
  { id = "voiceprint", keys = { "audio.voiceprint", "audio.voiceprint_strictness" } },
  { id = "connect", keys = { "moodle.url" } },
  { id = "use", keys = {} },
  { id = "done", keys = {} },
}

local function welcomeVisible()
  if not cfg or cfg.error or welcomeClosed then return false end
  return welcomeForced or cfg["panel.bienvenida"] ~= true
end

local function pendingCount()
  local count = 0
  for _ in pairs(draft) do count = count + 1 end
  return count
end

local function closeWelcome(saveDraft)
  local changes = { { key = "panel.bienvenida", value = "true" } }
  if saveDraft then
    for key, item in pairs(draft) do table.insert(changes, { key = key, value = textValue(item) }) end
  end
  welcomeFinishing = saveDraft and #changes > 1
  -- Ya lo vio en el último paso: Torvis no lo avisa al arrancar.
  if saveDraft and draft["desktop.botones_web"] == nil then
    table.insert(changes, { key = "desktop.botones_web", value = textValue(value("desktop.botones_web") ~= false) })
  end
  -- Si se guarda algo, Torvis se reinicia y el saludo lo da el nuevo.
  if not welcomeFinishing then request({ action = "welcome", open = false }) end
  welcomeQuietSince = 30000
  welcomeClosed = true
  welcomeForced = false
  motor.guided, motor.view, motor.waiting, motor.auto = nil, nil, nil, nil
  welcomeStep = 1
  tab = "home"
  saving = true
  saveResult = nil
  request({ action = "save", changes = changes })
  render()
end

local function welcomeFields(id)
  local rows = {
    ui.label({ text = tr("welcome." .. id .. "_title"), fontSize = 20, fontWeight = "bold", color = accent() }),
    note(tr("welcome." .. id .. "_text")),
  }
  if id == "hello" then
    table.insert(rows, input("name", "settings.name"))
    table.insert(rows, choiceField("desktop.browser", "settings.browser",
      options and options.browsers and options.browsers.items, "choice.system"))
    table.insert(rows, detectionNote("browsers"))
  elseif id == "ia" then
    for _, row in ipairs(motor.guide()) do table.insert(rows, row) end
  elseif id == "mic" then
    table.insert(rows, choiceField("audio.device", "settings.microphone",
      options and options.microphones and options.microphones.items, "choice.system"))
    table.insert(rows, detectionNote("microphones"))
    table.insert(rows, micMeter() or note(tr("welcome.mic_offline")))
    table.insert(rows, note(tr("welcome.mic_meter_hint")))
    if welcomeTry.heard then
      table.insert(rows, ui.label({ text = tr("welcome.try_heard", { text = welcomeTry.heard.text }),
        color = accent(), maxWidth = TEXT_WIDTH }))
    end
  elseif id == "voice" then
    for _, row in ipairs(voiceSection()) do table.insert(rows, row) end
  elseif id == "voiceprint" then
    for _, row in ipairs(voiceprintRows()) do table.insert(rows, row) end
    if not snap.connected then table.insert(rows, note(tr("welcome.service_needed"))) end
  elseif id == "connect" then
    if dialog then
      table.insert(rows, dialogView())
    else
      for _, item in ipairs(exploreItems()) do table.insert(rows, item) end
    end
  elseif id == "use" then
    -- Dilo aquí mismo: enseña lo que oyó, contesta si está bien y no hace nada con ello.
    local meter = micMeter(backdrop())
    if meter then
      local heard = welcomeTry.heard
      local good = heard ~= nil and heard.named
      local answer = {
        ui.label({ text = tr(good and "welcome.try_ok" or heard and "welcome.try_name" or "welcome.try_title"),
          fontWeight = "bold", color = good and accent() or nil, maxWidth = TEXT_WIDTH - 260 }),
        ui.label({ text = heard and tr("welcome.try_heard", { text = heard.text }) or tr("welcome.try_hint"),
          fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH - 260 }),
      }
      table.insert(rows, card({}, { ui.row({ gap = 18, align = "center" }, { meter,
        ui.glyph({ name = good and "circle-check" or "message", size = 22,
          color = good and accent() or "on_surface_variant" }),
        ui.column({ gap = 2, flexGrow = 1 }, answer) }) }))
    end
    for _, group in ipairs({ { "welcome.use_examples", "welcome.use_ex1", "welcome.use_ex2", "welcome.use_ex3", "welcome.use_ex4" },
      { "welcome.use_tips", "welcome.use_follow", "welcome.use_stop", "welcome.use_permission", "welcome.use_write" } }) do
      local lines = {}
      for index, name in ipairs(group) do
        table.insert(lines, ui.label({ text = tr(name), maxWidth = TEXT_WIDTH - 30,
          fontWeight = index == 1 and "bold" or nil }))
      end
      table.insert(rows, card({}, lines))
    end
  else
    local count = pendingCount()
    table.insert(rows, note(count > 0 and tr("welcome.done_pending", { count = tostring(count) })
      or tr("welcome.done_nothing")))
    table.insert(rows, motor.webButtons())
    table.insert(rows, note(tr("welcome.done_later")))
  end
  return rows
end

local function welcomeTab()
  local step = WELCOME[welcomeStep] or WELCOME[1]
  local last = welcomeStep == #WELCOME
  local dots = {}
  for index = 1, #WELCOME do
    table.insert(dots, ui.glyph({ name = index <= welcomeStep and "circle-filled" or "circle", size = 10,
      color = index <= welcomeStep and accent() or "on_surface_variant" }))
  end
  table.insert(dots, ui.label({ text = tr("welcome.step", { n = tostring(welcomeStep), total = tostring(#WELCOME) }),
    fontSize = 11, color = "on_surface_variant", flexGrow = 1 }))
  table.insert(dots, ui.button({ text = tr("welcome.later"), variant = "ghost", controlSize = "sm",
    enabled = not saving, onClick = function() closeWelcome(false) end }))
  local nav = {
    ui.button({ text = tr("welcome.back"), glyph = "arrow-left", variant = "ghost", enabled = welcomeStep > 1,
      onClick = function() welcomeStep = welcomeStep - 1; render() end }),
    ui.label({ text = "", flexGrow = 1 }),
  }
  if not last then
    table.insert(nav, ui.button({ text = tr("welcome.skip"), variant = "ghost", onClick = function()
      for _, key in ipairs(step.keys) do draft[key] = nil; custom[key] = nil end
      inputRevision = inputRevision + 1
      welcomeStep = welcomeStep + 1
      render()
    end }))
  end
  table.insert(nav, button({ text = tr(last and "welcome.finish" or "welcome.next"),
    glyph = last and "rocket" or "arrow-right", variant = "primary", enabled = not saving,
    onClick = function()
      if last then closeWelcome(true) else welcomeStep = welcomeStep + 1; render() end
    end }))
  return ui.column({ gap = 12, flexGrow = 1 }, {
    ui.row({ gap = 6, align = "center" }, dots),
    ui.scroll({ key = "welcome-" .. step.id, flexGrow = 1, gap = 14 }, welcomeFields(step.id)),
    ui.row({ gap = 8, align = "center" }, nav),
  })
end

local function settingsTab()
  if not cfg then return note(tr("settings.loading")) end
  if cfg.error then return note(cfg.error) end
  local sections = {}
  for _, id in ipairs(SECTIONS) do
    table.insert(sections, ui.column({ radius = 10,
      fill = section == id and (noctalia.isDarkMode() and "#203d40" or "#ccece7") or backdrop() }, {
      ui.button({ key = "section-" .. id, text = tr("section." .. id), variant = "ghost", contentAlign = "start",
        onClick = function() section = id; render() end }),
    }))
  end
  -- Integraciones lleva su propio título grande (connectorFields).
  -- Una clave por pantalla: si no, Asistente se abría con el desplazamiento de
  -- la sección anterior. Mientras se guarda sigue a la vista, sin parpadeo.
  local fields = ui.scroll({ key = "fields-" .. section .. "-" .. (section == "agent" and motor.view or ""),
    flexGrow = 1, gap = 14 }, settingsFields())
  local form = section == "connectors" and {} or {
    ui.label({ text = tr("section." .. section), fontSize = 18, fontWeight = "bold" }),
    ui.row({ align = "center", gap = 6 }, {
      ui.label({ text = section == "agent" and tr("settings.apply_hint_agent") or tr("settings.apply_hint"), fontSize = 12, flexGrow = 1, color = "on_surface_variant" }),
      ui.button({ glyph = "refresh", variant = "ghost", controlSize = "sm", tooltip = tr("discovery.refresh"),
        onClick = function() request({ action = "options" }) end }),
    }),
  }
  local footer = {}
  if saveResult and not saveResult.ok then
    table.insert(footer, ui.label({ text = saveResult.error or tr("settings.failed"), color = "error", maxWidth = TEXT_WIDTH }))
  end
  if needsRestart then
    table.insert(footer, note(tr("settings.restart_hint")))
    table.insert(footer, button({ text = tr("action.restart"), variant = "outline", enabled = not saving,
      onClick = function() request({ action = "systemd", verb = "restart" }) end }))
  end
  local count = 0
  for _ in pairs(draft) do count = count + 1 end
  if count > 0 then table.insert(footer, note(tr("settings.pending", { count = tostring(count) }))) end
  -- En Integraciones casi todo se aplica al momento: Guardar solo aparece si
  -- hay algo que guardar (los ajustes de Moodle).
  if section == "connectors" and count == 0 then
    table.insert(form, fields)
    table.insert(form, ui.column({ gap = 6 }, footer))
    return ui.row({ gap = 18, flexGrow = 1 }, {
      ui.column({ width = 150, gap = 5, justify = "start" }, sections),
      ui.separator({ orientation = "vertical", color = "outline_variant" }),
      ui.column({ flexGrow = 1, gap = 10 }, form),
    })
  end
  table.insert(footer, ui.row({ gap = 8 }, {
    ui.button({ text = tr("action.discard"), variant = "ghost", flexGrow = 1, enabled = not saving and count > 0,
      onClick = function()
        draft = {}; custom = {}; saveResult = nil; previewResult = nil
        inputRevision = inputRevision + 1
        render()
      end }),
    button({ text = saving and tr("settings.saving") or tr("action.save"), glyph = "device-floppy",
      variant = "primary", flexGrow = 1, enabled = not saving and count > 0,
      onClick = function()
        -- Los límites de arranque también se explican antes de guardar.
        local threshold = draft["audio.threshold"]
        local timeout = draft["timeout"]
        local n = tonumber(threshold)
        local seconds = tonumber(timeout)
        if threshold and threshold ~= "" and (not n or not (n > 0 and n < 1)) then
          saveResult = { ok = false, error = tr("settings.threshold_hint") }
          render()
          return
        end
        local silence = tonumber(draft["audio.silence"])
        if draft["audio.silence"] and draft["audio.silence"] ~= "" and (not silence or silence < 0.3 or silence > 5) then
          saveResult = { ok = false, error = tr("settings.silence_hint") }
          render()
          return
        end
        local talk = tonumber(draft["audio.conversation"])
        if draft["audio.conversation"] and draft["audio.conversation"] ~= ""
            and (not talk or talk < 0 or talk > 60 or talk % 1 ~= 0) then
          saveResult = { ok = false, error = tr("settings.conversation_hint") }
          render()
          return
        end
        if timeout and timeout ~= "" and (not seconds or seconds < 30 or seconds % 1 ~= 0) then
          saveResult = { ok = false, error = tr("settings.timeout_hint") }
          render()
          return
        end
        local changes = {}
        for key, item in pairs(draft) do table.insert(changes, { key = key, value = textValue(item) }) end
        saving = true
        saveResult = nil
        request({ action = "save", changes = changes })
        render()
      end }),
  }))
  table.insert(form, fields)
  table.insert(form, ui.column({ gap = 6 }, footer))
  return ui.row({ gap = 18, flexGrow = 1 }, {
    ui.column({ width = 150, gap = 5, justify = "start" }, sections),
    ui.separator({ orientation = "vertical", color = "outline_variant" }),
    ui.column({ flexGrow = 1, gap = 10 }, form),
  })
end

render = function()
  local welcome = welcomeVisible()
  local children = { header() }
  if not welcome then table.insert(children, tabs()) end
  table.insert(children, ui.separator({ color = "outline_variant" }))
  -- La autorización sigue visible aunque se estén editando los ajustes.
  if snap.connected and snap.approval then table.insert(children, approvalCard()) end
  if actionError then
    table.insert(children, ui.label({ text = actionError, color = "error", maxLines = 2, maxWidth = TEXT_WIDTH }))
  end
  -- Noctalia reutiliza los controles por posición y no borra las propiedades
  -- que desaparecen: al volver de Ajustes, Inicio heredaba su disposición.
  -- Con una clave por pestaña, cada una se construye de nuevo al cambiar.
  if welcome then
    table.insert(children, ui.column({ key = "tab-welcome", flexGrow = 1 }, { welcomeTab() }))
  else
    table.insert(children, ui.column({ key = "tab-" .. tab, flexGrow = 1 }, {
      tab == "home" and homeTab() or (tab == "chat" and chatTab() or settingsTab()),
    }))
  end
  if snap.error and tab ~= "chat" then
    table.insert(children, ui.label({ text = snap.error, color = "error", maxLines = 2, maxWidth = 660 }))
  end
  table.insert(children, ui.separator({ color = "outline_variant" }))
  table.insert(children, serviceFooter())
  local root = ui.column({ gap = 12, padding = 16, fill = backdrop(), radius = 16, flexGrow = 1 }, children)
  motor.tidy(root)
  panel.render(root)
end

noctalia.state.watch("torvis.snap", function(next)
  if type(next) == "table" then
    snap = next
    if not snap.approval then answeredId = nil end
    render()
  end
end)

noctalia.state.watch("torvis.tried", function(next)
  if not next or not welcomeVisible() or not welcomeTry.steps[WELCOME[welcomeStep].id] then return end
  welcomeTry.step, welcomeTry.heard = welcomeStep, next
  render()
end)

noctalia.state.watch("torvis.level", function(next)
  -- Solo cambia el objetivo: onFrameTick anima la barra hasta él.
  level = type(next) == "table" and next or nil
end)

noctalia.state.watch("torvis.history_error", function(value) historyError = value == true; render() end)

noctalia.state.watch("torvis.history", function(next)
  if type(next) == "table" then history = next; render() end
end)

noctalia.state.watch("torvis.config", function(next)
  if type(next) == "table" then
    cfg = next
    inputRevision = inputRevision + 1
    motor.arrived()
    render()
  end
end)

noctalia.state.watch("torvis.options", function(next)
  if type(next) == "table" then
    options = next
    -- Lo pedido ya aparece como descargando (o terminó): deja de contar aparte.
    for _, voice in ipairs(type(next.voces) == "table" and next.voces or {}) do
      if voice.estado ~= "disponible" then voices.pending[tostring(voice.id)] = nil end
    end
    render()
  end
end)

noctalia.state.watch("torvis.result", function(result)
  if type(result) ~= "table" then return end
  if result.action == "preview" then
    previewing = false
    previewResult = result
  elseif result.action == "elevenlabs_voices" then
    voices.eleven = result.data or { ok = false, error = result.error }
  elseif result.action == "engine_models" then
    motor.data = result.data or { ok = false, error = result.error }
    if motor.auto then motor.chooseReady() end
  elseif result.action == "engine_favorite" then
    if result.ok and motor.data and motor.data.ok then motor.data.favoritos = result.data.favoritos end
  elseif result.action == "engine_connect" then
    if not result.ok then
      if motor.waiting == "tavily" then motor.view = nil end
      motor.waiting = nil
      actionError = result.error or tr("notify.failed")
    elseif result.id == motor.waiting then
      motor.started = true
    end
  elseif result.action == "engine_disconnect" then
    if not result.ok then
      actionError = result.error or tr("notify.failed")
    elseif result.notice then
      actionError = result.notice
    end
    if result.ok and result.id == "tavily" then
      motor.apply()
    elseif result.ok and result.active then
      -- Era la IA en uso: Torvis vuelve a Claude.
      for _, key in ipairs({ "motor.tipo", "motor.proveedor", "motor.modelo" }) do draft[key] = nil end
      motor.apply()
    end
  elseif result.action == "engine_apply" then
    if not result.ok then
      motor.changing, needsRestart = nil, true
    elseif not result.running then
      motor.changing = nil     -- Torvis está parado: la leerá al arrancar
    end
  elseif result.action == "engine_changed" then
    motor.changing = nil
    motor.changed = result.ok and tr("engine.changed", { name = textValue(result.name) }) or nil
    if not result.ok then actionError = tr("engine.change_failed", { error = textValue(result.error) }) end
  elseif result.action == "voice_download" then
    if not result.ok then voices.pending = {} end
  elseif result.action == "cancel_task" then
    if not result.ok then cancelling = {} end
  elseif result.action == "save" then
    saving = false
    saveResult = result
    -- Al terminar la bienvenida con cambios, Torvis se reinicia para usarlos.
    local engine, other, live = false, false, false
    for key in pairs(draft) do
      if key == "model" or string.sub(key, 1, 6) == "motor." then engine = true
      elseif key == "desktop.botones_web" then live = true else other = true end
    end
    if welcomeFinishing and result.ok then
      request({ action = "systemd", verb = snap.connected and "restart" or "start" })
      serviceBusy = true
    end
    -- La IA y los botones de las aplicaciones web cambian sin reiniciar; lo demás sí lo necesita.
    if engine and result.ok and not welcomeFinishing then motor.apply() end
    welcomeFinishing = false
    -- Un guardado parcial también puede requerir reinicio; el borrador se
    -- conserva ante errores para corregirlo y volver a intentarlo.
    needsRestart = needsRestart or other or not result.ok or not (engine or live)
    if result.ok then draft = {}; inputRevision = inputRevision + 1 end
  elseif string.sub(tostring(result.action), 1, 10) == "connector_"
      or string.sub(tostring(result.action), 1, 8) == "catalog_" then
    connectorBusy = false
    if dialog and result.ok and result.action == "catalog_disconnect" then dialog = nil end
    if dialog and not result.ok and result.action == "catalog_connect" then dialog.started = false end
    if not result.ok then actionError = result.error or tr("notify.failed") end
    -- Torvis lee los conectores al arrancar: cualquier cambio pide reiniciar.
    if result.ok then needsRestart = true end
  elseif result.action == "ask" then
    asking = false
    if result.ok then
      -- Un input nuevo (otra key) es la única forma de vaciarlo.
      askDraft = ""
      askRevision = askRevision + 1
      actionError = nil
    else
      actionError = result.error or tr("notify.failed")
    end
  elseif result.action == "mcp_check" or result.action == "mcp_save" or result.action == "mcp_remove" then
    -- Llegan dos avisos: el genérico y, si salió bien, otro con los datos.
    if result.oauth and mcpForm.transporte == "remoto" then
      -- El servicio pide iniciar sesión: el formulario pasa a esa forma.
      mcpBusy, mcpNotice = false, nil
      mcpForm.acceso, mcpForm.clave = "oauth", false
    elseif not result.ok then
      mcpBusy = false
      mcpNotice = result.error or tr("notify.failed")
    elseif result.action == "mcp_check" and result.herramientas then
      mcpBusy = false
      mcpTools = result.herramientas
    elseif result.action == "mcp_save" and result.id and dialog and dialog.loginAfterSave then
      -- Con inicio de sesión el diálogo sigue abierto: ahora toca el navegador.
      mcpBusy = false
      useOwn("torvis." .. result.id, true)
      needsRestart = true
      mcpForm.id = result.id
      dialog.editing, dialog.loginAfterSave = result.id, nil
      mcpLogin(result.id)
    elseif result.action == "mcp_save" and result.id then
      mcpBusy = false
      local names = mcpSecretNames(mcpDefinition())
      useOwn("torvis." .. result.id, true)
      needsRestart = true
      integNotice = #names > 0
        and tr("mcp.saved_secret", { command = "torvis --mcp-secreto " .. result.id .. " " .. names[1] })
        or tr("mcp.saved")
      dialog = nil
    elseif result.action == "mcp_remove" then
      mcpBusy = false
      if dialog and dialog.editing then useOwn("torvis." .. dialog.editing, false) end
      needsRestart = true
      dialog = nil
    end
  elseif result.action == "session_reset" then
    sessionNotice = result.ok and tr("chat.reset_done") or nil
    actionError = not result.ok and (result.error or tr("notify.failed")) or nil
  else
    actionError = not result.ok and (result.error or tr("notify.failed")) or nil
    if result.action == "approve" and not result.ok then answeredId = nil end
    if result.action == "systemd" then
      serviceBusy = false
      if result.ok then needsRestart = false end
    end
  end
  render()
end)

-- Los fotogramas solo avanzan mientras el panel está visible.
function onFrameTick(deltaMs)
  -- Noctalia 5.4 entrega los argumentos de callbacks como texto.
  local delta = math.min(tonumber(deltaMs) or 0, 1000)
  if welcomeVisible() then
    welcomeQuietSince = welcomeQuietSince + delta
    if welcomeTry.step ~= welcomeStep then
      welcomeTry.step, welcomeTry.heard = welcomeStep, nil
    end
    local mode = welcomeTry.steps[WELCOME[welcomeStep].id] or "abierta"
    if welcomeQuietSince >= 30000 or mode ~= welcomeTry.told then
      welcomeQuietSince, welcomeTry.told = 0, mode
      request({ action = "welcome", open = true, mode = mode })
    end
  end
  -- Mientras se descarga una voz, su progreso llega con las opciones.
  if voices.busy() then
    voices.since = voices.since + delta
    if voices.since >= 2000 then
      voices.since = 0
      request({ action = "options" })
    end
  end
  -- Mientras se escribe la clave de una IA en la terminal, igual.
  if motor.waiting then
    motor.since = motor.since + delta
    if motor.since >= 2000 then
      motor.since = 0
      request({ action = "config" })
    end
  end
  -- Mientras se espera al navegador, el estado del inicio de sesión llega
  -- con la configuración: se pide cada dos segundos.
  if dialog and dialog.waiting then
    mcpLoginSince = mcpLoginSince + delta
    if mcpLoginSince >= 2000 then
      mcpLoginSince = 0
      request({ action = "config" })
    end
  end
  local look = current()
  if playing ~= look.anim then playing, frame, elapsed = look.anim, 1, 0 end
  local anim = ROBOT[look.anim] or ROBOT.listening
  elapsed = elapsed + delta
  local ms = anim.loop[frame][2]
  local changed = false
  if ms > 0 and elapsed >= ms then
    frame, elapsed = frame % #anim.loop + 1, 0
    -- El robot solo se dibuja en Inicio: en las demás pestañas, redibujar por
    -- su animación volvía lento el panel (el chat tiene un campo por respuesta).
    changed = tab == "home"
  end
  -- Medidor: aproximación exponencial al objetivo. Noctalia repinta el panel
  -- entero en cada render, así que la barra se actualiza a ~30 fps como mucho
  -- y solo en Inicio y mientras se mueve.
  local target = level and decibels(level.rms) or 0
  local gap = target - shownLevel
  if gap ~= 0 then
    local tau = gap > 0 and METER_RISE_MS or METER_FALL_MS
    shownLevel = shownLevel + gap * (1 - math.exp(-delta / tau))
    if math.abs(target - shownLevel) < 0.002 then shownLevel = target end
  end
  meterSince = meterSince + delta
  -- Inicio y Ajustes → Escucha (la sensibilidad va junto al medidor); en
  -- Escucha, a la mitad de fotogramas: tiene campos que repintar.
  local meterHere = tab == "home" or (tab == "settings" and section == "listen")
  local frame = tab == "home" and METER_FRAME_MS or METER_FRAME_MS * 2
  if meterHere and math.abs(gap) > 0.003 and meterSince >= frame then
    changed = true
  end
  if changed then
    meterSince = 0
    render()
  end
end

function onOpen(_context)
  panel.setNeedsFrameTick(true)
  welcomeQuietSince = 30000       -- al volver a verse, avisa en el primer fotograma
  request({ action = "refresh" })
  render()
end

-- Solo navegación. Ninguna orden o aprobación se ofrece por IPC.
function onIpc(event, payload)
  if event == "tab" and (payload == "home" or payload == "chat" or payload == "settings") then
    tab = payload
    if payload == "settings" then request({ action = "config" }) end
    render()
  elseif event == "section" then
    -- Abrir una sección de Ajustes («section connectors»): solo navega.
    for _, id in ipairs(SECTIONS) do
      if payload == id then
        tab, section = "settings", id
        request({ action = "config" })
        render()
      end
    end
  end
end
