"""Entrar con ChatGPT (motores/chatgpt.py): sesión, renovación y la API Responses."""
import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from torvis import cli, config, credentials
from torvis.mcp_oauth import LoginError
from torvis.motores import chatgpt, modelos
from torvis.motores.proveedores import Client, ProviderError, Reply

TOOL = {"type": "function", "function": {"name": "Bash", "description": "d", "parameters": {"type": "object"}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.path = (self.folder / "config.toml").resolve()
        self.keyring = {}

        def read(path, dest="azure_key"):
            if dest not in self.keyring:
                raise credentials.CredentialError("No está en el llavero.")
            return self.keyring[dest]
        for name, double in (("read", read),
                             ("save", lambda path, value, dest="azure_key": self.keyring.update({dest: value})),
                             ("delete", lambda path, dest="azure_key": self.keyring.pop(dest, None))):
            patcher = patch(f"torvis.credentials.{name}", double)
            patcher.start()
            self.addCleanup(patcher.stop)

    @property
    def stored(self):
        return json.loads(self.keyring[chatgpt.DEST])

    def keep(self, **data):
        self.keyring[chatgpt.DEST] = json.dumps({"client_id": "oaiapp_1", "sub": "u1", "id_token": "id",
                                                 "access_token": "acceso", "refresh_token": "r1", "vence": 5000,
                                                 **data})


@unittest.skipUnless(importlib.util.find_spec("jwt") and importlib.util.find_spec("cryptography"), "sin PyJWT")
class LoginTests(Base):
    @classmethod
    def setUpClass(cls):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        cls.key, cls.other = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key()))
        cls.keys = {"keys": [{**public, "kid": "k1", "use": "sig", "alg": "RS256"}]}

    def login(self, scope=chatgpt.SCOPES, back=None, sign=None, claims=None, current=True, status=200):
        """Hace de navegador y de OpenAI."""
        import time

        import jwt
        self.sent = []

        def browser(url):
            self.query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            self.assertTrue(url.startswith("https://auth.openai.com/api/accounts/authorize?"))
            params = {"state": self.query["state"], "code": "c1", "client_id": "oaiapp_1", **(back or {})}
            url = self.query["redirect_uri"]
            with self.assertRaises(urllib.error.HTTPError):   # otro programa, sin el state, no cuenta
                urllib.request.urlopen(url + "?code=malo&state=otro", timeout=5)
            params = {k: v for k, v in params.items() if v is not None}
            threading.Thread(target=lambda: urllib.request.urlopen(url + "?" + urlencode(params), timeout=5).read(),
                             daemon=True).start()

        def request(url, form=None):
            self.sent.append((url, form))
            if url == chatgpt.KEYS:
                return 200, self.keys
            now = int(time.time())
            token = jwt.encode({"iss": chatgpt.ISSUER, "aud": form["client_id"], "sub": "u1", "iat": now,
                                "exp": now + 600, "nonce": self.query["nonce"], **(claims or {})},
                               sign or self.key, algorithm="RS256", headers={"kid": "k1"})
            return status, {"access_token": "a1", "refresh_token": "r1", "id_token": token, "expires_in": 3600,
                            "scope": scope}
        chatgpt.login(self.path, self.folder, browser, lambda: current, 10, request, lambda: 1000)

    def test_the_first_time_registers_this_torvis(self):
        self.login()
        query = self.query
        self.assertEqual((query["client_id"], query["agent_name_hint"]), ("dynamic_agent_client", "Torvis"))
        self.assertRegex(query["redirect_uri"], r"^http://127\.0\.0\.1:\d+/auth/callback$")
        self.assertRegex(query["ext_agent_host_id"], r"^urn:uuid:[0-9a-f-]{36}$")
        self.assertIn(chatgpt.PLAN, query["scope"])
        form = self.sent[0][1]
        self.assertEqual((form["client_id"], form["redirect_uri"]), ("oaiapp_1", query["redirect_uri"]))
        self.assertEqual((self.stored["client_id"], self.stored["sub"], self.stored["vence"]), ("oaiapp_1", "u1", 4600))
        text = self.path.read_text(encoding="utf-8")
        self.assertIn('clave_chatgpt = "@keyring"', text)
        for secret in ("a1", "r1", "oaiapp_1"):
            self.assertNotIn(secret, text)

    def test_coming_back_is_the_same_torvis(self):
        self.login()
        host = self.query["ext_agent_host_id"]
        self.login(back={"client_id": None})
        self.assertEqual((self.query["client_id"], self.query["ext_agent_host_id"]), ("oaiapp_1", host))
        self.assertIn("id_token_hint", self.query)
        self.assertNotIn("agent_name_hint", self.query)
        before = dict(self.keyring)
        for case in ({"claims": {"sub": "otra"}}, {"back": {"client_id": "oaiapp_2"}}):
            with self.assertRaisesRegex(LoginError, "otra cuenta"):
                self.login(**case)
        self.assertEqual(self.keyring, before, "no se pisa la sesión buena")

    def test_nothing_is_saved_unless_everything_is_right(self):
        for case, words in (({"back": {"error": "access_denied", "code": None}}, "No concediste"),
                            ({"scope": "openid email"}, "usar tu plan|use tu plan"),
                            ({"sign": self.other}, "identidad"), ({"claims": {"nonce": "x"}}, "este intento"),
                            ({"claims": {"aud": "otro"}}, "identidad"), ({"claims": {"iss": "https://x"}}, "identidad"),
                            ({"back": {"client_id": None}}, "registro"), ({"status": 400}, "400"),
                            ({"current": False}, "canceló")):
            with self.assertRaisesRegex(LoginError, words, msg=case):
                self.login(**case)
        self.assertEqual(self.keyring, {})
        self.assertFalse(self.path.exists())


class SessionTests(Base):
    def session(self, replies=(), now=1000):
        self.asked, replies = [], iter(replies)

        def request(url, form=None):
            self.asked.append((url, form))
            return next(replies)
        return chatgpt.Session(self.path, self.folder, request, lambda: now)

    def test_a_valid_token_is_used_and_an_old_one_renewed(self):
        self.keep()
        self.assertEqual(self.session().token(), "acceso")
        session = self.session([(200, {"access_token": "a2", "refresh_token": "r2", "expires_in": 3600})], now=4950)
        self.assertEqual(session.token(), "a2")
        self.assertEqual(session.token(), "a2")
        self.assertEqual(len(self.asked), 1)
        self.assertEqual((self.asked[0][0], self.asked[0][1]["refresh_token"]), (chatgpt.TOKEN, "r1"))
        self.assertEqual((self.stored["refresh_token"], self.stored["client_id"]), ("r2", "oaiapp_1"))
        self.assertNotIn("a2", repr(session))

    def test_a_revoked_session_asks_to_sign_in_again(self):
        self.keep(vence=0)
        with self.assertRaisesRegex(ProviderError, "Vuelve a conectarla"):
            self.session([(400, {"error": {"code": "refresh_token_reused"}})]).token()
        self.assertNotIn("refresh_token", self.stored)
        self.assertEqual(self.stored["client_id"], "oaiapp_1", "el registro se conserva")
        with self.assertRaisesRegex(ProviderError, "Vuelve a conectarla"):
            self.session().token()

    def test_a_passing_failure_keeps_the_session(self):
        self.keep(vence=0)
        before = dict(self.keyring)
        with self.assertRaisesRegex(ProviderError, "503"):
            self.session([(503, {})]).token()
        self.assertEqual(self.keyring, before)

    def test_disconnecting_closes_it_at_openai(self):
        self.keep()
        sent = []
        self.assertTrue(chatgpt.revoke(self.path, lambda url, form: sent.append((url, form)) or (200, {})))
        self.assertEqual((sent[0][0], sent[0][1]["token"]), (chatgpt.REVOKE, "r1"))
        self.assertFalse(chatgpt.revoke(self.path, lambda url, form: (500, {})))

    def test_the_session_is_not_loaded_into_the_settings(self):
        self.keep()
        self.path.write_text('[motor]\ntipo = "abierto"\nproveedor = "chatgpt"\nmodelo = "gpt-x"\n'
                             'clave_chatgpt = "@keyring"\n')
        self.path.chmod(0o600)
        values = config.resolve(self.path, {})[0]
        self.assertEqual(values[chatgpt.DEST], credentials.REFERENCE)
        self.assertIsInstance(modelos.key_of(values, "chatgpt", self.path), chatgpt.Session)
        self.assertIsNone(modelos.key_of({}, "chatgpt", self.path))
        for action in (lambda: modelos.ask_key("chatgpt", self.path), lambda: modelos.open_terminal("chatgpt")):
            with self.assertRaises(ValueError):
                action()

    def test_only_the_panel_or_a_person_can_sign_in(self):
        with patch("torvis.mcp_propios.from_panel", return_value=False), \
                patch("torvis.mcp_propios.from_claude", return_value=True), \
                patch("torvis.cli.print_json") as said, patch("torvis.motores.chatgpt.login") as login:
            self.assertEqual(cli.engine_connect("chatgpt", self.path), 1)
            self.assertEqual(cli.account_cancel(), 1)
        login.assert_not_called()
        self.assertFalse(said.call_args[0][0]["ok"])


class ResponsesTests(unittest.TestCase):
    def client(self, events=()):
        client = Client("chatgpt", "gpt-x", key="t")

        def stream(path, body, cancel, deadline):
            self.path, self.body = path, body
            return [b"data: " + json.dumps(e).encode() for e in events]
        client.stream = stream
        return client

    def test_the_conversation_as_this_api_wants_it(self):
        done = {"type": "response.completed", "response": {"usage": {"total_tokens": 12}}}
        self.client([done]).chat([
            {"role": "system", "content": "reglas"}, {"role": "user", "content": "hola"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "Bash",
                                                                 "arguments": {"command": "ls"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "Bash", "content": "a", "images": [("image/png", "QQ")]},
        ], [TOOL])
        body = self.body
        self.assertEqual((self.path, body["store"], body["stream"], body["instructions"]),
                         ("/responses", False, True, "reglas"))
        self.assertEqual([i.get("type") or i["role"] for i in body["input"]],
                         ["user", "function_call", "function_call_output", "user"])
        self.assertEqual(body["input"][1]["namespace"], body["tools"][0]["name"])
        self.assertEqual(body["input"][3]["content"][1]["image_url"], "data:image/png;base64,QQ")
        tool = body["tools"][0]["tools"][0]
        self.assertEqual((tool["type"], tool["name"], tool["strict"]), ("function", "Bash", False))
        for refused in ("temperature", "max_output_tokens", "metadata", "previous_response_id", "user"):
            self.assertNotIn(refused, body)

    def test_it_searches_with_its_own_engine(self):
        done = {"type": "response.completed", "response": {}}
        client = self.client([{"type": "response.output_item.done", "item": {"type": "web_search_call"}}, done])
        self.assertTrue(client.chat([{"role": "user", "content": "x"}], [TOOL]).unseen)
        self.assertEqual(self.body["tools"][-1], {"type": "web_search", "external_web_access": False})
        # Si la cuenta no lo admite, se sigue sin él en vez de fallar siempre.
        sent = []

        def stream(path, body, cancel, deadline):
            sent.append([t["type"] for t in body["tools"]])
            if len(sent) == 1:
                raise client.refusal(400, b'{"error": {"code": "subscription_sharing_unsupported_capability"}}')
            return [b"data: " + json.dumps(done).encode()]
        client.stream = stream
        client.chat([{"role": "user", "content": "x"}], [TOOL])
        self.assertEqual(sent, [["namespace", "web_search"], ["namespace"]])

    def test_text_and_calls(self):
        said = []
        reply = self.client([
            {"type": "response.output_text.delta", "delta": "Ho"},
            {"type": "response.output_text.delta", "delta": "la"},
            {"type": "response.output_item.done", "item": {"type": "reasoning"}},
            {"type": "response.output_item.done", "item": {"type": "function_call", "call_id": "c1", "name": "Bash",
                                                           "namespace": "torvis", "arguments": '{"command": "ls"}'}},
            {"type": "response.completed", "response": {"usage": {"total_tokens": 12}}},
        ]).chat([{"role": "user", "content": "x"}], [TOOL], on_text=said.append)
        self.assertIsInstance(reply, Reply)
        self.assertEqual((reply.text, said, reply.tokens), ("Hola", ["Ho", "la"], 12))
        self.assertEqual(reply.calls, [{"id": "c1", "name": "Bash", "arguments": {"command": "ls"}}])

    def test_a_cut_or_failed_answer_is_not_an_answer(self):
        code = "subscription_sharing_usage_limit_exceeded"
        limit = {"type": "response.failed", "response": {"error": {"code": code}}}
        for events, words in (([{"type": "response.output_text.delta", "delta": "Ho"}], "cortó"), ([limit], "límite"),
                              ([{"type": "error", "message": "algo raro"}], "algo raro"),
                              ([{"type": "response.incomplete", "response": {}}], "no terminó")):
            with self.assertRaisesRegex(ProviderError, words):
                self.client(events).chat([{"role": "user", "content": "x"}], [])

    def test_models_and_refusals(self):
        client = self.client()
        client.get = lambda path, timeout: (200, json.dumps({"models": [
            {"slug": "gpt-b", "display_name": "GPT B", "visibility": "list"}, {"slug": "oculto", "visibility": "hide"},
            {"slug": "gpt-a", "visibility": "list"}, {"slug": "con espacio", "visibility": "list"}]}).encode())
        self.assertEqual(client.models(), [{"value": "gpt-b", "label": "GPT B"}, {"value": "gpt-a", "label": "gpt-a"}])
        self.assertIn("Go, Plus, Pro", str(client.refusal(
            403, b'{"error": {"code": "subscription_sharing_user_not_eligible", "message": "no"}}')))
        echoed = str(client.refusal(401, b'{"error": {"message": "Incorrect API key provided: secreto"}}'))
        self.assertIn("Vuelve a conectarla", echoed)
        self.assertNotIn("secreto", echoed)
        self.assertIn("503", str(client.refusal(503, b'{"detail": "x"}')))


if __name__ == "__main__":
    unittest.main()
