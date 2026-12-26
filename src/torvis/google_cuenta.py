"""La sesión de Google del paquete «google» del catálogo (workspace-mcp).

Torvis inicia la sesión con su credencial de Google (`client_file`) y guarda
el resultado solo en el llavero.
Mientras el servidor corre, torvis.lanzador escribe una copia en memoria
($XDG_RUNTIME_DIR) en el formato que espera workspace-mcp y devuelve al
llavero lo que el servidor renueve.

Las bibliotecas de Google y keyring son del extra «correo»: se importan dentro
de las funciones.
"""
import json
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from . import catalogo, config

KEYRING_SERVICE = "torvis"
KEYRING_USER = "catalogo.google"
USERINFO = "https://www.googleapis.com/oauth2/v2/userinfo"
REVOKE = "https://oauth2.googleapis.com/revoke"
CLIENT_FILENAME = "google_client.json"
# La sesión del antiguo conector de correo (torvis-correo, retirado).
OLD_MAIL_USER = "gmail"
# Lo que workspace-mcp lee de su archivo (auth/credential_store.py).
FIELDS = ("token", "refresh_token", "token_uri", "client_id", "client_secret", "scopes", "expiry")


class GoogleError(RuntimeError):
    pass


def client_file():
    """La credencial de la app: la propia del usuario si la puso en su carpeta
    de configuración, o si no la de Torvis, que viene con el paquete. En apps
    de escritorio Google no la trata como secreta: no da acceso a ninguna
    cuenta, solo identifica la app ante Google."""
    own = config.config_path().parent / CLIENT_FILENAME
    return own if own.exists() else Path(__file__).with_name(CLIENT_FILENAME)


def _keyring():
    try:
        from . import credentials
        return credentials.keyring_module()
    except ImportError:
        raise GoogleError("Falta el extra de correo. Instálalo con: uv sync --inexact --extra correo") from None


def read():
    """La sesión guardada ({"account", "level", "token", …}) o None."""
    try:
        stored = _keyring().get_password(KEYRING_SERVICE, KEYRING_USER)
    except GoogleError:
        raise
    except Exception as exc:  # cada backend del llavero lanza su propio tipo
        raise GoogleError(f"No pude leer el llavero del sistema ({type(exc).__name__}).") from None
    if not stored:
        return None
    try:
        session = json.loads(stored)
    except ValueError:
        return None
    return session if isinstance(session, dict) and session.get("refresh_token") else None


def save(session):
    try:
        _keyring().set_password(KEYRING_SERVICE, KEYRING_USER, json.dumps(session))
    except GoogleError:
        raise
    except Exception as exc:
        raise GoogleError(f"No pude guardar la sesión en el llavero del sistema ({type(exc).__name__}).") from None


def covers(session, level):
    """La sesión concedió todos los permisos que necesita el nivel."""
    return set(catalogo.GOOGLE.scopes[level]) <= set((session or {}).get("scopes") or ())


def server_file(session):
    """El contenido del archivo de credenciales de workspace-mcp."""
    return {key: session.get(key) for key in FIELDS}


def merge(session, written):
    """La sesión con lo que el servidor reescribió (un token renovado). Solo
    se aceptan sus campos, y nunca se pierde el token de renovación."""
    updated = dict(session)
    for key in FIELDS:
        if key in written and written[key] is not None:
            updated[key] = written[key]
    return updated


def login(level):
    """Abre el navegador para iniciar sesión con los permisos del nivel y
    guarda la sesión. Devuelve la dirección de la cuenta."""
    if level not in catalogo.GOOGLE.scopes:
        raise GoogleError(f"Google no tiene el nivel «{level}».")
    try:
        from google.auth.transport.requests import AuthorizedSession
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        raise GoogleError("Falta el extra de correo. Instálalo con: uv sync --inexact --extra correo") from None
    path = client_file()
    if not path.exists():
        raise GoogleError("Esta instalación de Torvis no trae la credencial de Google.")
    scopes = list(catalogo.GOOGLE.scopes[level])
    flow = InstalledAppFlow.from_client_secrets_file(str(path), scopes)
    creds = flow.run_local_server(
        port=0, open_browser=True,
        authorization_prompt_message="Si no se abre el navegador, abre este enlace en este equipo:\n{url}",
        success_message="Torvis ya está conectado a tu cuenta de Google. Puedes cerrar esta pestaña.")
    if not creds.refresh_token:
        raise GoogleError("Google no entregó un token de larga duración; vuelve a intentarlo.")
    granted = set(creds.granted_scopes or creds.scopes or ())
    missing = sorted(set(scopes) - granted)
    if missing:
        # Google deja desmarcar permisos en su pantalla: sin ellos, las
        # herramientas de ese servicio fallarían a medias.
        names = ", ".join(scope.rsplit("/", 1)[-1] for scope in missing)
        raise GoogleError(f"Faltan permisos que desmarcaste en la pantalla de Google: {names}. "
                          "Vuelve a conectar y déjalos marcados.")
    account = AuthorizedSession(creds).get(USERINFO, timeout=15).json().get("email", "")
    if not account:
        raise GoogleError("Google no dijo qué cuenta se conectó; vuelve a intentarlo.")
    session = {**json.loads(creds.to_json()), "account": account, "level": level}
    session["scopes"] = sorted(granted)
    session["expiry"] = creds.expiry.isoformat() if creds.expiry else None
    save(session)
    return account


def logout(revoke=True):
    """Revoca el token en Google (si hay red) y lo borra del llavero.
    Devuelve False si no había sesión."""
    session = read()
    if session and revoke:
        data = urllib.parse.urlencode({"token": session["refresh_token"]}).encode()
        try:
            urllib.request.urlopen(urllib.request.Request(REVOKE, data=data), timeout=10).close()
        except OSError:
            pass   # sin red o ya revocado: se borra igual
    keyring = _keyring()
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except keyring.errors.PasswordDeleteError:
        return session is not None
    return True


def check(wait=3.5):
    """«connected», «expired», «disconnected» o «unknown» (sin red). Si el
    token sigue vigente no hace falta la red; si no, se intenta renovar con un
    límite de tiempo. Con la app de Google en modo prueba, la sesión caduca a
    los 7 días: mejor saberlo al arrancar que al pedir algo."""
    try:
        session = read()
    except GoogleError:
        return "unknown"
    if not session:
        return "disconnected"
    try:
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError:
        return "unknown"
    try:
        creds = Credentials.from_authorized_user_info(server_file(session))
    except (ValueError, KeyError):
        return "expired"
    if creds.valid:
        return "connected"
    outcome = []

    def refresh():
        try:
            creds.refresh(Request())
            save({**session, "token": creds.token,
                  "expiry": creds.expiry.isoformat() if creds.expiry else None})
            outcome.append("connected")
        except RefreshError:
            outcome.append("expired")
        except Exception:
            outcome.append("unknown")
    worker = threading.Thread(target=refresh, daemon=True)
    worker.start()
    worker.join(wait)
    return outcome[0] if outcome else "unknown"


def forget_old_mail():
    """Borra la sesión del antiguo conector de correo, si quedó en el llavero.
    Devuelve True si había una."""
    keyring = _keyring()
    try:
        keyring.delete_password(KEYRING_SERVICE, OLD_MAIL_USER)
    except keyring.errors.PasswordDeleteError:
        return False
    except Exception as exc:
        raise GoogleError(f"No pude limpiar el llavero ({type(exc).__name__}).") from None
    return True


def status():
    """Lo que se puede mostrar de la sesión: cuenta y nivel, nunca el token."""
    session = read()
    if not session:
        return {"connected": False}
    return {"connected": True, "account": session.get("account", ""), "level": session.get("level", "")}
