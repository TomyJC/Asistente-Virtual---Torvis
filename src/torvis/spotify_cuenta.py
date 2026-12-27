"""La sesión de Spotify del paquete «spotify» del catálogo.

Spotify no deja que una app compartida sirva a cualquiera, así que cada
usuario crea la suya (Client ID y Client Secret) y Torvis inicia la sesión con
ella. Todo, secreto incluido, se guarda solo en el llavero. Mientras el
servidor corre, torvis.lanzador escribe su spotify-config.json en memoria y
devuelve al llavero lo que el servidor renueve (Spotify puede rotar el token
de renovación).

Solo biblioteca estándar, salvo keyring (extra «correo»), que se importa
dentro de las funciones.
"""
import base64
import http.server
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from . import catalogo

KEYRING_SERVICE = "torvis"
KEYRING_USER = "catalogo.spotify"
KEYRING_APP = "catalogo.spotify.app"      # solo mientras se conecta desde la ventana
DASHBOARD = "https://developer.spotify.com/dashboard"
APPS = "https://www.spotify.com/account/apps/"
REDIRECT = "http://127.0.0.1:8888/callback"
AUTHORIZE = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
ME = "https://api.spotify.com/v1/me"
# Lo que spotify-mcp-server lee de su archivo (src/utils.ts, SpotifyConfig).
FIELDS = ("clientId", "clientSecret", "redirectUri", "accessToken", "refreshToken", "expiresAt")


class SpotifyError(RuntimeError):
    pass


def _keyring():
    try:
        from . import credentials
        return credentials.keyring_module()
    except ImportError:
        raise SpotifyError("Falta el llavero. Instálalo con: uv sync --inexact --extra correo") from None


def read():
    """La sesión guardada o None."""
    try:
        stored = _keyring().get_password(KEYRING_SERVICE, KEYRING_USER)
    except SpotifyError:
        raise
    except Exception as exc:  # cada backend del llavero lanza su propio tipo
        raise SpotifyError(f"No pude leer el llavero del sistema ({type(exc).__name__}).") from None
    try:
        session = json.loads(stored) if stored else None
    except ValueError:
        return None
    return session if isinstance(session, dict) and session.get("refreshToken") else None


def save(session):
    try:
        _keyring().set_password(KEYRING_SERVICE, KEYRING_USER, json.dumps(session))
    except SpotifyError:
        raise
    except Exception as exc:
        raise SpotifyError(f"No pude guardar la sesión en el llavero del sistema ({type(exc).__name__}).") from None


def server_file(session):
    return {key: session.get(key) for key in FIELDS}


def merge(session, written):
    """La sesión con lo que reescribió el servidor: solo sus campos, y nunca
    se pierde el token de renovación."""
    updated = dict(session)
    for key in FIELDS:
        if key in written and written[key] not in (None, ""):
            updated[key] = written[key]
    return updated


def authorize_url(client_id, state):
    return AUTHORIZE + "?" + urllib.parse.urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT,
        "scope": " ".join(catalogo.SPOTIFY_SCOPES), "state": state, "show_dialog": "true",
    })


def wait_for_code(state, timeout=300, port=8888, opener=webbrowser.open, url=""):
    """Espera la vuelta de Spotify en 127.0.0.1:8888/callback y devuelve el
    código. Un state distinto (otra pestaña, otra página) se rechaza."""
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            if query.get("state", [""])[0] != state:
                result["error"] = "La respuesta de Spotify no corresponde a este inicio de sesión."
            elif "error" in query:
                result["error"] = "Spotify no dio el permiso: " + query["error"][0][:100]
            else:
                result["code"] = query.get("code", [""])[0]
            body = ("Torvis ya está conectado a Spotify. Puedes cerrar esta pestaña." if "code" in result
                    else "No se pudo conectar Spotify. Vuelve a Torvis.").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    try:
        server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        raise SpotifyError(f"El puerto {port} está ocupado; ciérralo y vuelve a intentarlo.") from None
    server.timeout = 1
    try:
        if url:
            opener(url)
        deadline = time.monotonic() + timeout
        while not result and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if "error" in result:
        raise SpotifyError(result["error"])
    if not result.get("code"):
        raise SpotifyError("No llegó la respuesta de Spotify a tiempo.")
    return result["code"]


def post_token(client_id, client_secret, fields, opener=urllib.request.urlopen):
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    request = urllib.request.Request(TOKEN, data=urllib.parse.urlencode(fields).encode(),
                                     headers={"Authorization": "Basic " + basic,
                                              "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with opener(request, timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401):
            raise SpotifyError("Spotify rechazó el Client ID o el Client Secret. Revísalos en el panel "
                               "de tu app.") from None
        raise SpotifyError(f"Spotify respondió {exc.code} al pedir el token.") from None
    except (OSError, ValueError):
        raise SpotifyError("No pude hablar con Spotify; revisa la conexión.") from None


def profile(token, opener=urllib.request.urlopen):
    request = urllib.request.Request(ME, headers={"Authorization": "Bearer " + token})
    try:
        with opener(request, timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            # Modo desarrollo: solo entran las cuentas añadidas en la app.
            raise SpotifyError("Spotify no deja usar tu app con esta cuenta. En el panel de la app, en "
                               "«User Management», añade tu cuenta y vuelve a conectar.") from None
        raise SpotifyError(f"Spotify respondió {exc.code} al leer tu cuenta.") from None
    except (OSError, ValueError):
        raise SpotifyError("No pude hablar con Spotify; revisa la conexión.") from None


def login(client_id, client_secret, wait=wait_for_code, opener=urllib.request.urlopen, now=time.time):
    """Inicia sesión con la app del usuario y guarda todo en el llavero.
    Devuelve (cuenta, tipo de cuenta: «premium», «free»…)."""
    client_id, client_secret = check_app(client_id, client_secret)
    state = secrets.token_urlsafe(24)
    code = wait(state, url=authorize_url(client_id, state))
    tokens = post_token(client_id, client_secret,
                        {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT}, opener)
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise SpotifyError("Spotify no entregó los tokens; vuelve a intentarlo.")
    missing = sorted(set(catalogo.SPOTIFY_SCOPES) - set((tokens.get("scope") or "").split()))
    if missing:
        raise SpotifyError("Spotify no concedió todos los permisos: " + ", ".join(missing))
    me = profile(tokens["access_token"], opener)
    session = {"account": me.get("email") or me.get("display_name") or me.get("id") or "",
               "product": me.get("product") or "", "clientId": client_id, "clientSecret": client_secret,
               "redirectUri": REDIRECT, "accessToken": tokens["access_token"],
               "refreshToken": tokens["refresh_token"],
               "expiresAt": int((now() + int(tokens.get("expires_in") or 3600)) * 1000)}
    save(session)
    return session["account"], session["product"]


def check_app(client_id, client_secret):
    client_id, client_secret = str(client_id or "").strip(), str(client_secret or "").strip()
    if not (client_id.isalnum() and client_secret.isalnum()):
        raise SpotifyError("El Client ID y el Client Secret son letras y números; cópialos otra vez.")
    return client_id, client_secret


def save_app(client_id, client_secret):
    """La app que escribió el usuario en la ventana, para el inicio de sesión
    en segundo plano. En Windows ese proceso es otro y no hereda la entrada:
    la app espera en el llavero, nunca en su entorno ni en sus argumentos."""
    client_id, client_secret = check_app(client_id, client_secret)
    try:
        _keyring().set_password(KEYRING_SERVICE, KEYRING_APP, json.dumps([client_id, client_secret]))
    except SpotifyError:
        raise
    except Exception as exc:
        raise SpotifyError(f"No pude guardar la app en el llavero del sistema ({type(exc).__name__}).") from None


def take_app():
    """La app que dejó save_app(), y la borra del llavero."""
    keyring = _keyring()
    try:
        stored = keyring.get_password(KEYRING_SERVICE, KEYRING_APP)
        keyring.delete_password(KEYRING_SERVICE, KEYRING_APP)
    except Exception:
        stored = None
    try:
        client_id, client_secret = json.loads(stored or "")
    except (TypeError, ValueError):
        raise SpotifyError("No encontré los datos de tu app; vuelve a escribirlos.") from None
    return check_app(client_id, client_secret)


def logout():
    """Borra la sesión y la app del llavero. Spotify no tiene un servicio para
    revocar: el acceso se quita en APPS. Devuelve False si no había sesión."""
    keyring = _keyring()
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except keyring.errors.PasswordDeleteError:
        return False
    return True


def status():
    session = read()
    if not session:
        return {"connected": False}
    return {"connected": True, "account": session.get("account", ""), "product": session.get("product", "")}

