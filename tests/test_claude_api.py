"""Claude con una clave de API, contra un servidor falso con su formato."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_motor_abierto import EngineBase, FakeServer
from torvis import cli, sistema
from torvis.motores import claude, claude_api
from torvis.motores.proveedores import Client, ProviderError

TOOL = {"type": "function", "function": {"name": "Bash", "description": "Ejecuta", "parameters": {
    "type": "object", "properties": {"command": {"type": "string"}}}}}


def events(*blocks, reason="end_turn", end=True):
    """Una respuesta en el formato de Claude. Cada bloque: (inicio, deltas)."""
    out = [{"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 90,
                                                           "output_tokens": 1}}}]
    for i, (start, deltas) in enumerate(blocks):
        out.append({"type": "content_block_start", "index": i, "content_block": start})
        out += [{"type": "content_block_delta", "index": i, "delta": d} for d in deltas]
        out.append({"type": "content_block_stop", "index": i})
    out.append({"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": 20}})
    if end:
        out.append({"type": "message_stop"})
    return [b"event: " + e["type"].encode() + b"\ndata: " + json.dumps(e).encode() + b"\n\n" for e in out]


def text(*pieces):
    return {"type": "text", "text": ""}, [{"type": "text_delta", "text": p} for p in pieces]


def tool(name, arguments, identifier="toolu_1"):
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return ({"type": "tool_use", "id": identifier, "name": name, "input": {}},
            [{"type": "input_json_delta", "partial_json": p} for p in (raw[:5], raw[5:])])


THINKING = ({"type": "thinking", "thinking": "", "signature": ""}, [{"type": "signature_delta", "signature": "firma"}])
MODERN = claude_api.limits(None)


class Base(EngineBase):
    def client(self, *replies, model="claude-sonnet-5-5", able=MODERN):
        replies = iter(replies)
        server = FakeServer(lambda body: next(replies))
        self.addCleanup(server.close)
        client = Client("anthropic", model, server.address, "sk-clave")
        client.able = able
        return client, server


class RequestTests(Base):
    def test_streams_text_and_tool_calls(self):
        client, server = self.client((200, events(THINKING, text("Voy ", "a mirar."), tool("Bash", {"command": "df"}),
                                                  reason="tool_use")))
        heard = []
        reply = client.chat([{"role": "system", "content": "Reglas"}, {"role": "user", "content": "¿disco?"}], [TOOL],
                            on_text=heard.append)
        self.assertEqual((reply.text, heard), ("Voy a mirar.", ["Voy ", "a mirar."]))
        self.assertEqual(reply.calls, [{"id": "toolu_1", "name": "Bash", "arguments": {"command": "df"}}])
        self.assertEqual(reply.tokens, 120)
        self.assertEqual(reply.blocks[0], {"type": "thinking", "thinking": "", "signature": "firma"})
        sent = server.seen[0]
        self.assertEqual(sent["path"], "/messages")
        headers = {k.lower(): v for k, v in sent["headers"].items()}
        self.assertEqual((headers["x-api-key"], headers["anthropic-version"]), ("sk-clave", "2026-10-21"))
        self.assertNotIn("authorization", headers)
        body = sent["body"]
        self.assertEqual((body["system"], body["messages"]),
                         ("Reglas", [{"role": "user", "content": [{"type": "text", "text": "¿disco?"}]}]))
        self.assertEqual(body["tools"][0]["input_schema"], TOOL["function"]["parameters"])
        # Ninguno de los ajustes que esta versión de la API rechaza.
        self.assertFalse({"temperature", "top_p", "top_k", "tool_choice"} & set(body))
        self.assertEqual(body["tools"][1]["allowed_callers"], ["direct"])

    def test_results_go_together_with_their_images(self):
        sent = claude_api.messages([
            {"role": "system", "content": "x"}, {"role": "user", "content": "mira"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "a", "name": "X", "arguments": {}},
                                                                {"id": "b", "name": "Y", "arguments": None}]},
            {"role": "tool", "tool_call_id": "a", "name": "X", "content": "uno", "images": [("image/png", "QUJD")]},
            {"role": "tool", "tool_call_id": "b", "name": "Y", "content": ""}])
        self.assertEqual([m["role"] for m in sent], ["user", "assistant", "user"])
        self.assertEqual([c["tool_use_id"] for c in sent[2]["content"]], ["a", "b"])
        self.assertEqual(sent[2]["content"][0]["content"][1]["source"],
                         {"type": "base64", "media_type": "image/png", "data": "QUJD"})

    def test_an_old_model_gets_only_what_it_accepts(self):
        able = claude_api.limits({"max_tokens": 8000, "capabilities": {
            "thinking": {"types": {"adaptive": {"supported": False}}}, "effort": {"medium": {"supported": False}}}})
        body = claude_api.body("claude-haiku-4-5", [], [], able)
        self.assertEqual(body["max_tokens"], 8000)
        self.assertFalse({"thinking", "output_config", "fallbacks"} & set(body))
        self.assertEqual(claude_api.body("claude-opus-5-5", [], [], MODERN)["fallbacks"], "default")

    def test_the_search_is_claudes_own_and_marks_what_nobody_saw(self):
        search = ({"type": "server_tool_use", "id": "s", "name": "web_search", "input": {}},
                  [{"type": "input_json_delta", "partial_json": '{"query": "clima"}'}])
        found = ({"type": "web_search_tool_result", "tool_use_id": "s", "content": [
            {"type": "web_search_result", "encrypted_content": "zzz"}]}, [])
        client, server = self.client((200, events(search, found, reason="pause_turn")),
                                     (200, events(text("Hace sol."))))
        reply = client.chat([{"role": "user", "content": "¿clima?"}], [])
        self.assertTrue(client.native_search and reply.unseen)
        self.assertEqual((reply.text, reply.calls), ("Hace sol.", []))
        # Se le devuelve lo suyo sin tocar para que siga donde estaba.
        again = server.seen[1]["body"]["messages"][1]["content"]
        self.assertEqual(again[0]["input"], {"query": "clima"})
        self.assertEqual(again[1]["content"][0]["encrypted_content"], "zzz")

    def test_without_permission_to_search_it_goes_on(self):
        error = json.dumps({"error": {"type": "invalid_request_error", "message": "Web search is not enabled"}})
        client, server = self.client((400, [error.encode()]), (200, events(text("Hola."))))
        self.assertEqual(client.chat([{"role": "user", "content": "hola"}], []).text, "Hola.")
        self.assertEqual(server.seen[1]["body"]["tools"], [])

    def test_what_another_model_asked_before_the_change_is_not_run(self):
        change = ({"type": "fallback", "from": {"model": "a"}, "to": {"model": "b"}}, [])
        client, _ = self.client((200, events(THINKING, tool("Bash", {"command": "rm x"}), change, text("No puedo."))))
        reply = client.chat([{"role": "user", "content": "x"}], [TOOL])
        self.assertEqual((reply.calls, reply.blocks, reply.text), ([], [], "No puedo."))

    def test_a_call_cut_short_is_not_run(self):
        client, _ = self.client((200, events(tool("Bash", {"command": "rm a"}), reason="max_tokens")))
        self.assertIsNone(client.chat([{"role": "user", "content": "x"}], [TOOL]).calls[0]["arguments"])

    def test_problems_are_said_plainly_and_without_the_key(self):
        def error(status, kind, message):
            return status, [json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()]
        for reply, words in ((error(401, "authentication_error", "invalid x-api-key"), "rechazó la clave"),
                             (error(400, "invalid_request_error", "Your credit balance is too low"), "no tiene saldo"),
                             (error(429, "rate_limit_error", "x"), "limitando"),
                             (error(529, "overloaded_error", "x"), "saturados"),
                             ((200, events(reason="refusal")), "normas de seguridad"),
                             ((200, events(text("a medias"), end=False)), "Se cortó"),
                             ((200, [b'data: {"type":"error","error":{"type":"overloaded_error","message":"x"}}\n']),
                              "saturados")):
            client, _ = self.client(reply)
            with self.subTest(words), self.assertRaisesRegex(ProviderError, words) as caught:
                client.chat([{"role": "user", "content": "x"}], [])
            self.assertNotIn("sk-clave", str(caught.exception))

    def test_lists_the_models_of_the_account(self):
        client, _ = self.client()
        data = {"data": [{"id": "claude-fable-5-2", "display_name": "Claude Fable 5.2"},
                         {"id": "claude-sonnet-5-5", "display_name": "Claude Sonnet 5.5"},
                         {"id": "claude-sonnet-5", "display_name": "Claude Sonnet 5"}, {"id": "con espacio"}]}
        with mock.patch.object(client, "get", return_value=(200, json.dumps(data).encode())) as get:
            found = client.models()
        self.assertEqual(get.call_args[0][0], "/models?limit=1000")
        self.assertEqual([m["value"] for m in found], ["claude-fable-5-2", "claude-sonnet-5-5", "claude-sonnet-5"])
        self.assertEqual([m["value"] for m in found if m.get("recomendado")], ["claude-sonnet-5-5"])


class OrderTests(Base):
    @unittest.skipIf(
        sistema.WINDOWS,
        "Decidido por el dueño: en Windows sudo y la configuración "
        "se preguntan, no se rechazan (test_permisos_windows)")
    def test_the_gatekeeper_decides_and_the_raw_answer_is_not_kept(self):
        client, server = self.client(
            (200, events(THINKING, tool("Bash", {"command": "sudo ls"}), reason="tool_use")),
            (200, events(text("No puedo."))))
        run, agent = self.agent(client)
        self.assertEqual(run("haz algo"), "No puedo.")
        self.assertEqual(self.asked, [], "lo prohibido se rechaza sin preguntar")
        second = server.seen[1]["body"]["messages"]
        self.assertEqual(second[1]["content"][0]["signature"], "firma", "en la misma orden, su razonamiento vuelve")
        self.assertIn("Denegado", second[2]["content"][0]["content"][0]["text"])
        saved = next(agent.engine.folder.glob("*.json")).read_text("utf-8")
        self.assertNotIn("blocks", saved)
        self.assertNotIn("firma", saved)


class SignInTests(unittest.TestCase):
    def test_claude_code_signs_in_by_itself(self):
        for way, option in (("claude", "--claudeai"), ("claude-consola", "--console")):
            with self.subTest(way), mock.patch.object(cli, "engine_program", return_value="/usr/bin/claude"), \
                    mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)) as run, \
                    mock.patch.object(cli, "echo"):
                self.assertTrue(cli.claude_login(way))
                self.assertEqual(run.call_args[0][0], ["/usr/bin/claude", "auth", "login", option])

    def test_only_a_person_can_start_it(self):
        with mock.patch.object(cli, "engine_program", return_value="/usr/bin/claude"), \
                mock.patch("torvis.mcp_propios.from_claude", return_value=True), \
                mock.patch("torvis.mcp_propios.from_panel", return_value=False), \
                mock.patch("subprocess.run") as run, mock.patch("subprocess.Popen") as opened, \
                mock.patch.object(cli, "print_json") as said:
            self.assertEqual(cli.engine_connect("claude"), 1)
        self.assertFalse(run.called or opened.called)
        self.assertFalse(said.call_args[0][0]["ok"])

    def signing_in(self, installed):
        """«Instalar y entrar» sin Claude Code: devuelve (código, instalar, subprocess.run)."""
        place = "/home/u/.local/bin/claude"
        state = {"there": False}

        def install():
            state["there"] = installed
            return place if installed else None
        with mock.patch.object(cli, "engine_program", side_effect=lambda _: place if state["there"] else None), \
                mock.patch.object(claude, "install", side_effect=install) as installing, \
                mock.patch("torvis.mcp_propios.from_claude", return_value=False), \
                mock.patch.object(cli.sistema, "is_terminal", return_value=True), \
                mock.patch("builtins.input", return_value=""), \
                mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)) as run, \
                mock.patch.object(cli, "echo"):
            return cli.engine_connect("claude"), installing, run

    def test_without_claude_code_it_installs_it_and_then_signs_in(self):
        code, installing, run = self.signing_in(installed=True)
        self.assertEqual(code, 0)
        installing.assert_called_once()
        self.assertEqual(run.call_args[0][0], ["/home/u/.local/bin/claude", "auth", "login", "--claudeai"])

    def test_if_it_cannot_install_it_it_does_not_try_to_sign_in(self):
        code, installing, run = self.signing_in(installed=False)
        self.assertEqual(code, 1)
        installing.assert_called_once()
        run.assert_not_called()


class ClaudeCodeProgramTests(unittest.TestCase):
    def test_it_is_found_where_its_installer_leaves_it_even_off_the_path(self):
        """Su instalador no toca el PATH, y en Windows se llama claude.exe."""
        for windows, name in ((False, "claude"), (True, "claude.exe")):
            with self.subTest(windows=windows), tempfile.TemporaryDirectory() as home, \
                    mock.patch.object(claude.sistema, "WINDOWS", windows), \
                    mock.patch.object(claude.Path, "home", return_value=Path(home)), \
                    mock.patch.object(claude.shutil, "which", return_value=None):
                own = Path(home) / ".local" / "bin" / name
                own.parent.mkdir(parents=True)
                own.write_bytes(b"")
                self.assertEqual(claude.program(), str(own))
                own.unlink()
                self.assertIsNone(claude.program())

    def test_installed_is_not_the_same_as_signed_in(self):
        """El instalador deja Claude Code sin sesión: elegirlo así dejaría a Torvis mudo."""
        def asks(answer):
            def run(command, **_):
                self.assertEqual(command[1:], ["auth", "status"])
                if isinstance(answer, Exception):
                    raise answer
                return mock.Mock(stdout=answer)
            return run
        with tempfile.TemporaryDirectory() as home, mock.patch.object(claude, "program", return_value="/x/claude"), \
                mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": home}):
            self.assertFalse(claude.signed_in(asks('{"loggedIn": false}')))
            self.assertTrue(claude.signed_in(asks('{"loggedIn": true}')))
            for unknown in ("error: unknown command", "[]", OSError(), claude.subprocess.TimeoutExpired("claude", 10)):
                self.assertTrue(claude.signed_in(asks(unknown)), "si no se sabe, como antes")
            (Path(home) / ".credentials.json").write_text('{"claudeAiOauth": {"x": 1}}', encoding="utf-8")
            self.assertTrue(claude.signed_in(lambda *_, **__: self.fail("con la sesión guardada no se pregunta")))
        with mock.patch.object(claude, "program", return_value=None):
            self.assertFalse(claude.signed_in(asks("")))

    def test_windows_gets_git_before_signing_in(self):
        """Claude ejecuta las órdenes con el bash de Git. Sin winget se dice dónde está, y se entra igual."""
        ran, said = [], []

        def missing(command, **_):
            raise FileNotFoundError(command[0])
        with mock.patch.object(cli, "echo", said.append):
            for windows, bash, run, expected in (
                    (False, None, missing, 0), (True, "C:/bash.exe", missing, 0),
                    (True, None, lambda c, **_: ran.append(c), 2), (True, None, missing, 2)):
                said.clear()
                with mock.patch.object(sistema, "WINDOWS", windows), \
                        mock.patch.object(sistema, "git_bash", return_value=bash):
                    self.assertTrue(cli.git_install(run))
                self.assertEqual(len(said), expected)
        self.assertEqual(ran[0][:4], ["winget", "install", "--id", "Git.Git"])
        # El winget de un Windows 11 recién puesto falla con la tienda, y sin esto no instala nada.
        self.assertIn("--source winget", " ".join(ran[0]))
        self.assertIn("git-scm.com", said[-1])

    def test_without_git_claude_knows_what_is_missing(self):
        """Sin Git, Claude Code no trae Bash: que lo diga en vez de fallar sin explicación."""
        engine = claude.ClaudeEngine(mock.Mock(**{"system_prompt.return_value": "Eres Torvis."}))
        for windows, bash, told in ((True, None, True), (True, "C:/bash.exe", False), (False, None, False)):
            with self.subTest(windows=windows, bash=bash), mock.patch.object(sistema, "WINDOWS", windows), \
                    mock.patch.object(sistema, "git_bash", return_value=bash):
                self.assertEqual("git-scm.com" in engine.system_prompt(), told)

    def test_it_is_installed_with_the_official_installer(self):
        for windows, url, shell in ((False, "https://claude.ai/install.sh", "bash"),
                                    (True, "https://claude.ai/install.ps1", "powershell.exe")):
            fetched, ran = [], []

            def fetch(address, target, fetched=fetched):
                fetched.append(address)
                Path(target).write_text("guion", encoding="utf-8")

            def run(command, ran=ran, **_):
                self.assertTrue(Path(command[-1]).is_file(), "ejecuta lo que acaba de bajar")
                ran.append(command)
            with self.subTest(windows=windows), mock.patch.object(claude.sistema, "WINDOWS", windows), \
                    mock.patch.object(claude, "program", return_value="/x/claude"):
                self.assertEqual(claude.install(fetch=fetch, run=run), "/x/claude")
            self.assertEqual(fetched, [url])
            self.assertEqual(ran[0][0], shell)
            self.assertEqual(Path(ran[0][-1]).name, url.rsplit("/", 1)[1])


if __name__ == "__main__":
    unittest.main()
