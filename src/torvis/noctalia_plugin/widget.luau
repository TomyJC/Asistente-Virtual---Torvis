--!nonstrict
-- Widget de la barra: el estado de Torvis de un vistazo.
--   clic izquierdo  abre el panel
--   clic derecho    pausa o reanuda la escucha

local PANEL = "tomyjc/torvis:panel"
local showLabel = noctalia.getConfig("show_label")
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }

-- Robot animado: fotogramas de Torvis (robot/robot.json), como un personaje.
-- Las imágenes las copia --install-noctalia a assets/; si faltan o el robot
-- está desactivado, el icono de siempre.
local SIZE = 22
local IDLE = 5000   -- ms entre repasos cuando el fotograma es fijo
local step, playing = 1, nil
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

local function useRobot()
  local enabled = noctalia.getConfig("robot")
  return robotFiles and enabled ~= false
end

-- El fotograma que toca: al cambiar de estado la secuencia empieza de nuevo.
local function frameOf(look)
  local anim = ROBOT[look.anim] or ROBOT.listening
  if playing ~= look.anim then
    playing, step = look.anim, 1
  end
  local entry = anim.loop[step] or anim.loop[1]
  return anim, entry[1], entry[2]
end

local function robotNode(look)
  local anim, frame = frameOf(look)
  local image = ui.image({ path = "assets/cabeza/torvis-" .. frame .. ".png",
    width = SIZE, height = SIZE, fit = "contain" })
  if not anim.ring then
    return ui.row({ padding = 2 }, { image })
  end
  return ui.row({ padding = 1, radius = SIZE, border = anim.ring, borderWidth = 1 }, { image })
end

-- Lo que Torvis está haciendo (la orden de ahora y las tareas en segundo
-- plano): un círculo con su número sobre la esquina del icono. Noctalia no
-- superpone nodos: el círculo va al lado y se pinta desplazado (translateX/Y
-- solo mueven el dibujo, no el hueco que ocupa).
local function taskCount()
  local count = type(snap.tasks) == "table" and #snap.tasks or 0
  if type(snap.order) == "string" and snap.order ~= "" then count = count + 1 end
  return count
end

local BADGE = 14

local function badge(count, vertical)
  return ui.row({ width = BADGE, height = BADGE, radius = BADGE, fill = "primary", justify = "center",
    align = "center", translateX = vertical and 6 or -10, translateY = vertical and -10 or -7 }, {
    ui.label({ text = count > 9 and "9+" or tostring(count), fontSize = 9, fontWeight = "bold",
      color = "on_primary" }),
  })
end

local function render()
  local look = current()
  local vertical = barWidget.isVertical()
  local container = vertical and ui.column or ui.row
  local children = {}
  if useRobot() then
    table.insert(children, robotNode(look))
  else
    table.insert(children, ui.glyph({ name = look.glyph, size = 16, color = look.color }))
  end
  -- Oyendo lo que suena en el equipo: se ve siempre, lo encienda quien lo encienda.
  local hearing = type(snap.listening) == "table" and snap.listening.active == true
  local tasks = taskCount()
  if tasks > 0 then
    table.insert(children, badge(tasks, vertical))
  end
  if hearing then
    table.insert(children, ui.glyph({ name = "ear", size = 14, color = "primary" }))
  end
  if showLabel or snap.approval ~= nil or snap.state == "approval" then
    table.insert(children, ui.label({ text = noctalia.tr(look.text), color = look.color }))
  end
  barWidget.render(container({ gap = tasks > 0 and 0 or 6, align = "center" }, children))
  local rows = { { noctalia.tr("tooltip.state"), noctalia.tr(look.text) } }
  if snap.conversation and look == LOOKS.hearing then
    table.insert(rows, { noctalia.tr("tooltip.state"),
      snap.wake and noctalia.tr("state.wake_hint") or noctalia.tr("state.conversation_hint") })
  end
  if snap.approval then
    table.insert(rows, { noctalia.tr("tooltip.approval"), snap.approval.summary or "" })
  elseif snap.heard and snap.heard ~= "" then
    table.insert(rows, { noctalia.tr("tooltip.heard"), snap.heard })
  end
  if tasks > 0 then
    local names = {}
    if type(snap.order) == "string" and snap.order ~= "" then
      table.insert(names, "• " .. noctalia.tr("tooltip.now", { text = snap.order }))
    end
    for _, task in ipairs(type(snap.tasks) == "table" and snap.tasks or {}) do
      table.insert(names, "• " .. tostring(task.texto or ""))
    end
    table.insert(rows, { noctalia.tr("tooltip.tasks", { count = tostring(tasks) }), table.concat(names, "\n") })
  end
  if hearing then
    table.insert(rows, { noctalia.tr("tooltip.hearing"), noctalia.tr("hear.since", { time = tostring(snap.listening.since or "") }) })
  end
  table.insert(rows, { noctalia.tr("tooltip.hint"), noctalia.tr("tooltip.clicks") })
  barWidget.setTooltip(rows)
end

noctalia.state.watch("torvis.snap", function(value)
  if type(value) == "table" then
    snap = value
    render()
    -- Estado nuevo: su primer fotograma ya está puesto; que el siguiente
    -- repaso llegue cuando toque y no tras la espera del estado anterior.
    if useRobot() then
      local _, _, ms = frameOf(current())
      noctalia.setUpdateInterval(ms > 0 and ms or IDLE)
    end
  end
end)

-- Cada repaso avanza un fotograma y pide el siguiente justo cuando toca:
-- en reposo son pocos repasos; al hablar o escuchar, unos cinco por segundo.
function update()
  local look = current()
  if not useRobot() then
    noctalia.setUpdateInterval(IDLE)
    render()
    return
  end
  local anim = ROBOT[look.anim] or ROBOT.listening
  if playing == look.anim then
    step = step % #anim.loop + 1
  end
  local _, _, ms = frameOf(look)
  noctalia.setUpdateInterval(ms > 0 and ms or IDLE)
  render()
end

function onClick()
  noctalia.togglePanel(PANEL)
end

function onRightClick()
  if snap.connected then
    noctalia.state.set("torvis.request", { action = "pause", n = os.clock() .. ":" .. math.random() })
  end
end

render()
