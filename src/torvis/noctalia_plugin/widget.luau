--!nonstrict
-- Widget de la barra: el estado de Torvis de un vistazo.
--   clic izquierdo  abre el panel
--   clic derecho    pausa o reanuda la escucha

local PANEL = "tomyjc/torvis:panel"
local showLabel = noctalia.getConfig("show_label")
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }

-- Apariencia por estado: glifo, color (rol de la paleta) y clave de texto.
local LOOKS = {
  offline = { glyph = "plug-connected-x", color = "on_surface_variant", text = "state.offline" },
  starting = { glyph = "loader-2", color = "on_surface_variant", text = "state.starting" },
  listening = { glyph = "microphone", color = "on_surface", text = "state.listening" },
  paused = { glyph = "microphone-off", color = "on_surface_variant", text = "state.paused" },
  thinking = { glyph = "brain", color = "primary", text = "state.thinking" },
  speaking = { glyph = "volume", color = "primary", text = "state.speaking" },
  approval = { glyph = "alert-triangle", color = "error", text = "state.approval" },
  enrolling = { glyph = "fingerprint", color = "primary", text = "state.enrolling" },
  stopped = { glyph = "plug-connected-x", color = "on_surface_variant", text = "state.offline" },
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

local function render()
  local look = current()
  barWidget.setGlyph(look.glyph)
  barWidget.setGlyphColor(look.color, "script")
  barWidget.setText((showLabel or snap.approval ~= nil or snap.state == "approval") and noctalia.tr(look.text) or "")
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
  noctalia.setUpdateInterval(5000)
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
