"""La IA en la ventana, sin Qt: el modelo en uso, el buscador de modelos y las
formas de conectar cada servicio. Los mismos servicios que el panel de Noctalia.

Las claves nunca pasan por aquí: van directas a la orden que las guarda o se entra en
el navegador, y solo llega si cada servicio está conectado.
"""
import re

CLOUD = ("claude-menu", "openai-menu", "gemini-menu", "copilot", "grok-menu", "openrouter-menu", "groq", "mistral",
         "deepseek", "compatible")
# Los servicios con varias formas de entrar; la primera es la recomendada.
MENUS = {
    "claude-menu": ("claude", "claude-consola", "anthropic"),
    "openai-menu": ("chatgpt", "codex", "codex-codigo", "openai"),
    "gemini-menu": ("antigravity", "gemini"),
    "grok-menu": ("grok", "xai"),
    "openrouter-menu": ("openrouter-cuenta", "openrouter"),
}
# Se entra en el navegador: forma de entrar → servicio que queda conectado.
ACCOUNT = {"chatgpt": "chatgpt", "codex": "codex", "codex-codigo": "codex", "antigravity": "antigravity",
           "copilot": "copilot", "grok": "grok", "openrouter-cuenta": "openrouter"}
CHATGPT = ("chatgpt", "codex")                                  # gastan el plan de ChatGPT
SEARCHES = ("chatgpt", "codex", "antigravity", "anthropic")     # traen su buscador
OWN_LOGIN = ("claude", "claude-consola")                        # entra Claude Code, en su terminal
CLAUDE = {"sonnet": "Claude Sonnet", "opus": "Claude Opus", "haiku": "Claude Haiku"}
NAMES = {
    "claude": "Claude", "claude-menu": "Claude", "claude-consola": "Claude", "anthropic": "Claude (API)",
    "ollama": "Ollama", "openrouter": "OpenRouter", "groq": "Groq", "openai": "OpenAI", "tavily": "Tavily",
    "chatgpt": "ChatGPT", "codex": "ChatGPT (Codex)", "codex-codigo": "ChatGPT (Codex)",
    "openai-menu": "ChatGPT (OpenAI)", "gemini": "Google Gemini", "gemini-menu": "Google Gemini",
    "openrouter-menu": "OpenRouter", "openrouter-cuenta": "OpenRouter", "mistral": "Mistral", "deepseek": "DeepSeek",
    "xai": "xAI (Grok)", "copilot": "GitHub Copilot", "grok": "Grok", "grok-menu": "Grok (xAI)"}
ABOUT = {
    "claude-menu": "claude_menu", "anthropic": "anthropic", "claude": "claude", "claude-consola": "claude_console",
    "chatgpt": "chatgpt", "codex": "codex", "codex-codigo": "codex_code", "openai-menu": "openai_menu",
    "gemini-menu": "gemini_menu", "openrouter-menu": "openrouter", "copilot": "copilot", "grok": "grok",
    "grok-menu": "grok_menu", "antigravity": "google", "openrouter-cuenta": "openrouter_account", "openrouter": "key",
    "groq": "groq", "gemini": "gemini", "mistral": "key", "deepseek": "key", "xai": "key", "openai": "openai",
    "compatible": "compatible"}
WAYS = {"claude": "claude", "claude-consola": "claude_console", "chatgpt": "chatgpt", "codex": "codex",
        "codex-codigo": "codex_code", "antigravity": "google", "grok": "grok", "openrouter-cuenta": "openrouter"}
EXAMPLE = "ollama pull qwen3.5:4b"
PAGE, RESULTS = 5, 15       # modelos de cada servicio a la vista y resultados al buscar


def nombre(provider, t):
    if provider == "compatible":
        return t("engine.compatible")
    if provider == "antigravity":
        return t("engine.google_account")
    return NAMES.get(provider, provider)


def en_uso(config):
    """(servicio, modelo)."""
    if config.get("motor.tipo") != "abierto":
        return "claude", str(config.get("model") or "")
    return str(config.get("motor.proveedor") or "ollama"), str(config.get("motor.modelo") or "")


def elegir(provider, model):
    if provider == "claude":
        return {"motor.tipo": "claude", "model": model}
    return {"motor.tipo": "abierto", "motor.proveedor": provider, "motor.modelo": model}


def conectado(provider, config):
    if provider in MENUS:
        return any(conectado(ACCOUNT.get(way, way), config) for way in MENUS[provider])
    if provider == "compatible":
        return bool(config.get("motor.direccion"))
    if provider == "claude":
        return (config.get("engine_programs") or {}).get("claude") is True \
            and config.get("engine_claude_session") is not False
    return config.get(f"engine_key_{provider}_set") is True


def para_terminal(order):
    """«torvis --conectar spotify» → lo que entiende --en-terminal, o None si no es una de esas órdenes."""
    words = str(order).split()
    if words == ["torvis", "--conectar", "spotify"]:
        return ["spotify"]
    if words == ["torvis", "md", "login"]:
        return ["moodle"]
    if len(words) == 4 and words[:2] == ["torvis", "--mcp-secreto"]:
        return ["mcp", *words[2:]]
    return None


def resumen(config, draft, t):
    """La cabecera de Asistente: la IA en uso y lo que implica."""
    provider, model = en_uso(config)
    name = nombre(provider, t)
    mode = config.get("motor.permisos")
    hint = {"automatico": "engine.automatic_hint", "sin_preguntar": "engine.never_ask_hint"}
    return {"proveedor": provider, "servicio": name, "claude": provider == "claude", "local": provider == "ollama",
            "modelo": (CLAUDE.get(model, model) if provider == "claude" else model) or t("engine.none"),
            "editada": bool({"motor.tipo", "motor.proveedor", "motor.modelo", "model"} & set(draft)),
            "automatico": mode == "automatico", "sin_preguntar": mode == "sin_preguntar",
            "permisos": t(hint.get(mode, "engine.permissions_hint")),
            "nube": t("engine.cloud_hint", name=name), "chatgpt": provider in CHATGPT,
            "busca_sola": provider in SEARCHES, **buscador(config, t)}


def buscador(config, t):
    """Con qué buscan las IA que no traen buscador: Tavily si se conectó; si no, el navegador con su extensión."""
    tavily = conectado("tavily", config)
    browser = (config.get("navegador") or {}).get("preparada") is True
    return {"tavily": tavily, "falta_buscador": not tavily and not browser,
            "buscador": t("engine.search_on" if tavily else "engine.search_browser" if browser
                          else "engine.search_missing")}


# --- elegir modelo

def _modelo(provider, item, config, data, t, con_servicio=False):
    value = item["value"]
    detail = t("engine.free") if item.get("gratis") else str(item.get("detalle") or "")
    if con_servicio:
        detail = " · ".join(filter(None, (nombre(provider, t), detail)))
    return {"tipo": "modelo", "proveedor": provider, "valor": value, "texto": str(item.get("label") or value),
            "detalle": detail, "gratis": bool(item.get("gratis")), "usado": en_uso(config) == (provider, value),
            "favorito": f"{provider}/{value}" in (data.get("favoritos") or []),
            # Claude admite nombres fuera de lo que Torvis guarda como favorito.
            "favoritable": bool(re.fullmatch(r"[\w.:/@-]+", value, re.A))}


def _titulo(text):
    return {"tipo": "titulo", "texto": text}


def _nota(text):
    return {"tipo": "nota", "texto": text}


def _error(text):
    return {"tipo": "error", "texto": str(text)}


def modelos(data, config, t, query="", only="", shown=None):
    """Las filas del selector: favoritos, recientes y un grupo por servicio,
    o lo que coincida con la búsqueda."""
    if data is None:
        return [_nota(t("discovery.loading"))]
    if not data.get("ok"):
        return [_error(data.get("error") or t("notify.failed"))]
    groups = [g for g in data.get("grupos") or [] if not only or g["id"] == only]
    if query.strip():
        return _buscar(groups, data, config, t, query.strip())
    rows, skip, shown = [], set(), shown or {}
    by_id = {f"{g['id']}/{item['value']}": (g["id"], item) for g in groups for item in g.get("modelos") or []}
    if not only:
        for key, title in (("favoritos", "engine.favorites"), ("recientes", "engine.recent")):
            found = [i for i in dict.fromkeys(data.get(key) or []) if i in by_id and i not in skip]
            if found:
                rows.append(_titulo(t(title)))
                rows += [_modelo(*by_id[i], config, data, t, con_servicio=True) for i in found]
                skip.update(found)
    used = en_uso(config)[0]
    for group in groups:
        gid, models, error = group["id"], group.get("modelos") or [], group.get("error")
        rest = [item for item in models if f"{gid}/{item['value']}" not in skip]
        # Ollama apagado o sin instalar no estorba, salvo que sea la IA en uso.
        if gid == "ollama" and used != "ollama" and error or not (rest or error or gid == "ollama"):
            continue
        rows.append(_titulo(nombre(gid, t)))
        if error:
            rows.append(_error(error))
        elif gid == "ollama" and not models:
            rows += [_nota(t("engine.no_models")), {"tipo": "copiar", "texto": EXAMPLE},
                     {"tipo": "preparar", "texto": t("engine.prepare_ollama")}]
        limit = shown.get(gid) or (RESULTS if only else PAGE)
        rows += [_modelo(gid, item, config, data, t) for item in rest[:limit]]
        if len(rest) > limit:
            rows.append({"tipo": "mas", "proveedor": gid, "hasta": limit + RESULTS,
                         "texto": t("engine.more", count=len(rest) - limit)})
    return rows


def _buscar(groups, data, config, t, query):
    """Todas las palabras, en cualquier orden, en el nombre o en el servicio."""
    words, found = query.lower().split(), []
    for group in groups:
        for item in group.get("modelos") or []:
            text = " ".join((nombre(group["id"], t), str(item.get("label") or ""), item["value"],
                             t("engine.free") if item.get("gratis") else "")).lower()
            if all(word in text for word in words):
                found.append((group["id"], item))
    rows = [_modelo(gid, item, config, data, t, con_servicio=True) for gid, item in found[:RESULTS]]
    if len(found) > RESULTS:
        rows.append(_nota(t("engine.more_results", count=len(found) - RESULTS)))
    if not found:
        rows.append(_nota(t("engine.no_match")))
        # Claude Code y un servicio propio aceptan modelos que no están en la lista.
        for provider, allowed in (("claude", r"[\w.:/@\[\]-]+"), ("compatible", r"[\w.:/@-]+")):
            if any(g["id"] == provider for g in groups) and re.fullmatch(allowed, query, re.A):
                rows.append({"tipo": "usar", "proveedor": provider, "valor": query,
                             "texto": t("engine.use_anyway", model=query, name=nombre(provider, t))})
    return rows


# --- conectar un servicio

def conectar(config, data, t, menu=""):
    """Los servicios (o, con menu, las formas de entrar en uno)."""
    rows = []
    no_claude = (config.get("engine_programs") or {}).get("claude") is not True
    for provider in MENUS.get(menu, CLOUD):
        account, own = ACCOUNT.get(provider), provider in OWN_LOGIN
        # Otra forma de entrar en un servicio que ya tiene su fila: ahí sale su estado.
        on = (account in (None, provider)) and conectado(provider, config)
        if provider in MENUS:
            text = "engine.openai_options"
        elif own or account:
            text = "engine.chatgpt_again" if on else \
                "engine.chatgpt_button" if provider == "chatgpt" else "engine.sign_in"
        else:
            text = "engine.change_key" if on else "integ.connect"
        hint = "engine.about_" + ABOUT[provider]
        if own and no_claude:
            text, hint = "engine.install_claude", "engine.guided_claude_missing"
        rows.append({"id": provider, "menu": provider in MENUS, "conectado": on, "pista": t(hint),
                     "nombre": t("engine.way_" + WAYS.get(provider, "key")) if menu else nombre(provider, t),
                     "boton": t(text) if text else "", "quitar": on and not own and provider not in MENUS})
    if not menu:
        ollama = next((g for g in (data or {}).get("grupos") or [] if g["id"] == "ollama"), None)
        off = bool(ollama and ollama.get("error"))
        missing = (config.get("engine_programs") or {}).get("ollama") is not True
        # Sin instalar o apagado: el botón lo instala o lo enciende, en una terminal.
        button = "engine.install_ollama" if missing else "engine.prepare_ollama" if off else ""
        rows.append({"id": "ollama", "nombre": "Ollama", "boton": t(button) if button else "", "menu": False,
                     "quitar": False,
                     "pista": t("engine.no_ollama" if off else "engine.about_ollama"),
                     "conectado": bool(ollama) and not off})
    return rows


GUIDE = ("claude-menu", "openai-menu", "gemini-menu", "copilot", "grok-menu", "openrouter-menu", "groq",
         "mistral", "deepseek", "compatible", "ollama")
MAIN = 3        # Claude, ChatGPT y Gemini: los demás, plegados en la bienvenida


def guia(config, t, choosing=""):
    """El paso de la IA en la bienvenida: una tarjeta por servicio y el modelo
    lo elige Torvis. «usar» es el servicio ya conectado, para un solo toque."""
    current, model = en_uso(config)
    rows = []
    for place, provider in enumerate(GUIDE):
        ways = [ACCOUNT.get(way, way) for way in MENUS.get(provider, (provider,))]
        local = provider == "ollama"
        if local:
            missing = (config.get("engine_programs") or {}).get("ollama") is not True
            ready = "" if missing else provider
        else:
            missing, ready = False, next((way for way in ways if conectado(way, config)), "")
        # La de fábrica es Claude: sin Claude Code no cuenta como elegida.
        chosen = current in ways and bool(model) and not missing and (local or conectado(current, config))
        enter = not local and (provider in MENUS or not ready)
        install = local and missing         # Ollama se instala desde aquí
        # Uno plegado que ya está en uso o listo para usar sale con los principales.
        rows.append({"id": provider, "principal": place < MAIN or chosen or bool(ready) and not local,
                     "nombre": t("engine.guided_local") if local else nombre(provider, t),
                     "pista": CLAUDE.get(model, model) if chosen else
                     t("engine.guided_local_hint" if local else "engine.about_" + ABOUT[provider]),
                     "elegida": chosen, "usar": "" if chosen else ready, "cargando": bool(ready) and ready == choosing,
                     "estado": t("engine.guided_chosen") if chosen else t("engine.guided_missing") if missing else "",
                     "boton": t("engine.openai_options" if ready else "engine.sign_in") if enter
                     else t("engine.install_ollama") if install else ""})
    return rows


def recomendado(data, provider):
    """(modelo, error) para quien no quiere elegir: el recomendado o el primero."""
    group = next((g for g in (data or {}).get("grupos") or [] if g.get("id") == provider), {})
    models = group.get("modelos") or []
    best = next((item for item in models if item.get("recomendado")), models[0] if models else None)
    return (best["value"], "") if best else ("", str(group.get("error") or (data or {}).get("error") or ""))


def acceso(provider, config):
    """Cómo va el inicio de sesión de una cuenta: {estado, error, codigo, direccion}."""
    login = (config.get("engine_login") or {}).get(ACCOUNT.get(provider, provider))
    return login if isinstance(login, dict) else {}


def espera(provider, started, config, t):
    """La pantalla mientras se entra en el navegador o se escribe la clave."""
    if not provider:
        return {}
    name, programs = nombre(provider, t), config.get("engine_programs") or {}
    view = {"titulo": t("engine.connecting", name=name), "codigo": "", "direccion": ""}
    program = {"codex": ("codex", "Codex"), "codex-codigo": ("codex", "Codex"), "antigravity": ("agy", "Antigravity")}
    notes = []
    if provider in program and programs.get(program[provider][0]) is False:
        notes.append(t("engine.downloads_first", name=program[provider][1]))
    if ACCOUNT.get(provider) == "codex":
        body = "engine.codex_connecting" if provider == "codex" else "engine.codex_code"
        privacy = "engine.codex_privacy"
        if provider == "codex-codigo":
            login = acceso(provider, config) if started else {}
            code = str(login.get("codigo") or "") if login.get("estado") == "en curso" else ""
            view["codigo"] = code or t("discovery.loading")
            view["direccion"] = str(login.get("direccion") or "") if code else ""
    else:
        body, privacy = {
            "tavily": ("engine.search_connecting", "engine.key_hint"),
            "chatgpt": ("engine.chatgpt_connecting", "engine.chatgpt_privacy"),
            "antigravity": ("engine.google_connecting", "engine.google_privacy"),
            "copilot": ("engine.program_connecting", "engine.program_privacy"),
            "grok": ("engine.program_connecting", "engine.program_privacy"),
            "openrouter-cuenta": ("engine.openrouter_connecting", "engine.openrouter_privacy"),
        }.get(provider, ("engine.connecting_body", "engine.key_hint"))
    return {**view, "texto": t(body, name=name), "notas": [*notes, t(privacy, name=name)]}
