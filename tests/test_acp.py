"""GitHub Copilot y Grok con la cuenta del usuario, y la descarga de sus programas."""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from torvis import sistema
from torvis.instalar import InstallError
from torvis.mcp_oauth import LoginError
from torvis.motores import acp, antigravity, codex, modelos, programas
from torvis.motores.proveedores import ProviderError

FAKE = [sys.executable, str(Path(__file__).parent / "fixtures" / "acp_falso.py")]
BASH = {"type": "function", "function": {"name": "Bash", "description": "Ejecuta.", "parameters": {
    "type": "object", "properties": {"command": {"type": "string"}}}}}
SESSION = {"result": {"sessionId": "s1", "models": {"availableModels": [
    {"modelId": "auto", "name": "Auto"}, {"modelId": "m-1", "name": "M 1"}, {"modelId": "con espacio"}]}}}
ASK = [{"role": "system", "content": "Eres Torvis."}, {"role": "user", "content": "¿espacio?"}]


def say(text):
    return {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}


def copilot(title):
    return {"sessionUpdate": "tool_call", "toolCallId": "c1", "title": title, "status": "pending"}


def grok(name, tool=None):
    return {"sessionUpdate": "tool_call", "toolCallId": "c1", "title": name, "rawInput": {"tool_name": tool},
            "_meta": {"x.ai/tool": {"name": name}}}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def plan(self, server, turn=(), **rest):
        self.home = acp.home(server.account, self.folder)
        self.home.mkdir(exist_ok=True)
        (self.home / "guion.json").write_text(json.dumps({"session/new": SESSION, "turno": list(turn), **rest}))

    def seen(self):
        return [json.loads(line) for line in (self.home / "visto.jsonl").read_text("utf-8").splitlines()]

    def order(self, server, running=None):
        client = acp.AcpClient(partial(server, command=FAKE), "m-1", self.folder)
        order = client.order(running)
        self.addCleanup(order.close)
        return order


@unittest.skipIf(sistema.WINDOWS, "Solo Linux: el canal entre procesos (AF_UNIX) no existe todavía en Windows")
class OrderTests(Base):
    def test_each_tool_goes_back_to_torvis(self):
        for server, used in ((acp.Copilot, copilot("torvis-Bash")), (acp.Grok, grok("use_tool", "torvis__Bash"))):
            with self.subTest(server.name):
                done = {"sessionUpdate": "tool_call_update", "toolCallId": "c1", "title": "otra cosa"}
                self.plan(server, [used, {"usa": "Bash", "con": {"command": "df"}}, done, say("Quedan 132.")])
                running = set()
                order = self.order(server, running)
                reply = order.chat(ASK, [BASH])
                self.assertEqual([(c["name"], c["arguments"]) for c in reply.calls], [("Bash", {"command": "df"})])
                self.assertEqual(running, {order.agy.process.pid}, "no puede aprobar")
                talk = [*ASK, {"role": "assistant", "content": "", "tool_calls": reply.calls},
                        {"role": "tool", "name": "Bash", "tool_call_id": reply.calls[0]["id"], "content": "132G"}]
                self.assertEqual(order.chat(talk, [BASH]).text, "Quedan 132.")
                order.close()
                self.assertFalse((self.home / "sessions").exists() and (self.home / "session-state").exists(),
                                 "la conversación no se queda")
                self.assertEqual(list(self.home.glob("orden-*")), [])

    def test_they_only_get_the_tools_of_torvis(self):
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x", "XAI_API_KEY": "x", "TORVIS_SECRETO": "x"}):
            for server in (acp.Copilot, acp.Grok):
                self.plan(server, [say("Hola.")])
                self.order(server).chat(ASK, [BASH])
                start = self.seen()[0]
                self.assertFalse({"GH_TOKEN", "XAI_API_KEY", "TORVIS_SECRETO"} & set(start["env"]))
                self.assertIn("Eres Torvis.", start["agente"])
                if server is acp.Copilot:
                    args = start["args"]
                    tools = [args[i + 1] for i, a in enumerate(args) if a == "--available-tools"]
                    denied = [args[i + 1] for i, a in enumerate(args) if a == "--deny-tool"]
                    self.assertEqual(tools, ["torvis-Bash"])
                    self.assertEqual(denied, ["shell", "write", "read", "url", "memory"])
                    self.assertFalse([a for a in args if a.startswith(("--allow-all", "--yolo"))])
                else:
                    self.assertIn("tools:\n  - search_tool\n  - use_tool\npromptMode", start["agente"])
                    self.assertIn("torvis__Bash: Ejecuta.", start["agente"])
                    config = (self.home / "config.toml").read_text("utf-8")
                    self.assertIn('deny = ["Bash", "Read", "Edit", "Write"', config)
                    self.assertEqual((start["env"]["GROK_SUBAGENTS"], start["env"]["GROK_CLAUDE_HOOKS_ENABLED"]),
                                     ("0", "0"))
                    self.assertNotIn("--always-approve", start["args"])

    def test_without_tools_the_list_is_never_empty(self):
        self.plan(acp.Copilot, [say("Hola.")])
        self.order(acp.Copilot).chat(ASK, [])
        self.assertIn("torvis-ninguna", self.seen()[0]["args"])

    def test_a_tool_of_its_own_stops_the_order(self):
        for server, used in ((acp.Copilot, copilot("touch /x")), (acp.Copilot, copilot("torvis-rm /x")),
                             (acp.Grok, grok("run_terminal_command")), (acp.Grok, grok("web_search")),
                             (acp.Grok, grok("use_tool", "otro__Bash")), (acp.Grok, copilot("write")),
                             (acp.Grok, {"sessionUpdate": "tool_call_update", "toolCallId": "nueva"})):
            with self.subTest(str(used)):
                self.plan(server, [used, say("hecho")])
                with self.assertRaisesRegex(ProviderError, "sin los permisos de Torvis"):
                    self.order(server).chat(ASK, [BASH])

    def test_problems_are_said_clearly(self):
        for server, plan, text in (
                (acp.Grok, {"fin": {"error": {"code": -32000, "message": "Authentication required"}}}, "Grok caducó"),
                (acp.Copilot, {"fin": {"error": {"code": 1, "message": "raro"}}}, "GitHub Copilot: raro")):
            self.plan(server, **plan)
            with self.subTest(text), self.assertRaisesRegex(ProviderError, text):
                self.order(server).chat(ASK, [])
        self.plan(acp.Copilot, [say("Info: reintento"), say("Error: you exceeded your quota")])
        with self.assertRaisesRegex(ProviderError, "límite"):
            self.order(acp.Copilot).chat(ASK, [])

    def test_another_order_in_progress_keeps_its_files(self):
        self.plan(acp.Grok, [say("Hola.")])
        one, two = self.order(acp.Grok), self.order(acp.Grok)
        one.chat(ASK, [])
        two.chat(ASK, [])
        one.close()
        self.assertTrue((self.home / "sessions").exists())
        two.close()
        self.assertFalse((self.home / "sessions").exists())


class AccountTests(Base):
    def login(self, code, **rest):
        acp.login(acp.Grok, self.folder, install=lambda package: sys.executable, **rest,
                  popen=lambda command, **options: subprocess.Popen([command[0], "-c", code], **options))

    def test_the_program_signs_in_and_torvis_only_takes_note(self):
        self.login("import os; assert os.environ['GROK_HOME']")
        self.assertTrue(acp.GROK.connected(self.folder))
        acp.GROK.logout(self.folder)
        self.assertFalse(acp.home("grok", self.folder).exists(), "con su sesión")

    def test_what_is_not_a_login(self):
        with self.assertRaisesRegex(LoginError, "no completó"):
            self.login("raise SystemExit(1)")
        with self.assertRaises(LoginError) as caught:
            self.login("import time; time.sleep(60)", still_current=lambda: False)
        self.assertEqual(caught.exception.state, "cancelado")
        with self.assertRaisesRegex(LoginError, "tiempo"):
            self.login("import time; time.sleep(60)", timeout=0)
        with self.assertRaisesRegex(LoginError, "huella"):
            acp.login(acp.Grok, self.folder, install=mock.Mock(side_effect=InstallError("No coincide su huella.")))
        self.assertFalse(acp.GROK.connected(self.folder))

    def test_models_of_this_account(self):
        self.plan(acp.Copilot)
        self.assertEqual(acp.COPILOT.models(self.folder, partial(acp.Copilot, command=FAKE)), [
            {"value": "auto", "label": "Auto", "recomendado": True}, {"value": "m-1", "label": "M 1"}])

    def test_they_are_two_more_services(self):
        for provider in ("copilot", "grok"):
            self.assertTrue(modelos.valid(f"{provider}/m-1"))
            self.assertFalse(modelos.PROGRAMS[provider].client("m-1").native_search)
            with self.assertRaises(ValueError):
                modelos.open_terminal(provider)


class DownloadTests(Base):
    def program(self, content=b"#!/bin/sh\n", member="package/copilot"):
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w:gz") as tar:
            info = tarfile.TarInfo(member)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        self.data = packed.getvalue()
        digest = base64.b64encode(hashlib.sha512(self.data).digest()).decode()
        return programas.Program("copilot", programas.COPILOT.url, "1.0.0", {"x64": digest},
                                 {"package/copilot": "copilot"})

    def fetch(self, url, target):
        self.urls = [*getattr(self, "urls", []), url]
        Path(target).write_bytes(self.data)

    def install(self, program, machine="x86_64"):
        return programas.install(program, {"XDG_DATA_HOME": str(self.folder)}, self.fetch, machine)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_it_is_downloaded_once_and_the_old_one_goes(self):
        program = self.program()
        old = self.folder / "torvis/programas/copilot-0.9"
        old.mkdir(parents=True)
        path = self.install(program)
        self.assertEqual(Path(path).read_bytes(), b"#!/bin/sh\n")
        self.assertEqual(Path(path).stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.install(program), path)
        self.assertEqual(self.urls, [
            "https://registry.npmjs.org/@github/copilot-linux-x64/-/copilot-linux-x64-1.0.0.tgz"])
        self.assertFalse(old.exists())

    def test_another_content_is_never_installed(self):
        program = self.program()
        self.data += b"x"
        with self.assertRaisesRegex(InstallError, "huella"):
            self.install(program)
        with self.assertRaisesRegex(InstallError, "procesador"):
            self.install(program, "riscv64")
        self.assertIsNone(programas.installed(program, {"XDG_DATA_HOME": str(self.folder)}))

    @unittest.skipIf(sistema.WINDOWS, "Codex: el catálogo solo tiene paquetes de Linux (musl)")
    def test_a_program_with_several_files(self):
        self.program(member="package/x86_64/bin/codex")
        digest = base64.b64encode(hashlib.sha512(self.data).digest()).decode()
        program = programas.Program("codex", programas.CODEX.url, "1.0.0", {"x64": digest},
                                    {"package/{cpu}/bin/codex": "bin/codex"}, {"x64": {"cpu": "x86_64"}})
        self.assertTrue(self.install(program).endswith("/codex-1.0.0/bin/codex"))
        self.assertEqual(self.urls, ["https://registry.npmjs.org/@openai/codex/-/codex-1.0.0-linux-x64.tgz"])

    def test_what_a_cancelled_download_left_goes(self):
        left = self.folder / "torvis/programas/.bajando-viejo"
        recent = left.with_name(".bajando-ahora")
        left.mkdir(parents=True)
        recent.mkdir()
        os.utime(left, (0, 0))
        self.install(self.program())
        self.assertFalse(left.exists())
        self.assertTrue(recent.exists(), "puede ser otra descarga en marcha")

    def test_codex_and_antigravity_are_only_downloaded_if_missing(self):
        for module, program, name in ((codex, programas.CODEX, "Codex"),
                                      (antigravity, programas.ANTIGRAVITY, "Google")):
            get = mock.Mock(side_effect=InstallError("No coincide su huella."))
            with self.subTest(name), mock.patch.object(module, "program", return_value="/usr/bin/x") as found:
                self.assertEqual(programas.ensure(program, name, module.program, get), "/usr/bin/x")
                get.assert_not_called()
                found.return_value = None
                with self.assertRaisesRegex(LoginError, f"programa de {name}. No coincide su huella"):
                    module.login(folder=self.folder, install=get)
                get.assert_called_once_with(program)

    def test_the_copy_of_torvis_goes_first_and_stays_fixed(self):
        with mock.patch.object(programas, "installed", return_value="/torvis/x"):
            self.assertEqual((codex.program(), antigravity.program()), ("/torvis/x", "/torvis/x"))
            self.assertEqual(antigravity.Server.variables(None), {"AGY_CLI_DISABLE_AUTO_UPDATE": "true"})
        with mock.patch.object(programas, "installed", return_value=None):
            self.assertEqual(antigravity.Server.variables(None), {}, "la del usuario se actualiza como siempre")

    def test_the_versions_are_pinned(self):
        for program in (programas.COPILOT, programas.GROK, programas.CODEX, programas.ANTIGRAVITY):
            self.assertRegex(program.version, r"^\d+\.\d+\.\d+$")
            for arch in ("x64", "arm64"):
                words = {"arch": arch, "version": program.version, **program.words.get(arch, {})}
                self.assertRegex(program.url.format(**words), r"^https://(registry\.npmjs\.org|storage\.googleapis\.com)/")
                self.assertTrue(all(name.format(**words) for name in program.members))
            self.assertEqual({len(base64.b64decode(d)) for d in program.digests.values()}, {64})


if __name__ == "__main__":
    unittest.main()
