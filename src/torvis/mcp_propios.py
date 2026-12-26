"""MCP propios: servidores que el usuario añade desde el panel, locales
(un programa de este equipo) o remotos (una dirección https://).

La lista vive en ~/.config/torvis/mcp-propios.json (0600): nombre, programa y
argumentos o dirección, nombres de sus variables o cabeceras con clave, y
herramientas desactivadas. Nunca un secreto: los valores van al llavero.

Sello: al guardar desde el panel se guarda en el llavero la huella (SHA-256)
de la definición y, en uno local, del propio programa. Al arrancar, un
servidor cuya huella no coincide no se lanza: si alguien (también Claude)
edita el archivo o cambia el programa, hay que revisarlo y volver a guardarlo.

Un remoto no va directo al motor: lo arranca torvis.lanzador como un puente
local (stdio) que añade las cabeceras desde el llavero, así la clave no
aparece en --mcp-config ni en ningún argumento.

Guardar, borrar y comprobar solo los acepta un proceso que desciende de
Noctalia y no de Claude (from_panel), como aprobar una acción.
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from . import sistema

FILENAME = "mcp-propios.json"
SECRETS = "torvis-mcp"          # llavero: «<id>:<VARIABLE>» -> valor
SEALS = "torvis-mcp-sello"      # llavero: «<id>» -> huella aprobada
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
VARIABLE = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
TOOL = re.compile(r"[A-Za-z0-9_.-]{1,64}")
HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
# Cabeceras que pone el propio protocolo: una clave no puede sustituirlas.
RESERVED_HEADERS = {"host", "content-length", "content-type", "accept", "connection", "transfer-encoding",
                    "mcp-session-id", "mcp-protocol-version", "last-event-id", "upgrade", "te", "trailer"}
MAX_ARGS, MAX_ARG, MAX_VARIABLES, MAX_SERVERS, MAX_HEADERS = 40, 500, 20, 30, 5
LOCAL, REMOTE = "local", "remoto"
OAUTH = "oauth"   # remoto con inicio de sesión (mcp_oauth.py)
# Programas que ejecutan otra orden que no se ve en la definición.
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "csh", "tcsh", "busybox", "env", "xargs", "sudo", "su",
          "doas", "pkexec", "run0", "nohup", "setsid", "systemd-run",
          # Windows: intérpretes de órdenes y lanzadores que ejecutan otra cosa.
          "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe", "bash.exe", "sh.exe",
          "wsl", "wsl.exe", "runas", "runas.exe"}
INLINE_CODE = {"-c", "-e", "--eval", "--command", "-p", "--print"}
INTERPRETER = re.compile(r"(python|node|perl|ruby|php|lua|deno|bun)[0-9.]*")


class McpError(ValueError):
    """La definición no es válida o no se puede guardar; el texto es para el usuario.
    oauth: el servidor pide iniciar sesión (OAuth), no una clave."""

    def __init__(self, text, oauth=False):
        super().__init__(text)
        self.oauth = oauth


def config_dir(environ=None):
    return sistema.config_home(environ) / "torvis"


def file_path(environ=None):
    return config_dir(environ) / FILENAME


def slug(text):
    value = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:31].strip("-")
    return value


def _disabled(raw):
    disabled = raw.get("desactivadas") or []
    if not isinstance(disabled, list) or not all(isinstance(t, str) and TOOL.fullmatch(t) for t in disabled):
        raise McpError("Lista de herramientas desactivadas no válida.")
    return sorted(set(disabled))


def _validate_remote(raw, identifier, name):
    from .fuentes import CONNECTOR_URL
    url = str(raw.get("url") or "").strip()
    if not CONNECTOR_URL.fullmatch(url):
        raise McpError("La dirección empieza por https:// (o http:// hacia este equipo), sin «?» ni datos "
                       "de acceso: la clave va aparte, en el llavero.")
    headers = raw.get("cabeceras") or []
    if not isinstance(headers, list) or len(headers) > MAX_HEADERS or not all(
            isinstance(h, str) and HEADER.fullmatch(h) for h in headers) \
            or len({h.lower() for h in headers}) != len(headers):
        raise McpError("Las cabeceras van por su nombre, separadas por comas (por ejemplo Authorization).")
    if any(h.lower() in RESERVED_HEADERS for h in headers):
        raise McpError("Esa cabecera la pone el protocolo MCP: usa la que pida el servicio para su clave.")
    access = raw.get("acceso")
    if access not in (None, "", OAUTH):
        raise McpError("Forma de acceso desconocida.")
    entry = {"id": identifier, "nombre": name, "transporte": REMOTE, "url": url, "cabeceras": list(headers),
             "desactivadas": _disabled(raw)}
    if access == OAUTH:
        if headers:
            raise McpError("Con inicio de sesión no hace falta una clave en una cabecera.")
        entry["acceso"] = OAUTH
    return entry


def validate(raw, which=None):
    """La definición limpia, o McpError. raw viene del panel (JSON)."""
    if not isinstance(raw, dict):
        raise McpError("La definición no es válida.")
    name = " ".join(str(raw.get("nombre") or "").split())[:40]
    identifier = slug(raw.get("id") or name)
    if not name or not NAME.fullmatch(identifier):
        raise McpError("Ponle un nombre con letras o números.")
    kind = raw.get("transporte") or LOCAL
    if kind == REMOTE:
        return _validate_remote(raw, identifier, name)
    if kind != LOCAL:
        raise McpError("Tipo de servidor desconocido.")
    command = str(raw.get("comando") or "").strip()
    if not os.path.isabs(command):
        raise McpError("El programa va con su ruta completa, por ejemplo /usr/bin/mi-servidor-mcp "
                       "o C:\\Programas\\servidor\\servidor.exe.")
    real = os.path.realpath(command)
    if not os.path.isfile(real) or not os.access(real, os.X_OK):
        raise McpError(f"No encuentro un programa ejecutable en {command}.")
    base = os.path.basename(command)
    if base.lower() in SHELLS or os.path.basename(real).lower() in SHELLS:
        raise McpError("Un intérprete de órdenes ejecutaría algo que no se ve aquí: elige el programa del servidor.")
    args = raw.get("args") or []
    if not isinstance(args, list) or len(args) > MAX_ARGS or not all(
            isinstance(a, str) and a and len(a) <= MAX_ARG and "\0" not in a and "\n" not in a for a in args):
        raise McpError(f"Los argumentos van uno por línea (como mucho {MAX_ARGS}).")
    if INTERPRETER.fullmatch(re.sub(r"\.exe$", "", base.lower())) and any(a in INLINE_CODE for a in args):
        raise McpError("El código escrito en los argumentos no se puede revisar: usa el archivo del servidor.")
    variables = raw.get("variables") or []
    if not isinstance(variables, list) or len(variables) > MAX_VARIABLES or not all(
            isinstance(v, str) and VARIABLE.fullmatch(v) for v in variables) or len(set(variables)) != len(variables):
        raise McpError("Las variables van en MAYÚSCULAS, separadas por comas (por ejemplo API_KEY).")
    return {"id": identifier, "nombre": name, "transporte": LOCAL, "comando": command, "args": list(args),
            "variables": list(variables), "desactivadas": _disabled(raw)}


def remote(entry):
    return entry.get("transporte") == REMOTE


def oauth(entry):
    return remote(entry) and entry.get("acceso") == OAUTH


def secret_names(entry):
    """Los nombres de lo que va al llavero: variables (local) o cabeceras (remoto)."""
    return entry["cabeceras"] if remote(entry) else entry["variables"]


def load(environ=None):
    """Las definiciones guardadas (sin comprobar el sello). [] si no hay o está dañado."""
    try:
        data = json.loads(file_path(environ).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for raw in (data.get("servidores") if isinstance(data, dict) else None) or []:
        try:
            out.append(validate(raw))
        except McpError:
            continue   # una entrada rota no tumba las demás; su sello tampoco coincidirá
    return out[:MAX_SERVERS]


def find(identifier, environ=None):
    return next((entry for entry in load(environ) if entry["id"] == identifier), None)


def program_hash(command):
    digest = hashlib.sha256()
    with open(os.path.realpath(command), "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(entry):
    """La huella de lo que se ejecuta: definición y contenido del programa
    (en un remoto, la definición: dirección, cabeceras y desactivadas)."""
    if remote(entry):
        # «acceso» solo entra si es OAuth: las huellas de la fase 3 no cambian.
        keys = ("id", "transporte", "url", "cabeceras", "desactivadas") + (("acceso",) if oauth(entry) else ())
        payload = {key: entry[key] for key in keys}
        return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    try:
        program = program_hash(entry["comando"])
    except OSError:
        program = "falta"
    payload = {key: entry[key] for key in ("id", "comando", "args", "variables", "desactivadas")}
    payload["programa"] = program
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _keyring():
    try:
        from . import credentials
        return credentials.keyring_module()
    except ImportError:
        raise McpError("Falta el llavero del sistema (extra correo de Torvis).") from None


def sealed(entry, store=None):
    """True si la definición es exactamente la que se guardó en el panel."""
    store = store or _keyring()
    try:
        return store.get_password(SEALS, entry["id"]) == fingerprint(entry)
    except Exception:
        return False


def missing_secrets(entry, store=None):
    store = store or _keyring()
    out = []
    for name in secret_names(entry):
        try:
            if not store.get_password(SECRETS, f"{entry['id']}:{name}"):
                out.append(name)
        except Exception:
            out.append(name)
    return out


def secrets(entry, store=None):
    """{nombre: valor} desde el llavero: el entorno de un local o las
    cabeceras de un remoto."""
    store = store or _keyring()
    values = {}
    for name in secret_names(entry):
        value = store.get_password(SECRETS, f"{entry['id']}:{name}")
        if value:
            values[name] = value
    return values


def _write(entries, environ=None):
    folder = config_dir(environ)
    folder.mkdir(parents=True, exist_ok=True)
    data = json.dumps({"servidores": entries}, ensure_ascii=False, indent=2) + "\n"
    fd, temp = tempfile.mkstemp(dir=folder, prefix=".mcp-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(data)
        os.chmod(temp, 0o600)
        os.replace(temp, file_path(environ))
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def save(raw, store=None, environ=None):
    """Guarda (o reemplaza) una definición y la sella. Devuelve la definición."""
    entry = validate(raw)
    store = store or _keyring()
    entries = [e for e in load(environ) if e["id"] != entry["id"]]
    if len(entries) >= MAX_SERVERS:
        raise McpError(f"Como mucho {MAX_SERVERS} servidores propios.")
    old = find(entry["id"], environ)
    _write(entries + [entry], environ)
    store.set_password(SEALS, entry["id"], fingerprint(entry))
    if old and oauth(old) and (not oauth(entry) or old["url"] != entry["url"]):
        # La sesión es de esa dirección: no se lleva a otra ni se conserva sin uso.
        from . import mcp_oauth
        mcp_oauth.forget(entry["id"], store)
    for name in secret_names(old) if old else []:
        if name not in secret_names(entry):
            _forget(store, SECRETS, f"{entry['id']}:{name}")
    return entry


def _forget(store, service, user):
    try:
        store.delete_password(service, user)
    except Exception:
        pass


def remove(identifier, store=None, environ=None):
    entry = find(identifier, environ)
    if entry is None:
        raise McpError("Ese servidor ya no está.")
    store = store or _keyring()
    _write([e for e in load(environ) if e["id"] != identifier], environ)
    _forget(store, SEALS, identifier)
    for name in secret_names(entry):
        _forget(store, SECRETS, f"{identifier}:{name}")
    if oauth(entry):
        from . import mcp_oauth
        mcp_oauth.forget(identifier, store)


def set_secret(identifier, name, value, store=None, environ=None):
    entry = find(identifier, environ)
    if entry is None or name not in secret_names(entry):
        raise McpError("Ese servidor no tiene esa variable." if entry is None or not remote(entry)
                       else "Ese servidor no tiene esa cabecera.")
    if not value or any(c in value for c in "\0\r\n") or len(value) > 4096:
        raise McpError("El valor está vacío o no es válido.")
    (store or _keyring()).set_password(SECRETS, f"{identifier}:{name}", value)


# --- Quién lo pide -------------------------------------------------------------

def _parent(pid):
    try:
        return int(Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def _names(pid):
    """(ejecutable, argv[0]) de un proceso, sin ruta."""
    try:
        exe = os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        exe = ""
    try:
        argv0 = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0", 1)[0].decode(errors="replace")
    except OSError:
        argv0 = ""
    return exe, os.path.basename(argv0)


def ancestry(pid=None, parent=_parent, names=_names):
    chain, seen = [], set()
    pid = pid or os.getpid()
    while pid and pid > 1 and pid not in seen and len(seen) < 64:
        seen.add(pid)
        chain.append(names(pid))
        pid = parent(pid)
    return chain


def from_panel(chain=None):
    """True si lo pide el panel de Noctalia o la ventana de Torvis, y no Claude
    (ni un hijo suyo). La ventana no se reconoce por su nombre, que cualquiera
    puede llevar: responde Torvis, que apuntó el proceso al arrancarlo."""
    ask, chain = chain is None, ancestry() if chain is None else chain
    if any("claude" in (exe, argv0) for exe, argv0 in chain):
        return False
    return any("noctalia" in (exe, argv0) for exe, argv0 in chain) or ask and from_window()


def from_window():
    from . import events
    secret = sistema.window_pass
    try:
        return events.request({"cmd": "from_panel", **({"pase": secret} if secret else {})}).get("ok") is True
    except (OSError, ValueError, AttributeError):
        return False


def from_claude(chain=None):
    """En Windows no se sabe de quién desciende un proceso: sin una terminal ni
    el pase de la ventana, se toma por la IA."""
    if chain is None and sistema.WINDOWS:
        return not (sistema.is_terminal() or from_window())
    chain = ancestry() if chain is None else chain
    return any("claude" in (exe, argv0) for exe, argv0 in chain)


# --- Comprobar: arrancar, pedir las herramientas y cerrar ------------------------

def http_client(headers=None, on_status=None, auth=None):
    """El cliente HTTP de un remoto: los tiempos del SDK de MCP y las
    cabeceras con clave. No sigue redirecciones por su cuenta: el transporte
    del SDK solo las sigue dentro del mismo origen, así la clave no viaja a
    otro sitio."""
    import httpx2
    from mcp.shared._httpx_utils import MCP_DEFAULT_SSE_READ_TIMEOUT, MCP_DEFAULT_TIMEOUT

    async def record(response):
        on_status(response)

    return httpx2.AsyncClient(headers=headers or {}, follow_redirects=False, auth=auth,
                              timeout=httpx2.Timeout(MCP_DEFAULT_TIMEOUT, read=MCP_DEFAULT_SSE_READ_TIMEOUT),
                              event_hooks={"response": [record]} if on_status else {})


def _transport(entry, env, stack, responses, auth=None):
    """Las corrientes de lectura y escritura del servidor, para Comprobar."""
    if remote(entry):
        from mcp.client.streamable_http import streamable_http_client
        if auth is None and oauth(entry):
            from . import mcp_oauth
            storage = mcp_oauth.Storage(entry)
            auth = mcp_oauth.provider(entry, storage)   # sin navegador: solo la sesión guardada
        client = http_client(env, responses.append, auth=auth)
        return stack.enter_async_context(streamable_http_client(entry["url"], http_client=client))
    from mcp import StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=entry["comando"], args=entry["args"], env={**os.environ, **(env or {})})
    return stack.enter_async_context(stdio_client(params))


def asks_login(challenge):
    """True si la cabecera WWW-Authenticate de un 401 anuncia OAuth (MCP
    pide resource_metadata; un «Bearer» a secas también lo sugiere)."""
    text = (challenge or "").strip().lower()
    return "resource_metadata" in text or text.startswith("bearer")


def explain(statuses, entry, challenge=""):
    """Un texto claro para un remoto que no contestó como MCP, según la
    última respuesta HTTP, o None si no hay nada que decir."""
    code = next((c for c in reversed(statuses) if c >= 400), None)
    if code in (401, 403) and oauth(entry):
        return "La sesión no está iniciada o caducó: inicia sesión desde Gestionar."
    if code == 401 and asks_login(challenge) and not entry.get("cabeceras"):
        return "Este servicio pide iniciar sesión con tu cuenta."
    if code in (401, 403):
        if entry.get("cabeceras"):
            return (f"El servidor rechazó la clave (HTTP {code}). Guárdalo y escribe su valor con «torvis "
                    f"--mcp-secreto {entry['id']} {entry['cabeceras'][0]}» en una terminal; después vuelve "
                    "a comprobar desde Gestionar.")
        return (f"El servidor pide una clave (HTTP {code}). Añade el nombre de la cabecera que indique el "
                "servicio (por ejemplo Authorization) y guárdalo; la clave se escribe después en una terminal.")
    if code == 404:
        return "En esa dirección no hay un servidor MCP (HTTP 404). Revisa la ruta, suele acabar en /mcp."
    if code:
        return f"El servidor respondió con un error (HTTP {code})."
    if statuses and 300 <= statuses[-1] < 400:
        # El transporte no sigue una redirección a otro origen: la clave no viaja allí.
        return "Esa dirección redirige a otro sitio. Pon directamente la dirección final del servidor."
    return None


def list_tools(entry, env=None, timeout=20, auth=None):
    """Las herramientas que anuncia el servidor, sin ejecutar ninguna. env
    son las variables (local) o las cabeceras (remoto) del llavero; auth, el
    OAuth de un inicio de sesión (mcp_oauth.login)."""
    import contextlib

    import anyio
    from mcp import ClientSession

    responses = []

    async def ask():
        with anyio.fail_after(timeout):
            async with contextlib.AsyncExitStack() as stack:
                read, write = await _transport(entry, env, stack, responses, auth)
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                result = await session.list_tools()
                return [{"nombre": tool.name, "descripcion": " ".join((tool.description or "").split())[:200]}
                        for tool in result.tools]
    try:
        return anyio.run(ask)
    except Exception as exc:
        statuses = [r.status_code for r in responses]
        challenge = next((r.headers.get("www-authenticate", "") for r in reversed(responses)
                          if r.status_code == 401), "")
        reason = explain(statuses, entry, challenge) if remote(entry) else None
        if reason:
            login = 401 in statuses and asks_login(challenge) and not entry.get("cabeceras") and not oauth(entry)
            raise McpError(reason, oauth=login) from exc
        if remote(entry) and not statuses:
            raise McpError("No pude conectar con esa dirección. ¿Está bien escrita y el servicio en marcha?") from exc
        raise
