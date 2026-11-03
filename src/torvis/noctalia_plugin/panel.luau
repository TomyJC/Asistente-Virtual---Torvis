--!nonstrict
-- Panel de Torvis: conversación en vivo, autorización con clic, historial y
-- ajustes. Todo lo que hace lo pide al servicio por "torvis.request".

local ENGINES = { "auto", "piper", "azure" }
local DEVICES = { "cuda", "cpu" }
local VOICES = {
  "es-ES-AlvaroNeural",
  "es-ES-ElviraNeural",
  "es-MX-JorgeNeural",
  "es-MX-DaliaNeural",
  "en-GB-OllieMultilingualNeural",
}
local STATES = {
  offline = "state.offline",
  stopped = "state.offline",
  starting = "state.starting",
  listening = "state.listening",
  thinking = "state.thinking",
  speaking = "state.speaking",
  approval = "state.approval",
}
local TEXT_WIDTH = 380

local tab = "chat"
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }
local history = noctalia.state.get("torvis.history") or {}
local cfg = noctalia.state.get("torvis.config")
local draft = {} -- cambios sin guardar: clave del archivo -> valor
local saving = false
local saveResult = nil
local needsRestart = false
local answeredId = nil -- la autorización que ya se respondió con un clic

local render -- se define abajo; los callbacks la necesitan antes

local function request(payload)
  payload.n = os.clock() .. ":" .. math.random()
  noctalia.state.set("torvis.request", payload)
end

local function tr(key, subst)
  return noctalia.tr(key, subst)
end

-- Valores ------------------------------------------------------------------

local function value(key)
  if draft[key] ~= nil then
    return draft[key]
  end
  if cfg and cfg[key] ~= nil then
    return cfg[key]
  end
  return nil
end

local function indexOf(list, item)
  for i, candidate in ipairs(list) do
    if candidate == item then
      return i - 1 -- ui.select cuenta desde 0
    end
  end
  return 0
end

local function percent(text)
  return tonumber(string.match(tostring(text or ""), "^([+-]?%d+)%%$")) or 0
end

local function signed(number)
  local n = math.floor((tonumber(number) or 0) + 0.5)
  return (n > 0 and "+" or "") .. tostring(n) .. "%"
end

local function contains(list, item)
  for _, candidate in ipairs(list) do
    if candidate == item then
      return true
    end
  end
  return false
end

local function voices()
  local list = table.clone(VOICES)
  local current = value("azure.voice")
  if type(current) == "string" and current ~= "" and not contains(list, current) then
    table.insert(list, current) -- una voz elegida a mano también aparece
  end
  return list
end

local function statusLabel()
  if not snap.connected then
    return tr("state.offline")
  end
  if snap.approval then
    return tr("state.approval")
  end
  if snap.paused and snap.state == "listening" then
    return tr("state.paused")
  end
  return tr(STATES[snap.state] or "state.listening")
end

-- Piezas -------------------------------------------------------------------

local function card(props, children)
  props.gap = props.gap or 8
  props.padding = props.padding or 12
  props.radius = props.radius or 12
  props.fill = props.fill or "surface_container"
  return ui.column(props, children)
end

local function header()
  local children = {
    ui.glyph({ name = "robot", size = 22, color = "primary" }),
    ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = "Torvis", fontSize = 16, fontWeight = "bold" }),
      ui.label({ text = statusLabel(), fontSize = 12, color = "on_surface_variant" }),
    }),
  }
  if snap.connected then
    table.insert(children, ui.button({
      glyph = snap.paused and "player-play" or "player-pause",
      variant = "ghost",
      tooltip = snap.paused and tr("action.resume") or tr("action.pause"),
      onClick = function()
        request({ action = "pause" })
      end,
    }))
  end
  table.insert(children, ui.button({ glyph = "x", variant = "ghost", onClick = function()
    panel.close()
  end }))
  return ui.row({ gap = 10, align = "center" }, children)
end

local function tabs()
  local function tabButton(id, glyph)
    return ui.button({
      text = tr("tab." .. id),
      glyph = glyph,
      variant = tab == id and "primary" or "outline",
      selected = tab == id,
      flexGrow = 1,
      controlSize = "sm",
      onClick = function()
        tab = id
        if id == "settings" then
          request({ action = "config" })
        end
        render()
      end,
    })
  end
  return ui.row({ gap = 8 }, { tabButton("chat", "message-circle"), tabButton("settings", "settings") })
end

local function offlineCard()
  return card({}, {
    ui.label({ text = tr("offline.title"), fontWeight = "bold" }),
    ui.label({ text = tr("offline.body"), color = "on_surface_variant", maxWidth = TEXT_WIDTH }),
    ui.button({ text = tr("action.start"), glyph = "player-play", variant = "primary", onClick = function()
      request({ action = "systemd", verb = "start" })
    end }),
  })
end

local function approvalCard()
  local approval = snap.approval
  local answered = answeredId == approval.id
  local function answer(yes)
    answeredId = approval.id
    request({ action = "approve", id = approval.id, answer = yes })
    render()
  end
  return card({ border = "error", borderWidth = 1 }, {
    ui.row({ gap = 8, align = "center" }, {
      ui.glyph({ name = "alert-triangle", size = 18, color = "error" }),
      ui.label({ text = tr("approval.title"), fontWeight = "bold", color = "error" }),
    }),
    ui.label({ text = approval.summary or "", maxWidth = TEXT_WIDTH }),
    ui.label({ text = tr("approval.hint"), fontSize = 12, color = "on_surface_variant", maxWidth = TEXT_WIDTH }),
    ui.row({ gap = 8 }, {
      ui.button({ text = tr("approval.yes"), glyph = "check", variant = "primary", flexGrow = 1,
        enabled = not answered, onClick = function() answer(true) end }),
      ui.button({ text = tr("approval.no"), glyph = "x", variant = "destructive", flexGrow = 1,
        enabled = not answered, onClick = function() answer(false) end }),
    }),
  })
end

local function nowCard()
  local children = {
    ui.label({ text = tr("now.you", { text = snap.heard }), fontWeight = "medium", maxWidth = TEXT_WIDTH }),
  }
  if snap.answer and snap.answer ~= "" then
    table.insert(children, ui.label({ text = snap.answer, color = "on_surface_variant", maxWidth = TEXT_WIDTH }))
  elseif snap.state == "thinking" then
    table.insert(children, ui.label({ text = tr("state.thinking"), color = "on_surface_variant" }))
  end
  if snap.error then
    table.insert(children, ui.label({ text = snap.error, color = "error", fontSize = 12, maxWidth = TEXT_WIDTH }))
  end
  return card({}, children)
end

local function historyList()
  local rows = {}
  for i = #history, 1, -1 do -- la más reciente arriba
    local entry = history[i]
    if type(entry) == "table" then
      table.insert(rows, ui.column({ key = "h" .. tostring(entry.time) .. "-" .. i, gap = 3, paddingV = 6 }, {
        ui.label({ text = os.date("%d/%m %H:%M", entry.time or 0), fontSize = 11, color = "outline" }),
        ui.label({ text = "› " .. tostring(entry.you or ""), fontWeight = "medium", maxWidth = TEXT_WIDTH }),
        ui.label({ text = tostring(entry.torvis or ""), maxWidth = TEXT_WIDTH, maxLines = 5,
          color = entry.ok == false and "error" or "on_surface_variant" }),
      }))
      table.insert(rows, ui.separator({ color = "outline_variant" }))
    end
  end
  if #rows == 0 then
    rows = { ui.label({ text = tr("history.empty"), color = "on_surface_variant" }) }
  end
  return rows
end

local function chatTab()
  local children = {}
  if not snap.connected then
    table.insert(children, offlineCard())
  else
    if snap.approval then
      table.insert(children, approvalCard())
    end
    if snap.heard and snap.heard ~= "" then
      table.insert(children, nowCard())
    end
  end
  table.insert(children, ui.row({ gap = 8, align = "center" }, {
    ui.label({ text = tr("history.title"), fontWeight = "bold", flexGrow = 1 }),
    ui.button({ glyph = "refresh", variant = "ghost", controlSize = "sm", tooltip = tr("action.refresh"),
      onClick = function()
        request({ action = "history" })
      end }),
  }))
  table.insert(children, ui.scroll({ flexGrow = 1, gap = 2 }, historyList()))
  return ui.column({ gap = 12, flexGrow = 1 }, children)
end

local function field(label, control)
  return ui.column({ gap = 6 }, {
    ui.label({ text = label, fontWeight = "medium", color = "on_surface_variant" }),
    control,
  })
end

local function settingsTab()
  if cfg == nil then
    return ui.label({ text = tr("settings.loading"), color = "on_surface_variant" })
  end
  if cfg.error then
    return card({}, { ui.label({ text = cfg.error, color = "error", maxWidth = TEXT_WIDTH }) })
  end
  local voiceList = voices()
  local rate = percent(value("azure.rate"))
  local pitch = percent(value("azure.pitch"))
  local form = ui.scroll({ flexGrow = 1, gap = 14 }, {
    field(tr("settings.name"), ui.input({ key = "in-name", value = value("name") or "",
      onChange = function(text) draft["name"] = text end })),
    field(tr("settings.browser"), ui.input({ key = "in-browser", value = value("desktop.browser") or "",
      placeholder = "Zen", onChange = function(text) draft["desktop.browser"] = text end })),
    field(tr("settings.engine"), ui.select({ options = ENGINES, selectedIndex = indexOf(ENGINES, value("voice.engine")),
      onChange = function(index)
        draft["voice.engine"] = ENGINES[(tonumber(index) or 0) + 1]
        render()
      end })),
    field(tr("settings.voice"), ui.select({ options = voiceList, selectedIndex = indexOf(voiceList, value("azure.voice")),
      onChange = function(index)
        draft["azure.voice"] = voiceList[(tonumber(index) or 0) + 1]
        render()
      end })),
    field(tr("settings.rate", { value = signed(rate) }), ui.slider({ min = -30, max = 30, step = 1, value = rate,
      onChange = function(number)
        draft["azure.rate"] = signed(number)
        render()
      end })),
    field(tr("settings.pitch", { value = signed(pitch) }), ui.slider({ min = -30, max = 30, step = 1, value = pitch,
      onChange = function(number)
        draft["azure.pitch"] = signed(number)
        render()
      end })),
    field(tr("settings.whisper"), ui.select({ options = DEVICES, selectedIndex = indexOf(DEVICES, value("whisper.device")),
      onChange = function(index)
        draft["whisper.device"] = DEVICES[(tonumber(index) or 0) + 1]
        render()
      end })),
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("settings.history"), flexGrow = 1 }),
      ui.toggle({ checked = value("history.enabled") ~= false, onChange = function(checked)
        draft["history.enabled"] = checked == "true"
        render()
      end }),
    }),
    ui.label({ text = cfg.azure_key_set and tr("settings.key_set") or tr("settings.key_missing"),
      fontSize = 12, color = cfg.azure_key_set and "on_surface_variant" or "error", maxWidth = TEXT_WIDTH }),
  })

  local footer = {}
  if saveResult and not saveResult.ok then
    table.insert(footer, ui.label({ text = saveResult.error or tr("settings.failed"), color = "error",
      fontSize = 12, maxWidth = TEXT_WIDTH }))
  elseif needsRestart then
    table.insert(footer, ui.label({ text = tr("settings.restart_hint"), fontSize = 12,
      color = "on_surface_variant", maxWidth = TEXT_WIDTH }))
  end
  local buttons = {
    ui.button({ text = saving and tr("settings.saving") or tr("action.save"), glyph = "device-floppy",
      variant = "primary", flexGrow = 1, enabled = not saving and next(draft) ~= nil,
      onClick = function()
        local changes = {}
        for key, item in pairs(draft) do
          table.insert(changes, { key = key, value = type(item) == "boolean" and tostring(item) or item })
        end
        saving = true
        saveResult = nil
        request({ action = "save", changes = changes })
        render()
      end }),
  }
  if needsRestart then
    table.insert(buttons, ui.button({ text = tr("action.restart"), glyph = "reload", variant = "outline", flexGrow = 1,
      onClick = function()
        needsRestart = false
        request({ action = "systemd", verb = "restart" })
        render()
      end }))
  end
  table.insert(footer, ui.row({ gap = 8 }, buttons))
  return ui.column({ gap = 12, flexGrow = 1 }, { form, ui.column({ gap = 8 }, footer) })
end

render = function()
  panel.render(ui.column({ gap = 14, flexGrow = 1 }, {
    header(),
    tabs(),
    tab == "chat" and chatTab() or settingsTab(),
  }))
end

-- Estado que publica el servicio -------------------------------------------

noctalia.state.watch("torvis.snap", function(next)
  if type(next) == "table" then
    snap = next
    if not snap.approval then
      answeredId = nil
    end
    render()
  end
end)

noctalia.state.watch("torvis.history", function(next)
  if type(next) == "table" then
    history = next
    render()
  end
end)

noctalia.state.watch("torvis.config", function(next)
  if type(next) == "table" then
    cfg = next
    render()
  end
end)

noctalia.state.watch("torvis.result", function(result)
  if type(result) == "table" and result.action == "save" then
    saving = false
    saveResult = result
    if result.ok then
      draft = {}
      needsRestart = true
    end
    render()
  end
end)

function onOpen(_context)
  -- Una sola petición: dos seguidas sobre la misma clave podrían fundirse.
  request({ action = "refresh" })
  render()
end

-- `noctalia msg plugin tomyjc/torvis:panel all tab settings` cambia de pestaña.
-- Solo navegación: aprobar no está disponible por IPC.
function onIpc(event, payload)
  if event == "tab" and (payload == "chat" or payload == "settings") then
    tab = payload
    if payload == "settings" then
      request({ action = "config" })
    end
    render()
  end
end
