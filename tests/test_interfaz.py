"""La interfaz propia: solo la copia que arranca Torvis puede aprobar."""
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import cli, events, interfaz
from torvis.events import EventBus, approval_allowed
from torvis.interfaz.estado import Estado, language, tr, translations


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


class EstadoTests(unittest.TestCase):
    def setUp(self):
        self.estado = Estado()

    def feed(self, *events_):
        for event in events_:
            self.estado.apply(event)

    def test_offline_until_the_snapshot_and_after_losing_torvis(self):
        self.assertEqual(self.estado.shown, "offline")
        self.assertFalse(self.estado.can_ask)
        self.feed({"event": "snapshot", "state": "listening", "heard": "hola", "answer": "Hola.", "paused": False})
        self.assertEqual(self.estado.shown, "listening")
        self.assertTrue(self.estado.can_ask)
        self.assertEqual(self.estado.turns, [{"orden": "hola", "respuesta": "Hola.", "error": ""}])
        self.estado.disconnected()
        self.assertEqual((self.estado.shown, self.estado.turns), ("offline", []))

    def test_a_conversation_builds_turns_with_their_gaps(self):
        self.feed({"event": "snapshot", "state": "listening"},
                  {"event": "heard", "text": "dame un ejemplo"}, {"event": "state", "state": "speaking"},
                  {"event": "say", "text": "Aquí tienes:", "gap": " "},
                  {"event": "say", "text": "print(1)", "gap": "\n"},
                  {"event": "state", "state": "listening"},
                  {"event": "heard", "text": "y otro"}, {"event": "error", "text": "sin conexión"})
        self.assertEqual(self.estado.turns, [
            {"orden": "dame un ejemplo", "respuesta": "Aquí tienes:\nprint(1)", "error": ""},
            {"orden": "y otro", "respuesta": "", "error": "sin conexión"}])

    def test_paused_shows_while_idle_and_writing_waits_for_idle(self):
        self.feed({"event": "snapshot", "state": "listening"}, {"event": "paused", "paused": True})
        self.assertEqual(self.estado.shown, "paused")
        self.assertTrue(self.estado.can_ask)      # la pausa cierra el micrófono, no el asistente
        self.feed({"event": "state", "state": "thinking"})
        self.assertEqual(self.estado.shown, "thinking")
        self.assertTrue(self.estado.busy)
        self.assertFalse(self.estado.can_ask)

    def test_an_approval_comes_and_goes_by_its_id(self):
        self.feed({"event": "snapshot", "state": "approval"},
                  {"event": "approval", "id": "a1", "tool": "Bash", "summary": "Borrar x"})
        self.assertEqual(self.estado.approval, {"id": "a1", "tool": "Bash", "summary": "Borrar x"})
        self.feed({"event": "approval_done", "id": "otra", "answer": True})
        self.assertIsNotNone(self.estado.approval)
        self.feed({"event": "approval_done", "id": "a1", "answer": True})
        self.assertIsNone(self.estado.approval)

    def test_a_new_conversation_clears_the_turns_and_unknown_events_change_nothing(self):
        self.feed({"event": "snapshot", "state": "listening"}, {"event": "heard", "text": "hola"})
        self.assertFalse(self.estado.apply({"event": "level", "rms": 0.1}))
        self.assertFalse(self.estado.apply("basura"))
        self.feed({"event": "session_reset", "ok": False})
        self.assertEqual(len(self.estado.turns), 1)
        self.feed({"event": "session_reset", "ok": True})
        self.assertEqual(self.estado.turns, [])

    def test_the_turns_are_capped(self):
        self.feed({"event": "snapshot", "state": "listening"})
        for n in range(60):
            self.feed({"event": "heard", "text": str(n)})
        self.assertEqual(len(self.estado.turns), 40)
        self.assertEqual(self.estado.turns[-1]["orden"], "59")

    def test_the_texts_are_the_plugins_in_both_languages(self):
        self.assertEqual(language({"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(language({"LANG": "es_PE.UTF-8"}), "es")
        self.assertEqual(language({}), "es")
        es, en = translations("es"), translations("en")
        self.assertEqual(tr(es, "approval.yes"), "Sí, hazlo")
        self.assertNotEqual(tr(en, "approval.yes"), "Sí, hazlo")
        self.assertEqual(tr(es, "approval.tool", tool="Bash"), "Herramienta: Bash")
        self.assertEqual(tr(es, "clave.que.no.existe"), "clave.que.no.existe")

    def test_every_key_the_window_uses_is_translated(self):
        qml = (Path(interfaz.__file__).parent / "qml" / "Main.qml").read_text(encoding="utf-8")
        python = (Path(interfaz.__file__).parent / "ventana.py").read_text(encoding="utf-8")
        used = {k for k in re.findall(r'tr\("([a-z_.]+)"', qml + python) if not k.endswith(".")}
        keys = used | {f"state.{s}" for s in (
            "offline", "starting", "listening", "paused", "thinking", "speaking", "approval", "hearing", "enrolling")}
        for lang in ("es", "en"):
            table = translations(lang)
            self.assertEqual({k for k in keys if k not in table}, set(), lang)


class OpenAtStartTests(unittest.TestCase):
    def test_auto_opens_only_without_noctalia(self):
        self.assertTrue(cli.open_interface("auto", noctalia=""))
        self.assertFalse(cli.open_interface("auto", noctalia="/usr/bin/noctalia"))
        self.assertTrue(cli.open_interface("siempre", noctalia="/usr/bin/noctalia"))
        self.assertFalse(cli.open_interface("nunca", noctalia=""))

    def test_the_setting_only_takes_its_choices(self):
        from torvis import config
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[desktop]\ninterfaz = "nunca"\n')
            self.assertEqual(config.resolve(path, {})[0]["interface"], "nunca")
            path.write_text('[desktop]\ninterfaz = "a veces"\n')
            with self.assertRaises(config.ConfigError):
                config.resolve(path, {})
        self.assertEqual(config.resolve(Path(directory) / "no-existe.toml", {})[0]["interface"], "auto")

def qt_available():
    try:
        import PySide6.QtWidgets  # noqa: F401
    except ImportError:          # sin el extra «interfaz» o sin las bibliotecas del sistema
        return False
    return True


def wait(condition, timeout=10):
    from PySide6.QtWidgets import QApplication
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(qt_available(), "sin PySide6")
class WindowTests(unittest.TestCase):
    """La ventana de verdad, sin pantalla (QT_QPA_PLATFORM=offscreen)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = patch.dict(os.environ, {"XDG_RUNTIME_DIR": temp.name, "QT_QPA_PLATFORM": "offscreen"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bus = EventBus(out=lambda *_: None).start()
        self.addCleanup(self.bus.stop)
        self.bus.set_state("listening")

    def test_the_launcher_starts_the_real_window_and_it_subscribes(self):
        launcher = interfaz.Launcher(self.bus)
        self.addCleanup(launcher.stop)
        self.assertTrue(launcher.show(hidden=True)["ok"])
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not self.bus.subscribers:
            time.sleep(0.1)
        self.assertEqual(len(self.bus.subscribers), 1, "la ventana no llegó a suscribirse")
        self.assertIsNone(launcher.process.poll())

    def test_the_window_answers_an_approval_when_torvis_trusts_it(self):
        from PySide6.QtWidgets import QApplication

        from torvis.interfaz.ventana import Puente
        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        approval = self.bus.request_approval("Bash", "Borrar x")
        self.bus.set_state("approval")
        self.bus.trust_frontend(os.getpid())
        puente = Puente()
        puente.start()
        self.assertTrue(wait(lambda: puente.approval is not None))
        self.assertEqual(puente.state, "approval")
        puente.answer(False)
        self.assertTrue(approval.done.wait(5))
        self.assertFalse(approval.answer)


if __name__ == "__main__":
    unittest.main()
