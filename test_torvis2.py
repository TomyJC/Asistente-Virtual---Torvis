import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from torvis_agent import Agent, AutoModeUnavailable, check_version, failure
from torvis_hook import atomic_json
from torvis_policy import automatic, confirmation, extract_command, reset_requested

# Valores que acepta hoy `claude --permission-mode`. "default" era un alias
# heredado y ya no figura en la ayuda de la CLI.
PERMISSION_MODES = {"acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan"}

ROOT = Path(__file__).resolve().parent


class PolicyTests(unittest.TestCase):
    def test_activation(self):
        self.assertEqual(extract_command("Hola Torvis, abre Zen"), "abre Zen")
        self.assertIsNone(extract_command("estoy hablando de Torvis"))

    def test_confirmation_is_exact(self):
        for text in ("Confirmo.", "Sí, confirmo", "Torvis, confirmo", "Sí.", "Adelante", "Sí, hazlo"):
            self.assertIs(confirmation(text), True)
        for text in ("no confirmo", "Cancelar.", "No"):
            self.assertIs(confirmation(text), False)
        for text in ("si no sé", "tal vez confirmo", "no sé si confirmo", ""):
            self.assertIsNone(confirmation(text))

    def test_reading(self):
        for tool in ("Read", "Glob", "Grep"):
            self.assertTrue(automatic(tool, {}))

    def test_changes_require_confirmation(self):
        for tool in ("Write", "Edit", "Unknown"):
            self.assertFalse(automatic(tool, {}))
        self.assertFalse(automatic("Bash", {"command": "mkdir /tmp/example"}))

    def test_shell_injection_not_autoapproved(self):
        for command in ("pwd; touch /tmp/x", "pwd > /tmp/x", "$(pwd)",
                        "niri msg action focus-workspace 2 && echo x",
                        "niri msg action focus-workspace 2\necho x",
                        "niri msg action spawn sh", "sudo ls"):
            self.assertFalse(automatic("Bash", {"command": command}))

    def test_simple_actions(self):
        self.assertTrue(automatic("Bash", {"command": "niri msg action focus-workspace 2"}))
        self.assertTrue(automatic("Bash", {"command": "niri msg -j windows"}))
        self.assertFalse(automatic("Bash", {"command": "pwd", "run_in_background": True}))
        self.assertTrue(automatic("Bash", {"command": "command -v zen-browser"}))
        self.assertTrue(automatic("Bash", {"command": "niri msg action spawn -- zen-browser"}))
        self.assertFalse(automatic("Bash", {"command": "niri msg action spawn -- alacritty -e rm -rf x"}))

    def test_reset(self):
        self.assertTrue(reset_requested("Nueva conversación."))
        self.assertFalse(reset_requested("borra todos mis archivos"))


class StorageTests(unittest.TestCase):
    def test_atomic_json_survives_stale_temp(self):
        """Un .tmp huérfano de un cierre abrupto no debe bloquear la ruta."""
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "session.json"
            (Path(directory) / "session.json.tmp").write_text("basura de un cierre anterior")
            atomic_json(target, {"session_id": "x"})
            self.assertEqual(json.loads(target.read_text()), {"session_id": "x"})
            atomic_json(target, {"session_id": "y"})
            self.assertEqual(json.loads(target.read_text()), {"session_id": "y"})

    def test_atomic_json_is_private(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "session.json"
            atomic_json(target, {"a": 1})
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_atomic_json_leaves_no_debris(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "session.json"
            atomic_json(target, {"a": 1})
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["session.json"])


class FailureTests(unittest.TestCase):
    def test_auto_unavailable_is_typed(self):
        for message in ("Auto permission mode is not available for this account.",
                        "auto mode unsupported on this model",
                        "permission mode auto is not enabled",
                        "Error: option '--permission-mode' argument is invalid"):
            self.assertIsInstance(failure(message, manual=False), AutoModeUnavailable)

    def test_other_errors_are_plain(self):
        for message in ("No space left on device", "ENOENT: no such file", ""):
            error = failure(message, manual=False)
            self.assertIsInstance(error, RuntimeError)
            self.assertNotIsInstance(error, AutoModeUnavailable)

    def test_manual_mode_never_blames_auto(self):
        self.assertNotIsInstance(failure("auto is not available", manual=True), AutoModeUnavailable)


class HookTests(unittest.TestCase):
    def test_malformed_input_denies(self):
        result = subprocess.run([sys.executable, str(ROOT / "torvis_hook.py"), "/nonexistent"],
            input="not json", capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_read_hook_works(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, str(ROOT / "torvis_hook.py"), directory],
                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": "x"}}),
                capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_auto_hook_does_not_bypass_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            for tool in ("Bash", "Write", "Edit", "Read"):
                result = subprocess.run([sys.executable, str(ROOT / "torvis_hook.py"), directory, "auto"],
                    input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": "anything"}}),
                    capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout), {})
            self.assertFalse(list(Path(directory).glob("*.request")))


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cli = self.root / "fake-claude"
        self.cli.write_text("#!" + sys.executable + "\n" + r'''
import json, pathlib, shlex, subprocess, sys
args = sys.argv[1:]
if "--version" in args:
    print("2.1.295 (Claude Code)")
    sys.exit(0)
prompt = sys.stdin.read()
pathlib.Path("last-args.json").write_text(json.dumps(args))
if prompt == "auto unavailable":
    print(json.dumps({"session_id": "ec273721-2037-4ac7-a35a-a0ced0cfd5fd",
                      "result": "Auto permission mode is not available for this account.",
                      "is_error": True}))
    sys.exit(0)
settings = json.loads(args[args.index("--settings") + 1])
hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]
assert hook["onFailure"] == "block"
payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
           "tool_input": {"command": "crear archivo de prueba"}}
run = subprocess.run(shlex.split(hook["command"]), input=json.dumps(payload),
                     capture_output=True, text=True)
verdict = json.loads(run.stdout)
if args[args.index("--permission-mode") + 1] == "auto":
    assert verdict == {}, "PreToolUse must not override auto mode"
    if prompt == "requires permission":
        payload["hook_event_name"] = "PermissionRequest"
        permission_hook = settings["hooks"]["PermissionRequest"][0]["hooks"][0]
        run = subprocess.run(shlex.split(permission_hook["command"]), input=json.dumps(payload),
                             capture_output=True, text=True)
        decision = json.loads(run.stdout)["hookSpecificOutput"]["decision"]["behavior"]
    else:
        decision = "allow"  # Simulated classifier; no real Claude account in tests.
else:
    decision = verdict["hookSpecificOutput"]["permissionDecision"]
if decision == "allow":
    pathlib.Path("action-executed").write_text("ok")
print(json.dumps({"session_id": "ec273721-2037-4ac7-a35a-a0ced0cfd5fd",
                  "result": decision, "is_error": False}))
''')
        self.cli.chmod(0o700)

    def tearDown(self):
        self.temp.cleanup()

    def agent(self, manual=True, verbose=False):
        return Agent(self.cli, self.root, self.root / "state", timeout=20, manual=manual, verbose=verbose)

    def test_auto_routine_without_confirmation_or_progress(self):
        def fail_if_called(*args):
            self.fail("Routine auto task must not request confirmation")
        progress = []
        self.assertEqual(self.agent(manual=False).run("normal task", fail_if_called, progress.append), "allow")
        self.assertEqual(progress, [])

    def test_auto_exception_requests_permission(self):
        requests = []
        def approve(tool, data):
            requests.append(tool)
            return True
        self.assertEqual(self.agent(manual=False).run("requires permission", approve, lambda s: None), "allow")
        self.assertEqual(requests, ["Bash"])

    def test_auto_exception_respects_denial(self):
        self.assertEqual(self.agent(manual=False).run("requires permission", lambda *a: False, lambda s: None), "deny")
        self.assertFalse((self.root / "action-executed").exists())

    def test_verbose_opt_in(self):
        progress = []
        self.agent(verbose=True).run("normal", lambda *a: False, progress.append)
        self.assertTrue(any("Herramienta:" in s for s in progress))

    def test_manual_mode_uses_a_documented_permission_mode(self):
        self.agent(manual=True).run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text())
        mode = args[args.index("--permission-mode") + 1]
        self.assertEqual(mode, "manual")
        self.assertIn(mode, PERMISSION_MODES)

    def test_auto_unavailable_surfaces_as_its_own_error(self):
        with self.assertRaises(AutoModeUnavailable):
            self.agent(manual=False).run("auto unavailable", lambda *a: True, lambda s: None)

    def test_version(self):
        self.assertIn("2.1.295", check_version(self.cli))

    def test_old_version_rejected(self):
        with patch("torvis_agent.subprocess.run") as run:
            run.return_value.stdout = "2.1.100"
            run.return_value.returncode = 0
            with self.assertRaises(RuntimeError):
                check_version(self.cli)

    def test_confirmation_and_resume(self):
        agent = self.agent()
        self.assertEqual(agent.run("prueba", lambda tool, data: True, lambda s: None), "allow")
        self.assertTrue((self.root / "action-executed").exists())
        self.assertEqual(agent.run("siguiente", lambda tool, data: False, lambda s: None), "deny")
        args = json.loads((self.root / "last-args.json").read_text())
        self.assertIn("--resume", args)
        agent.reset()
        self.assertIsNone(agent.session())

    def test_denial_does_not_execute(self):
        result = self.agent().run("prueba", lambda tool, data: False, lambda s: None)
        self.assertEqual(result, "deny")
        self.assertFalse((self.root / "action-executed").exists())

    def test_missing_confirmation_does_not_execute(self):
        result = self.agent().run("prueba", lambda tool, data: None, lambda s: None)
        self.assertEqual(result, "deny")
        self.assertFalse((self.root / "action-executed").exists())


if __name__ == "__main__":
    unittest.main()
