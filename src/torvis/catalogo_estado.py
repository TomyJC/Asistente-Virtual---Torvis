"""El estado de cada paquete del catálogo para la terminal y el panel: si está
activo, qué le falta para arrancar y su sesión (cuenta y nivel, nunca un
token)."""
import json

from . import catalogo, lanzador, sistema
from .storage import atomic_json

LOGIN_FILE = "catalogo-login.json"   # el último inicio de sesión lanzado desde el panel
# Lo que se conecta desde el panel de Noctalia. Spotify pide su Client Secret,
# que no pasa por el panel: allí se conecta en la terminal.
PANEL_CONNECTS = {"google"}
# Lo que se conecta desde la ventana de Torvis. Spotify también: su app va por
# la entrada estándar de «torvis --conectar spotify --segundo-plano».
WINDOW_CONNECTS = {"google", "spotify"}


def state_dir():
    return sistema.state_home() / "torvis"


def read_login():
    try:
        value = json.loads((state_dir() / LOGIN_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def save_login(identifier, value):
    current = read_login()
    current[identifier] = value
    state_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    atomic_json(state_dir() / LOGIN_FILE, current)


def store(identifier):
    if identifier == "google":
        from . import google_cuenta
        return google_cuenta
    if identifier == "spotify":
        from . import spotify_cuenta
        return spotify_cuenta
    return None


def session(identifier):
    """{"connected", "account", "level"|"product"} o {"connected": False, "error"}."""
    module = store(identifier)
    if module is None:
        return {"connected": False}
    try:
        return module.status()
    except RuntimeError:
        return {"connected": False, "error": "No se pudo leer el llavero."}


def missing(package, environ=None):
    """Lo que le falta a un paquete para arrancar."""
    from . import instalar
    out = [name for name in package.origen.requisitos() if not lanzador.available(name, environ)]
    if isinstance(package.origen, catalogo.Npm):
        if not instalar.installed(package, environ):
            out.append("instalar el servidor")
        elif not instalar.find_node(package.origen.node_minimo, environ):
            out.append(f"Node.js {package.origen.node_minimo}")
    return out


def rows(active, levels=None, environ=None, with_session=True):
    levels = levels or {}
    login = read_login() if with_session else {}
    out = []
    for identifier, package in catalogo.PAQUETES.items():
        row = {"id": identifier, "nombre": package.nombre, "categoria": package.categoria,
               "descripcion": package.descripcion, "activo": identifier in active,
               "falta": missing(package, environ), "panel": identifier in PANEL_CONNECTS,
               "ventana": identifier in WINDOW_CONNECTS,
               "terminal": f"torvis --conectar {identifier}"}
        if package.niveles:
            row["niveles"] = list(package.niveles)
            row["nivel"] = levels.get(identifier) or package.nivel_defecto
        if with_session:
            row["sesion"] = session(identifier)
            if isinstance(login.get(identifier), dict):
                row["login"] = login[identifier]
        out.append(row)
    return out
