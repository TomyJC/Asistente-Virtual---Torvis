"""El puente de permisos, invocado como lo invoca Claude Code."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HOOK = [sys.executable, "-m", "torvis.hook"]


class HookTests(unittest.TestCase):
    def test_malformed_input_denies(self):
        result = subprocess.run(HOOK + ["/nonexistent"],
            input="not json", capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_read_hook_works(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(HOOK + [directory],
                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": "x"}}),
                capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_auto_hook_does_not_bypass_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            for tool in ("Bash", "Write", "Edit", "Read"):
                result = subprocess.run(HOOK + [directory, "auto"],
                    input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": "anything"}}),
                    capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout), {})
            self.assertFalse(list(Path(directory).glob("*.request")))
