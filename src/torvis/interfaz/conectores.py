"""Ajustes → Integraciones en la ventana: qué se enseña de cada cuenta,
extensión y servidor MCP, sin Qt.

Todo sale de «torvis --get-config», como en el panel de Noctalia: una cuenta
solo aparece conectada cuando Torvis lo confirma.
"""
from urllib.parse import urlsplit

LEVELS = ("leer", "organizar", "borradores", "enviar")
# Lo que podrá hacer Torvis en cada cuenta, según el nivel en la de Google.
CAPABILITIES = {"google": {"leer": ("read",), "organizar": ("read", "organize"),
                           "borradores": ("read", "organize", "drafts"),
                           "enviar": ("read", "organize", "drafts", "send")},
                "spotify": ("music",)}
# Por para qué sirven. Un grupo sin nada no se muestra.
GROUPS = ("cuentas", "musica", "estudios", "trabajo", "proyectos", "otros")
LOGOS = {"google": "brand-google", "spotify": "brand-spotify", "github": "brand-github", "moodle": "school",
         "navegador": "world"}
DEFAULT_HEADER = "Authorization"


def _dict(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def catalogo(config):
    return _rows(config.get("catalogo"))


def paquete(config, identifier):
    return next((row for row in catalogo(config) if row.get("id") == identifier), None)


def sesion(row):
    return _dict(row.get("sesion"))


def acceso(row):
    """El último inicio de sesión lanzado desde el panel o la ventana."""
    return _dict(row.get("login"))


def propio(config, identifier):
    """La fila de un MCP propio, con su sesión y su último intento."""
    return next((row for row in _rows(config.get("importables")) if row.get("id") == "torvis." + identifier), {})


def activos(config, key):
    """La lista de catalogo.activos o importar.usar."""
    value = config.get(key)
    return [str(item) for item in value] if isinstance(value, list) else []


def con(ids, identifier, on):
    """La lista con ese id dentro o fuera."""
    return [i for i in ids if i != identifier] + ([identifier] if on else [])


def cuenta(row, tr):
    """«ana@x.com · Leer»."""
    session = sesion(row)
    level = session.get("level")
    detail = tr(f"catalog.level_{level}") if level in LEVELS else \
        "Premium" if session.get("product") == "premium" else str(session.get("product") or "")
    return " · ".join(part for part in (str(session.get("account") or ""), detail) if part)


def _tarjeta(identifier, name, subtitle, description, status, connected, action, view, strong):
    return {"id": identifier, "logo": LOGOS.get(identifier, "plug"), "nombre": name, "sub": subtitle,
            "descripcion": description, "estado": status, "conectado": connected, "boton": action,
            "vista": view, "destacado": strong}


def _navegador(config, tr):
    now = _dict(config.get("navegador"))
    status = "browser.on" if now.get("conectada") else "browser.pending" if now.get("preparada") \
        else "integ.not_connected"
    return _tarjeta("navegador", tr("browser.title"), tr("browser.subtitle"), tr("browser.description"), tr(status),
                    now.get("conectada") is True, tr("integ.manage" if now.get("preparada") else "integ.connect"),
                    "navegador", not now.get("preparada"))


def explorar(config, tr):
    """[{titulo, filas}]: el navegador y las cuentas, por grupos."""
    groups = {name: [] for name in GROUPS}
    for row in catalogo(config):
        on = sesion(row).get("connected") is True
        status = tr("catalog.login_pending") if acceso(row).get("estado") == "en curso" else \
            cuenta(row, tr) if on else tr("integ.not_connected")
        groups[row.get("categoria") if row.get("categoria") in groups else "otros"].append(_tarjeta(
            row["id"], str(row.get("nombre") or row["id"]), tr("integ.sub." + row["id"]),
            str(row.get("descripcion") or ""), status, on, tr("integ.manage" if on else "integ.connect"),
            "cuenta", not on))
    ready = bool(config.get("moodle.url"))
    groups["estudios"].append(_tarjeta(
        "moodle", "Moodle", tr("integ.sub.moodle"), tr("integ.moodle_description"),
        tr("integ.configured" if ready else "integ.not_configured"), ready,
        tr("integ.manage" if ready else "integ.configure"), "moodle", not ready))
    return [{"titulo": "", "filas": [_navegador(config, tr)]}] + [
        {"titulo": tr("connectors.group." + name), "filas": rows} for name, rows in groups.items() if rows]


def incluido(config, niri, screen, tr):
    """Lo que no necesita cuenta, con su estado real en este escritorio."""
    google = paquete(config, "google")
    return [{"glifo": glyph, "nombre": tr("integ." + name), "pista": tr(hint), "activo": bool(on)}
            for glyph, name, hint, on in (
        ("device-desktop", "desktop", "integ.desktop_hint" if niri else "integ.desktop_hint_basic", True),
        ("eye", "screen", "integ.screen_hint" if screen else "settings.screen_unavailable",
         screen and config.get("pantalla.vision") is not False),
        ("calendar", "agenda", "integ.agenda_hint",
         config.get("moodle.url") or google and sesion(google).get("connected")))]


def importados(config):
    """Los MCP de otras herramientas y los propios; «fuente» solo en el
    primero de cada una."""
    chosen, last, rows = activos(config, "importar.usar"), None, []
    for item in _rows(config.get("importables")):
        source = str(item.get("fuente_nombre") or "")
        rows.append({"id": str(item.get("id")), "fuente": "" if source == last else source,
                     "nombre": str(item.get("nombre") or ""), "detalle": str(item.get("detalle") or ""),
                     "motivo": str(item.get("motivo") or ""), "usar": item.get("id") in chosen,
                     "propio": item.get("fuente") == "torvis" and isinstance(item.get("propio"), dict)})
        last = source
    return rows


def conectadas(config, tr):
    rows = [{"id": row["id"], "logo": LOGOS.get(row["id"], "plug"), "nombre": str(row.get("nombre") or row["id"]),
             "detalle": cuenta(row, tr), "vista": "cuenta"}
            for row in catalogo(config) if sesion(row).get("connected")]
    if config.get("moodle.url"):
        rows.append({"id": "moodle", "logo": LOGOS["moodle"], "nombre": "Moodle",
                     "detalle": str(config["moodle.url"]), "vista": "moodle"})
    if _dict(config.get("navegador")).get("conectada"):
        card = _navegador(config, tr)
        rows.insert(0, {**card, "detalle": card["estado"]})
    # Los servidores MCP en uso, que se gestionan en Explorar salvo los propios.
    for item in importados(config):
        if item["usar"] and not item["motivo"]:
            rows.append({"id": item["id"], "logo": "plug", "nombre": item["nombre"], "detalle": item["detalle"],
                         "vista": "propio" if item["propio"] else ""})
    return rows


# --- una cuenta del catálogo

def permisos(identifier, level, tr):
    keys = CAPABILITIES.get(identifier, ())
    if isinstance(keys, dict):
        keys = keys.get(level, ())
    return [{"nombre": tr("integ.cap." + key), "pista": tr(f"integ.cap.{key}_hint")} for key in (*keys, "identify")]


def vista_cuenta(row, level, pending, managing, tr):
    """El diálogo de una cuenta. pending: se lanzó el inicio de sesión y aún
    no se sabe cómo acabó; managing: se abrió ya conectada."""
    identifier, session, login = row["id"], sesion(row), acceso(row)
    name = str(row.get("nombre") or identifier)
    saved = str(session.get("level") or row.get("nivel") or "leer")
    level = level or saved
    on = session.get("connected") is True
    view = {"id": identifier, "logo": LOGOS.get(identifier, "plug"), "filas": [], "error": "", "nota": "",
            "aviso": "", "orden": "", "cuenta": "", "usar": False, "cambia": False, "falta": "", "boton": "",
            "niveles": {"opciones": [], "actual": -1}, "app": False, "pasos": [], "enlace": "", "redireccion": ""}
    if pending or login.get("estado") == "en curso" and not on and identifier != "spotify":
        # Si lo lanzó otro o se cortó a medias, se puede empezar de nuevo. Spotify vuelve a
        # sus campos: para reintentar hacen falta otra vez los datos de la app.
        return {**view, "paso": "espera", "boton": "" if pending else tr("integ.retry"),
                "titulo": tr("integ.waiting_title"), "texto": tr("integ.waiting_body"),
                "aviso": tr("integ.waiting_box", name=name), "nota": tr("integ.waiting_note")}
    if on and not managing:
        return {**view, "paso": "hecho", "titulo": tr("integ.done_title"),
                "texto": tr("integ.done_body", account=str(session.get("account") or name))}
    if not on and not row.get("ventana", row.get("panel")):
        # Lo que no se conecta desde la ventana: la orden para la terminal.
        return {**view, "paso": "terminal", "titulo": tr("integ.terminal_title", name=name),
                "texto": tr("integ.terminal_body_window"), "orden": str(row.get("terminal") or "")}
    options = [{"value": item, "label": tr(f"catalog.level_{item}")} for item in LEVELS] if row.get("panel") else []
    problem = login.get("error") if login.get("estado") == "error" else None
    view.update(filas=permisos(identifier, level, tr),
                niveles={"opciones": options, "actual": LEVELS.index(level) if level in LEVELS else -1},
                error=str(problem or session.get("error") or ""))
    if on:
        return {**view, "paso": "gestionar", "titulo": tr("integ.manage_title", name=name),
                "texto": tr("integ.manage_body"), "cuenta": cuenta(row, tr) or name, "usar": row.get("activo") is True,
                "cambia": bool(options) and level != saved,
                "aviso": tr("catalog.send_hint") if options and level == "enviar" else "",
                "nota": tr("integ.disconnect_note")}
    missing = [str(item) for item in row.get("falta") or []]
    if identifier == "spotify":
        return vista_app_spotify(view, name, missing, tr)
    return {**view, "paso": "conectar", "titulo": tr("integ.connect_title", name=name),
            "texto": tr("integ.connect_body", name=name), "nota": tr("integ.provider_note", name=name),
            "aviso": tr({"leer": "integ.readonly", "enviar": "catalog.send_hint"}.get(level, "integ.writes")),
            "falta": tr("catalog.missing", what=", ".join(missing)) if missing else "",
            "boton": tr("integ.retry" if view["error"] else "integ.continue", name=name)}


def vista_app_spotify(view, name, missing, tr):
    """Conectar Spotify: la app del usuario (Client ID y Client Secret) se pega
    aquí y va al llavero por la entrada estándar. Lo que falte se instala al
    conectar, en la carpeta de Torvis: no bloquea el botón."""
    from .. import spotify_cuenta
    return {**view, "paso": "conectar", "app": True, "titulo": tr("integ.connect_title", name=name),
            "texto": tr("integ.spotify_body"), "enlace": spotify_cuenta.DASHBOARD,
            "redireccion": spotify_cuenta.REDIRECT,
            "pasos": [tr(f"integ.spotify_step{n}", uri=spotify_cuenta.REDIRECT) for n in range(1, 5)],
            "nota": tr("integ.spotify_install") if missing else tr("integ.provider_note", name=name),
            "aviso": tr("integ.writes"), "boton": tr("integ.retry" if view["error"] else "integ.continue", name=name)}


def vista_moodle(config, waiting, tr):
    """El inicio de sesión de Moodle: abre su propia ventana del navegador."""
    url = str(config.get("moodle.url") or "")
    login = _dict(config.get("moodle_login"))
    on = config.get("moodle_sesion") is True
    if not url:
        state, text = "sin_url", tr("integ.moodle_need_url")
    elif waiting or login.get("estado") == "en curso":
        state, text = "espera", tr("integ.moodle_waiting")
    elif on:
        state, text = "hecha", tr("integ.moodle_connected", site=str(login.get("cuenta") or url))
    else:
        state, text = "nueva", tr("integ.moodle_login_hint")
    error = str(login.get("error") or "") if login.get("estado") == "error" and state == "nueva" else ""
    return {"estado": state, "texto": text, "error": error, "conectada": on,
            # Esperando a este intento, sin botón; si lo empezó otro o se cortó a medias, se puede repetir.
            "boton": "" if waiting or state == "sin_url" else tr(
                "integ.retry" if state == "espera" else "mcp.login_again" if on or error else "mcp.login_start")}


def vista_navegador(config):
    now = _dict(config.get("navegador"))
    return {"preparada": now.get("preparada") is True, "conectada": now.get("conectada") is True,
            "carpeta": str(now.get("carpeta") or ""), "archivo": str(now.get("archivo") or ""),
            "firmada": bool(now.get("firmada")), "firefox": str(now.get("firefox") or "")}


# --- un MCP propio

def formulario(own=None, remote=False):
    """Vacío, o el de un MCP ya guardado."""
    own = own or {}
    remote = own.get("transporte") == "remoto" if own else remote
    return {"id": own.get("id") or "", "nombre": own.get("nombre") or "", "remoto": remote,
            "comando": own.get("comando") or "", "args": "\n".join(own.get("args") or []),
            "variables": ", ".join(own.get("variables") or []), "url": own.get("url") or "",
            "clave": bool(own.get("cabeceras")),
            "cabeceras": ", ".join(own.get("cabeceras") or []) or DEFAULT_HEADER,
            "oauth": own.get("acceso") == "oauth", "desactivadas": sorted(own.get("desactivadas") or [])}


def nombre_por_defecto(form):
    """El del programa o el de la dirección, si no se puso uno."""
    if not form["remoto"]:
        return form["comando"].strip().rsplit("/", 1)[-1]
    try:
        return (urlsplit(form["url"].strip()).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def _words(text):
    return text.replace(",", " ").split()


def definicion(form):
    """Lo que valida y sella Torvis. Sin secretos: solo sus nombres."""
    common = {"nombre": form["nombre"].strip() or nombre_por_defecto(form),
              "desactivadas": sorted(form["desactivadas"])}
    if form["id"]:
        common["id"] = form["id"]
    if form["remoto"]:
        headers = _words(form["cabeceras"]) or [DEFAULT_HEADER]
        return {**common, "transporte": "remoto", "url": form["url"].strip(),
                "cabeceras": headers if form["clave"] and not form["oauth"] else [],
                **({"acceso": "oauth"} if form["oauth"] else {})}
    return {**common, "comando": form["comando"].strip(),
            "args": [line.strip() for line in form["args"].splitlines() if line.strip()],
            "variables": _words(form["variables"])}


def vista_sesion(row, saved, waiting, tr):
    """La tarjeta de inicio de sesión de un MCP remoto: {titulo, texto, estado}."""
    login = acceso(row)
    if not saved:
        return {"estado": "nuevo", "titulo": tr("mcp.login_title"), "texto": tr("mcp.login_hint")}
    if waiting or login.get("estado") == "en curso":
        return {"estado": "espera", "titulo": tr("mcp.login_waiting"), "texto": tr("mcp.login_waiting_hint")}
    if row.get("sesion") is True:
        return {"estado": "hecha", "titulo": tr("mcp.login_done"), "texto": tr("mcp.login_done_hint")}
    problem = tr("mcp.login_missing")
    if login.get("estado") not in (None, "conectado"):
        problem = str(login.get("error") or tr("mcp.login_cancelled" if login["estado"] == "cancelado"
                                               else "mcp.login_failed"))
    return {"estado": "falta", "titulo": tr("mcp.login_needed"), "texto": problem}


def vista_mcp(config, form, tools, busy, waiting, error, tr):
    saved, remote = bool(form["id"]), form["remoto"]
    row = propio(config, form["id"]) if saved else {}
    title = ("mcp.remote_edit_title" if saved else "mcp.remote_title") if remote else \
        ("mcp.edit_title" if saved else "mcp.local_title")
    default, ready = nombre_por_defecto(form), bool(form["url" if remote else "comando"].strip())
    off = set(form["desactivadas"])
    # Las claves de un servidor ya guardado: sus nombres y si faltan, nunca los valores.
    saved_def = _dict(row.get("propio")) if saved else {}
    names = (saved_def.get("cabeceras") if remote else saved_def.get("variables")) or []
    absent = set(row.get("faltan") or []) if isinstance(row.get("faltan"), list) else set(names)
    hint = "" if tools is not None or form["oauth"] else tr(
        "mcp.check_or_save" if remote and form["clave"] else "mcp.check_first_remote" if remote else "mcp.check_first")
    return {"titulo": tr(title), "texto": tr("mcp.remote_body" if remote else "mcp.local_body"), "form": form,
            "guardado": saved, "ocupado": busy, "listo": ready, "motivo": str(row.get("motivo") or ""), "error": error,
            "nombre_pista": tr("mcp.name_auto", name=default) if default else tr(
                "mcp.remote_name_hint" if remote else "mcp.name_hint"),
            "programa": form["comando"].strip().rsplit("/", 1)[-1], "aviso": hint,
            "sesion": vista_sesion(row, saved, waiting, tr) if form["oauth"] else {},
            "puede_guardar": ready and (tools is not None or remote and (form["clave"] or form["oauth"])),
            "comprobado": tools is not None,
            "secretos": [{"nombre": str(name), "falta": name in absent} for name in names
                         if not form["oauth"]],
            "herramientas": [{"nombre": str(t.get("nombre") or ""), "descripcion": str(t.get("descripcion") or ""),
                              "activa": t.get("nombre") not in off} for t in tools or []]}
