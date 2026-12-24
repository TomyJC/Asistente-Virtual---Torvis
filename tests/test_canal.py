"""El canal entre Torvis y su ventana. Corre en Linux y con un Python de Windows."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import canal, events, interfaz, mcp_propios, sistema

SRC = Path(sistema.__file__).resolve().parents[1]
# Una «ventana» que aprueba la autorización que ve y pide un pase.
WINDOW = """
import json, sys, threading
sys.path[:0] = [sys.argv[1]]
from torvis import canal
window = canal.Window.standard()
seen = threading.Event()
box = {}
def event(line):
    box.setdefault("first", json.loads(line))
    seen.set()
threading.Thread(target=window.subscribe, args=(event,), daemon=True).start()
print("esto no debe llegar a Torvis")
seen.wait(10)
box["reply"] = window.request({"cmd": "approve", "id": box["first"]["approval"]["id"], "answer": True})
box["pase"] = window.request({"cmd": "pase"})["pase"]
open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(box))
"""


def wine():
    import ctypes
    return hasattr(ctypes.CDLL("ntdll"), "wine_get_version")


def wait(ready, seconds=15):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        time.sleep(0.02)
    return ready()


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "torvis" / "events.sock"
        self.bus = events.EventBus(self.path, out=lambda *_: None).start()
        self.addCleanup(self.bus.stop)


class PrivateTests(Base):
    def launch(self):
        self.out = self.folder / "salida.json"
        launcher = interfaz.Launcher(self.bus, piped=True, argv=lambda *_: [
            sys.executable, "-c", WINDOW, str(SRC), str(self.out)])
        self.addCleanup(launcher.stop)
        self.assertTrue(launcher.show()["ok"])
        return launcher

    def test_the_window_approves_through_its_pipe(self):
        approval = self.bus.request_approval("Bash", "Borrar ñandú")
        launcher = self.launch()
        self.assertTrue(wait(self.out.exists))
        launcher.process.wait(10)
        box = json.loads(self.out.read_text("utf-8"))
        self.assertEqual(box["reply"], {"ok": True})
        self.assertIs(approval.answer, True)
        self.assertIn("ñandú", json.dumps(box["first"], ensure_ascii=False))
        # Su pase vale para las órdenes que ejecuta ella, y solo para eso.
        ask = {"cmd": "from_panel", "pase": box["pase"]}
        self.assertTrue(events.request(ask, self.path)["ok"])
        self.assertFalse(events.request({"cmd": "ask", "text": "hola", "pase": box["pase"]}, self.path)["ok"])
        with patch.object(events.time, "monotonic", return_value=time.monotonic() + events.PASS_SECONDS + 1):
            self.assertFalse(self.bus._valid_pass(box["pase"]))

    def test_without_a_pass_or_with_a_wrong_one(self):
        for secret in (None, "", "x" * 43, 5, ["a"]):
            self.assertFalse(events.request({"cmd": "from_panel", "pase": secret}, self.path)["ok"])
        self.assertFalse(events.request({"cmd": "pase"}, self.path)["ok"])

    def test_a_window_that_does_not_read_is_dropped_not_waited_for(self):
        blocked = threading.Event()
        self.addCleanup(blocked.set)
        writer = canal.Writer(lambda data: blocked.wait(20), lambda: None)
        began = time.monotonic()
        with self.assertRaises(OSError):
            for _ in range(canal.PENDING + 5):
                writer.put(b"x")
        self.assertLess(time.monotonic() - began, 2)

    def test_garbage_does_not_stop_the_channel(self):
        inward, outward = os.pipe(), os.pipe()
        window = canal.Window(os.fdopen(outward[0], "rb"), os.fdopen(inward[1], "wb"))
        self.bus.serve_window(os.fdopen(inward[0], "rb"), os.fdopen(outward[1], "wb"))
        window.sink.write(b"basura\n[1]\n\n")
        window.sink.flush()
        reader = threading.Thread(target=window.subscribe, args=(lambda line: None,), daemon=True)
        reader.start()
        self.assertEqual(window.request({"cmd": "nada"}), {"ok": False, "error": "orden desconocida"})
        window.sink.close()
        reader.join(5)
        self.assertFalse(reader.is_alive())
        with self.assertRaises(OSError):
            window.request({"cmd": "nada"})
        window.source.close()


class PassTests(unittest.TestCase):
    def test_programs_started_by_an_order_do_not_get_the_pass(self):
        code = ("import os, subprocess, sys; sys.path[:0] = [sys.argv[1]]\n"
                "from torvis import sistema\n"
                "assert sistema.window_pass == 'secreto'\n"
                "child = 'import os; print(\"TORVIS_PASE\" in os.environ)'\n"
                "print(subprocess.run([sys.executable, '-c', child], capture_output=True, text=True).stdout)")
        done = subprocess.run([sys.executable, "-c", code, str(SRC)], capture_output=True, text=True, timeout=60,
                              env={**os.environ, sistema.PASS_VARIABLE: "secreto"})
        self.assertEqual(done.stdout.strip(), "False", done.stderr)


@unittest.skipUnless(sistema.WINDOWS, "Solo en Windows")
class WindowsTests(unittest.TestCase):
    def test_starting_with_the_session(self):
        import winreg

        from torvis import service

        def value():
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, service.RUN_KEY) as key:
                try:
                    return winreg.QueryValueEx(key, "Torvis")[0]
                except FileNotFoundError:
                    return None
        with patch.object(service, "RUN_KEY", r"Software\TorvisPrueba"):
            service.start_with_windows(True, ["--config", r"C:\Mis cosas\config.toml"])
            self.assertIn(r'-m torvis --arrancar --config "C:\Mis cosas\config.toml"', value())
            service.start_with_windows(False)
            service.start_with_windows(False)       # quitarlo dos veces no falla
            self.assertIsNone(value())

    def test_an_order_goes_on_in_the_background(self):
        """fork(): la copia recibe la nota, y quien la llamó no espera."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            out = Path(folder) / "salida.txt"
            code = ("import sys; sys.path[:0] = [sys.argv[1]]\n"
                    "from torvis import sistema\n"
                    "note = sistema.handed()\n"
                    "if sistema.fork('ñandú'): raise SystemExit(0)\n"
                    "sistema.go_background()\n"
                    "open(sys.argv[2], 'w', encoding='utf-8').write(note)")
            subprocess.run([sys.executable, "-c", code, str(SRC), str(out)], check=True, timeout=30)
            self.assertTrue(wait(lambda: out.exists() and out.read_text("utf-8") == "ñandú"))


class UnknownCallerTests(Base):
    """Quien llama por una tubería con nombre: no se sabe quién es."""

    def test_only_what_harms_nobody(self):
        approval = self.bus.request_approval("Bash", "Borrar x")
        self.bus.show_interface = lambda: {"ok": True}
        self.bus.change_engine = self.bus.finish = self.bus.cancel_task = lambda *_: self.fail("no debe llegar")
        self.bus.state = "speaking"
        self.assertTrue(self.bus._answer(None, {"cmd": "show_interface"})["ok"])
        for request in ({"cmd": "approve", "id": approval.id, "answer": True}, {"cmd": "ask", "text": "hola"},
                        {"cmd": "enroll"}, {"cmd": "change_engine"}, {"cmd": "reset_conversation"},
                        {"cmd": "interrupt"}, {"cmd": "cancel_task", "id": 1}, {"cmd": "restart"}, {"cmd": "stop"},
                        {"cmd": "from_panel"}, {"cmd": "pase"}, {"cmd": "welcome", "open": True}):
            self.assertFalse(self.bus._answer(None, request)["ok"], request)
        self.assertIsNone(self.bus.ask_text)

    def test_without_proof_an_order_is_taken_for_the_ai(self):
        with patch.object(sistema, "WINDOWS", True), patch.object(mcp_propios.sys, "stdin", None):
            with patch.object(mcp_propios, "from_window", return_value=False):
                self.assertTrue(mcp_propios.from_claude())
            with patch.object(mcp_propios, "from_window", return_value=True):
                self.assertFalse(mcp_propios.from_claude())


class GeneralTests(Base):
    def test_requests_and_events(self):
        got = []
        threading.Thread(target=events.subscribe, args=(got.append, self.path), daemon=True).start()
        self.assertTrue(wait(lambda: got))
        self.bus.publish({"event": "x", "texto": "ñ" * 70000})
        self.assertTrue(wait(lambda: len(got) > 1))
        self.assertEqual(json.loads(got[1])["texto"], "ñ" * 70000)
        self.assertEqual(events.request({"cmd": "nada"}, self.path)["error"], "orden desconocida")

    def test_nobody_home(self):
        self.bus.stop()
        with self.assertRaises(OSError):
            events.request({"cmd": "nada"}, self.path)

    @unittest.skipUnless(sistema.WINDOWS and not wine(), "Tuberías con nombre; Wine no lo comprueba")
    def test_nobody_can_take_the_name_first(self):
        said = []
        events.EventBus(self.path, out=said.append).start()
        self.assertIn("no pude abrir", said[0])


class AliveTests(unittest.TestCase):
    def test_asking_does_not_kill(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertTrue(sistema.alive(child.pid))
            self.assertTrue(sistema.alive(str(child.pid)))
            time.sleep(0.2)
            self.assertIsNone(child.poll())
        finally:
            child.kill()
            child.wait()
        self.assertFalse(sistema.alive(child.pid))
        self.assertFalse(sistema.alive("nada"))


if __name__ == "__main__":
    unittest.main()
