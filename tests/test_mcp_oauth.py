"""MCP propios remotos con inicio de sesión (OAuth), contra un servidor de
autorización de prueba delante de un servidor MCP real en 127.0.0.1."""
import base64
import hashlib
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode

from tests.test_mcp_propios import FakeKeyring
from torvis import fuentes, lanzador, mcp_oauth
from torvis import mcp_propios as mcp


class AuthServer:
    """Descubrimiento (RFC 9728 y 8414), registro dinámico, /authorize con
    PKCE, /token (código y renovación) y /mcp protegido con Bearer."""

    def __init__(self, inner, port):
        self.inner, self.port = inner, port
        self.base = f"http://127.0.0.1:{port}"
        self.deny = False
        self.codes, self.valid = {}, set()
        self.issued = 0
        self.refreshes = 0
        self.authorizations = 0

    async def body(self, receive):
        chunks = b""
        while True:
            message = await receive()
            chunks += message.get("body", b"")
            if not message.get("more_body"):
                return chunks

    async def reply(self, send, status, payload=None, headers=()):
        data = json.dumps(payload).encode() if payload is not None else b""
        head = [(b"content-type", b"application/json"), *headers]
        await send({"type": "http.response.start", "status": status, "headers": head})
        await send({"type": "http.response.body", "body": data})

    def token(self):
        self.issued += 1
        token = f"tok-{self.issued}"
        self.valid.add(token)
        return {"access_token": token, "token_type": "bearer", "expires_in": 3600, "refresh_token": f"r-{self.issued}"}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        path = scope["path"]
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        query = {k: v[0] for k, v in parse_qs(scope.get("query_string", b"").decode()).items()}
        if path == "/.well-known/oauth-protected-resource/mcp":
            return await self.reply(send, 200, {"resource": self.base + "/mcp", "authorization_servers": [self.base]})
        if path.startswith("/.well-known/oauth-authorization-server"):
            return await self.reply(send, 200, {
                "issuer": self.base, "authorization_endpoint": self.base + "/authorize",
                "token_endpoint": self.base + "/token", "registration_endpoint": self.base + "/register",
                "response_types_supported": ["code"], "code_challenge_methods_supported": ["S256"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "token_endpoint_auth_methods_supported": ["none"]})
        if path.startswith("/.well-known/"):
            return await self.reply(send, 404)
        if path == "/register":
            meta = json.loads(await self.body(receive))
            return await self.reply(send, 201, {**meta, "client_id": "cliente-torvis"})
        if path == "/authorize":
            self.authorizations += 1
            target = query["redirect_uri"]
            if self.deny:
                params = {"error": "access_denied", "state": query["state"]}
            else:
                code = f"codigo-{len(self.codes)}"
                self.codes[code] = query["code_challenge"]
                params = {"code": code, "state": query["state"], "iss": self.base}
            location = target + "?" + urlencode(params)
            await send({"type": "http.response.start", "status": 302, "headers": [(b"location", location.encode())]})
            return await send({"type": "http.response.body", "body": b""})
        if path == "/token":
            form = {k: v[0] for k, v in parse_qs((await self.body(receive)).decode()).items()}
            if form.get("grant_type") == "authorization_code":
                challenge = self.codes.pop(form.get("code"), None)
                verifier = form.get("code_verifier", "").encode()
                expected = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).rstrip(b"=").decode()
                if challenge is None or challenge != expected:
                    return await self.reply(send, 400, {"error": "invalid_grant"})
                return await self.reply(send, 200, self.token())
            if form.get("grant_type") == "refresh_token":
                self.refreshes += 1
                return await self.reply(send, 200, self.token())
            return await self.reply(send, 400, {"error": "unsupported_grant_type"})
        if path.startswith("/mcp"):
            token = headers.get("authorization", "").removeprefix("Bearer ")
            if token not in self.valid:
                challenge = f'Bearer resource_metadata="{self.base}/.well-known/oauth-protected-resource/mcp"'
                return await self.reply(send, 401, {"error": "invalid_token"},
                                        [(b"www-authenticate", challenge.encode())])
        return await self.inner(scope, receive, send)


def browser(url):
    """Un navegador que acepta solo: sigue las redirecciones hasta 127.0.0.1."""
    threading.Thread(target=lambda: urllib.request.urlopen(url, timeout=10).read(), daemon=True).start()


class OAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import uvicorn
        from mcp.server.mcpserver import MCPServer

        server = MCPServer("prueba")

        @server.tool()
        def leer(nombre: str) -> str:
            """Lee una nota."""
            return f"nota {nombre}"

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            cls.port = probe.getsockname()[1]
        cls.auth = AuthServer(server.streamable_http_app(), cls.port)
        cls.server = uvicorn.Server(uvicorn.Config(cls.auth, host="127.0.0.1", port=cls.port, log_level="error"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.monotonic() + 15
        while not cls.server.started and time.monotonic() < deadline:
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(10)

    def setUp(self):
        self.auth.deny = False
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(self.temp.name) / "config"),
                                      "XDG_STATE_HOME": str(Path(self.temp.name) / "state")})
        env.start()
        self.addCleanup(env.stop)
        self.store = FakeKeyring()
        keyring = patch.object(mcp, "_keyring", return_value=self.store)
        keyring.start()
        self.addCleanup(keyring.stop)

    def raw(self, **extra):
        return {"nombre": "Notas", "transporte": "remoto", "url": f"http://127.0.0.1:{self.port}/mcp",
                "acceso": "oauth", **extra}

    def saved(self):
        return mcp.save(self.raw())

    def test_check_detects_that_the_service_asks_to_sign_in(self):
        entry = mcp.validate(self.raw(acceso=None))
        with self.assertRaises(mcp.McpError) as caught:
            mcp.list_tools(entry, {})
        self.assertTrue(caught.exception.oauth)
        self.assertIn("iniciar sesión", str(caught.exception))

    def test_sign_in_stores_the_session_in_the_keyring_only(self):
        entry = self.saved()
        tools = mcp_oauth.login(entry, open_browser=browser, timeout=20)
        self.assertEqual([t["nombre"] for t in tools], ["leer"])
        stored = json.loads(self.store.get_password(mcp_oauth.SERVICE, "notas"))
        self.assertEqual(stored["url"], entry["url"])
        self.assertTrue(stored["tokens"]["access_token"].startswith("tok-"))
        self.assertNotIn("tok-", mcp.file_path().read_text(encoding="utf-8"), "el archivo nunca lleva un token")
        self.assertTrue(mcp_oauth.connected(entry))
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.notas")
        self.assertIsNone(row["motivo"])
        self.assertTrue(row["sesion"])
        self.assertNotIn("tok-", json.dumps(row), "el panel nunca ve un token")
        # Comprobar y el puente usan la sesión guardada, sin navegador.
        self.assertEqual([t["nombre"] for t in mcp.list_tools(entry)], ["leer"])
        url, headers, auth = lanzador.remote("torvis.notas")
        self.assertEqual((url, headers), (entry["url"], {}))
        self.assertIsNotNone(auth)

    def test_an_expired_token_is_renewed_without_the_browser(self):
        entry = self.saved()
        mcp_oauth.login(entry, open_browser=browser, timeout=20)
        data = json.loads(self.store.get_password(mcp_oauth.SERVICE, "notas"))
        self.auth.valid.discard(data["tokens"]["access_token"])   # el servidor ya no lo acepta
        data["vence"] = time.time() - 60                         # y caducó ayer
        self.store.set_password(mcp_oauth.SERVICE, "notas", json.dumps(data))
        before, logins = self.auth.refreshes, self.auth.authorizations
        self.assertEqual([t["nombre"] for t in mcp.list_tools(entry)], ["leer"])
        self.assertEqual(self.auth.refreshes, before + 1)
        self.assertEqual(self.auth.authorizations, logins, "sin abrir el navegador")
        renewed = json.loads(self.store.get_password(mcp_oauth.SERVICE, "notas"))
        self.assertNotEqual(renewed["tokens"]["access_token"], data["tokens"]["access_token"])

    def test_without_a_session_nothing_opens_and_it_is_explained(self):
        entry = self.saved()
        logins = self.auth.authorizations
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.notas")
        self.assertIn("iniciar sesión", row["motivo"])
        self.assertFalse(row["sesion"])
        with self.assertRaises(mcp.McpError) as caught:
            mcp.list_tools(entry)
        self.assertIn("inicia sesión desde Gestionar", str(caught.exception))
        self.assertEqual(self.auth.authorizations, logins, "el puente y Comprobar nunca abren el navegador")

    def test_denying_access_stores_nothing(self):
        entry = self.saved()
        self.auth.deny = True
        with self.assertRaises(mcp_oauth.LoginError) as caught:
            mcp_oauth.login(entry, open_browser=browser, timeout=20)
        self.assertEqual(caught.exception.state, "denegado")
        self.assertIsNone(self.store.get_password(mcp_oauth.SERVICE, "notas"))

    def test_a_cancelled_attempt_does_not_connect_even_if_the_browser_returns(self):
        entry = self.saved()
        with self.assertRaises(mcp_oauth.LoginError) as caught:
            mcp_oauth.login(entry, open_browser=browser, still_current=lambda: False, timeout=20)
        self.assertEqual(caught.exception.state, "cancelado")
        self.assertIsNone(self.store.get_password(mcp_oauth.SERVICE, "notas"))

    def test_time_runs_out_if_the_browser_never_returns(self):
        entry = self.saved()
        with self.assertRaises(mcp_oauth.LoginError) as caught:
            mcp_oauth.login(entry, open_browser=lambda _url: None, timeout=1)
        self.assertEqual(caught.exception.state, "tiempo agotado")

    def test_the_session_is_bound_to_the_address(self):
        entry = self.saved()
        mcp_oauth.login(entry, open_browser=browser, timeout=20)
        moved = {**entry, "url": "https://otro.ejemplo/mcp"}
        self.assertFalse(mcp_oauth.connected(moved), "otra dirección no usa esta sesión")
        mcp.save({**self.raw(), "url": "https://otro.ejemplo/mcp"})
        self.assertIsNone(self.store.get_password(mcp_oauth.SERVICE, "notas"), "cambiarla en el panel la olvida")

    def test_removing_the_server_forgets_its_session(self):
        entry = self.saved()
        mcp_oauth.login(entry, open_browser=browser, timeout=20)
        mcp.remove("notas")
        self.assertEqual(self.store.data, {})


class DefinitionTests(unittest.TestCase):
    def test_sign_in_and_a_key_header_do_not_mix(self):
        with self.assertRaises(mcp.McpError):
            mcp.validate({"nombre": "x", "transporte": "remoto", "url": "https://a.ejemplo/mcp", "acceso": "oauth",
                          "cabeceras": ["Authorization"]})
        with self.assertRaises(mcp.McpError):
            mcp.validate({"nombre": "x", "transporte": "remoto", "url": "https://a.ejemplo/mcp", "acceso": "otro"})

    def test_switching_to_sign_in_breaks_the_seal(self):
        plain = mcp.validate({"nombre": "x", "transporte": "remoto", "url": "https://a.ejemplo/mcp"})
        login = mcp.validate({"nombre": "x", "transporte": "remoto", "url": "https://a.ejemplo/mcp", "acceso": "oauth"})
        self.assertNotIn("acceso", plain, "sin OAuth la definición (y su huella) es la de la fase 3")
        self.assertNotEqual(mcp.fingerprint(plain), mcp.fingerprint(login))

    def test_the_browser_only_opens_encrypted_or_local_addresses(self):
        import anyio
        opened = []
        entry = mcp.validate({"nombre": "x", "transporte": "remoto", "url": "https://a.ejemplo/mcp", "acceso": "oauth"})

        def fake_tools(entry, auth=None, timeout=0):
            anyio.run(auth.context.redirect_handler, "http://phishing.ejemplo/login")

        with patch.object(mcp, "list_tools", fake_tools):
            with self.assertRaises(mcp_oauth.LoginError):
                mcp_oauth.login(entry, FakeKeyring(), open_browser=opened.append, timeout=1)
        self.assertEqual(opened, [])


class CancelTests(unittest.TestCase):
    def test_cancel_only_kills_that_sign_in_process(self):
        from torvis import catalogo_estado, cli
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"XDG_STATE_HOME": temp}):
            killed = []
            catalogo_estado.save_login("mcp:notas", {"estado": "en curso", "intento": "a", "pid": os.getpid()})
            cli.mcp_login_cancel("notas", kill=lambda pid, sig: killed.append(pid))
            self.assertEqual(killed, [], "este proceso no es un --mcp-login: no se toca")
            self.assertEqual(catalogo_estado.read_login()["mcp:notas"], {"estado": "cancelado"})


if __name__ == "__main__":
    unittest.main()
