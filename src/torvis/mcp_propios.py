"""MCP propios: servidores locales que el usuario añade desde el panel.

La lista vive en ~/.config/torvis/mcp-propios.json (0600): nombre, programa,
argumentos, nombres de sus variables y herramientas desactivadas. Nunca un
secreto: los valores de las variables van al llavero del sistema.

Sello: al guardar desde el panel se guarda en el llavero la huella (SHA-256)
de la definición y del propio programa. Al arrancar, un servidor cuya huella no
coincide no se lanza: si alguien (también Claude) edita el archivo o cambia el
programa, hay que revisarlo y volver a guardarlo en el panel.

Guardar, borrar y comprobar solo los acepta un proceso que desciende de
Noctalia y no de Claude (from_panel), como aprobar una acción.
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

FILENAME = "mcp-propios.json"
SECRETS = "torvis-mcp"          # llavero: «<id>:<VARIABLE>» -> valor
SEALS = "torvis-mcp-sello"      # llavero: «<id>» -> huella aprobada
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
VARIABLE = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
TOOL = re.compile(r"[A-Za-z0-9_.-]{1,64}")
MAX_ARGS, MAX_ARG, MAX_VARIABLES, MAX_SERVERS = 40, 500, 20, 30
# Programas que ejecutan otra orden que no se ve en la definición.
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "csh", "tcsh", "busybox", "env", "xargs", "sudo", "su",
          "doas", "pkexec", "run0", "nohup", "setsid", "systemd-run"}
INLINE_CODE = {"-c", "-e", "--eval", "--command", "-p", "--print"}
INTERPRETER = re.compile(r"(python|node|perl|ruby|php|lua|deno|bun)[0-9.]*")


class McpError(ValueError):
    """La definición no es válida o no se puede guardar; el texto es para el usuario."""


def config_dir(environ=None):
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_CONFIG_HOME") or os.path.join(environ.get("HOME") or str(Path.home()), ".config")
    return Path(base) / "torvis"


def file_path(environ=None):
    return config_dir(environ) / FILENAME


def slug(text):
    value = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:31].strip("-")
    return value


def validate(raw, which=None):
    """La definición limpia, o McpError. raw viene del panel (JSON)."""
    if not isinstance(raw, dict):
        raise McpError("La definición no es válida.")
    name = " ".join(str(raw.get("nombre") or "").split())[:40]
    identifier = slug(raw.get("id") or name)
    if not name or not NAME.fullmatch(identifier):
        raise McpError("Ponle un nombre con letras o números.")
    command = str(raw.get("comando") or "").strip()
    if not command.startswith("/"):
        raise McpError("El programa va con su ruta completa, por ejemplo /usr/bin/mi-servidor-mcp.")
    real = os.path.realpath(command)
    if not os.path.isfile(real) or not os.access(real, os.X_OK):
        raise McpError(f"No encuentro un programa ejecutable en {command}.")
    base = os.path.basename(command)
    if base in SHELLS or os.path.basename(real) in SHELLS:
        raise McpError("Un intérprete de órdenes ejecutaría algo que no se ve aquí: elige el programa del servidor.")
    args = raw.get("args") or []
    if not isinstance(args, list) or len(args) > MAX_ARGS or not all(
            isinstance(a, str) and a and len(a) <= MAX_ARG and "\0" not in a and "\n" not in a for a in args):
        raise McpError(f"Los argumentos van uno por línea (como mucho {MAX_ARGS}).")
    if INTERPRETER.fullmatch(base) and any(a in INLINE_CODE for a in args):
        raise McpError("El código escrito en los argumentos no se puede revisar: usa el archivo del servidor.")
    variables = raw.get("variables") or []
    if not isinstance(variables, list) or len(variables) > MAX_VARIABLES or not all(
            isinstance(v, str) and VARIABLE.fullmatch(v) for v in variables) or len(set(variables)) != len(variables):
        raise McpError("Las variables van en MAYÚSCULAS, separadas por comas (por ejemplo API_KEY).")
    disabled = raw.get("desactivadas") or []
    if not isinstance(disabled, list) or not all(isinstance(t, str) and TOOL.fullmatch(t) for t in disabled):
        raise McpError("Lista de herramientas desactivadas no válida.")
    return {"id": identifier, "nombre": name, "comando": command, "args": list(args),
            "variables": list(variables), "desactivadas": sorted(set(disabled))}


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
    """La huella de lo que se ejecuta: definición y contenido del programa."""
    try:
        program = program_hash(entry["comando"])
    except OSError:
        program = "falta"
    payload = {key: entry[key] for key in ("id", "comando", "args", "variables", "desactivadas")}
    payload["programa"] = program
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _keyring():
    try:
        import keyring
    except ImportError:
        raise McpError("Falta el llavero del sistema (extra correo de Torvis).") from None
    return keyring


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
    for name in entry["variables"]:
        try:
            if not store.get_password(SECRETS, f"{entry['id']}:{name}"):
                out.append(name)
        except Exception:
            out.append(name)
    return out


def secrets(entry, store=None):
    store = store or _keyring()
    values = {}
    for name in entry["variables"]:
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
    for name in (old or {}).get("variables", []):
        if name not in entry["variables"]:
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
    for name in entry["variables"]:
        _forget(store, SECRETS, f"{identifier}:{name}")


def set_secret(identifier, name, value, store=None, environ=None):
    entry = find(identifier, environ)
    if entry is None or name not in entry["variables"]:
        raise McpError("Ese servidor no tiene esa variable.")
    if not value or "\0" in value or len(value) > 4096:
        raise McpError("El valor está vacío o no es válido.")
    (store or _keyring()).set_password(SECRETS, f"{identifier}:{name}", value)


# --- Quién lo pide -------------------------------------------------------------

def _parent(pid):
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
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
    """True si lo pide el panel de Noctalia y no Claude (ni un hijo suyo)."""
    chain = ancestry() if chain is None else chain
    if any("claude" in (exe, argv0) for exe, argv0 in chain):
        return False
    return any("noctalia" in (exe, argv0) for exe, argv0 in chain)


def from_claude(chain=None):
    chain = ancestry() if chain is None else chain
    return any("claude" in (exe, argv0) for exe, argv0 in chain)


# --- Comprobar: arrancar, pedir las herramientas y cerrar ------------------------

def list_tools(entry, env=None, timeout=20):
    """Las herramientas que anuncia el servidor, sin ejecutar ninguna."""
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=entry["comando"], args=entry["args"],
                                   env={**os.environ, **(env or {})})

    async def ask():
        with anyio.fail_after(timeout):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.list_tools()
                    return [{"nombre": tool.name, "descripcion": " ".join((tool.description or "").split())[:200]}
                            for tool in result.tools]
    return anyio.run(ask)
