"""El instalador de Windows: el comando «torvis», el menú Inicio y el PATH del usuario.

Ninguna prueba toca el PATH ni el menú reales: el registro y PowerShell se sustituyen."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from torvis import instalador, navegador, service, sistema


class FakeRegistry:
    """El registro de usuario, con solo lo que usa add_to_user_path."""

    def __init__(self, path=""):
        self.values = {"Path": (path, 2)} if path is not None else {}

    def CreateKey(self, *_):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def QueryValueEx(self, _key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name]

    def SetValueEx(self, _key, name, _reserved, kind, value):
        self.values[name] = (value, kind)


class ShortcutTests(unittest.TestCase):
    def test_values_travel_in_the_environment_not_in_the_script(self):
        calls = []
        folder = Path(tempfile.mkdtemp())
        instalador.make_shortcut(folder / "Torvis.lnk", Path("C:/Python/pythonw.exe"), "-m torvis", folder,
                                 run=lambda *args, **kwargs: calls.append((args, kwargs)))
        (command,), kwargs = calls[0]
        self.assertEqual(command[0], "powershell.exe")
        self.assertNotIn(str(folder), " ".join(command), "las rutas no van en el guion")
        self.assertEqual(kwargs["env"]["TORVIS_ARGS"], "-m torvis")
        self.assertEqual(kwargs["env"]["TORVIS_TARGET"], str(Path("C:/Python/pythonw.exe")))
        self.assertTrue(kwargs["check"])


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp()) / "home"
        patches = [mock.patch.object(instalador.Path, "home", return_value=self.home),
                   mock.patch.object(instalador, "add_to_user_path", return_value=False)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_command_is_written_and_reused(self):
        messages = []
        instalador.ensure_windows_command(messages.append, target=Path("C:/venv/Scripts/torvis.exe"))
        text = instalador.windows_command_path().read_text(encoding="utf-8")
        self.assertIn(instalador.CMD_MARK, text)
        self.assertIn('"C:\\venv\\Scripts\\torvis.exe" %*', text.replace("/", "\\"))
        instalador.ensure_windows_command(messages.append, target=Path("C:/venv/Scripts/torvis.exe"))
        self.assertEqual(messages, [])

    def test_a_name_with_accents_does_not_break_it(self):
        """Con «José» en la ruta y en UTF-8, cmd decía «no puede encontrar la ruta»."""
        self.assertEqual(sistema.batch("C:\\José", "cp850"), b"C:\\Jos\x82")
        self.assertEqual(sistema.batch("C:\\Иван", "cp850"), "C:\\Иван".encode())
        if sistema.WINDOWS:
            instalador.ensure_windows_command(print, target=Path(r"C:\José\torvis.exe"))
            self.assertIn("José", instalador.windows_command_path().read_text(encoding="oem"))

    def test_a_foreign_torvis_command_is_kept(self):
        messages = []
        instalador.windows_command_path().parent.mkdir(parents=True)
        instalador.windows_command_path().write_text("@echo ajeno\n", encoding="utf-8")
        instalador.ensure_windows_command(messages.append, target=Path("C:/venv/Scripts/torvis.exe"))
        self.assertEqual(instalador.windows_command_path().read_text(encoding="utf-8"), "@echo ajeno\n")
        self.assertTrue(messages and "no lo toco" in messages[0])

    def test_uninstall_removes_only_what_torvis_made(self):
        instalador.windows_command_path().parent.mkdir(parents=True)
        instalador.windows_command_path().write_text(f"{instalador.CMD_MARK}\n", encoding="utf-8")
        menu = Path(tempfile.mkdtemp()) / "Torvis.lnk"
        menu.write_text("acceso", encoding="utf-8")
        with mock.patch.object(instalador, "windows_menu_path", return_value=menu), \
                mock.patch.object(instalador.service, "start_with_windows") as run_key:
            instalador.uninstall_windows(print)
        self.assertFalse(menu.exists())
        self.assertFalse(instalador.windows_command_path().exists())
        run_key.assert_called_once_with(False)


class ExeTests(unittest.TestCase):
    """Lo que cambia cuando Torvis viene de Torvis-….exe."""

    def install(self, packaged):
        said, names = [], ("ensure_voice", "ensure_config", "ensure_whisper", "ensure_windows_command",
                           "make_shortcut", "windows_icon")
        patches = [mock.patch.object(instalador, name) for name in names]
        patches += [mock.patch.object(instalador.service, "start_with_windows"),
                    mock.patch.object(instalador.service, "packaged", return_value=packaged),
                    mock.patch.object(navegador, "installed", return_value=packaged),
                    mock.patch.object(sistema, "git_bash", return_value="bash.exe")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        with mock.patch.object(instalador.service, "close_running", return_value=True) as close, \
                mock.patch.object(navegador, "install") as browser:
            self.assertEqual(instalador.install_windows(said.append, []), [])
        return close.called, browser.called, said

    def test_it_closes_the_running_one_and_updates_the_browser(self):
        self.assertEqual(self.install(True), (True, True, ["Cerré el Torvis que estaba abierto."]))

    def test_from_a_folder_nothing_is_closed(self):
        self.assertEqual(self.install(False), (False, False, []))

    def test_only_torvis_is_closed_not_what_it_opened(self):
        """Si el instalador lo abrió Torvis, cerrarlo con sus hijos cerraría el instalador."""
        calls = []
        with mock.patch.object(service, "running_pid", return_value=42):
            self.assertTrue(service.close_running(run=lambda command, **_: calls.append(command)))
        self.assertEqual(calls, [["taskkill", "/PID", "42", "/F"]])
        with mock.patch.object(service, "running_pid", return_value=None):
            self.assertFalse(service.close_running(run=lambda *_, **__: self.fail("no hay nada que cerrar")))

    def test_the_environment_is_the_one_of_the_installer(self):
        with mock.patch.object(sistema, "WINDOWS", True), \
                mock.patch.object(sistema, "data_home", return_value=Path("C:/Local")):
            self.assertEqual(service.environment_dir(), Path("C:/Local/Programs/Torvis/entorno"))
            with mock.patch.object(service, "packaged", return_value=True):
                self.assertIn("instalador", service.extra_command("moodle"))
        script = (Path(__file__).resolve().parents[1] / "scripts/paquete/torvis.nsi").read_text("utf-8")
        self.assertIn(r'InstallDir "$LOCALAPPDATA\Programs\Torvis"', script)
        self.assertIn(r'UV_PROJECT_ENVIRONMENT "$INSTDIR\entorno"', script)

    def test_the_torvis_it_opens_writes_in_utf8(self):
        """El mbcs con que el instalador lee sus órdenes no llega al Torvis que abre al terminar: su
        ventana lee UTF-8 y las tildes y eñes saldrían como «�»."""
        script = (Path(__file__).resolve().parents[1] / "scripts/paquete/torvis.nsi").read_text("utf-8")
        self.assertIn('!insertmacro Variable TORVIS_SALIDA "mbcs"', script)
        opens = script[script.index("Function Abre"):].split("FunctionEnd")[0]
        clear = opens.find('SetEnvironmentVariable(t "TORVIS_SALIDA", p 0)')
        self.assertNotEqual(clear, -1, "Abre no quita TORVIS_SALIDA")
        self.assertLess(clear, opens.index("Exec "), "la quita después de abrir Torvis")

    def test_it_offers_claude_code_with_its_official_installer(self):
        """Marcado si falta y oculto si ya está; con el PowerShell de 64 bits, que es el que ve el sistema."""
        script = (Path(__file__).resolve().parents[1] / "scripts/paquete/torvis.nsi").read_text("utf-8")
        section = script[script.index('Section /o "$(SecClaude)" Claude'):].split("SectionEnd")[0]
        self.assertIn(r"$WINDIR\Sysnative\WindowsPowerShell", section)
        self.assertIn("irm https://claude.ai/install.ps1 | iex", section)
        init = script[script.index("Function .onInit"):].split("FunctionEnd")[0]
        self.assertIn(r'"$PROFILE\.local\bin\claude.exe"', init)
        self.assertIn("!insertmacro SelectSection ${Claude}", init)
        self.assertIn('SectionSetText ${Claude} ""', init)

    def test_a_long_download_says_how_much(self):
        said, folder = [], Path(tempfile.mkdtemp())
        with instalador.counting(said.append, folder, every=0.02):
            (folder / "modelo.incomplete").write_bytes(b"x" * 3_000_000)
            limit = time.monotonic() + 5
            while "  … 3 MB" not in said and time.monotonic() < limit:
                time.sleep(0.02)
        self.assertIn("  … 3 MB", said)


class UserPathTests(unittest.TestCase):
    def test_the_folder_is_added_once(self):
        registry = FakeRegistry("C:\\Windows;C:\\Tools\\")
        with mock.patch.dict(sys.modules, {"winreg": mock.Mock(HKEY_CURRENT_USER=0, REG_EXPAND_SZ=2,
                                                                CreateKey=registry.CreateKey,
                                                                QueryValueEx=registry.QueryValueEx,
                                                                SetValueEx=registry.SetValueEx)}):
            self.assertTrue(instalador.add_to_user_path("C:\\Users\\u\\.local\\bin"))
            self.assertFalse(instalador.add_to_user_path("c:\\users\\u\\.local\\bin\\"))
        value = registry.values["Path"][0]
        self.assertEqual(value, "C:\\Windows;C:\\Tools\\;C:\\Users\\u\\.local\\bin")


if __name__ == "__main__":
    unittest.main()
