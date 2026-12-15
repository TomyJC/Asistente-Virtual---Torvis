"""Entrar en OpenRouter con la cuenta, en vez de copiar una clave.

OpenRouter ofrece este camino a cualquier aplicación local (OAuth con PKCE,
openrouter.ai/docs): el usuario permite el acceso en el navegador y OpenRouter
crea una clave solo para Torvis, que va directa al llavero. Se quita o se le
pone un límite de gasto en openrouter.ai/keys.
"""
import base64
import hashlib
import http.client
import json
import secrets
from pathlib import Path
from urllib.parse import urlencode

from .. import catalogo_estado, config
from ..mcp_oauth import Callback, LoginError

LOGIN = "ia:openrouter"
LOGIN_TIMEOUT = 600
PAGE = "https://openrouter.ai/auth"
HOST, KEYS = "openrouter.ai", "/api/v1/auth/keys"
SETTING = "motor.clave_openrouter"


def exchange(code, verifier, connect=http.client.HTTPSConnection):
    """La clave que corresponde a ese código. http.client no sigue
    redirecciones: el código solo va a openrouter.ai."""
    connection = connect(HOST, timeout=20)
    try:
        connection.request("POST", KEYS, json.dumps({
            "code": code, "code_verifier": verifier, "code_challenge_method": "S256"}),
            {"Content-Type": "application/json"})
        response = connection.getresponse()
        data = json.loads(response.read(65536) or b"{}")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise LoginError("No pude hablar con OpenRouter. Comprueba tu conexión.") from exc
    finally:
        connection.close()
    key = data.get("key") if isinstance(data, dict) else None
    if response.status != 200 or not isinstance(key, str) or not key:
        raise LoginError(f"OpenRouter no entregó el acceso ({response.status}).")
    return key


def login(path=None, open_browser=None, still_current=lambda: True, timeout=LOGIN_TIMEOUT, request=exchange):
    """Entra en el navegador y guarda la clave en el llavero, si el intento
    sigue vigente."""
    if open_browser is None:
        import webbrowser
        open_browser = webbrowser.open
    path = Path(path or config.config_path()).resolve()
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    # OpenRouter no devuelve «state»: lo hace la propia ruta, que no se adivina.
    callback = Callback("/" + secrets.token_urlsafe(24), None, "Ya puedes cerrar esta pestaña y volver a Torvis.")
    try:
        open_browser(PAGE + "?" + urlencode({"callback_url": callback.uri, "code_challenge": challenge,
                                             "code_challenge_method": "S256", "key_label": "Torvis"}))
        params = callback.wait(timeout)
    finally:
        callback.close()
    if params is None:
        raise LoginError("Se acabó el tiempo para terminar en el navegador.", "tiempo agotado")
    if not params.get("code"):
        raise LoginError("No concediste el acceso.", "denegado")
    key = request(params["code"], verifier)
    if not still_current():
        raise LoginError("Se canceló este inicio de sesión.", "cancelado")
    config.set_value(SETTING, key, path, from_stdin=True)


def login_state():
    state = catalogo_estado.read_login().get(LOGIN)
    state = state if isinstance(state, dict) else {}
    return {"estado": state.get("estado"), "error": state.get("error")}
