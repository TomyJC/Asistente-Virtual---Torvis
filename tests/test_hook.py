"""El puente de permisos, invocado como lo invoca Claude Code."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = [sys.executable, "-m", "torvis.hook"]


class HookTests(unittest.TestCase):
    def test_malformed_input_denies(self):
        result = subprocess.run(HOOK + ["/nonexistent"],
            input="not json", capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_read_hook_works(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(HOOK + [directory],
                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read",
                                  "tool_input": {"file_path": "x"}}),
                capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_auto_hook_does_not_bypass_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            for tool in ("Bash", "Write", "Edit", "Read"):
                result = subprocess.run(HOOK + [directory, "auto"],
                    input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool,
                                      "tool_input": {"command": "anything"}}),
                    capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout), {})
            self.assertFalse(list(Path(directory).glob("*.request")))

    def test_auto_never_asks_for_screen_or_connectors_that_write(self):
        """En modo auto el hook no pregunta: Enter, Supr y las descargas de
        Moodle los decide el modo auto del motor."""
        calls = [("mcp__torvis-pantalla__escribir", {"texto": "ls", "intro": True}),
                 ("mcp__torvis-pantalla__pulsar_teclas", {"teclas": "enter"}),
                 ("mcp__torvis-pantalla__pulsar_teclas", {"teclas": "ctrl+shift+Return"}),
                 ("mcp__torvis-pantalla__clic", {"que": "Enviar", "destructivo": True}),
                 ("mcp__torvis-moodle__descargar_material", {}),
                 ("mcp__torvis-moodle__ordenar_material", {"orden": {}})]
        with tempfile.TemporaryDirectory() as directory:
            for tool, params in calls:
                result = subprocess.run(HOOK + [directory, "auto"],
                    input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": params}),
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(json.loads(result.stdout), {}, tool)
            self.assertFalse(list(Path(directory).glob("*.request")))

    def test_auto_refuses_a_confirmation_instead_of_asking(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(HOOK + [directory, "auto"],
                input=json.dumps({"hook_event_name": "PermissionRequest", "tool_name": "Bash",
                                  "tool_input": {"command": "rm -rf ~"}}),
                capture_output=True, text=True, timeout=10)
            decision = json.loads(result.stdout)["hookSpecificOutput"]["decision"]
            self.assertEqual(decision["behavior"], "deny")
            self.assertFalse(list(Path(directory).glob("*.request")))

    def test_unknown_tools_are_still_refused_in_auto(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(HOOK + [directory, "auto"],
                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "mcp__otro__borrar",
                                  "tool_input": {}}),
                capture_output=True, text=True, timeout=10)
            self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
