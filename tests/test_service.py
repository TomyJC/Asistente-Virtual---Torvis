"""Arranque automático: servicio de systemd, instancia única y pausa por señal."""
import os
import subprocess
import sys
import sys as _sys
import tempfile
import textwrap
import time
import unittest

if _sys.platform == "win32":
    raise unittest.SkipTest("Solo Linux: systemd --user y el arranque por la sesión de Linux")
from pathlib import Path
from unittest.mock import patch

from torvis import cli, service
from torvis.audio import PauseSwitch

SRC = str(Path(__file__).resolve().parents[1] / "src")


class UnitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "systemd" / "user" / "torvis.service"
        which = patch("torvis.service.shutil.which", return_value=None)   # sin daemon-reload real
        which.start()
        self.addCleanup(which.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_the_unit_follows_the_graphical_session(self):
        text = service.unit_text("/venv/bin/python")
        self.assertIn("ExecStart=/venv/bin/python -m torvis\n", text)
        self.assertIn("WantedBy=graphical-session.target", text)
        self.assertIn("PartOf=graphical-session.target", text)
        self.assertIn("Restart=on-failure", text)
        self.assertIn("KillMode=control-group", text)

    def test_extra_options_are_passed_and_quoted(self):
        text = service.unit_text("/venv/bin/python", ["--model", "opus", "--config", "/a b/c.toml"])
        self.assertIn("ExecStart=/venv/bin/python -m torvis --model opus --config '/a b/c.toml'", text)

    def test_install_writes_the_unit(self):
        service.install(path=self.path, python="/venv/bin/python")
        self.assertIn(service.MARKER, self.path.read_text("utf-8"))

    def test_a_unit_generated_by_torvis_can_be_replaced(self):
        service.install(path=self.path, python="/old/python")
        service.install(path=self.path, python="/new/python")
        self.assertIn("/new/python", self.path.read_text("utf-8"))

    def test_a_foreign_unit_is_never_overwritten(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[Service]\nExecStart=/usr/bin/otra-cosa\n", encoding="utf-8")
        with self.assertRaises(service.ServiceError):
            service.install(path=self.path)
        self.assertIn("otra-cosa", self.path.read_text("utf-8"))


class PreflightTests(unittest.TestCase):
    def test_terminal_variables_the_service_will_not_see(self):
        env = {"AZURE_SPEECH_KEY": "clave-real", "AZURE_SPEECH_VOICE": "en-GB-OllieMultilingualNeural"}
        missing = service.preflight({}, env)
        lines = [line for _, _, line in missing]
        self.assertIn('# Guarda la clave en el llavero con: torvis --set azure.key -', lines)
        self.assertIn('voice = "en-GB-OllieMultilingualNeural"', lines)
        self.assertFalse(any("clave-real" in line for line in lines), "la clave nunca se muestra")

    def test_values_already_in_the_file_are_fine(self):
        self.assertEqual(service.preflight({"azure_key": "x"}, {"AZURE_SPEECH_KEY": "x"}), [])


class LockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "torvis.lock"

    def tearDown(self):
        self.temp.cleanup()

    def test_the_lock_records_the_pid(self):
        lock = service.single_instance(self.path)
        self.addCleanup(lock.close)
        self.assertEqual(service.running_pid(self.path), os.getpid())

    def test_a_second_instance_is_refused_without_erasing_the_pid(self):
        lock = service.single_instance(self.path)
        self.addCleanup(lock.close)
        with self.assertRaises(SystemExit) as error:
            service.single_instance(self.path)
        self.assertIn("systemctl --user stop torvis", str(error.exception))
        self.assertEqual(service.running_pid(self.path), os.getpid())

    def test_nothing_running(self):
        self.assertIsNone(service.running_pid(self.path))
        service.single_instance(self.path).close()   # quedó el archivo, pero sin cerrojo
        self.assertIsNone(service.running_pid(self.path))
        with self.assertRaises(service.ServiceError):
            service.toggle_pause(self.path)

    def test_toggle_reaches_a_real_running_instance(self):
        received = Path(self.temp.name) / "received"
        script = textwrap.dedent(f"""
            import signal, sys, time
            from pathlib import Path
            from torvis import service
            lock = service.single_instance({str(self.path)!r})
            signal.signal(signal.SIGUSR1, lambda *_: Path({str(received)!r}).write_text("ok", encoding="utf-8"))
            print("ready", flush=True)
            time.sleep(10)
        """)
        child = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True,
                                 env=dict(os.environ, PYTHONPATH=SRC))
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.addCleanup(child.stdout.close)
        self.assertEqual(child.stdout.readline().strip(), "ready")
        self.assertEqual(service.toggle_pause(self.path), child.pid)
        deadline = time.monotonic() + 5
        while not received.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(received.exists())


class PauseTests(unittest.TestCase):
    def setUp(self):
        self.printed, self.notified = [], []
        self.switch = PauseSwitch(self.printed.append, self.notified.append)

    def test_not_paused_passes_straight_through(self):
        self.assertTrue(self.switch.wait())
        self.assertEqual(self.printed, [])

    def test_paused_waits_until_the_deadline(self):
        self.switch.toggle()
        started = time.monotonic()
        self.assertFalse(self.switch.wait(time.monotonic() + 0.2))
        self.assertGreaterEqual(time.monotonic() - started, 0.2)
        self.assertEqual(len(self.notified), 1)

    def test_pause_and_resume_are_announced_once_each(self):
        self.switch.toggle()
        self.switch.wait(time.monotonic() + 0.05)
        self.switch.wait(time.monotonic() + 0.05)   # sigue en pausa: no se repite
        self.switch.toggle()
        self.assertTrue(self.switch.wait())
        self.assertEqual(self.notified, ["En pausa: no escucho.", "Te escucho de nuevo."])


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": self.temp.name, "XDG_RUNTIME_DIR": self.temp.name})
        env.start()
        self.addCleanup(env.stop)
        which = patch("torvis.service.shutil.which", return_value=None)
        which.start()
        self.addCleanup(which.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_install_service_writes_the_unit_and_explains_the_next_step(self):
        printed = []
        with patch.object(cli, "echo", printed.append), self.assertRaises(SystemExit) as done:
            cli.parse_args(["--install-service", "--verbose"])
        self.assertEqual(done.exception.code, 0)
        unit = Path(self.temp.name) / "systemd" / "user" / "torvis.service"
        self.assertIn("-m torvis --verbose", unit.read_text("utf-8"))
        self.assertTrue(any("systemctl --user enable --now torvis" in p for p in printed))

    def test_install_service_lists_what_the_service_will_not_see(self):
        printed = []
        with patch.dict(os.environ, {"AZURE_SPEECH_KEY": "secreta"}), \
             patch.object(cli, "echo", printed.append), self.assertRaises(SystemExit):
            cli.parse_args(["--install-service"])
        output = "\n".join(printed)
        self.assertIn('torvis --set azure.key -', output)
        self.assertNotIn("secreta", output)

    def test_toggle_without_an_instance_says_so(self):
        with self.assertRaises(SystemExit) as error:
            cli.parse_args(["--toggle-pause"])
        self.assertIn("no está en marcha", str(error.exception))


class DesktopEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "applications" / "torvis.desktop"

    def test_it_opens_the_window_with_an_existing_icon(self):
        text = service.install_desktop(self.path, "/a b/python").read_text("utf-8")
        self.assertIn('Exec="/a b/python" "-m" "torvis" "--interfaz"\n', text)
        icon = next(line for line in text.splitlines() if line.startswith("Icon="))
        self.assertTrue(Path(icon.removeprefix("Icon=")).is_file())

    def test_exec_escapes_what_the_specification_reserves(self):
        self.assertEqual(service.desktop_quote("/a$b%c"), r'"/a\\$b%%c"')

    def test_it_replaces_its_own_entry_but_never_another(self):
        service.install_desktop(self.path)
        service.install_desktop(self.path)
        self.path.write_text("[Desktop Entry]\nName=Otro\n", encoding="utf-8")
        with self.assertRaisesRegex(service.ServiceError, "no lo sobrescribo"):
            service.install_desktop(self.path)
        self.assertIn("Otro", self.path.read_text("utf-8"))


class ShowInterfaceTests(unittest.TestCase):
    def show(self, replies, started=True, wait=60):
        with patch.object(cli.events, "request", side_effect=replies), \
                patch.object(cli.service, "start", return_value=started) as start:
            return cli.show_interface(wait=wait, sleep=lambda _: None), start

    def test_a_running_torvis_is_not_started_again(self):
        error, start = self.show([{"ok": True}])
        self.assertIsNone(error)
        start.assert_not_called()

    def test_a_stopped_torvis_is_started_and_awaited(self):
        error, start = self.show([OSError, OSError, {"ok": True}])
        self.assertIsNone(error)
        start.assert_called_once()

    def test_every_failure_is_explained(self):
        self.assertIn("no está en marcha", self.show([OSError], started=False)[0])
        self.assertIn("no terminó de arrancar", self.show([OSError], wait=0)[0])
        self.assertEqual(self.show([{"ok": False, "error": "x"}])[0], "x")
