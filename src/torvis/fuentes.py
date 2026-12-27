"""Los servidores MCP que el usuario ya tiene en otras herramientas: Claude
Code, Claude Desktop, Codex, Gemini CLI, Cursor y VS Code.

Torvis no los copia. Guarda solo cuáles usa (importar.usar, con
identificadores «<fuente>.<nombre>») y los lee en vivo de su archivo, así un
cambio hecho en la otra herramienta llega solo. Sus variables de entorno, que
pueden ser tokens, tampoco pasan por Torvis: torvis.lanzador las lee del
archivo original al arrancar el servidor.

Lo que no se puede usar fuera de su herramienta (cabeceras con token, SSE,
variables que pide VS Code al usuario…) se lista con el motivo, sin
ofrecerlo.
"""
import json
import os
import re
import sys
import tomllib
from pathlib import Path

from . import policy, sistema

# Sin dependencias de config ni del resto de Torvis: lanzador.py la importa
# en cada arranque de un conector.
ID = re.compile(r"([a-z0-9-]+)\.([a-z0-9][a-z0-9-]{0,30})")
CONNECTOR_URL = re.compile(r"(?:https://[A-Za-z0-9.-]+|http://(?:localhost|127\.0\.0\.1|\[::1\]))"
                           r"(?::\d+)?(?:/[A-Za-z0-9._~/%-]*)?")
PLAIN_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def home():
    return Path(os.environ.get("HOME") or Path.home())


def xdg_config():
    return sistema.config_home()


def slug(raw):
    text = re.sub(r"[^a-z0-9-]+", "-", str(raw or "").strip().lower()).strip("-")[:31].strip("-")
    return text or "servidor"


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_toml(path):
    try:
        with open(path, "rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError):
        return None


def json_servers(key):
    def read(path):
        data = read_json(path)
        servers = data.get(key) if isinstance(data, dict) else None
        return servers if isinstance(servers, dict) else {}
    return read


def codex_servers(path):
    data = read_toml(path)
    servers = data.get("mcp_servers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return {}
    out = {}
    for name, spec in servers.items():
        if not isinstance(spec, dict):
            continue
        spec = dict(spec)
        # Codex llama así a sus cabeceras y a un token sacado del entorno.
        if spec.get("http_headers") or spec.get("bearer_token_env_var") or spec.get("env_http_headers"):
            spec["headers"] = True
        out[name] = spec
    return out


def gemini_servers(path):
    servers = json_servers("mcpServers")(path)
    out = {}
    for name, spec in servers.items():
        if isinstance(spec, dict):
            spec = dict(spec)
            # En Gemini, «url» es SSE y «httpUrl» es HTTP.
            if spec.get("httpUrl"):
                spec["url"], spec["type"] = spec.pop("httpUrl"), "http"
            elif spec.get("url"):
                spec["type"] = "sse"
            out[name] = spec
    return out


def _logged_in(entry):
    from . import mcp_oauth
    return mcp_oauth.connected(entry)


# (identificador, nombre visible, ruta, lector). El orden es el del panel.
def own_servers(_path):
    """Los MCP propios (mcp_propios.py), con el formato de las demás fuentes.
    Su «motivo» dice si el sello no coincide o faltan valores de variables."""
    from . import mcp_propios
    out = {}
    for entry in mcp_propios.load():
        try:
            ok = mcp_propios.sealed(entry)
            missing = mcp_propios.missing_secrets(entry) if ok else []
        except mcp_propios.McpError as exc:
            ok, missing = False, []
            reason = str(exc)
        else:
            reason = None
        if not ok:
            reason = reason or "Cambió fuera del panel: revísalo en Integraciones y vuelve a guardarlo."
        elif mcp_propios.oauth(entry) and not _logged_in(entry):
            reason = "Falta iniciar sesión: en Integraciones, Gestionar → Iniciar sesión."
        elif missing:
            reason = ("Faltan valores: " + ", ".join(missing) + ". Escríbelos en Integraciones → Gestionar, "
                      f"o con «torvis --mcp-secreto {entry['id']} {missing[0]}» en una terminal.")
        # Un remoto también arranca por torvis.lanzador (el puente que pone
        # sus cabeceras): para el motor siempre es un servidor stdio.
        if mcp_propios.remote(entry):
            spec = {"url": entry["url"], "type": "stdio"}
        else:
            spec = {"command": entry["comando"], "args": entry["args"]}
        out[entry["id"]] = {**spec, "torvis": True, "torvis_motivo": reason, "propio": entry}
    return out


SOURCES = (
    ("torvis", "Torvis", lambda: None, own_servers),
    ("claude-code", "Claude Code", lambda: home() / ".claude.json", json_servers("mcpServers")),
    ("claude-desktop", "Claude Desktop", lambda: xdg_config() / "Claude" / "claude_desktop_config.json",
     json_servers("mcpServers")),
    ("codex", "Codex", lambda: home() / ".codex" / "config.toml", codex_servers),
    ("gemini", "Gemini CLI", lambda: home() / ".gemini" / "settings.json", gemini_servers),
    ("cursor", "Cursor", lambda: home() / ".cursor" / "mcp.json", json_servers("mcpServers")),
    ("vscode", "VS Code", lambda: xdg_config() / "Code" / "User" / "mcp.json", json_servers("servers")),
)
SOURCE_NAMES = {key: label for key, label, _, _ in SOURCES}


def kind_of(spec):
    return str(spec.get("type") or spec.get("transport") or ("http" if spec.get("url") else "stdio")).lower()


def problem(spec):
    """Por qué no se puede usar fuera de su herramienta, o None."""
    if spec.get("torvis"):
        return spec.get("torvis_motivo")
    if spec.get("headers"):
        return "Necesita cabeceras con un token, que Torvis aún no admite."
    kind = kind_of(spec)
    if kind == "sse":
        return "Usa SSE, que Torvis aún no admite."
    if kind in ("http", "streamable-http", "streamablehttp"):
        url = spec.get("url")
        if not isinstance(url, str) or not CONNECTOR_URL.fullmatch(url):
            return "Su dirección no es https:// (o http:// hacia este equipo)."
        return None
    if kind != "stdio":
        return f"Es de tipo «{kind}», que Torvis no admite."
    command = spec.get("command")
    if not isinstance(command, str) or not command or "\n" in command or "\0" in command:
        return "No tiene una orden para arrancarlo."
    args = spec.get("args") or []
    env = spec.get("env") or {}
    if not isinstance(args, list) or not all(isinstance(a, str) and "\0" not in a for a in args):
        return "Sus argumentos no son una lista de textos."
    if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
        return "Sus variables de entorno no son textos."
    if any("${input:" in v for v in [*args, *env.values()]):
        return "Pide datos al usuario al arrancar (VS Code), y Torvis no puede preguntarlos."
    return None


def discover():
    """Todos los servidores de todas las fuentes, usables o no."""
    found = []
    for key, label, path, reader in SOURCES:
        try:
            servers = reader(path())
        except Exception:
            continue
        seen = set()
        for raw_name, spec in servers.items():
            if not isinstance(spec, dict):
                continue
            name = slug(raw_name)
            base, n = name, 2
            while name in seen:
                name = f"{base[:28]}-{n}"
                n += 1
            seen.add(name)
            found.append({"id": f"{key}.{name}", "fuente": key, "fuente_nombre": label, "nombre": name,
                          "original": str(raw_name), "spec": spec, "motivo": problem(spec)})
    return found


def find(identifier):
    """El servidor de un identificador «<fuente>.<nombre>», o None."""
    return next((item for item in discover() if item["id"] == identifier), None)


def expand(value, environ):
    """${VAR} y ${VAR:-valor}, como los expanden Claude Code y Cursor."""
    return PLAIN_VAR.sub(lambda m: environ.get(m.group(1)) or (m.group(2) or ""), value)


def launch_spec(item, environ=None):
    """(orden, argumentos, entorno extra, carpeta) para arrancar un servidor
    stdio importado. Solo lo llama torvis.lanzador."""
    environ = os.environ if environ is None else environ
    spec = item["spec"]
    env = {key: expand(value, environ) for key, value in (spec.get("env") or {}).items()}
    args = [expand(a, environ) for a in spec.get("args") or []]
    cwd = spec.get("cwd") if isinstance(spec.get("cwd"), str) else None
    return expand(spec["command"], environ), args, env, cwd


def connectors(selected):
    """Los servidores elegidos (importar.usar) para el agente. Uno que ya no
    existe o que no se puede usar se omite y se devuelve aparte, para avisar
    al arrancar."""
    wanted = [i for i in selected or [] if isinstance(i, str) and ID.fullmatch(i)]
    available = {item["id"]: item for item in discover()}
    out, missing = {}, []
    for identifier in wanted:
        item = available.get(identifier)
        if item is None or item["motivo"]:
            missing.append(identifier)
            continue
        spec = item["spec"]
        if kind_of(spec) != "stdio":
            out[identifier] = {"type": "http", "url": spec["url"], "activo": True, "origen": identifier}
        else:
            out[identifier] = {"type": "stdio", "activo": True, "origen": identifier,
                               "command": str(spec.get("command") or sys.executable)}
            if spec.get("torvis"):
                out[identifier]["propio"] = {"desactivadas": list(spec["propio"]["desactivadas"])}
    return out, missing


def status(selected):
    """Lo que el panel muestra: cada servidor encontrado, si se usa y por qué
    no se puede usar. Nunca los valores de su entorno, solo cuántas variables."""
    chosen = set(selected or [])
    out = []
    for item in discover():
        spec = item["spec"]
        if spec.get("url"):
            detail = str(spec["url"])
        else:
            detail = " ".join([str(spec.get("command") or ""), *[str(a) for a in spec.get("args") or []]])
        row = {"id": item["id"], "fuente": item["fuente"], "fuente_nombre": item["fuente_nombre"],
               "nombre": item["original"], "detalle": detail[:200], "usar": item["id"] in chosen,
               "variables": len(spec.get("env") or {}) if isinstance(spec.get("env"), dict) else 0,
               "motivo": item["motivo"]}
        if spec.get("torvis"):
            # La definición, para Gestionar en el panel. Nunca los valores.
            own = spec["propio"]
            row["propio"] = {key: value for key, value in own.items()}
            row["nombre"] = own["nombre"]
            row["variables"] = len(mcp_secret_names(own))
            row["faltan"] = mcp_missing_secrets(own)        # los nombres, para escribirlos en la ventana
            if own.get("acceso") == "oauth":
                # Si hay sesión y cómo fue el último intento; nunca un token.
                row["sesion"] = _logged_in(own)
                from . import catalogo_estado
                login = catalogo_estado.read_login().get("mcp:" + own["id"])
                if isinstance(login, dict):
                    row["login"] = {k: login[k] for k in ("estado", "error", "herramientas") if k in login}
        out.append(row)
    return out


def mcp_secret_names(entry):
    from . import mcp_propios
    return mcp_propios.secret_names(entry)


def mcp_missing_secrets(entry):
    from . import mcp_propios
    try:
        return mcp_propios.missing_secrets(entry)
    except mcp_propios.McpError:            # sin llavero: no se sabe, se piden todos
        return list(mcp_propios.secret_names(entry))


def engine_name(identifier, taken):
    """El nombre con que lo ve el motor: «ext-<nombre>», sin chocar con otro."""
    name = ID.fullmatch(identifier).group(2)
    base, n = name, 2
    while name in taken or not policy.CONNECTOR_NAME.fullmatch(name):
        name = f"{base[:28]}-{n}"
        n += 1
    return name
