"""El puente de permisos, invocado como lo invoca Claude Code."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from torvis import hook, policy, sistema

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
                                  "tool_input": {"file_path": os.path.join(directory, "x")}}),
                capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "allow")

    @unittest.skipIf(sistema.WINDOWS, "Rutas y pantalla de Linux: el portero de Windows pregunta")
    def test_auto_hook_does_not_bypass_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            for tool in ("Bash", "Write", "Edit", "Read"):
                result = subprocess.run(HOOK + [directory, "auto"],
                    input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool,
                                      "tool_input": {"command": "anything"}}),
                    capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout), {})
            self.assertFalse(list(Path(directory).glob("*.request")))

    @unittest.skipIf(sistema.WINDOWS, "Rutas y pantalla de Linux: el portero de Windows pregunta")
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
                                  "tool_input": {"command": "git push --force"}}),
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


ADMIN = "mcp__torvis-admin__ejecutar_como_admin"


@unittest.skipIf(sistema.WINDOWS, "Administrar tareas: todavía no funciona en Windows")
class AdminHookTests(unittest.TestCase):
    """Las órdenes de administrador las decide Torvis, también en modo auto."""

    def call(self, directory, tool, params, mode="auto"):
        result = subprocess.run(HOOK + [directory, mode],
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": params}),
            capture_output=True, text=True, timeout=20)
        return json.loads(result.stdout)["hookSpecificOutput"]

    def test_an_everyday_order_goes_to_the_terminal_without_asking(self):
        with tempfile.TemporaryDirectory() as directory:
            out = self.call(directory, ADMIN, {"comando": ["pacman", "-S", "discord"], "motivo": "Discord"})
            self.assertEqual(out["permissionDecision"], "allow")
            self.assertIn("contraseña", out["permissionDecisionReason"])
            self.assertFalse(list(Path(directory).glob("*.request")))

    def test_a_forbidden_order_is_refused_with_the_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            out = self.call(directory, ADMIN, {"comando": ["rm", "-rf", "/usr"], "motivo": "x"})
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("carpeta entera del sistema", out["permissionDecisionReason"])

    def test_a_warning_order_is_asked_even_in_auto_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            def answer():
                import time
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    requests = list(Path(directory).glob("*.request"))
                    if requests:
                        requests[0].with_suffix(".response").write_text(json.dumps({"approved": False}))
                        return
                    time.sleep(0.05)
            import threading
            thread = threading.Thread(target=answer)
            thread.start()
            out = self.call(directory, ADMIN, {"comando": ["sysctl", "kernel.yama.ptrace_scope=0"], "motivo": "x"})
            thread.join()
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("no autorizó", out["permissionDecisionReason"])

    def test_sudo_in_bash_points_to_the_admin_tool(self):
        with tempfile.TemporaryDirectory() as directory:
            for command in ("sudo pacman -S discord", "ls | xargs sudo rm", "pkexec id", "su -c id"):
                with self.subTest(command=command):
                    out = self.call(directory, "Bash", {"command": command})
                    self.assertEqual(out["permissionDecision"], "deny")
                    self.assertIn("ejecutar_como_admin", out["permissionDecisionReason"])
            result = subprocess.run(HOOK + [directory, "auto"],
                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                  "tool_input": {"command": 'notify-send "Terminó su descarga"'}}),
                capture_output=True, text=True, timeout=10)
            self.assertEqual(json.loads(result.stdout), {}, "«su» en un texto no es la orden su")


class CalendarHookTests(unittest.TestCase):
    def call(self, directory, params):
        result = subprocess.run(HOOK + [directory, "auto", "", "", "", "google"],
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "mcp__cat-google__manage_event",
                              "tool_input": params}),
            capture_output=True, text=True, timeout=5)
        return json.loads(result.stdout)

    def test_auto_mode_does_not_ask_for_a_private_event(self):
        with tempfile.TemporaryDirectory() as directory:
            out = self.call(directory, {"action": "create", "summary": "Examen", "send_updates": "none"})
            self.assertEqual(out, {})   # decide el clasificador, sin preguntar
            self.assertFalse(list(Path(directory).glob("*.request")))

    def test_auto_mode_still_asks_before_deleting(self):
        with tempfile.TemporaryDirectory() as directory:
            try:
                self.call(directory, {"action": "delete", "event_id": "x"})
            except subprocess.TimeoutExpired:
                pass   # espera la respuesta del usuario
            self.assertTrue(list(Path(directory).glob("*.request")))


@unittest.skipIf(
    sistema.WINDOWS,
    "Expectativas de Linux (rutas /etc, sudo): en Windows se preguntan, como decidió el dueño (test_permisos_windows)")
class DecideTests(unittest.TestCase):
    """El portero como función: lo que usará cualquier motor de Torvis."""

    def test_unknown_tools_and_bad_input_are_refused(self):
        self.assertEqual(hook.decide("Inventada", {}), (hook.DENY, hook.NOT_ENABLED))
        self.assertEqual(hook.decide("Bash", "ls"), (hook.DENY, hook.NOT_ENABLED))

    def test_sudo_and_the_config_are_refused_in_every_mode(self):
        for mode in ("auto", "manual"):
            self.assertEqual(hook.decide("Bash", {"command": "sudo pacman -S vim"}, mode)[0], hook.DENY)
            config = {"file_path": str(Path(policy.config_dir()) / "config.toml"), "content": "x"}
            self.assertEqual(hook.decide("Write", config, mode)[0], hook.DENY)

    def test_simple_reads_pass_and_writes_are_asked_in_manual_mode(self):
        self.assertEqual(hook.decide("Read", {"file_path": "/etc/hosts"}, "manual")[0], hook.ALLOW)
        self.assertEqual(hook.decide("Write", {"file_path": "/tmp/a", "content": "a"}, "manual"), (hook.ASK, None))

    def test_auto_mode_leaves_the_rest_to_the_engine(self):
        decision, reason = hook.decide("Write", {"file_path": "/tmp/a", "content": "a"}, "auto")
        self.assertEqual(decision, hook.ENGINE)
        self.assertIn("filtro de seguridad", reason)

    def test_admin_levels_are_decided_by_torvis(self):
        tool = policy.ADMIN_TOOL
        self.assertEqual(hook.decide(tool, {"comando": ["pacman", "-S", "vim"]}, "auto")[0], hook.ALLOW)
        self.assertEqual(hook.decide(tool, {"comando": ["bash", "-c", "x"]}, "auto")[0], hook.DENY)
        # «aviso»: se pregunta también en modo auto.
        self.assertEqual(hook.decide(tool, {"comando": ["sysctl", "kernel.yama.ptrace_scope=0"]}, "auto")[0],
                         hook.ASK)
