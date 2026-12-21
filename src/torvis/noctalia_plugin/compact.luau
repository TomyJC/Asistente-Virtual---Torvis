--!nonstrict
-- Vista compacta del mismo bus; todas las acciones pasan por service.luau.
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }
local render
local answeredId, actionError = nil, nil
local frame, elapsed, playing = 1, 0, nil
local busy = false
local robotFiles = noctalia.fileExists(noctalia.expandPath(
  "~/.local/share/noctalia/plugins/torvis/assets/cabeza/torvis-reposo.png"))
local function tr(key, subst) return noctalia.tr(key, subst) end
local function request(payload)
  payload.n = os.clock() .. ":" .. math.random()
  noctalia.state.set("torvis.request", payload)
end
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


render = function()
  local look = current()
  local children = {
    ui.row({ gap = 12, align = "center" }, {
      avatar(look, 64, true),
      ui.column({ gap = 4, flexGrow = 1 }, {
        ui.label({ text = tr("app.name"), fontSize = 18, fontWeight = "bold" }),
        ui.label({ text = tr(look.text), color = look.color, fontSize = 12 }),
        look == LOOKS.hearing and snap.conversation and
          ui.label({ text = tr("state.conversation_hint"), fontSize = 10, color = "on_surface_variant" }) or
          ui.label({ text = "", fontSize = 10 }),
      }),
      ui.button({ glyph = (not snap.connected or snap.paused) and "player-play" or "player-pause",
        variant = "outline", enabled = not busy,
        tooltip = tr(not snap.connected and "action.start" or (snap.paused and "action.resume" or "action.pause")),
        onClick = function()
          busy = true
          request(not snap.connected and { action = "systemd", verb = "start" } or { action = "pause" })
          render()
        end }),
      (snap.connected and (snap.state == "thinking" or snap.state == "speaking" or snap.state == "approval")) and
        ui.button({ glyph = "player-stop", variant = "primary", tooltip = tr("action.interrupt"),
          onClick = function() request({ action = "interrupt" }) end }) or ui.label({ text = "", fontSize = 1 }),
      ui.button({ glyph = "arrows-maximize", variant = "ghost", tooltip = tr("action.expand"),
        onClick = function() panel.close(); noctalia.togglePanel("tomyjc/torvis:panel") end }),
      ui.button({ glyph = "x", variant = "ghost", tooltip = tr("action.close"), onClick = function() panel.close() end }),
    }),
  }
  if snap.connected and snap.approval then
    local approval = snap.approval
    local function answer(yes)
      answeredId = approval.id
      request({ action = "approve", id = approval.id, answer = yes })
      render()
    end
    table.insert(children, ui.separator({ color = "error" }))
    table.insert(children, ui.label({ text = tr("approval.title"), color = "error", fontWeight = "bold" }))
    table.insert(children, ui.label({ text = approval.summary or "", maxWidth = 366, maxLines = 4 }))
    if (approval.preview or "") ~= "" then
      table.insert(children, ui.label({ text = approval.preview, fontFamily = "monospace", fontSize = 11, maxWidth = 366 }))
    end
    if approval.more then
      table.insert(children, ui.label({ text = tr("approval.more"), fontSize = 11, color = "on_surface_variant", maxWidth = 366 }))
    end
    table.insert(children, ui.row({ gap = 8 }, {
      ui.button({ text = tr("approval.no"), variant = "outline", flexGrow = 1,
        enabled = answeredId ~= approval.id, onClick = function() answer(false) end }),
      ui.button({ text = tr("approval.yes"), variant = "primary", flexGrow = 1,
        enabled = answeredId ~= approval.id, onClick = function() answer(true) end }),
    }))
  end
  if actionError or snap.error then
    table.insert(children, ui.label({ text = actionError or snap.error, color = "error", maxWidth = 366, maxLines = 3 }))
  end
  panel.render(ui.column({ gap = 10, padding = 12, radius = 14,
    fill = noctalia.isDarkMode() and "#111c28" or "#edf5f8" }, children))
end
noctalia.state.watch("torvis.snap", function(value)
  if type(value) ~= "table" then return end
  snap = value
  if not snap.approval then answeredId = nil end
  render()
end)
noctalia.state.watch("torvis.result", function(result)
  if type(result) ~= "table" then return end
  if result.action == "pause" or result.action == "systemd" then busy = false end
  actionError = not result.ok and (result.error or tr("notify.failed")) or nil
  if result.action == "approve" and not result.ok then answeredId = nil end
  render()
end)
function onFrameTick(deltaMs)
  -- Noctalia 5.4 entrega los argumentos de callbacks como texto.
  local delta = math.min(tonumber(deltaMs) or 0, 1000)
  local look = current()
  if playing ~= look.anim then playing, frame, elapsed = look.anim, 1, 0 end
  local anim = ROBOT[look.anim] or ROBOT.listening
  elapsed = elapsed + delta
  local ms = anim.loop[frame][2]
  if ms > 0 and elapsed >= ms then
    frame, elapsed = frame % #anim.loop + 1, 0
    render()
  end
end

function onOpen(_context)
  panel.setNeedsFrameTick(true)
  render()
end
