"""Conectores externos (MCP de otras herramientas): política y puente de
permisos. Descubrirlos y arrancarlos está en test_fuentes."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import cli, policy

HOOK = [sys.executable, "-m", "torvis.hook"]


class PolicyTests(unittest.TestCase):
    def test_only_active_servers_and_well_formed_tools(self):
        servers = policy.external_servers("github,casa")
        self.assertEqual(policy.external("mcp__ext-github__create_issue", servers), "github")
        self.assertIsNone(policy.external("mcp__ext-notion__search", servers))
        self.assertIsNone(policy.external("mcp__github__create_issue", servers))
        self.assertIsNone(policy.external("mcp__ext-github__a b", servers))
        self.assertIsNone(policy.external(None, servers))

    def test_a_connector_cannot_pose_as_a_torvis_one(self):
        """Un conector externo siempre lleva «ext-»: nunca hereda las
        aprobaciones de los de Torvis."""
        servers = policy.external_servers("torvis-correo")
        self.assertIsNone(policy.external("mcp__torvis-correo__leer_correos", servers))
        self.assertFalse(any(t.startswith("mcp__ext-") for t in policy.ALLOWED | policy.CONNECTOR_OPT_IN))

    def test_malformed_server_names_are_dropped(self):
        self.assertEqual(policy.external_servers("github,,MAL,a b,-x,ok-2"), {"github", "ok-2"})

    def test_external_tools_are_never_automatic(self):
        self.assertFalse(policy.automatic("mcp__ext-github__get_issue", {"numero": 1}))

    def test_describe_names_the_connector_and_summarizes(self):
        title, detail = policy.describe("mcp__ext-github__create_issue",
                                        {"repo": "torvis", "title": "Fallo\nal  abrir", "labels": ["bug"],
                                         "body": "x" * 200, "a": 1, "b": 2})
        self.assertEqual(title, "Conector github: create_issue")
        self.assertIn("repo: torvis", detail)
        self.assertIn("title: Fallo al abrir", detail)
        self.assertIn('labels: ["bug"]', detail)
        self.assertIn("…", detail)
        self.assertIn("y 2 datos más", detail)
        self.assertEqual(policy.describe("mcp__ext-github__x", {})[1], "Sin datos")


class HookTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def call(self, tool, mode="auto", servers="github", event="PreToolUse"):
        return subprocess.Popen(HOOK + [str(self.directory), mode, "", "", servers], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True), json.dumps(
            {"hook_event_name": event, "tool_name": tool, "tool_input": {"repo": "torvis"}})

    def run_hook(self, *args, **kwargs):
        process, payload = self.call(*args, **kwargs)
        return json.loads(process.communicate(payload, timeout=30)[0])

    def test_auto_mode_leaves_external_tools_to_the_classifier(self):
        self.assertEqual(self.run_hook("mcp__ext-github__create_issue"), {})
        self.assertFalse(list(self.directory.glob("*.request")))
        self.assertTrue(list(self.directory.glob("*.event")), "el panel ve la herramienta en curso")

    def test_tool_search_only_loads_descriptions(self):
        """ToolSearch no ejecuta nada: en modo auto decide el motor y en
        manual se aprueba sin preguntar, como Read."""
        self.assertEqual(self.run_hook("ToolSearch"), {})
        verdict = self.run_hook("ToolSearch", mode="manual")
        self.assertEqual(verdict["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(policy.describe("ToolSearch", {"query": "packet tracer"}),
                         ("Buscar una herramienta de un conector", "packet tracer"))

    def test_unknown_or_inactive_servers_are_denied(self):
        for tool, servers in (("mcp__ext-notion__search", "github"), ("mcp__ext-github__x", "")):
            with self.subTest(tool=tool, servers=servers):
                verdict = self.run_hook(tool, servers=servers)
                self.assertEqual(verdict["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_auto_mode_refuses_a_confirmation_without_asking(self):
        verdict = self.run_hook("mcp__ext-github__create_issue", event="PermissionRequest")
        self.assertEqual(verdict["hookSpecificOutput"]["decision"]["behavior"], "deny")
        self.assertFalse(list(self.directory.glob("*.request")))

    def test_manual_mode_asks_the_user(self):
        for mode, event in (("manual", "PreToolUse"), ("manual", "PermissionRequest")):
            with self.subTest(mode=mode, event=event):
                for old in self.directory.iterdir():
                    old.unlink()
                process, payload = self.call("mcp__ext-github__create_issue", mode=mode, event=event)
                process.stdin.write(payload)
                process.stdin.close()
                deadline = time.monotonic() + 20
                while not list(self.directory.glob("*.request")) and time.monotonic() < deadline:
                    time.sleep(0.05)
                request = next(self.directory.glob("*.request"))
                self.assertEqual(json.loads(request.read_text("utf-8"))["tool"], "mcp__ext-github__create_issue")
                request.with_suffix(".response").write_text(json.dumps({"approved": False}))
                verdict = json.loads(process.stdout.read())
                process.wait(timeout=10)
                process.stdout.close()
                decision = verdict["hookSpecificOutput"]
                self.assertEqual(decision.get("permissionDecision") or decision["decision"]["behavior"], "deny")


class ExactTests(unittest.TestCase):
    """Lo que se enseña antes de autorizar es lo que se ejecuta, no un resumen."""

    def test_each_tool_shows_what_it_will_do(self):
        self.assertEqual(policy.exact("Bash", {"command": "rm x", "description": "Ordenar"}), "rm x")
        for windows, order in ((False, "sudo rm 'a b'"), (True, "rm 'a b'")):       # en Windows no hay sudo
            with patch.object(policy.sistema, "WINDOWS", windows):
                self.assertEqual(policy.exact(policy.ADMIN_TOOL, {"comando": ["rm", "a b"]}), order)
        self.assertEqual(policy.exact("Write", {"file_path": "/a", "content": "hola"}), "/a\n\nhola")
        edit = policy.exact("Edit", {"file_path": "/a", "old_string": "uno", "new_string": "dos", "replace_all": True})
        for part in ("/a", "uno", "dos", "En todo el archivo"):
            self.assertIn(part, edit)
        data = {f"campo{n}": "x" * 100 for n in range(6)}       # summarize() lo recortaría
        shown = policy.exact("mcp__ext-correo__enviar", data)
        self.assertTrue(all(f"{key}: {value}" in shown for key, value in data.items()))
        self.assertEqual(policy.exact("mcp__ext-x__y", None), "")

    def test_a_long_operation_says_what_is_missing_and_keeps_the_end(self):
        shown = policy.exact("Bash", {"command": "echo " + "a" * 9000 + "; rm -r ~"})
        self.assertIn("faltan 3014 caracteres", shown)
        self.assertTrue(shown.endswith("; rm -r ~"))

    def test_invisible_characters_are_seen(self):
        self.assertEqual(policy.exact("Bash", {"command": "ls \u202eabc\u200b\x1b[2K\r"}),
                         "ls \\u202eabc\\u200b\\u001b[2K\\u000d")

    def test_the_preview_marks_line_breaks_and_says_if_there_is_more(self):
        self.assertEqual(policy.preview("cd a\n\n  rm   b"), ("cd a ⏎ rm b", False))
        text, more = policy.preview("x" * 500)
        self.assertEqual((len(text), more), (policy.PREVIEW_LIMIT + 1, True))


class WarningTests(unittest.TestCase):
    def test_a_missing_command_is_reported(self):
        warnings = list(cli.connector_warnings({
            "a": {"type": "stdio", "command": "orden-que-no-existe-torvis"},
            "b": {"type": "http", "url": "https://x.ejemplo"}}))
        self.assertIn("Aviso: el conector «a» usa «orden-que-no-existe-torvis», que no está instalado.", warnings)
        self.assertEqual(warnings[-1], "Conectores externos: a, b.")
        self.assertEqual(list(cli.connector_warnings({})), [])
