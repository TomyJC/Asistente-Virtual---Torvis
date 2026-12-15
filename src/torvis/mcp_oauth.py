"""Inicio de sesión OAuth de los MCP propios remotos (fase 4).

El SDK de MCP hace el trabajo de OAuth: descubre el servidor de
autorización, registra a Torvis como cliente, usa PKCE y renueva el token.
Aquí va lo que es de Torvis:

- Los tokens y el registro del cliente viven en el llavero, por servidor y
  atados a su dirección: si la dirección cambia, no se envían allí.
- El inicio de sesión abre el navegador y espera la vuelta en 127.0.0.1. Lo
  que obtiene se guarda en memoria y solo pasa al llavero al final, si ese
  intento sigue siendo el vigente: cancelar invalida un retorno tardío.
- El puente (torvis.lanzador) y Comprobar usan la sesión guardada sin poder
  abrir el navegador: si caduca y no se puede renovar, se pide iniciar sesión
  otra vez desde el panel.

Nunca se muestra un token, ni llega al modelo, al panel o a un archivo.
"""
import html
import http.server
import json
import threading
import time
from urllib.parse import parse_qs, urlparse

SERVICE = "torvis-mcp-oauth"   # llavero: «<id>» -> {"url", "tokens", "vence", "cliente"}
LOGIN_TIMEOUT = 300            # segundos para terminar en el navegador
CALLBACK = "/callback"


class LoginError(Exception):
    """El inicio de sesión no terminó; estado: «denegado», «tiempo agotado» o «error»."""

    def __init__(self, text, state="error"):
        super().__init__(text)
        self.state = state


def _keyring():
    from . import mcp_propios
    return mcp_propios._keyring()


class Storage:
    """TokenStorage del SDK sobre el llavero. Con memory=True (al iniciar
    sesión) no escribe nada hasta commit()."""

    def __init__(self, entry, store=None, memory=False):
        self.entry = entry
        self.store = store or _keyring()
        self.memory = {} if memory else None
        self.expiry = None

    def read(self):
        if self.memory is not None:
            return dict(self.memory)
        try:
            raw = self.store.get_password(SERVICE, self.entry["id"])
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {}
        if not isinstance(data, dict) or data.get("url") != self.entry["url"]:
            return {}   # la sesión de otra dirección nunca se usa en esta
        return data

    def write(self, data):
        data = {**data, "url": self.entry["url"]}
        if self.memory is not None:
            self.memory = data
        else:
            self.store.set_password(SERVICE, self.entry["id"], json.dumps(data))

    def commit(self):
        """Pasa al llavero lo obtenido en memoria (fin de un inicio de sesión)."""
        if self.memory is None or not self.memory.get("tokens"):
            raise LoginError("El servicio no entregó una sesión.")
        self.store.set_password(SERVICE, self.entry["id"], json.dumps(self.memory))

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        data = self.read()
        self.expiry = data.get("vence")
        return OAuthToken.model_validate(data["tokens"]) if data.get("tokens") else None

    async def set_tokens(self, tokens):
        data = self.read()
        value = tokens.model_dump(mode="json", exclude_none=True)
        old = data.get("tokens") or {}
        if not value.get("refresh_token") and old.get("refresh_token"):
            value["refresh_token"] = old["refresh_token"]   # una renovación puede no traer otro
        data["tokens"] = value
        data["vence"] = time.time() + tokens.expires_in if tokens.expires_in else None
        self.expiry = data["vence"]
        self.write(data)

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        data = self.read()
        return OAuthClientInformationFull.model_validate(data["cliente"]) if data.get("cliente") else None

    async def set_client_info(self, client_info):
        data = self.read()
        data["cliente"] = client_info.model_dump(mode="json", exclude_none=True)
        self.write(data)


def connected(entry, store=None):
    """True si hay una sesión guardada para esta dirección."""
    try:
        return bool(Storage(entry, store).read().get("tokens"))
    except Exception:
        return False


def forget(identifier, store=None):
    try:
        (store or _keyring()).delete_password(SERVICE, identifier)
    except Exception:
        pass


def provider(entry, storage, redirect_handler=None, callback_handler=None, redirect_uri=None):
    """El OAuthClientProvider del SDK. Sin manejadores (el puente, Comprobar)
    no puede abrir el navegador: solo usa y renueva la sesión guardada."""
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import OAuthClientMetadata

    class Provider(OAuthClientProvider):
        async def _initialize(self):
            # El SDK calcula la caducidad al recibir el token, no al leerlo:
            # sin esto, un token caducado de ayer se daría por bueno, el
            # servidor diría 401 y se intentaría un inicio de sesión completo
            # en vez de renovarlo.
            await super()._initialize()
            if storage.expiry:
                self.context.token_expiry_time = storage.expiry

    metadata = OAuthClientMetadata(
        client_name="Torvis", redirect_uris=[redirect_uri or f"http://127.0.0.1{CALLBACK}"],
        grant_types=["authorization_code", "refresh_token"], response_types=["code"],
        token_endpoint_auth_method="none")
    return Provider(server_url=entry["url"], client_metadata=metadata, storage=storage,
                    redirect_handler=redirect_handler, callback_handler=callback_handler)


class Callback:
    """Un servidor HTTP mínimo en 127.0.0.1 que recibe la vuelta del
    navegador (code, state, iss o error) una sola vez. Con state, ignora una
    vuelta que no lo traiga: otro programa no puede estropear el intento."""

    def __init__(self, path=CALLBACK, state=None, done_text="Torvis ya tiene acceso. Puedes cerrar esta pestaña."):
        result, done = {}, threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urlparse(self.path)
                query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
                if parsed.path != path or done.is_set() or state is not None and query.get("state") != state:
                    self.send_error(404)
                    return
                result.update(query)
                done.set()
                ok = "code" in query and "error" not in query
                text = (done_text if ok
                        else "No se concedió el acceso. Puedes cerrar esta pestaña y volver al panel.")
                body = f"<!doctype html><meta charset=utf-8><title>Torvis</title><p>{html.escape(text)}</p>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_args):
                pass   # la consulta lleva el código: no se anota en ningún sitio

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.uri = f"http://127.0.0.1:{self.server.server_address[1]}{path}"
        self.result, self.done = result, done
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait(self, timeout):
        return dict(self.result) if self.done.wait(timeout) else None

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def login(entry, store=None, open_browser=None, still_current=lambda: True, timeout=LOGIN_TIMEOUT):
    """Inicia sesión en el navegador y, si el intento sigue vigente, guarda
    la sesión en el llavero. Devuelve las herramientas del servidor."""
    import anyio
    from mcp.shared.auth import AuthorizationCodeResult

    from . import mcp_propios

    if open_browser is None:
        import webbrowser
        open_browser = webbrowser.open
    storage = Storage(entry, store, memory=True)
    callback = Callback()
    # El SDK puede envolver un error del navegador en otro del transporte:
    # se anota aquí para decir el motivo real (cancelado, tiempo, denegado).
    failure = []

    def fail(text, state="error"):
        failure.append(LoginError(text, state))
        raise failure[-1]

    async def redirect(url):
        if urlparse(url).scheme != "https" and not url.startswith(("http://127.0.0.1", "http://localhost")):
            fail("El servicio pidió abrir una dirección sin cifrar; no la abro.")
        open_browser(url)

    async def wait():
        params = await anyio.to_thread.run_sync(callback.wait, timeout)
        if params is None:
            fail("Se acabó el tiempo para terminar en el navegador.", "tiempo agotado")
        if params.get("error"):
            denied = params["error"] == "access_denied"
            fail("No concediste el acceso." if denied else "El servicio rechazó el inicio de sesión.",
                 "denegado" if denied else "error")
        if not params.get("code"):
            fail("El navegador volvió sin código de acceso.")
        return AuthorizationCodeResult(code=params["code"], state=params.get("state"), iss=params.get("iss"))

    try:
        auth = provider(entry, storage, redirect, wait, callback.uri)
        tools = mcp_propios.list_tools(entry, auth=auth, timeout=timeout + 60)
    except Exception as exc:
        if failure:
            raise failure[0] from None
        if isinstance(exc, mcp_propios.McpError):
            raise LoginError(str(exc)) from None
        raise LoginError(f"El servicio no completó el inicio de sesión ({type(exc).__name__}).") from None
    finally:
        callback.close()
    if not still_current():
        raise LoginError("Se canceló este inicio de sesión.", "cancelado")
    storage.commit()
    return tools
