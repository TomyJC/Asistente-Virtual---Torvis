--!nonstrict
-- Interfaz de Noctalia. La configuración y las acciones pertenecen al núcleo
-- de Torvis; este panel solo presenta datos y envía peticiones al servicio.

local ENGINES = { "auto", "piper", "azure" }
local DEVICES = { "cuda", "cpu" }
local SECTIONS = { "personal", "voice", "listen", "agent", "mail", "privacy" }
local TEXT_WIDTH = 364
local tab = "home"
local section = "personal"
local search = ""
local snap = noctalia.state.get("torvis.snap") or { connected = false, state = "offline" }
local history = noctalia.state.get("torvis.history") or {}
local cfg = noctalia.state.get("torvis.config")
local draft = {}
local options = noctalia.state.get("torvis.options")
local mail = noctalia.state.get("torvis.mail")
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
local render

local function request(payload)
  payload.n = os.clock() .. ":" .. math.random()
  noctalia.state.set("torvis.request", payload)
end

local function tr(key, subst)
  return noctalia.tr(key, subst)
end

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

local function card(props, children)
  props.gap = props.gap or 8
  props.padding = props.padding or 12
  props.radius = props.radius or 12
  props.fill = props.fill or "surface_container"
  return ui.column(props, children)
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

local function header()
  local look = current()
  return ui.row({ gap = 10, align = "center" }, {
    card({ padding = 10 }, { ui.glyph({ name = look.glyph, size = 24, color = look.color }) }),
    ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = tr("app.name"), fontSize = 18, fontWeight = "bold" }),
      ui.label({ text = tr(look.text), fontSize = 12, color = look.color }),
    }),
    ui.button({ glyph = snap.paused and "player-play" or "player-pause", variant = "ghost",
      enabled = snap.connected, tooltip = snap.paused and tr("action.resume") or tr("action.pause"),
      onClick = function() request({ action = "pause" }) end }),
    ui.button({ glyph = "x", variant = "ghost", tooltip = tr("action.close"),
      onClick = function() panel.close() end }),
  })
end

local function tabs()
  local buttons = {}
  for _, item in ipairs({ { "home", "robot" }, { "chat", "message-circle" }, { "settings", "settings" } }) do
    local id = item[1]
    table.insert(buttons, ui.button({ text = tr("tab." .. id), glyph = item[2],
      variant = tab == id and "primary" or "ghost", selected = tab == id,
      flexGrow = 1, controlSize = "sm", onClick = function()
        tab = id
        if id == "settings" then request({ action = "config" }) end
        render()
      end }))
  end
  return ui.row({ gap = 4 }, buttons)
end

-- Lo que se va a hacer, tal cual: la orden, el cambio del archivo o la
-- dirección. compact recorta para la tarjeta de Inicio; el detalle completo
-- está en Conversación. Sin vista (un Torvis antiguo), solo el resumen.
local CODE_FONT = "monospace"

local function codeBlock(text, lines)
  return ui.column({ fill = "surface", radius = 8, padding = 8 }, {
    ui.label({ text = text, fontFamily = CODE_FONT, fontSize = 12, maxWidth = TEXT_WIDTH - 24, maxLines = lines }),
  })
end

local function approvalBody(approval, compact)
  local view = approval.view
  if type(view) ~= "table" or not view.title then
    return { ui.label({ text = approval.summary or "", maxWidth = TEXT_WIDTH, maxLines = compact and 3 or nil }) }
  end
  local lines = compact and 4 or nil
  local rows = {
    ui.row({ gap = 8, align = "center" }, {
      ui.glyph({ name = view.glyph or "tool", size = 18, color = "primary" }),
      ui.label({ text = view.title, fontWeight = "bold", maxWidth = TEXT_WIDTH - 30 }),
    }),
  }
  if view.purpose and view.purpose ~= "" then
    table.insert(rows, ui.label({ text = view.purpose, maxWidth = TEXT_WIDTH, maxLines = compact and 2 or nil }))
  end
  if view.path then table.insert(rows, note(view.path)) end
  if view.code and view.code ~= "" then table.insert(rows, codeBlock(view.code, lines)) end
  if view.removes then
    table.insert(rows, note(tr("approval.removes")))
    table.insert(rows, codeBlock(view.removes ~= "" and view.removes or tr("approval.nothing"), lines))
    table.insert(rows, note(tr("approval.adds")))
    table.insert(rows, codeBlock(view.adds ~= "" and view.adds or tr("approval.nothing"), lines))
  end
  if view.detail and view.detail ~= "" then
    table.insert(rows, ui.label({ text = view.detail, maxWidth = TEXT_WIDTH, maxLines = lines }))
  end
  for _, risk in ipairs(view.risks or {}) do
    table.insert(rows, ui.row({ gap = 6, align = "center" }, {
      ui.glyph({ name = "alert-triangle", size = 14, color = "error" }),
      ui.label({ text = risk, color = "error", fontSize = 12, maxWidth = TEXT_WIDTH - 24 }),
    }))
  end
  return rows
end

local function approvalCard()
  local approval = snap.approval
  local answered = answeredId == approval.id
  local function answer(yes)
    answeredId = approval.id
    request({ action = "approve", id = approval.id, answer = yes })
    render()
  end
  local children = { ui.label({ text = tr("approval.title"), fontWeight = "bold", color = "error" }) }
  for _, row in ipairs(approvalBody(approval, true)) do table.insert(children, row) end
  table.insert(children,
    ui.row({ gap = 8 }, {
      ui.button({ text = tr("approval.no"), variant = "outline", flexGrow = 1,
        enabled = not answered, onClick = function() answer(false) end }),
      ui.button({ text = tr("approval.yes"), variant = "primary", flexGrow = 1,
        enabled = not answered, onClick = function() answer(true) end }),
      ui.button({ glyph = "message-circle", variant = "ghost", tooltip = tr("approval.details"),
        onClick = function() tab = "chat"; render() end }),
    }))
  return card({ border = "error", borderWidth = 1 }, children)
end

local function shortcut(id, glyph, detail)
  return card({ flexGrow = 1 }, {
    ui.row({ gap = 6, align = "center" }, {
      ui.glyph({ name = glyph, size = 18, color = "primary" }),
      ui.label({ text = tr("section." .. id), fontWeight = "bold" }),
    }),
    ui.label({ text = detail, fontSize = 12, maxWidth = 156, maxLines = 2, color = "on_surface_variant" }),
    ui.button({ text = tr("action.configure"), variant = "ghost", controlSize = "sm",
      onClick = function() openSettings(id) end }),
  })
end

local function homeTab()
  local look = current()
  local children = {
    card({ fill = "primary_container", padding = 16 }, {
      ui.label({ text = tr("home.title"), fontSize = 20, fontWeight = "bold", color = "on_primary_container" }),
      ui.label({ text = tr("home.body"), color = "on_primary_container", maxWidth = TEXT_WIDTH - 8 }),
      ui.button({ text = not snap.connected and tr("action.start")
          or (snap.paused and tr("action.resume") or tr("action.pause")),
        glyph = (not snap.connected or snap.paused) and "player-play" or "player-pause",
        variant = "primary", onClick = function()
          request(not snap.connected and { action = "systemd", verb = "start" } or { action = "pause" })
        end }),
    }),
    note(tr("home.hint." .. (look == LOOKS.offline and "offline" or (snap.paused and "paused" or "ready")))),
  }
  if cfg and not cfg.error then
    table.insert(children, ui.row({ gap = 8 }, {
      shortcut("voice", "volume", tr("engine." .. tostring(cfg["voice.engine"]))),
      shortcut("listen", "microphone", tostring(cfg["whisper.model"]) .. " · " .. tostring(cfg["whisper.device"])),
    }))
    table.insert(children, ui.row({ gap = 8 }, {
      shortcut("agent", "brain", tostring(cfg.model)),
      shortcut("mail", "message-circle", tr(#(cfg["mail.domains"] or {}) > 0 and "home.mail_configured" or "home.mail_setup")),
    }))
  else
    table.insert(children, note(cfg and cfg.error or tr("settings.loading")))
  end
  table.insert(children, ui.label({ text = tr("home.try"), fontWeight = "bold" }))
  table.insert(children, card({}, {
    note(tr("home.example.desktop")), note(tr("home.example.files")),
    note(tr("home.example.memory")), note(tr("home.example.session")),
  }))
  table.insert(children, ui.button({ text = tr("home.privacy"), variant = "ghost",
    onClick = function() openSettings("privacy") end }))
  return ui.scroll({ flexGrow = 1, gap = 10 }, children)
end

local function message(who, text, own, failed)
  return card({ fill = own and "primary_container" or "surface_container",
    border = failed and "error" or "outline_variant", borderWidth = failed and 1 or 0 }, {
    ui.label({ text = who, fontSize = 11, fontWeight = "bold",
      color = own and "on_primary_container" or "primary" }),
    ui.label({ text = text, maxWidth = TEXT_WIDTH,
      color = failed and "error" or (own and "on_primary_container" or "on_surface") }),
  })
end

local function chatTab()
  local rows = {}
  if snap.approval then
    local detail = { ui.label({ text = tr("approval.details"), fontWeight = "bold" }) }
    for _, row in ipairs(approvalBody(snap.approval, false)) do table.insert(detail, row) end
    table.insert(detail, note(tr("approval.hint")))
    table.insert(rows, card({ border = "error", borderWidth = 1 }, detail))
  end
  if snap.connected and snap.heard and snap.heard ~= "" then
    table.insert(rows, ui.label({ text = tr("chat.current"), fontWeight = "bold" }))
    table.insert(rows, message(tr("chat.you"), snap.heard, true, false))
    if snap.answer and snap.answer ~= "" then
      table.insert(rows, message(tr("app.name"), snap.answer, false, false))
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
  local lastDay = nil
  for i = #history, 1, -1 do
    local entry = history[i]
    if type(entry) == "table" then
      local content = tostring(entry.you or "") .. " " .. tostring(entry.torvis or "")
      if search == "" or string.find(string.lower(content), string.lower(search), 1, true) then
        count = count + 1
        local day = os.date("%d/%m/%Y", entry.time or 0)
        if lastDay ~= day then
          table.insert(rows, note(day))
          lastDay = day
        end
        table.insert(rows, message(tr("chat.you") .. " · " .. os.date("%H:%M", entry.time or 0),
          tostring(entry.you or ""), true, false))
        table.insert(rows, message(tr("app.name"), tostring(entry.torvis or ""), false, entry.ok == false))
      end
    end
  end
  if count == 0 then table.insert(rows, note(tr(search == "" and "history.empty" or "history.no_results"))) end
  return ui.column({ gap = 8, flexGrow = 1 }, {
    ui.input({ key = "history-search", value = search, placeholder = tr("history.search"),
      onChange = function(text) search = text; render() end }),
    ui.scroll({ flexGrow = 1, gap = 8 }, rows),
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
  return field(key, label, ui.input({ key = "in-" .. key .. "-" .. inputRevision, value = textValue(value(key)),
    placeholder = placeholder or "", onChange = function(text) change(key, text) end }))
end

local function selectField(key, label, options, labels)
  return field(key, label, ui.select({ key = "select-" .. key, options = labels or options, selectedIndex = indexOf(options, value(key)),
    onChange = function(index) change(key, options[(tonumber(index) or 0) + 1]) end }))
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

-- Correo: estado de la sesión de Google, con qué cuenta, y conectar o
-- desconectar. Conectar abre el navegador; al volver, «Actualizar».
local MAIL_LOOKS = {
  connected = { glyph = "circle-check", color = "primary", text = "mail.connected" },
  expired = { glyph = "alert-triangle", color = "error", text = "mail.expired" },
  disconnected = { glyph = "plug-connected-x", color = "on_surface_variant", text = "mail.disconnected" },
  unknown = { glyph = "help-circle", color = "on_surface_variant", text = "mail.unknown" },
}

local function mailCard()
  local children = { ui.label({ text = tr("settings.mail_connect"), fontWeight = "bold" }) }
  if not mail then
    table.insert(children, note(tr("settings.loading")))
    return card({}, children)
  end
  if mail.error or mail.available == false then
    table.insert(children, note(tr(mail.error and "notify.failed" or "mail.missing")))
    return card({}, children)
  end
  local look = MAIL_LOOKS[mail.state] or MAIL_LOOKS.unknown
  table.insert(children, ui.row({ gap = 8, align = "center" }, {
    ui.glyph({ name = look.glyph, size = 18, color = look.color }),
    ui.label({ text = tr(look.text), color = look.color, maxWidth = TEXT_WIDTH - 30 }),
  }))
  if mail.account then table.insert(children, note(tr("mail.account", { account = mail.account }))) end
  if mail.state == "expired" then table.insert(children, note(tr("mail.expired_hint"))) end
  if mail.login == "en curso" then table.insert(children, note(tr("mail.login_pending"))) end
  if mail.error then table.insert(children, ui.label({ text = mail.error, color = "error", maxWidth = TEXT_WIDTH })) end
  local buttons = {}
  if mail.state ~= "connected" then
    table.insert(buttons, ui.button({ text = tr(mail.state == "expired" and "mail.reconnect" or "mail.connect"),
      glyph = "login", variant = "primary", flexGrow = 1,
      onClick = function() request({ action = "mail_login" }) end }))
  else
    table.insert(buttons, ui.button({ text = tr("mail.disconnect"), glyph = "logout", variant = "outline", flexGrow = 1,
      onClick = function() request({ action = "mail_logout" }) end }))
  end
  table.insert(buttons, ui.button({ glyph = "refresh", variant = "ghost", tooltip = tr("mail.refresh"),
    onClick = function() request({ action = "mail_status" }) end }))
  table.insert(children, ui.row({ gap = 8 }, buttons))
  table.insert(children, note(tr("mail.privacy")))
  return card({}, children)
end

-- Huella de voz: estado, botón para configurarla y cuánto se exige.
local function voiceprintCard()
  local status = options and options.voiceprint or {}
  local children = { ui.label({ text = tr("settings.voiceprint"), fontWeight = "bold" }) }
  if not status.available then
    table.insert(children, note(tr("settings.voiceprint_missing")))
    return card({}, children)
  end
  table.insert(children, note(tr(status.configured and "settings.voiceprint_ready" or "settings.voiceprint_none")))
  table.insert(children, ui.button({
    text = tr(status.configured and "action.voiceprint_redo" or "action.voiceprint_setup"),
    glyph = "fingerprint", variant = "outline",
    onClick = function() request({ action = "enroll" }) end }))
  if status.configured then
    table.insert(children, ui.button({ text = tr("action.voiceprint_add"), glyph = "map-pin", variant = "ghost",
      onClick = function() request({ action = "enroll", mode = "add" }) end }))
  end
  table.insert(children, note(tr("settings.voiceprint_how")))
  if status.configured then table.insert(children, note(tr("settings.voiceprint_positions"))) end
  table.insert(children, ui.row({ gap = 8, align = "center" }, {
    ui.label({ text = tr("settings.voiceprint_use"), flexGrow = 1 }),
    ui.toggle({ checked = value("audio.voiceprint") ~= false, onChange = function(checked)
      change("audio.voiceprint", checked == true or checked == "true")
    end }),
  }))
  table.insert(children, selectField("audio.voiceprint_strictness", "settings.voiceprint_strictness",
    { "baja", "media", "alta" }, { tr("strictness.low"), tr("strictness.medium"), tr("strictness.high") }))
  table.insert(children, note(tr("settings.voiceprint_strictness_hint")))
  return card({}, children)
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

local function detectionNote(group)
  if not options then return note(tr("discovery.loading")) end
  if options.error or not options[group] or options[group].status ~= "ok" then
    return note(tr("discovery.unavailable"))
  end
  if #options[group].items == 0 then return note(tr("discovery.empty")) end
  return note(tr(group == "browsers" and "settings.browser_hint" or "settings.microphone_hint"))
end

local function settingsFields()
  if section == "personal" then
    return moreFields({
      input("name", "settings.name"),
      choiceField("desktop.browser", "settings.browser", options and options.browsers and options.browsers.items,
        "choice.system"), detectionNote("browsers"),
    }, {
      input("desktop.system", "settings.system"),
      input("desktop.apps", "settings.apps"), note(tr("settings.apps_hint")),
    })
  elseif section == "voice" then
    local engine = value("voice.engine")
    local rows = {
      selectField("voice.engine", "settings.engine", ENGINES,
        { tr("engine.auto"), tr("engine.piper"), tr("engine.azure") }),
      note(tr("settings.engine_hint")),
    }
    if engine ~= "azure" then
      table.insert(rows, choiceField("voice.piper_model", "settings.piper", options and options.piper))
    end
    if engine ~= "piper" then
      table.insert(rows, choiceField("azure.voice", "settings.voice", options and options.azure_voices))
      table.insert(rows, note(tr("settings.voices_suggested")))
      table.insert(rows, percentSlider("azure.rate", "settings.rate_label"))
      table.insert(rows, percentSlider("azure.pitch", "settings.pitch_label"))
      table.insert(rows, note(tr(cfg.azure_key_set and "settings.key_set" or "settings.key_missing")))
    end
    table.insert(rows, ui.button({ text = tr(previewing and "voice.testing" or "voice.test"),
      glyph = "volume", variant = "outline", enabled = not previewing and not snap.approval
        and snap.state ~= "thinking" and snap.state ~= "speaking",
      onClick = function()
        local changes = {}
        for _, key in ipairs({ "voice.engine", "voice.piper_model", "azure.voice", "azure.region",
            "azure.language", "azure.rate", "azure.pitch" }) do
          changes[key] = textValue(value(key))
        end
        previewing = true
        previewResult = nil
        request({ action = "preview", changes = changes })
        render()
      end }))
    table.insert(rows, note(tr("voice.test_hint")))
    if previewResult then
      table.insert(rows, note(previewResult.ok and tr("voice.test_done") or previewResult.error or tr("notify.failed")))
    end
    local extra = { input("azure.region", "settings.region"), input("azure.language", "settings.language") }
    if engine == "azure" then
      table.insert(extra, choiceField("voice.piper_model", "settings.piper", options and options.piper))
    end
    return moreFields(rows, extra)
  elseif section == "listen" then
    return moreFields({
      choiceField("audio.device", "settings.microphone", options and options.microphones and options.microphones.items,
        "choice.system"), detectionNote("microphones"),
      choiceField("whisper.model", "settings.whisper_model", {
        { value = "base", label = tr("whisper.light") },
        { value = "small", label = tr("whisper.balanced") },
        { value = "medium", label = tr("whisper.precise") },
      }), note(tr("settings.whisper_hint")),
      input("audio.conversation", "settings.conversation"), note(tr("settings.conversation_hint")),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.quick"), flexGrow = 1 }),
        ui.toggle({ checked = value("quick.enabled") ~= false, onChange = function(checked)
          change("quick.enabled", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.quick_hint")),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.echo"), flexGrow = 1 }),
        ui.toggle({ checked = value("audio.echo_cancel") ~= false, onChange = function(checked)
          change("audio.echo_cancel", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.echo_hint")),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.vad"), flexGrow = 1 }),
        ui.toggle({ checked = value("audio.vad") ~= false, onChange = function(checked)
          change("audio.vad", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.vad_hint")),
      ui.row({ gap = 8, align = "center" }, {
        ui.label({ text = tr("settings.duck"), flexGrow = 1 }),
        ui.toggle({ checked = value("audio.duck") ~= false, onChange = function(checked)
          change("audio.duck", checked == true or checked == "true")
        end }),
      }),
      note(tr("settings.duck_hint")),
      voiceprintCard(),
    }, {
      input("audio.silence", "settings.silence"), note(tr("settings.silence_hint")),
      input("audio.threshold", "settings.threshold"), note(tr("settings.threshold_hint")),
      selectField("whisper.device", "settings.whisper", DEVICES, { tr("device.cuda"), tr("device.cpu") }),
    })
  elseif section == "agent" then
    return {
      input("model", "settings.model"), input("workdir", "settings.workdir"),
      input("timeout", "settings.timeout"), note(tr("settings.agent_hint")),
    }
  elseif section == "mail" then
    return {
      note(tr("settings.mail_hint")), input("mail.domains", "settings.domains"),
      note(tr("settings.domains_hint")),
      mailCard(),
    }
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

local function settingsTab()
  if not cfg then return note(tr("settings.loading")) end
  if cfg.error then return note(cfg.error) end
  local sections = {}
  for _, id in ipairs(SECTIONS) do table.insert(sections, tr("section." .. id)) end
  local form = {
    ui.select({ key = "settings-section", options = sections, selectedIndex = indexOf(SECTIONS, section),
      onChange = function(index) section = SECTIONS[(tonumber(index) or 0) + 1]; render() end }),
    ui.row({ align = "center", gap = 6 }, {
      ui.label({ text = tr("settings.apply_hint"), fontSize = 12, flexGrow = 1, color = "on_surface_variant" }),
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
    table.insert(footer, ui.button({ text = tr("action.restart"), variant = "outline", enabled = not saving,
      onClick = function() request({ action = "systemd", verb = "restart" }) end }))
  end
  local count = 0
  for _ in pairs(draft) do count = count + 1 end
  if count > 0 then table.insert(footer, note(tr("settings.pending", { count = tostring(count) }))) end
  table.insert(footer, ui.row({ gap = 8 }, {
    ui.button({ text = tr("action.discard"), variant = "ghost", flexGrow = 1, enabled = not saving and count > 0,
      onClick = function()
        draft = {}; custom = {}; saveResult = nil; previewResult = nil
        inputRevision = inputRevision + 1
        render()
      end }),
    ui.button({ text = saving and tr("settings.saving") or tr("action.save"), glyph = "device-floppy",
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
  table.insert(form, saving and note(tr("settings.saving")) or ui.scroll({ flexGrow = 1, gap = 14 }, settingsFields()))
  table.insert(form, ui.column({ gap = 6 }, footer))
  return ui.column({ flexGrow = 1, gap = 10 }, form)
end

render = function()
  local children = { header(), tabs() }
  -- La autorización sigue visible aunque se estén editando los ajustes.
  if snap.connected and snap.approval then table.insert(children, approvalCard()) end
  if actionError then
    table.insert(children, ui.label({ text = actionError, color = "error", maxLines = 2, maxWidth = TEXT_WIDTH }))
  end
  table.insert(children, tab == "home" and homeTab() or (tab == "chat" and chatTab() or settingsTab()))
  panel.render(ui.column({ gap = 12, flexGrow = 1 }, children))
end

noctalia.state.watch("torvis.snap", function(next)
  if type(next) == "table" then
    snap = next
    if not snap.approval then answeredId = nil end
    render()
  end
end)

noctalia.state.watch("torvis.history", function(next)
  if type(next) == "table" then history = next; render() end
end)

noctalia.state.watch("torvis.config", function(next)
  if type(next) == "table" then
    cfg = next
    inputRevision = inputRevision + 1
    render()
  end
end)

noctalia.state.watch("torvis.options", function(next)
  if type(next) == "table" then options = next; render() end
end)

noctalia.state.watch("torvis.mail", function(next)
  if type(next) == "table" then mail = next; render() end
end)

noctalia.state.watch("torvis.result", function(result)
  if type(result) ~= "table" then return end
  if result.action == "preview" then
    previewing = false
    previewResult = result
  elseif result.action == "save" then
    saving = false
    saveResult = result
    -- Un guardado parcial también puede requerir reinicio; el borrador se
    -- conserva ante errores para corregirlo y volver a intentarlo.
    needsRestart = true
    if result.ok then draft = {}; inputRevision = inputRevision + 1 end
  else
    actionError = not result.ok and (result.error or tr("notify.failed")) or nil
    if result.action == "approve" and not result.ok then answeredId = nil end
    if result.action == "systemd" and result.ok then needsRestart = false end
  end
  render()
end)

function onOpen(_context)
  request({ action = "refresh" })
  render()
end

-- Solo navegación. Ninguna orden o aprobación se ofrece por IPC.
function onIpc(event, payload)
  if event == "tab" and (payload == "home" or payload == "chat" or payload == "settings") then
    tab = payload
    if payload == "settings" then request({ action = "config" }) end
    render()
  end
end
