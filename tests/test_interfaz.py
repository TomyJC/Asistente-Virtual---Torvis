"""La interfaz propia: solo la copia que arranca Torvis puede aprobar."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import events, interfaz
from torvis.events import EventBus, approval_allowed


class OwnFrontendTrustTests(unittest.TestCase):
    TREE = {
        900: (1, "systemd"),
        700: (900, "python3"),        # Torvis
        710: (700, "python3"),        # la interfaz que arrancó Torvis
        711: (710, "torvis"),         # una orden que lanza la interfaz
        701: (700, "claude"),         # Claude Code
        702: (701, "python3"),        # Claude arranca otra «interfaz»
        720: (900, "python3"),        # una copia desprendida (setsid -f) de Claude
    }
    STARTS = {710: 5000, 702: 5100, 720: 5200}

    def allowed(self, pid, own=((710, 5000),), forbidden=(701,), start=None):
        return approval_allowed(pid, set(forbidden),
                                parent=lambda p: self.TREE.get(p, (None,))[0],
                                exe=lambda p: self.TREE.get(p, (None, None))[1],
                                session=lambda p: p, own=own,
                                start=start or self.STARTS.get)

    def test_the_interface_torvis_started_is_trusted_with_its_children(self):
        self.assertTrue(self.allowed(710))
        self.assertTrue(self.allowed(711))

    def test_a_copy_started_by_anyone_else_is_not(self):
        self.assertFalse(self.allowed(720))
        self.assertFalse(self.allowed(702))
        self.assertFalse(self.allowed(710, own=()))

    def test_a_reused_pid_is_not_the_interface(self):
        """Mismo PID, otra hora de inicio: el proceso de confianza ya terminó."""
        self.assertFalse(self.allowed(710, start=lambda p: 9999))

    def test_claude_is_refused_even_if_registered(self):
        self.assertFalse(self.allowed(702, own=((702, 5100),)))

    def test_the_start_time_of_this_process_is_read(self):
        self.assertIsInstance(events.start_of(os.getpid()), int)
        self.assertIsNone(events.start_of(2 ** 22 + 12345))


class BusRegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "torvis" / "events.sock"
        self.bus = EventBus(self.path, out=lambda *_: None).start()
        self.addCleanup(self.bus.stop)

    def test_a_registered_process_can_approve_and_is_forgotten(self):
        approval = self.bus.request_approval("Bash", "Borrar x")
        reply = events.request({"cmd": "approve", "id": approval.id, "answer": True}, self.path)
        self.assertFalse(reply["ok"])
        self.bus.trust_frontend(os.getpid())
        reply = events.request({"cmd": "approve", "id": approval.id, "answer": True}, self.path)
        self.assertEqual(reply, {"ok": True})
        self.bus.forget_frontend(os.getpid())
        self.assertFalse(self.bus.from_frontend(os.getpid()))

    def test_a_registered_process_is_refused_while_it_is_claude(self):
        self.bus.forbidden = lambda: {os.getpid()}
        self.bus.trust_frontend(os.getpid())
        self.assertFalse(self.bus.from_frontend(os.getpid()))

    def test_show_interface_needs_the_launcher_and_refuses_claude(self):
        reply = events.request({"cmd": "show_interface"}, self.path)
        self.assertFalse(reply["ok"])
        self.bus.show_interface = lambda: {"ok": True, "running": False}
        self.assertEqual(events.request({"cmd": "show_interface"}, self.path), {"ok": True, "running": False})
        with patch("torvis.events.from_engine", return_value=True):
            self.assertFalse(events.request({"cmd": "show_interface"}, self.path)["ok"])


class FakeBus:
    def __init__(self):
        self.trusted, self.events = set(), []

    def trust_frontend(self, pid):
        self.trusted.add(pid)

    def forget_frontend(self, pid):
        self.trusted.discard(pid)

    def publish(self, event):
        self.events.append(event)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.bus = FakeBus()
        self.spawned = []

        def popen(argv, **kwargs):
            self.spawned.append((argv, kwargs))
            return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                    stdin=subprocess.DEVNULL)
        self.launcher = interfaz.Launcher(self.bus, popen=popen)
        self.addCleanup(self.launcher.stop)

    def test_it_starts_once_trusts_it_and_then_only_shows_it(self):
        self.assertEqual(self.launcher.show(), {"ok": True, "running": False})
        pid = self.launcher.process.pid
        self.assertEqual(self.bus.trusted, {pid})
        self.assertEqual(self.launcher.show(), {"ok": True, "running": True})
        self.assertEqual(len(self.spawned), 1)
        self.assertEqual(self.bus.events, [{"event": "show_interface"}])

    def test_closing_torvis_closes_and_forgets_it(self):
        self.launcher.show()
        process = self.launcher.process
        self.launcher.stop()
        self.assertIsNotNone(process.poll())
        self.assertEqual(self.bus.trusted, set())

    def test_a_closed_interface_is_forgotten_and_started_again(self):
        self.launcher.show()
        first = self.launcher.process
        first.kill()
        first.wait()
        self.launcher.show()
        self.assertEqual(self.bus.trusted, {self.launcher.process.pid})
        self.assertEqual(len(self.spawned), 2)

    def test_the_command_is_fixed_isolated_and_without_loader_tricks(self):
        self.assertEqual(interfaz.command(), [sys.executable, "-I", "-m", "torvis.interfaz"])
        self.assertEqual(interfaz.command(hidden=True)[-1], "--oculta")
        env = interfaz.clean_env({"HOME": "/home/ana", "WAYLAND_DISPLAY": "wayland-1", "LD_PRELOAD": "/tmp/x.so",
                                  "PYTHONPATH": "/tmp/evil", "PYTHONSTARTUP": "/tmp/s.py"})
        self.assertEqual(env, {"HOME": "/home/ana", "WAYLAND_DISPLAY": "wayland-1"})
        self.launcher.show()
        self.assertNotIn("LD_PRELOAD", self.spawned[0][1]["env"])
        self.assertTrue(self.spawned[0][1]["start_new_session"])


if __name__ == "__main__":
    unittest.main()
