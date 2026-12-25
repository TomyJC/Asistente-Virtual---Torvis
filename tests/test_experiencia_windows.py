"""Lo que hace que Torvis se sienta igual en Windows: arranca sin consola, avisa, sus atajos caben siempre
y lo caro se paga una vez. Todo con piezas de mentira: vale en cualquier sistema."""
import importlib.util
import io
import subprocess
import sys
import tempfile
import types
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from torvis import (
    apps_windows,
    atajos,
    cli,
    config,
    escritorio_windows,
    events,
    huella,
    instalador,
    interfaz,
    policy,
    service,
    sistema,
)


class StartTests(unittest.TestCase):
    def test_the_menu_and_the_session_use_the_python_without_console(self):
        command = service.windows_front("--arrancar", ["--config", "C:/a b.toml"])
        self.assertEqual(Path(command[0]).name, "pythonw.exe")
        self.assertEqual(command[1:], ["-m", "torvis", "--arrancar", "--config", "C:/a b.toml"])

    def test_starting_twice_leaves_one(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(sistema, "WINDOWS", True), \
                patch.object(service, "open_log", side_effect=lambda: open(Path(folder) / "log", "ab")), \
                patch.object(sistema, "detached") as detached, \
                patch.object(service, "running_pid", side_effect=[None, 77]):
            self.assertTrue(service.start())
            self.assertTrue(service.start())
        self.assertEqual(detached.call_count, 1)

    def test_a_window_without_console_has_somewhere_to_complain(self):
        """Con pythonw no hay stderr: heredarlo hacía fallar la ventana (WinError 50)."""
        for broken in (None, io.StringIO()):
            with patch.object(sys, "stderr", broken):
                self.assertEqual(interfaz.errors(), subprocess.DEVNULL)


class NoticeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bus = events.EventBus(Path(self.temp.name) / "x.sock", out=lambda *_: None)

    def test_a_notice_reaches_the_window(self):
        with patch.object(self.bus, "publish") as publish:
            self.bus.notice("En pausa.")
        publish.assert_called_once_with({"event": "notice", "text": "En pausa."})

    def test_the_engine_cannot_move_the_shortcuts(self):
        self.assertFalse(self.bus._answer(events.WINDOW, {"cmd": "reload_shortcuts"})["ok"])
        self.bus.reload_shortcuts = lambda: ["uno"]
        self.assertEqual(self.bus._answer(events.WINDOW, {"cmd": "reload_shortcuts"}), {"ok": True, "avisos": ["uno"]})
        with patch.object(self.bus, "_from_engine", return_value=True):
            self.assertFalse(self.bus._answer(events.WINDOW, {"cmd": "reload_shortcuts"})["ok"])
            self.bus.release_shortcuts = lambda: self.fail("la IA no puede dejar al usuario sin atajos")
            self.assertFalse(self.bus._answer(events.WINDOW, {"cmd": "release_shortcuts"})["ok"])


class HotkeyTests(unittest.TestCase):
    def place(self, taken):
        moved = []
        actions = {s.id: None for s in atajos.SHORTCUTS}
        keys = escritorio_windows.Hotkeys(actions, lambda: atajos.SHORTCUTS, moved.append)
        keys.taken, keys.warnings = [], []
        used = set(taken)

        def register(_number, combination):
            if combination in used or combination[-1] in used:
                return False
            used.add(combination)
            return True
        keys.register = register
        return keys, keys.place(register), moved

    def test_all_free(self):
        keys, by_number, moved = self.place(())
        self.assertEqual(list(by_number.values()), [s.id for s in atajos.SHORTCUTS])
        self.assertEqual((keys.warnings, moved), ([], []))

    def test_a_taken_key_gets_another_one_and_is_told(self):
        first = atajos.SHORTCUTS[0]
        keys, by_number, moved = self.place((first.keys,))
        self.assertEqual(len(by_number), len(atajos.SHORTCUTS))
        self.assertEqual(moved[0].id, first.id)
        self.assertNotIn(moved[0].keys, {s.keys for s in atajos.SHORTCUTS})
        self.assertIn(moved[0].shown, keys.warnings[0])

    def test_no_key_left_is_told(self):
        keys, by_number, moved = self.place("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        self.assertEqual((by_number, moved), ({}, []))
        self.assertIn("queda sin atajo", keys.warnings[0])

    def test_if_the_new_one_is_taken_the_one_that_worked_stays(self):
        first = atajos.SHORTCUTS[0]
        keys, _, moved = self.place(("Ctrl+Alt+K",))
        keys.wanted = lambda: [replace(first, keys="Ctrl+Alt+K")]
        keys.warnings = []
        keys.place(lambda _number, combination: combination != "Ctrl+Alt+K")
        self.assertEqual([s.keys for s in moved], [first.keys])
        self.assertIn(first.shown, keys.warnings[0])

    def test_they_are_released_while_a_new_one_is_typed_and_come_back(self):
        keys = escritorio_windows.Hotkeys({})
        keys.thread, keys.thread_id = Mock(), None
        with patch.object(escritorio_windows.threading, "Timer") as timer, patch.object(keys, "start") as start:
            start.return_value.warnings = ["x"]
            keys.release()
            self.assertEqual(timer.call_args.args, (escritorio_windows.RELEASED, keys.reload))
            start.assert_not_called()
            self.assertEqual(keys.reload(), ["x"])
        timer.return_value.cancel.assert_called_once()


class StoreAppsTests(unittest.TestCase):
    APP = [{"name": "Calculadora", "path": r"shell:AppsFolder\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"}]

    def test_the_slow_list_is_asked_once_and_kept(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(sistema, "state_home", return_value=Path(folder)), \
                patch.object(escritorio_windows, "_store", None), \
                patch.object(escritorio_windows, "_read_store_apps", return_value=self.APP) as read:
            self.assertEqual(escritorio_windows.store_apps(), self.APP)
            escritorio_windows._store = None                    # otro proceso
            self.assertEqual(escritorio_windows.store_apps(), self.APP)
            self.assertEqual(read.call_count, 1)
            # Lo que no es una app de la tienda no se abre aunque esté en el archivo.
            escritorio_windows.store_file().write_text('[{"name": "x", "path": "C:/malo.exe"}]', "utf-8")
            escritorio_windows._store = None
            self.assertEqual(escritorio_windows.store_apps(), self.APP)


class GateTests(unittest.TestCase):
    def test_a_line_break_counts_as_enter(self):
        self.assertTrue(policy.newline("hola\n"))
        self.assertTrue(policy.newline("hola\r"))
        self.assertFalse(policy.newline("hola"))

    def test_a_search_box_is_told_apart_from_a_message(self):
        for name in ("Buscar", "Search", "¿Qué quieres reproducir?", "What do you want to play?", "Filtrar"):
            self.assertTrue(policy.app_search(name), name)
        for name in ("Escribe un mensaje", "¿Qué quieres decir?", "Comentario", ""):
            self.assertFalse(policy.app_search(name), name)

    def test_the_voice_model_has_both_published_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "modelo.onnx"
            path.write_bytes(b"x")
            for known in huella.MODEL_SHA256:
                with patch.object(huella, "sha256", return_value=known):
                    self.assertIn(huella.sha256(path), huella.MODEL_SHA256)
        self.assertEqual(len(set(huella.MODEL_SHA256)), 2)


class PowerShellTests(unittest.TestCase):
    """Un PowerShell que se queda abierto contesta a la segunda sin arrancar otra vez."""

    def test_a_script_becomes_a_server(self):
        text = apps_windows.repeated("'50%'")
        self.assertIn("$torvisBody = {\n'50%'\n}", text)
        self.assertIn("ReadLine", text)
        self.assertEqual(apps_windows.Worker(script=text).script, text)
        screen = (Path(service.__file__).parent / "pantalla_windows.py").read_text("utf-8")
        self.assertNotRegex(screen, r"(?m)^\s*exit\b", "cerraría el PowerShell compartido")

    def test_spotify_searches_and_presses_with_the_same_process(self):
        from torvis import spotify_windows
        self.assertNotRegex(spotify_windows.SCRIPT, r"(?m)^\s*exit\b")
        asked = []

        class Worker:
            def __init__(self, script):
                asked.append("nuevo")

            def ask(self, request, timeout):
                asked.append(request["env"]["TORVIS_BOTON"])
                return {"error": "fallo"} if len(asked) > 3 else {"botones": []}
        with patch.object(apps_windows, "Worker", Worker), patch.object(spotify_windows, "_worker", None):
            spotify_windows.run_script({"TORVIS_ESPERA": "1"})
            spotify_windows.run_script({"TORVIS_BOTON": "Reproducir X", "TORVIS_ESPERA": "1"})
            self.assertEqual(spotify_windows.run_script({}), {})
        self.assertEqual(asked, ["nuevo", "", "Reproducir X", ""])


class MusicTests(unittest.TestCase):
    def test_each_system_has_its_own_way(self):
        from torvis import sonido_windows
        with patch.object(sistema, "WINDOWS", True), patch.object(sonido_windows, "Ducker") as ducker:
            self.assertIs(cli.build_ducker(), ducker.return_value)
            self.assertIs(cli.music_probe(), sonido_windows.music_playing)
        with patch.object(sistema, "WINDOWS", False), patch.object(cli.shutil, "which", return_value=None):
            self.assertIsNone(cli.build_ducker())
            self.assertIsNone(cli.music_probe())


class SettingTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "Necesita el extra «interfaz»")
    def test_the_floating_notice_forgets_the_previous_answer(self):
        """Al transcribir, el último turno todavía es el de antes."""
        from PySide6.QtCore import QObject, Signal

        from torvis.interfaz.ventana import Flotante

        class Window(QObject):
            activeChanged = Signal()

        class Bridge(QObject):
            changed = Signal()
            state = "speaking"
            estado = types.SimpleNamespace(turns=[{"orden": "hola", "respuesta": "Buenas", "error": ""}])

            def move(self, state):
                self.state = state
                self.changed.emit()
        bridge, window = Bridge(), Window()
        notice = Flotante(bridge, window, None, "windows")
        self.assertEqual(notice.texto, "Buenas")
        for state in ("hearing", "thinking"):
            bridge.move(state)
            self.assertEqual(notice.texto, "", state)
        bridge.estado.turns = [*bridge.estado.turns, {"orden": "qué hora es", "respuesta": "", "error": ""}]
        bridge.move("thinking")
        self.assertEqual(notice.texto, "«qué hora es»")

    def test_the_floating_notice_can_be_turned_off(self):
        self.assertIn("desktop.flotante", [s.key for s in config.SETTINGS])
        self.assertTrue(hasattr(instalador, "make_shortcut"))


if __name__ == "__main__":
    unittest.main()
