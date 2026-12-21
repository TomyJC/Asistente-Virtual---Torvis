"""Entrar con ChatGPT: usar el plan del usuario (Go, Plus, Pro o Business) en
vez de una clave de OpenAI.

Es el inicio de sesión que OpenAI ofrece a las aplicaciones de código abierto
que corren en el equipo del usuario (developers.openai.com/siwc, leído el 15
de diciembre de 2026). Cada usuario registra su propio Torvis al autorizarlo:
no hay una clave de Torvis que repartir.

- El usuario entra en su navegador; Torvis nunca ve su contraseña.
- La sesión vive solo en el llavero. El token de acceso va solo a
  api.openai.com y el de renovación solo a auth.openai.com, sin seguir
  redirecciones. Nunca al panel, al modelo, a un archivo ni a un mensaje.
- El token de renovación cambia en cada uso: se renueva con un cerrojo entre
  procesos (el panel lista modelos mientras Torvis trabaja).
"""
import base64
import hashlib
import hmac
import http.client
import json
import secrets
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .. import catalogo_estado, config, credentials, sistema
from ..mcp_oauth import Callback, LoginError
from .proveedores import ProviderError, decode

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
REVOKE = ISSUER + "/api/accounts/oauth/revoke"
KEYS = ISSUER + "/.well-known/jwks.json"
RESOURCE = "https://api.openai.com/v1"
REGISTER = "dynamic_agent_client"          # solo para registrarse; el id propio llega en la vuelta
PLAN = "chatgpt.tokens.use.direct"         # el permiso de usar el plan: el usuario puede negarlo
SCOPES = "openid profile email offline_access resource.invoke " + PLAN
USAGE = "https://chatgpt.com/settings/usage"
CALLBACK = "/auth/callback"
SETTING, DEST = "motor.clave_chatgpt", "engine_key_chatgpt"
LOGIN = "ia:chatgpt"                       # su estado en catalogo_estado.LOGIN_FILE
LOGIN_TIMEOUT = 300
MARGIN = 120                               # segundos antes de caducar en que ya se renueva
TIMEOUT = 20
# Con estos errores el token de renovación ya no sirve: hay que entrar otra vez.
EXPIRED = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
           "refresh_token_invalidated", "refresh_token_reused"}
AGAIN = "Tu sesión de ChatGPT caducó o la desconectaste. Vuelve a conectarla en el panel de Torvis."


def call(url, form=None, connect=http.client.HTTPSConnection):
    """(estado, datos) de auth.openai.com. http.client no sigue redirecciones."""
    parts = urlsplit(url)
    connection = connect(parts.hostname, timeout=TIMEOUT)
    try:
        if form is None:
            connection.request("GET", parts.path)
        else:
            connection.request("POST", parts.path, body=urlencode(form).encode(),
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
        response = connection.getresponse()
        return response.status, decode(response.read(1024 * 1024)) or {}
    except (OSError, http.client.HTTPException) as exc:
        raise ProviderError("No pude conectar con ChatGPT. Revisa tu conexión.") from exc
    finally:
        connection.close()


def error_code(data):
    error = data.get("error")
    return str((error.get("code") or error.get("type")) if isinstance(error, dict) else error or "")


def host_id(folder=None):
    """El identificador de este equipo que pide OpenAI: uno al azar, siempre el mismo."""
    path = Path(folder or catalogo_estado.state_dir()) / "chatgpt-equipo"
    try:
        value = path.read_text(encoding="utf-8").strip()
        if value == f"urn:uuid:{uuid.UUID(value.removeprefix('urn:uuid:'))}":
            return value
    except (OSError, ValueError):
        pass
    value = f"urn:uuid:{uuid.uuid4()}"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(value + "\n", encoding="utf-8")
    return value


# --- La sesión guardada ---------------------------------------------------------

class Session:
    """La sesión del llavero, renovada cuando hace falta. Vale como clave de
    proveedores.Client: token() da el de acceso vigente."""

    def __init__(self, path=None, folder=None, request=call, clock=time.time):
        self.path = Path(path or config.config_path()).resolve()
        self.folder = Path(folder or catalogo_estado.state_dir())
        self.request, self.clock = request, clock
        self.data = None

    def __repr__(self):
        return "Session(ChatGPT)"   # nunca los tokens, tampoco en un error

    def read(self):
        try:
            data = decode(credentials.read(self.path, DEST))
        except credentials.CredentialError as exc:
            raise ProviderError(str(exc)) from None
        if data is None:
            raise ProviderError(AGAIN)
        return data

    def fresh(self):
        return bool(self.data and self.data.get("access_token")
                    and self.data.get("vence", 0) - MARGIN > self.clock())

    def token(self):
        if self.fresh():
            return self.data["access_token"]
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.folder / "chatgpt.lock", "w", encoding="utf-8") as lock:
            sistema.lock(lock)
            self.data = self.read()   # otro proceso pudo renovarla mientras se esperaba
            if not self.fresh():
                self.refresh()
        return self.data["access_token"]

    def refresh(self):
        data = self.data
        if not data.get("refresh_token"):
            raise ProviderError(AGAIN)
        status, reply = self.request(TOKEN, {
            "grant_type": "refresh_token", "client_id": data["client_id"],
            "refresh_token": data["refresh_token"], "resource": RESOURCE})
        if status != 200 or not reply.get("access_token"):
            if error_code(reply) in EXPIRED:
                # Se conserva el registro: al volver a entrar es el mismo Torvis.
                self.store({k: v for k, v in data.items() if k not in ("access_token", "refresh_token", "vence")})
                raise ProviderError(AGAIN)
            raise ProviderError(f"ChatGPT no renovó la sesión ({status}). Prueba en un rato.")
        self.store({**data, **tokens(reply, self.clock()),
                    "refresh_token": reply.get("refresh_token") or data["refresh_token"]})

    def store(self, data):
        self.data = data
        credentials.save(self.path, json.dumps(data), DEST)


def tokens(reply, now):
    expires = reply.get("expires_in")
    return {"access_token": reply["access_token"],
            "vence": now + (expires if isinstance(expires, int | float) else 3600)}


# --- Entrar ----------------------------------------------------------------------

def verify(token, client_id, nonce, keys):
    """Los datos del token de identidad, comprobada su firma y que es para
    este Torvis y este intento."""
    try:
        import jwt
    except ImportError:
        raise LoginError("Falta el extra «correo» de Torvis, que trae lo necesario para entrar.") from None
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        key = next(k for k in jwt.PyJWKSet.from_dict(keys).keys if k.key_id == kid)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=client_id, issuer=ISSUER, leeway=60,
                            options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except (jwt.PyJWTError, StopIteration) as exc:
        raise LoginError("No pude comprobar la identidad que devolvió ChatGPT.") from exc
    if not hmac.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise LoginError("La respuesta de ChatGPT no corresponde a este intento.")
    return claims


def saved(path):
    """El registro guardado, para volver a entrar como el mismo Torvis, o {}."""
    try:
        data = decode(credentials.read(path, DEST)) or {}
    except credentials.CredentialError:
        return {}
    return data if data.get("client_id") and data.get("sub") else {}


def login(path=None, folder=None, open_browser=None, still_current=lambda: True, timeout=LOGIN_TIMEOUT,
          request=call, clock=time.time):
    """Entra en el navegador y guarda la sesión en el llavero, si el intento
    sigue vigente. LoginError si no termina."""
    if open_browser is None:
        import webbrowser
        open_browser = webbrowser.open
    path = Path(path or config.config_path()).resolve()
    known = saved(path)
    verifier, state, nonce = (secrets.token_urlsafe(48) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    callback = Callback(CALLBACK, state, "Ya puedes cerrar esta pestaña y volver a Torvis.")
    query = {"client_id": known.get("client_id") or REGISTER, "ext_agent_host_id": host_id(folder),
             "response_type": "code", "redirect_uri": callback.uri, "scope": SCOPES, "resource": RESOURCE,
             "state": state, "nonce": nonce, "code_challenge_method": "S256", "code_challenge": challenge}
    if not known:
        query["agent_name_hint"] = "Torvis"
    elif known.get("id_token"):
        query["id_token_hint"] = known["id_token"]
    try:
        open_browser(AUTHORIZE + "?" + urlencode(query))
        params = callback.wait(timeout)
    finally:
        callback.close()
    if params is None:
        raise LoginError("Se acabó el tiempo para terminar en el navegador.", "tiempo agotado")
    if params.get("error"):
        denied = params["error"] == "access_denied"
        raise LoginError("No concediste el acceso." if denied else "ChatGPT rechazó el inicio de sesión.",
                         "denegado" if denied else "error")
    issued = params.get("client_id")
    if known and issued not in (None, known["client_id"]):
        raise LoginError("Entraste con otra cuenta. Desconecta ChatGPT en Torvis y vuelve a conectarlo.")
    client_id = known.get("client_id") or issued
    if not params.get("code") or not client_id or client_id == REGISTER:
        raise LoginError("ChatGPT no completó el registro. Vuelve a intentarlo.")
    try:
        status, reply = request(TOKEN, {
            "grant_type": "authorization_code", "client_id": client_id, "code": params["code"],
            "code_verifier": verifier, "redirect_uri": callback.uri, "resource": RESOURCE})
        if status != 200 or not reply.get("access_token") or not reply.get("id_token"):
            raise LoginError(f"ChatGPT no entregó una sesión ({status}).")
        claims = verify(reply["id_token"], client_id, nonce, request(KEYS)[1])
    except ProviderError as exc:
        raise LoginError(str(exc)) from None
    if known and claims["sub"] != known["sub"]:
        raise LoginError("Entraste con otra cuenta. Desconecta ChatGPT en Torvis y vuelve a conectarlo.")
    if PLAN not in str(reply.get("scope") or "").split():
        raise LoginError("Entraste, pero sin permitir que Torvis use tu plan. Vuelve a intentarlo y deja activado "
                         "«Usar tu plan de ChatGPT».", "denegado")
    if not reply.get("refresh_token"):
        raise LoginError("ChatGPT no entregó una sesión que se pueda renovar.")
    if not still_current():
        raise LoginError("Se canceló este inicio de sesión.", "cancelado")
    config.set_value(SETTING, json.dumps({
        **tokens(reply, clock()), "client_id": client_id, "sub": claims["sub"], "id_token": reply["id_token"],
        "refresh_token": reply["refresh_token"]}), path, from_stdin=True)


def revoke(path=None, request=call):
    """Cierra la sesión en OpenAI antes de borrarla aquí. False si no se pudo
    confirmar: el usuario la quita entonces desde los ajustes de ChatGPT."""
    data = saved(Path(path or config.config_path()).resolve())
    if not data.get("refresh_token"):
        return True
    try:
        status, _ = request(REVOKE, {"token": data["refresh_token"], "token_type_hint": "refresh_token",
                                     "client_id": data["client_id"]})
    except ProviderError:
        return False
    return status == 200


def login_state():
    """Cómo va el inicio de sesión, para el panel: sin ningún dato de la cuenta."""
    state = catalogo_estado.read_login().get(LOGIN)
    state = state if isinstance(state, dict) else {}
    return {"estado": state.get("estado"), "error": state.get("error")}


# --- La API Responses --------------------------------------------------------------
# Este acceso solo admite /responses (no /chat/completions), sin guardar nada en
# OpenAI, con streaming y con las herramientas dentro de un espacio de nombres.
SPACE = "torvis"
PROBLEMS = {
    "subscription_sharing_usage_limit_exceeded":
        "Llegaste al límite de tu plan de ChatGPT, o al que pusiste para Torvis. Míralo en " + USAGE + ".",
    "subscription_sharing_workplace_individual_usage_limit_exceeded":
        "Llegaste al límite que puso tu organización. Míralo en " + USAGE + ".",
    "subscription_sharing_user_not_eligible":
        "Tu cuenta de ChatGPT no permite usar el plan en otras aplicaciones: hace falta Go, Plus, Pro o "
        "Business, y que tu organización no lo bloquee.",
    "subscription_sharing_usage_unavailable": "ChatGPT no pudo comprobar tu plan. Prueba en un rato.",
    "subscription_sharing_user_unavailable": "ChatGPT no pudo comprobar tu cuenta. Prueba en un rato.",
    "subscription_sharing_invalid_user": AGAIN,
}


def body(model, messages, tools, search=False):
    request = {"model": model, "store": False, "stream": True,
               "instructions": "\n\n".join(m["content"] for m in messages if m["role"] == "system"),
               "input": [item for m in messages for item in items(m)]}
    if tools:
        # strict: sin decirlo, esta API exigiría todos los campos como obligatorios.
        request["tools"] = [{"type": "namespace", "name": SPACE, "description": "Las herramientas de Torvis.",
                             "tools": [{"type": "function", "strict": False, **t["function"]} for t in tools]}]
    if search:
        # El buscador de OpenAI, solo en su índice: no abre direcciones a pedido
        # de una página, que podrían llevarse datos.
        request.setdefault("tools", []).append({"type": "web_search", "external_web_access": False})
    return request


def items(message):
    """Un mensaje de Torvis (ver proveedores.py) como elementos de «input»."""
    role, text = message["role"], message.get("content") or ""
    if role == "user":
        yield {"role": "user", "content": text}
    elif role == "assistant":
        if text:
            yield {"role": "assistant", "content": text}
        for call_ in message.get("tool_calls") or []:
            arguments = call_["arguments"] if isinstance(call_["arguments"], dict) else {}
            yield {"type": "function_call", "call_id": call_["id"], "namespace": SPACE, "name": call_["name"],
                   "arguments": json.dumps(arguments, ensure_ascii=False)}
    elif role == "tool":
        yield {"type": "function_call_output", "call_id": message["tool_call_id"], "output": text}
        if message.get("images"):
            yield {"role": "user", "content": [
                {"type": "input_text", "text": f"Imagen que devolvió {message['name']}:"},
                *({"type": "input_image", "image_url": f"data:{kind};base64,{data}"}
                  for kind, data in message["images"])]}


def problem(error, fallback):
    """Un error de la API como texto para el usuario."""
    error = error if isinstance(error, dict) else {}
    known = PROBLEMS.get(str(error.get("code") or ""))
    detail = " ".join(str(error.get("message") or "").split())[:200]
    failure = ProviderError(known or (f"ChatGPT: {detail}" if detail else fallback))
    failure.unsupported = error.get("code") == "subscription_sharing_unsupported_capability"
    return failure


def event(line):
    """Un evento del streaming como dict, o None."""
    text = line.decode("utf-8", errors="replace").strip()
    return decode(text[5:]) if text.startswith("data:") else None

