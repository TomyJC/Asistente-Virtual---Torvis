"""La capa de sistema. Se ejecuta igual en Linux y con un Python de Windows."""
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

from torvis import canal, events, sistema

SRC = Path(sistema.__file__).resolve().parents[1]
CHILD = """
import sys, time
sys.path.insert(0, sys.argv[1])
from torvis import sistema
file = open(sys.argv[2], "a+")
sistema.lock(file)
print("tomado", flush=True)
time.sleep(60)
"""


class FolderTests(unittest.TestCase):
    def test_the_variables_win_on_every_system(self):
        for windows in (False, True):
            with patch.object(sistema, "WINDOWS", windows):
                for name, get in (("XDG_CONFIG_HOME", sistema.config_home), ("XDG_DATA_HOME", sistema.data_home),
                                  ("XDG_STATE_HOME", sistema.state_home), ("XDG_RUNTIME_DIR", sistema.runtime_home)):
                    self.assertEqual(get({name: "/otra", "APPDATA": "mal", "LOCALAPPDATA": "mal"}), Path("/otra"))

    def test_the_usual_places(self):
        with patch.object(sistema, "WINDOWS", False):
            env = {"HOME": "/home/ana", "XDG_CONFIG_HOME": ""}
            self.assertEqual(sistema.config_home(env), Path("/home/ana/.config"))
            self.assertEqual(sistema.data_home(env), Path("/home/ana/.local/share"))
            self.assertEqual(sistema.state_home(env), Path("/home/ana/.local/state"))
        with patch.object(sistema, "WINDOWS", True):
            env = {"APPDATA": "C:/r", "LOCALAPPDATA": "C:/l"}
            self.assertEqual(sistema.config_home(env), Path("C:/r"))
            self.assertEqual(sistema.data_home(env), Path("C:/l"))


class LockTests(unittest.TestCase):
    def test_another_process_waits_and_death_frees_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cerrojo"
            path.write_text("1234", encoding="utf-8")
            child = subprocess.Popen([sys.executable, "-c", CHILD, str(SRC), str(path)], stdout=subprocess.PIPE,
                                     text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "tomado")
                with open(path, "a+") as file:
                    with self.assertRaises(BlockingIOError):
                        sistema.lock(file, wait=False)
                    file.seek(0)
                    self.assertEqual(file.read(), "1234")   # --toggle-pause lee el PID del que lo tiene
                    child.kill()
                    child.wait()
                    end = time.monotonic() + 5
                    while True:
                        try:
                            sistema.lock(file, wait=False)
                            break
                        except BlockingIOError:
                            self.assertLess(time.monotonic(), end)
                            time.sleep(0.05)
                    sistema.unlock(file)
            finally:
                child.kill()
                child.wait()
                child.stdout.close()


class ProcessTests(unittest.TestCase):
    def test_stopping_takes_the_children_too(self):
        with tempfile.TemporaryDirectory() as folder:
            beat = Path(folder) / "latido"
            nested = f"import time\nwhile True:\n open({str(beat)!r}, 'a').write('x'); time.sleep(.05)"
            parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {nested!r}])"
            process = subprocess.Popen([sys.executable, "-c", parent], **sistema.apart())
            end = time.monotonic() + 15
            while not beat.exists() and time.monotonic() < end:
                time.sleep(0.05)
            self.assertTrue(beat.exists())
            sistema.stop_group(process.pid)
            process.wait(timeout=10)
            time.sleep(0.3)
            size = beat.stat().st_size
            time.sleep(0.4)
            self.assertEqual(beat.stat().st_size, size)

    def test_windows_checks_the_certificates_of_every_connection(self):
        """En un Windows recién estrenado, Python no conoce los de Hugging Face ni GitHub."""
        calls = []
        fake = mock.Mock(inject_into_ssl=lambda: calls.append(True))
        with mock.patch.dict(sys.modules, {"truststore": fake}):
            with mock.patch.object(sistema, "WINDOWS", False):
                sistema.trust_certificates()
            self.assertEqual(calls, [])
            with mock.patch.object(sistema, "WINDOWS", True):
                sistema.trust_certificates()
            self.assertEqual(calls, [True])
        root = Path(sistema.__file__).parent
        for name in ("cli", "moodle_mcp", "agenda_mcp", "lanzador"):       # los programas que se conectan
            main = (root / f"{name}.py").read_text("utf-8").split("\ndef main(")[1]
            self.assertIn("sistema.trust_certificates()", main, name)

    def test_what_windows_programs_write_keeps_its_accents(self):
        self.assertEqual(sistema.decode("Código".encode()), "Código")
        with mock.patch.object(sistema, "WINDOWS", False):
            self.assertEqual(sistema.decode(b"C\xe0d"), "C\ufffdd")

    @unittest.skipUnless(sistema.WINDOWS, "La codificación de la consola de Windows")
    def test_the_console_encoding_of_windows(self):
        self.assertEqual(sistema.decode("CÓDIGO".encode("oem")), "CÓDIGO")

    def test_a_user_with_accents_gets_a_plain_path_for_the_voice(self):
        """«C:\\Users\\José»: la biblioteca de la voz no la abre y cierra Torvis entero."""
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / "José" / "espeak-ng-data"
            data.mkdir(parents=True)
            (data / "phontab").write_text("x")
            with mock.patch.object(sistema, "WINDOWS", False):
                self.assertEqual(sistema.plain_path(data), data)
            with mock.patch.object(sistema, "WINDOWS", True):
                self.assertEqual(sistema.plain_path(Path("/ana/datos")), Path("/ana/datos"))
                self.assertEqual(sistema.plain_path(data, short=lambda _: "/JOS~1/datos"), Path("/JOS~1/datos"))
                for short in ("", str(data)):       # un disco sin nombres cortos
                    copy = sistema.plain_path(data, short=lambda _, s=short: s, environ={"ProgramData": temp})
                    self.assertTrue(copy.name.isascii() and copy.parent == Path(temp))
                    self.assertEqual((copy / "phontab").read_text(), "x")

    def test_a_new_windows_gets_the_libraries_whisper_needs(self):
        """Las de Visual C++ no vienen con Windows. Las suyas mandan si son iguales o más nuevas."""
        ours = Path("C:/Torvis/shiboken6")

        def loaded(system):
            names = []
            with mock.patch.object(sistema, "WINDOWS", True):
                used = sistema.load_runtime(ours, lambda p: (14, 44) if p.parent == ours else system,
                                            lambda path: names.append(Path(path).name))
            return used, names
        self.assertEqual(loaded(()), (True, list(sistema.RUNTIME)))         # equipo nuevo
        self.assertEqual(loaded((14, 28)), (True, list(sistema.RUNTIME)))   # anticuadas
        self.assertEqual(loaded((14, 44)), (False, []))
        self.assertEqual(loaded((14, 50)), (False, []))
        self.assertIn("sistema.load_runtime()", (SRC / "torvis/cli.py").read_text("utf-8").split("\ndef main(")[1])

    def test_names_of_the_machine(self):
        for said, name in (("AMD64", "x86_64"), ("x86_64", "x86_64"), ("ARM64", "aarch64")):
            with patch.object(sistema.platform, "machine", return_value=said):
                self.assertEqual(sistema.machine(), name)

    def test_unknown_origin_is_never_trusted(self):
        """En Windows, quien llama se identifica por su proceso. Un proceso conocido que no
        cuelga de la IA es de confianza; quien no se puede identificar (sin PID) cuenta como la IA."""
        parents = {os.getpid(): 4}
        with patch.object(sistema, "WINDOWS", True), patch.object(sistema, "parent_of", side_effect=parents.get):
            # Este proceso de prueba no cuelga del «motor» (pid 1 aquí): no es la IA.
            self.assertFalse(events.from_engine(os.getpid(), {1}))
            # Sin saber quién llama, es la IA: el bus lo trata así (EventBus._from_engine).
            bus = events.EventBus(path=Path(tempfile.mkdtemp()) / "s.sock", out=lambda *_: None)
            with patch.object(bus, "forbidden", return_value=[1]):
                self.assertTrue(bus._from_engine(None))
                self.assertFalse(bus._from_engine(os.getpid()))
            self.assertFalse(events.approval_allowed(None, {1}, own=((None, 1),)))


    def test_without_a_channel_torvis_goes_on(self):
        said = []
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(canal, "listen", side_effect=sistema.Unsupported("no hay canal")):
            bus = events.EventBus(path=Path(folder) / "x" / "s", out=said.append).start()
            bus.publish({"event": "state", "state": "listening"})
            with self.assertRaises(OSError):
                events.request({"cmd": "interrupt"}, Path(folder) / "x" / "s")
        self.assertIn("no hay canal", said[0])


class ImportTests(unittest.TestCase):
    def test_only_this_layer_uses_what_windows_lacks(self):
        """Si no, Torvis ni arrancaría en Windows. admin_run es solo de Linux y puente.py corre aislado."""
        bad = re.compile(r"^\s*(?:import|from) (?:fcntl|pwd|grp|pty|termios|resource)\b"
                         r"|os\.(?:killpg|getsid|setsid|fork)\b|start_new_session=|SIGKILL|socket\.AF_UNIX", re.M)
        for path in sorted((SRC / "torvis").rglob("*.py")):
            if path.name not in ("sistema.py", "admin_run.py", "puente.py"):
                self.assertIsNone(bad.search(path.read_text("utf-8")), path)



class TerminalTests(unittest.TestCase):
    def test_an_empty_input_or_a_pipe_is_not_a_terminal(self):
        """Lo que lanza la ventana tiene la entrada vacía (NUL en Windows, donde isatty() dice que sí)."""
        source = Path(__file__).resolve().parents[1] / "src"
        code = (f"import sys; sys.path.insert(0, {str(source)!r}); "
                "from torvis import sistema; print(sistema.is_terminal())")
        for feed in ({"stdin": subprocess.DEVNULL}, {"input": ""}):
            with self.subTest(feed=next(iter(feed))):
                done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, **feed)
                self.assertEqual(done.stdout.strip(), "False", done.stderr)

    def test_something_that_is_not_a_stream_is_not_a_terminal(self):
        self.assertFalse(sistema.is_terminal(object()))


if __name__ == "__main__":
    unittest.main()
