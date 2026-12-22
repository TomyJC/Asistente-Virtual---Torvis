"""El instalador de Windows: el comando «torvis», el menú Inicio y el PATH del usuario.

Ninguna prueba toca el PATH ni el menú reales: el registro y PowerShell se sustituyen."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from torvis import instalador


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
