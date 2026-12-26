"""Las entradas del menú de las aplicaciones hechas como una web. En una carpeta de mentira: nada
toca el menú de verdad."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from torvis import apps, cli, config, instalador, menu_web, sistema

ON = "env ACCESSIBILITY_ENABLED=1"
FLAG = "--force-renderer-accessibility"


@unittest.skipIf(sistema.WINDOWS, "Solo Linux: entradas .desktop")
class MenuWebTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.bin, self.system = self.home / "bin", self.home / "system/applications"
        self.own = self.home / "own/applications"
        self.bin.mkdir()
        self.system.mkdir(parents=True)
        env = {"HOME": str(self.home), "PATH": str(self.bin), "XDG_DATA_HOME": str(self.home / "own"),
               "XDG_DATA_DIRS": str(self.home / "system"), "XDG_CONFIG_HOME": str(self.home / "config"),
               "XDG_STATE_HOME": str(self.home / "state")}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Las de Flatpak del equipo no cuentan.
        dirs = mock.patch.object(menu_web, "application_dirs", lambda: [self.own, self.system])
        dirs.start()
        self.addCleanup(dirs.stop)

    def program(self, name, engine=True, *, text=b"\x7fELF", other=False):
        """Un programa en su carpeta, con su enlace en bin."""
        folder = self.home / "opt" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text)
        (folder / name).chmod(0o755)
        for there, file in ((engine, menu_web.ENGINE), (other, menu_web.OTHER_ENGINE)):
            if there:
                (folder / file).touch()
        (self.bin / name).symlink_to(folder / name)

    def entry(self, name, command, *more, folder=None, title=None):
        path = (folder or self.system) / f"{name}.desktop"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(["[Desktop Entry]", "Type=Application", f"Name={title or name}", f"Exec={command}",
                                   *more]) + "\n")
        return path

    def exec(self, name):
        return [line[5:] for line in (self.own / f"{name}.desktop").read_text().splitlines()
                if line.startswith("Exec=")]

    def test_a_web_like_app_gets_a_copy_and_the_original_stays(self):
        self.program("notas")
        original = self.entry("notas", "notas %U", "DBusActivatable=true", "", "[Desktop Action nueva]", "Name=Nueva",
                              "Exec=notas --new %U", title="Notas")
        before = original.read_text()
        self.assertEqual(menu_web.sync(), ["Notas"])
        self.assertEqual(self.exec("notas"), [f"{ON} notas {FLAG} %U", f"{ON} notas {FLAG} --new %U"])
        self.assertIn("DBusActivatable=false", (self.own / "notas.desktop").read_text())
        self.assertEqual(original.read_text(), before)
        self.assertEqual(menu_web.sync(), [], "la segunda vez no hay nada nuevo")

    def test_each_way_of_being_a_web(self):
        self.program("guion", False, text=b'#!/bin/bash\nexec electron43 /usr/lib/x/app.asar "$@"\n')
        self.program("discord", False)
        (self.home / "config/discord/app-1.0").mkdir(parents=True)
        self.program("electron43", False)
        for command, new in (
                ("guion %U", f"{ON} guion {FLAG} %U"),
                ('"guion" "%f"', f'{ON} "guion" {FLAG} "%f"'),
                ("electron43 /usr/lib/x/app.asar", f"{ON} electron43 {FLAG} /usr/lib/x/app.asar"),
                ("env X=1 guion", f"env X=1 ACCESSIBILITY_ENABLED=1 guion {FLAG}"),
                (f"{ON} guion {FLAG}", f"{ON} guion {FLAG}")):
            with self.subTest(command):
                self.assertEqual(menu_web.command(command), new)
        self.assertIsNone(menu_web.command("discord --url -- %u"), "aún no se ha descargado")
        (self.home / "config/discord/app-1.0" / menu_web.ENGINE).touch()
        self.assertEqual(menu_web.command("discord --url -- %u"), f"{ON} discord {FLAG} --url -- %u")

    def test_a_flatpak_is_looked_into(self):
        inside = self.home / "own/flatpak/app/com.ejemplo.Notas/current/active/files/extra/Notas"
        inside.mkdir(parents=True)
        line = "/usr/bin/flatpak run --branch=stable --command=Notas com.ejemplo.Notas @@u %U @@"
        self.assertIsNone(menu_web.command(line))
        (inside / menu_web.ENGINE).touch()
        self.assertEqual(menu_web.command(line), "/usr/bin/flatpak run --env=ACCESSIBILITY_ENABLED=1 --branch=stable "
                                                 f"--command=Notas com.ejemplo.Notas {FLAG} @@u %U @@")
        editor = self.home / "own/flatpak/app/com.visualstudio.code/current/active/files"
        editor.mkdir(parents=True)
        (editor / menu_web.ENGINE).touch()
        self.assertIsNone(menu_web.command("flatpak run com.visualstudio.code"))

    def test_what_might_break_is_left_alone(self):
        self.program("normal", False)
        self.program("code")
        self.program("cef", other=True)
        self.program("navegador")
        self.program("notas")
        self.program("sinpasar", False, text=b"#!/bin/sh\nexec electron43 /usr/lib/x/app.asar\n")
        for name in ("normal", "code", "cef", "falta", "sinpasar"):
            self.entry(name, name)
        self.entry("shell", "sh -c 'notas'")
        self.entry("navegador", "navegador %u", "Categories=Network;WebBrowser;")
        self.entry("oculta", "notas", "NoDisplay=true")
        self.assertEqual(menu_web.sync(), [])
        self.assertFalse(self.own.exists())

    def test_the_users_own_entry_wins(self):
        self.program("notas")
        self.entry("notas", "notas")
        mine = self.entry("notas", "notas --a-mi-manera", folder=self.own)
        text = mine.read_text()
        self.assertEqual(menu_web.sync(), [])
        menu_web.undo()
        self.assertEqual(mine.read_text(), text)

    def test_copies_follow_the_original_and_undo_removes_them(self):
        self.program("notas")
        self.program("chat")
        self.entry("notas", "notas")
        chat = self.entry("chat", "chat")
        menu_web.sync()
        self.entry("notas", "notas --nueva")
        chat.unlink()
        self.assertEqual(menu_web.sync(), [])
        self.assertEqual(self.exec("notas"), [f"{ON} notas {FLAG} --nueva"])
        self.assertFalse((self.own / "chat.desktop").exists(), "desinstalada")
        menu_web.undo()
        self.assertEqual(list(self.own.iterdir()), [])

    def test_uninstalling_torvis_gives_the_menu_back(self):
        self.program("notas")
        self.entry("notas", "notas")
        menu_web.sync()
        with mock.patch.multiple(instalador.service, remove_gnome=mock.DEFAULT, remove_noctalia=mock.DEFAULT), \
                mock.patch.object(instalador.atajos, "uninstall"):
            instalador.uninstall(lambda text: None, lambda *a: True)
        self.assertFalse((self.own / "notas.desktop").exists())

    # --- cuándo se hace y qué se dice

    def configured(self, text):
        path = config.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_who_already_used_torvis_is_told_once(self):
        self.program("notas")
        self.entry("notas", "notas", title="Notas")
        self.assertEqual(cli.prepare_menu(None, starting=True), [])
        self.assertFalse(self.own.exists(), "antes de la bienvenida, nada")
        self.configured("[panel]\nbienvenida = true\n")
        self.assertEqual(cli.prepare_menu(None), [])
        self.assertFalse(self.own.exists(), "sin haberlo dicho, nada")
        self.assertIn("Notas se abre", cli.prepare_menu(None, starting=True)[0])
        self.program("chat")
        self.entry("chat", "chat")
        self.assertEqual(cli.prepare_menu(None), [], "ya lo sabe")
        self.assertTrue((self.own / "chat.desktop").exists())

    def test_who_saw_it_in_the_welcome_is_not_told_again(self):
        self.program("notas")
        self.entry("notas", "notas")
        self.configured("[panel]\nbienvenida = true\n[desktop]\nbotones_web = true\n")
        self.assertEqual(cli.prepare_menu(None, starting=True), [])
        self.assertTrue((self.own / "notas.desktop").exists())

    def test_another_configuration_or_the_switch_off_change_nothing(self):
        self.program("notas")
        self.entry("notas", "notas")
        self.configured("[panel]\nbienvenida = true\n[desktop]\nbotones_web = false\n")
        self.assertEqual(cli.prepare_menu(None, starting=True), [])
        other = self.home / "otra.toml"
        other.write_text("[panel]\nbienvenida = true\n")
        self.assertEqual(cli.prepare_menu(str(other), starting=True), [])
        self.assertFalse(self.own.exists())

    def test_the_switch_works_when_saved(self):
        self.program("notas")
        self.entry("notas", "notas")
        for value, there in (("true", True), ("false", False)):
            with mock.patch("sys.argv", ["torvis", "--set", menu_web.SETTING, value]), \
                    mock.patch.object(cli, "print_json"), self.assertRaises(SystemExit):
                cli.main()
            self.assertEqual((self.own / "notas.desktop").exists(), there, value)

    def test_the_ai_reads_the_whole_command(self):
        """Sin la variable, Torvis abría la aplicación sin que enseñara nada."""
        self.program("notas")
        self.entry("notas", "notas %U", title="Notas")
        menu_web.sync()
        with mock.patch.object(apps, "application_dirs", lambda: [self.own, self.system]):
            self.assertIn(f"Notas ({ON} notas {FLAG})", apps.summary())
            self.assertEqual(apps.installed()[0]["command"], f"notas {FLAG}", "los permisos miran el programa")

    def test_the_notice_names_a_few(self):
        self.assertIn("A se abre", menu_web.notice(["A"]))
        self.assertIn("A y B se abren", menu_web.notice(["A", "B"]))
        self.assertIn("A, B y C se abren", menu_web.notice(["A", "B", "C"]))
        self.assertIn("A, B, C y otros se abren", menu_web.notice(["A", "B", "C", "D"]))


if __name__ == "__main__":
    unittest.main()
