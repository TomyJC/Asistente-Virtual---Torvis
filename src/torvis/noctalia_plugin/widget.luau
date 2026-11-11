--!nonstrict
-- Widget de la barra: el estado de Torvis de un vistazo.
--   clic izquierdo  abre el panel
--   clic derecho    pausa o reanuda la escucha

local PANEL = "tomyjc/torvis:panel"
local showLabel = noctalia.getConfig("show_label")
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }

-- Robot animado (robot.json de Torvis: cara, movimiento y aro por estado).
-- Las imágenes las copia --install-noctalia a assets/; si faltan o el robot
-- está desactivado, el icono de siempre.
local SIZE = 22
local FAST, SLOW = 120, 1000   -- ms entre fotogramas: animando o quieto
local frame = 0
local robotFiles = noctalia.fileExists(noctalia.expandPath(
  "~/.local/share/noctalia/plugins/torvis/assets/torvis-normal.png"))

-- Apariencia por estado: glifo, color (rol de la paleta) y clave de texto.
local LOOKS = {
  offline = { glyph = "plug-connected-x", color = "on_surface_variant", text = "state.offline", face = "gris", motion = "still" },
  starting = { glyph = "loader-2", color = "on_surface_variant", text = "state.starting", face = "gris", motion = "breathe" },
  listening = { glyph = "microphone", color = "on_surface", text = "state.listening", face = "normal", motion = "breathe" },
  hearing = { glyph = "wave-sine", color = "primary", text = "state.hearing", face = "oyendo", motion = "bounce", ring = "primary" },
  paused = { glyph = "microphone-off", color = "on_surface_variant", text = "state.paused", face = "gris", motion = "still" },
  thinking = { glyph = "brain", color = "primary", text = "state.thinking", face = "normal", motion = "tilt" },
  speaking = { glyph = "volume", color = "primary", text = "state.speaking", face = "talk", motion = "bob" },
  approval = { glyph = "alert-triangle", color = "error", text = "state.approval", face = "oyendo", motion = "still", ring = "error", blink = true },
  enrolling = { glyph = "fingerprint", color = "primary", text = "state.enrolling", face = "oyendo", motion = "breathe", ring = "primary" },
  stopped = { glyph = "plug-connected-x", color = "on_surface_variant", text = "state.offline", face = "gris", motion = "still" },
}

local function current()
  if not snap.connected then
    return LOOKS.offline
  end
  if snap.approval then
    return LOOKS.approval
  end
  if snap.paused and (snap.state == "listening" or snap.state == "starting") then
    return LOOKS.paused
  end
  return LOOKS[snap.state] or LOOKS.listening
end

local function useRobot()
  local enabled = noctalia.getConfig("robot")
  return robotFiles and enabled ~= false
end

local function faceOf(look)
  if look.face == "talk" then
    return frame % 4 < 2 and "hablando" or "normal"   -- boca abierta y cerrada
  end
  return look.face or "normal"
end

-- Transformaciones que solo pintan (no recolocan la barra): ver la API de UI.
local function motionOf(look)
  local t = frame
  if look.motion == "breathe" then
    return { scale = 1 + 0.04 * math.sin(t * 0.35) }
  elseif look.motion == "bounce" then
    return { translateY = -2.5 * math.abs(math.sin(t * 0.9)) }
  elseif look.motion == "tilt" then
    return { rotation = 9 * math.sin(t * 0.45) }
  elseif look.motion == "bob" then
    return { translateY = -1.5 * math.abs(math.sin(t * 1.4)), scale = 1 + 0.03 * math.sin(t * 1.4) }
  end
  return {}
end

local function robotNode(look)
  local props = motionOf(look)
  props.path = "assets/torvis-" .. faceOf(look) .. ".png"
  props.width, props.height, props.fit = SIZE, SIZE, "contain"
  local image = ui.image(props)
  if not look.ring or (look.blink and frame % 6 >= 3) then
    return ui.row({ padding = 2 }, { image })
  end
  return ui.row({ padding = 1, radius = SIZE, border = look.ring, borderWidth = 1 }, { image })
end

local function render()
  local look = current()
  local container = barWidget.isVertical() and ui.column or ui.row
  local children = {}
  if useRobot() then
    table.insert(children, robotNode(look))
  else
    table.insert(children, ui.glyph({ name = look.glyph, size = 16, color = look.color }))
  end
  if showLabel or snap.approval ~= nil or snap.state == "approval" then
    table.insert(children, ui.label({ text = noctalia.tr(look.text), color = look.color }))
  end
  barWidget.render(container({ gap = 6, align = "center" }, children))
  local rows = { { noctalia.tr("tooltip.state"), noctalia.tr(look.text) } }
  if snap.approval then
    table.insert(rows, { noctalia.tr("tooltip.approval"), snap.approval.summary or "" })
  elseif snap.heard and snap.heard ~= "" then
    table.insert(rows, { noctalia.tr("tooltip.heard"), snap.heard })
  end
  table.insert(rows, { noctalia.tr("tooltip.hint"), noctalia.tr("tooltip.clicks") })
  barWidget.setTooltip(rows)
end

noctalia.state.watch("torvis.snap", function(value)
  if type(value) == "table" then
    snap = value
    render()
  end
end)

function update()
  local look = current()
  local moving = useRobot() and (look.motion ~= "still" or look.blink)
  noctalia.setUpdateInterval(moving and FAST or SLOW * 5)
  frame = frame + 1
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
