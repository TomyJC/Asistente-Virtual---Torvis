"""ChatGPT a través de Codex (motores/codex.py), con un app-server de mentira."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import catalogo_estado, cli
from torvis.mcp_oauth import LoginError
from torvis.motores import Interrupted, codex, modelos
from torvis.motores.proveedores import ProviderError

FAKE = [sys.executable, str(Path(__file__).parent / "fixtures" / "codex_falso.py")]
ACCOUNT = {"result": {"account": {"type": "chatgpt"}}}
DONE = {"method": "turn/completed", "params": {"turn": {"status": "completed"}}}


def tool(name):
    return {"type": "function", "function": {"name": name, "description": "d", "parameters": {"type": "object"}}}


def says(text):
    return {"method": "item/agentMessage/delta", "params": {"itemId": "m1", "delta": text}}


def asks(number, call, name="Bash", **arguments):
    return {"method": "item/tool/call", "id": number, "params": {"callId": call, "tool": name, "arguments": arguments}}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.home = codex.home(self.folder)
        self.home.mkdir()

    def plan(self, *turns, **answers):
        (self.home / "guion.json").write_text(json.dumps({
            "account/read": ACCOUNT, "thread/start": {"result": {"thread": {"id": "t1"}}}, "turno": turns, **answers}))

    def server(self, folder, extra=()):
        self.extra = extra
        return codex.Server(folder, FAKE, extra)

    def seen(self, method=None):
        lines = [json.loads(line) for line in (self.home / "visto.jsonl").read_text("utf-8").splitlines()]
        return [m for m in lines if m.get("method") == method] if method else lines


class OrderTests(Base):
    def order(self, running=None):
        order = codex.CodexClient("gpt-x", self.folder, self.server).order(running)
        self.addCleanup(order.close)
        return order

    def test_each_tool_goes_back_to_torvis(self):
        self.plan([asks(7, "c1", command="ls")], [
            says("Hay "), says("uno."),
            {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"last": {"totalTokens": 9}}}}, DONE])
        running, heard = set(), []
        order = self.order(running)
        talk = [{"role": "system", "content": "REGLAS"}, {"role": "user", "content": "antes"},
                {"role": "assistant", "content": "dije", "tool_calls": []}, {"role": "user", "content": "¿qué hay?"}]
        reply = order.chat(talk, [tool("Bash")])
        self.assertEqual(reply.calls, [{"id": "c1", "name": "Bash", "arguments": {"command": "ls"}}])
        self.assertEqual(running, {order.codex.process.pid}, "Codex tampoco puede aprobar")
        talk += [{"role": "assistant", "content": "", "tool_calls": reply.calls},
                 {"role": "tool", "tool_call_id": "c1", "name": "Bash", "content": "a",
                  "images": [("image/png", "QQ")]}]
        reply = order.chat(talk, [tool("Bash")], on_text=heard.append)
        self.assertEqual((reply.text, reply.calls, reply.tokens, heard), ("Hay uno.", [], 9, ["Hay ", "uno."]))
        answer = next(m for m in self.seen() if m.get("id") == 7)
        self.assertEqual(answer["result"]["contentItems"], [
            {"type": "inputText", "text": "a"}, {"type": "inputImage", "imageUrl": "data:image/png;base64,QQ"}])
        start = self.seen("thread/start")[0]["params"]
        self.assertTrue(start["baseInstructions"].startswith("REGLAS"))
        self.assertEqual([t["name"] for t in start["dynamicTools"]], ["Bash"])
        self.assertEqual([i["role"] for i in self.seen("thread/inject_items")[0]["params"]["items"]],
                         ["user", "assistant"])
        self.assertEqual(self.seen("turn/start")[0]["params"]["input"], [{"type": "text", "text": "¿qué hay?"}])
        process = order.codex.process
        order.close()
        self.assertIsNotNone(process.poll())
        self.assertEqual(running, set())

    def test_codex_only_lends_the_model(self):
        self.plan([DONE])
        with patch.dict(os.environ, {"OPENAI_API_KEY": "x", "TORVIS_AZURE_KEY": "x", "CODEX_HOME": "/otra"}):
            self.order().chat([{"role": "user", "content": "x"}], [])
        start = self.seen("thread/start")[0]["params"]
        self.assertEqual((start["environments"], start["sandbox"], start["approvalPolicy"]), ([], "read-only", "never"))
        first = self.seen()[0]
        for setting in ('cli_auth_credentials_store="keyring"', 'web_search="indexed"', "agents.enabled=false",
                        "features.shell_tool=false", "features.unified_exec=false", "features.plugins=false"):
            self.assertIn(setting, first["args"])
        self.assertEqual(set(first["env"]) & {"OPENAI_API_KEY", "TORVIS_AZURE_KEY"}, set())
        self.assertEqual(Path(first["cwd"]).resolve(), (self.home / "vacio").resolve())

    def test_a_tool_of_its_own_stops_the_order(self):
        for kind in ("commandExecution", "fileChange", "mcpToolCall", "collabAgentToolCall", "algoNuevo"):
            self.plan([{"method": "item/started", "params": {"item": {"type": kind}}}, says("Hecho."), DONE])
            order = self.order()
            with self.assertRaisesRegex(ProviderError, "sin los permisos", msg=kind):
                order.chat([{"role": "user", "content": "x"}], [])
            self.assertIsNone(order.codex)

    def test_without_its_search_it_cannot_look_anything_up(self):
        self.plan([{"method": "item/started", "params": {"item": {"type": "webSearch"}}}, says("[1]"), DONE])
        order = self.order()
        order.client.native_search = False
        with self.assertRaisesRegex(ProviderError, "sin los permisos"):
            order.chat([{"role": "user", "content": "x"}], [])
        self.assertEqual(self.extra, ('web_search="disabled"',))

    def test_what_it_finds_on_the_web_is_kept_for_the_guard(self):
        def found(results):
            return {"method": "item/completed", "params": {"item": {"type": "webSearch", "results": results}}}
        self.plan([found([{"title": "Receta", "snippet": "con sal"}]), found([]), says("Con sal."), DONE])
        reply = self.order().chat([{"role": "user", "content": "x"}], [])
        self.assertIn("con sal", reply.read[0])
        self.assertTrue(reply.unseen, "abrió algo sin decir qué leyó")

    def test_codex_asking_for_permission_gets_a_no(self):
        self.plan([{"method": "item/commandExecution/requestApproval", "id": 5, "params": {}}], [DONE])
        self.order().chat([{"role": "user", "content": "x"}], [])
        self.assertIn("error", next(m for m in self.seen() if m.get("id") == 5 and "method" not in m))

    def test_tools_loaded_halfway_start_a_new_conversation(self):
        self.plan([asks(7, "c1", "ToolSearch", query="x")], [DONE])
        order = self.order()
        talk = [{"role": "system", "content": "R"}, {"role": "user", "content": "pon música"}]
        talk.append({"role": "assistant", "content": "", "tool_calls": order.chat(talk, [tool("ToolSearch")]).calls})
        talk.append({"role": "tool", "tool_call_id": "c1", "name": "ToolSearch", "content": "cargada"})
        self.plan([DONE])
        order.chat(talk, [tool("ToolSearch"), tool("musica")])
        self.assertEqual([t["name"] for t in self.seen("thread/start")[1]["params"]["dynamicTools"]],
                         ["ToolSearch", "musica"])
        self.assertEqual([i.get("role") or i["type"] for i in self.seen("thread/inject_items")[0]["params"]["items"]],
                         ["user", "function_call", "function_call_output"])

    def test_problems_are_said_clearly(self):
        def failed(error):
            return [{"method": "turn/completed", "params": {"turn": {"status": "failed", "error": error}}}]
        for error, words in (({"message": "x", "codexErrorInfo": "usageLimitExceeded"}, "límite de tu plan"),
                             ({"message": "x", "codexErrorInfo": {"httpConnectionFailed": {"httpStatusCode": 401}}},
                              "Vuelve a conectarla"), ({"message": "algo raro"}, "algo raro"), (None, "no terminó")):
            self.plan(failed(error))
            with self.assertRaisesRegex(ProviderError, words):
                self.order().chat([{"role": "user", "content": "x"}], [])
        self.plan([], **{"account/read": {"result": {"account": None}}})
        with self.assertRaisesRegex(ProviderError, "Vuelve a conectarla"):
            self.order().chat([{"role": "user", "content": "x"}], [])

    def test_stop_cuts_it(self):
        self.plan([says("Bla")])
        cancel = threading.Event()
        with self.assertRaises(Interrupted):
            self.order().chat([{"role": "user", "content": "x"}], [], on_text=lambda _: cancel.set(), cancel=cancel)


class AccountTests(Base):
    PAGE = "https://auth.openai.com/codex/device"

    def login(self, success=True, page=PAGE, current=lambda: True):
        self.plan(**{"account/login/start": {"result": {"loginId": "l", "verificationUrl": page, "userCode": "AB-12"}},
                     "avisos": [{"method": "account/login/completed", "params": {"success": success}}]})
        self.opened, self.shown = [], []
        codex.login("chatgptDeviceCode", self.folder, lambda *a: self.shown.append(a), self.opened.append, current, 10,
                    self.server)

    def test_signing_in_with_a_code_and_out(self):
        self.assertFalse(codex.connected(self.folder))
        self.login()
        self.assertEqual((self.opened, self.shown), ([self.PAGE], [(self.PAGE, "AB-12")]))
        self.assertTrue(codex.connected(self.folder))
        codex.logout(self.folder, self.server)
        self.assertEqual(len(self.seen("account/logout")), 1)
        self.assertFalse(codex.connected(self.folder))

    def test_what_is_not_a_login(self):
        for case, words in (({"success": False}, "no completó"), ({"page": "https://otra.example/"}, "no pudo empezar"),
                            ({"page": "file:///etc"}, "no pudo empezar"), ({"current": lambda: False}, "canceló")):
            with self.assertRaisesRegex(LoginError, words):
                self.login(**case)
            self.assertFalse(codex.connected(self.folder))
        self.assertEqual(self.opened, [self.PAGE], "solo se abre la página de OpenAI")

    def test_models_of_this_account(self):
        self.plan(**{"model/list": {"result": {"data": [
            {"id": "gpt-b", "displayName": "GPT B", "isDefault": True},
            {"id": "oculto", "hidden": True}, {"id": "con espacio"}]}}})
        self.assertEqual(codex.models(self.folder, self.server), [
            {"value": "gpt-b", "label": "GPT B", "recomendado": True}])
        self.plan(**{"account/read": {"result": {"account": None}}})
        with self.assertRaisesRegex(ProviderError, "Vuelve a conectarla"):
            codex.models(self.folder, self.server)

    def test_without_codex_it_says_how_to_install_it(self):
        with patch("torvis.motores.codex.program", return_value=None), \
                self.assertRaisesRegex(ProviderError, "se descarga solo"):
            codex.Server(self.folder)

    def test_only_the_panel_or_a_person_can_sign_in(self):
        with patch("torvis.mcp_propios.from_panel", return_value=False), \
                patch("torvis.mcp_propios.from_claude", return_value=True), \
                patch("torvis.cli.print_json") as said, patch("torvis.motores.codex.login") as login:
            self.assertEqual(cli.engine_connect("codex", None), 1)
            self.assertEqual(cli.engine_connect("codex-codigo", None), 1)
            self.assertEqual(cli.engine_disconnect("codex", None), 1)
        login.assert_not_called()
        self.assertFalse(said.call_args[0][0]["ok"])
        with self.assertRaises(ValueError):
            modelos.ask_key("codex")

    def test_cancelling_stops_the_one_that_is_waiting(self):
        states = {codex.LOGIN: {"estado": "en curso", "pid": 4}, "ia:chatgpt": {"estado": "conectado"}}
        with patch("torvis.mcp_propios.from_panel", return_value=True), patch("torvis.cli.print_json"), \
                patch.object(catalogo_estado, "read_login", return_value=states), \
                patch("torvis.cli.login_cancel") as cancel:
            self.assertEqual(cli.account_cancel(), 0)
        cancel.assert_called_once_with(codex.LOGIN, b"--conectar-ia", ("codex", "codex-codigo"))


if __name__ == "__main__":
    unittest.main()
