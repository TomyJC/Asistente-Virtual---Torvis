"""Los atajos de teclado: libres, sin pisar los del usuario y reversibles."""
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from torvis import atajos, config, escritorio, escritorio_windows, service
from torvis.interfaz import ajustes


def setUpModule():
    # Ningún test lee la configuración real del usuario: sin letras propias, las de serie.
    patcher = patch.object(config, "resolve", return_value=({}, []))
    patcher.start()
    globals()["_patcher"] = patcher


def tearDownModule():
    globals()["_patcher"].stop()


def reply(text="", code=0):
    return SimpleNamespace(returncode=code, stdout=text)


class FakeKde:
    """KGlobalAccel, lo justo: qué teclas tiene cada acción."""

    def __init__(self, taken=(), rejects=False):
        self.keys, self.taken, self.rejects, self.registered = {}, set(taken), rejects, set()
        self.cleaned = 0

    def __call__(self, args, **kwargs):
        if args[0] != "busctl":
            return reply()
        method, rest = args[6], args[7:]
        if method == "shortcutKeys":
            key = self.keys.get(rest[3])
            return reply(f"a(ai) 1 4 {key} 0 0 0" if key else "a(ai) 0")
        if method == "globalShortcutAvailable":
            return reply("b false" if rest[2] in self.taken | set(self.keys.values()) else "b true")
        if method == "doRegister":
            self.registered.add(rest[3])
        if method == "setShortcutKeys":
            if self.rejects or rest[-1] != "6" or rest[3] not in self.registered:
                return reply("a(ai) 0")
            self.keys[rest[3]] = rest[8]
            return reply(f"a(ai) 1 4 {rest[8]} 0 0 0")
        self.cleaned += method == "cleanUp"
        if method == "unregister":
            self.keys.pop(rest[2], None)
        return reply()


class FakeGnome:
    """gsettings, con sus valores en un diccionario."""

    def __init__(self, bindings=(), custom=()):
        self.lists = {"org.gnome.shell.keybindings": list(bindings)}
        self.values = {(atajos.MEDIA, "custom-keybindings"): str(list(custom)) if custom else "@as []"}

    def __call__(self, args, **kwargs):
        verb, schema, *rest = args[1:]
        if verb == "list-recursively":
            return reply("\n".join(f"{schema} algo {b}" for b in self.lists.get(schema, [])))
        if verb == "get":
            value = self.values.get((schema, rest[0]))
            return reply(value or "", 0 if value else 1)
        if verb == "set":
            self.values[schema, rest[0]] = rest[1]
        if verb == "reset-recursively":
            self.values = {k: v for k, v in self.values.items() if k[0] != schema}
        return reply()


class KdeTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(atajos.shutil, "which", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_all_are_set_once_and_removed(self):
        kde = FakeKde()
        done, busy, failed = atajos.install(escritorio.KDE, kde)
        self.assertEqual((done, busy, failed), (list(atajos.SHORTCUTS), [], []))
        self.assertEqual(kde.keys["pausa"], str(0x18000000 + ord("Z")))
        self.assertEqual(atajos.install(escritorio.KDE, kde), ([], [], []))
        atajos.uninstall(escritorio.KDE, kde)
        self.assertEqual(kde.keys, {})

    def test_a_taken_combination_is_left_alone(self):
        kde = FakeKde(taken=[str(0x18000000 + ord("X"))])
        done, busy, _ = atajos.install(escritorio.KDE, kde)
        self.assertEqual([i.id for i in busy], ["callar"])
        self.assertNotIn("callar", kde.keys)
        self.assertIn("ya usas esa combinación", "\n".join(atajos.describe((done, busy, []))))

    def test_one_changed_by_the_user_stays(self):
        kde = FakeKde()
        kde.keys["pausa"] = "123"
        atajos.install(escritorio.KDE, kde)
        self.assertEqual(kde.keys["pausa"], "123")

    def test_a_new_path_keeps_the_keys(self):
        kde = FakeKde()
        kde.keys["pausa"] = "123"
        atajos.refresh(escritorio.KDE, kde)
        self.assertEqual(kde.keys, {"pausa": "123"})
        self.assertEqual(kde.cleaned, 1)

    def test_a_refusal_is_told(self):
        self.assertEqual(len(atajos.install(escritorio.KDE, FakeKde(rejects=True))[2]), len(atajos.SHORTCUTS))


class GnomeTests(unittest.TestCase):
    def test_they_join_the_ones_of_the_user(self):
        gnome = FakeGnome(custom=["/mio/"])
        self.assertEqual(len(atajos.install(escritorio.GNOME, gnome)[0]), len(atajos.SHORTCUTS))
        paths = atajos.Gnome(gnome).paths()
        self.assertEqual(paths[0], "/mio/")
        schema = f"{atajos.CUSTOM}:{atajos.FOLDER}torvis-pausa/"
        self.assertEqual(gnome.values[schema, "binding"], "'<Super><Alt>z'")
        self.assertIn("--toggle-pause", gnome.values[schema, "command"])
        self.assertEqual(atajos.install(escritorio.GNOME, gnome), ([], [], []))
        gnome.values[schema, "command"] = "'/antes/torvis'"
        atajos.refresh(escritorio.GNOME, gnome)
        self.assertIn("--toggle-pause", gnome.values[schema, "command"])
        atajos.uninstall(escritorio.GNOME, gnome)
        self.assertEqual(atajos.Gnome(gnome).paths(), ["/mio/"])
        self.assertNotIn((schema, "binding"), gnome.values)

    def test_taken_ones_in_any_order_and_kind(self):
        gnome = FakeGnome(["['<Alt><Super>Z', 'F5']", "@as []", "true"], custom=["/mio/"])
        gnome.values[f"{atajos.CUSTOM}:/mio/", "binding"] = "'<Mod4><Mod1>a'"
        self.assertEqual([i.id for i in atajos.install(escritorio.GNOME, gnome)[1]], ["pausa", "equipo"])

    def test_without_gsettings_nothing_is_written(self):
        def broken(args, **kwargs):
            raise FileNotFoundError(args[0])
        self.assertEqual(atajos.install(escritorio.GNOME, broken)[0], [])


class OtherTests(unittest.TestCase):
    def test_niri_is_never_touched(self):
        def run(*args, **kwargs):
            raise AssertionError("no debe ejecutar nada")
        self.assertIsNone(atajos.install(escritorio.NIRI, run))
        self.assertFalse(atajos.uninstall(escritorio.NIRI, run))

    def test_the_menu_entry_has_every_action(self):
        text = service.desktop_text("/un sitio/python")
        for item in atajos.SHORTCUTS:
            self.assertIn(f"[Desktop Action {item.id}]\nName={item.name}\n", text)
            self.assertIn(f'"/un sitio/python" "-m" "torvis" "{item.option}"', text)
        self.assertLess(text.index(service.DESKTOP_MARKER), text.index("[Desktop Action"))

    def test_the_options_exist(self):
        env = {**os.environ, "XDG_CURRENT_DESKTOP": "niri"}
        text = subprocess.run([sys.executable, "-m", "torvis", "--help"], capture_output=True, text=True,
                              env=env).stdout
        for item in atajos.SHORTCUTS:
            self.assertIn(item.option, text)


@unittest.skipIf(sys.platform == "win32", "solo en Linux")
class ByHandTests(unittest.TestCase):
    """Niri, Hyprland y Sway: la línea para la configuración del usuario. Las cuatro formas
    se comprobaron con los compositores de verdad (niri, sway 1.12, Hyprland 0.54 y 0.57)."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = {"HOME": temp.name, "XDG_CONFIG_HOME": str(self.home / ".config")}
        for patcher in (patch.dict(os.environ, env),
                        patch.object(atajos, "_short", side_effect=lambda item: ["/un sitio/torvis", item.option])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, text):
        path = self.home / ".config" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def line(self, desktop, keys="Super+Alt+T"):
        hand = atajos.by_hand(desktop)
        return hand["linea"](replace(atajos.SHORTCUTS[0], keys=keys)), hand["archivo"]

    def test_only_where_torvis_cannot_set_them(self):
        self.assertIsNone(atajos.by_hand(escritorio.KDE))
        self.assertIsNone(atajos.by_hand(escritorio.GNOME))
        self.assertIsNone(atajos.by_hand(escritorio.WINDOWS))

    def test_niri(self):
        self.assertEqual(self.line(escritorio.NIRI), (
            'Super+Alt+T hotkey-overlay-title="Torvis: Abrir la ventana" { spawn "/un sitio/torvis" "--interfaz"; }',
            "~/.config/niri/config.kdl"))

    def test_hyprland_new_and_old(self):
        lua = """hl.bind("SUPER + SHIFT + 1", hl.dsp.exec_cmd("'/un sitio/torvis' --interfaz"))"""
        self.assertEqual(self.line(escritorio.HYPRLAND, "Super+Shift+1"), (lua, "~/.config/hypr/hyprland.lua"))
        self.write("hypr/hyprland.conf", "")
        self.assertEqual(self.line(escritorio.HYPRLAND), (
            "bind = SUPER ALT, T, exec, '/un sitio/torvis' --interfaz", "~/.config/hypr/hyprland.conf"))
        self.write("hypr/hyprland.lua", "")         # con los dos, Hyprland usa el nuevo
        self.assertEqual(self.line(escritorio.HYPRLAND, "Super+Shift+1")[0], lua)

    def test_sway(self):
        for keys, own in (("Super+Alt+T", "Mod4+Mod1+t"), ("Ctrl+Shift+F9", "Ctrl+Shift+F9"),
                          ("Ctrl+Alt+Space", "Ctrl+Mod1+space")):
            self.assertEqual(self.line(escritorio.SWAY, keys), (
                f"bindsym {own} exec '/un sitio/torvis' --interfaz", "~/.config/sway/config"))

    def test_the_file_is_the_one_with_the_shortcuts(self):
        self.write("niri/config.kdl", 'include "cfg/teclas.kdl"\n')
        self.write("niri/cfg/teclas.kdl", "binds {\n}\n")
        self.write("niri/cfg/sin-usar.kdl", "binds {\n}\nbinds {\n}\n")
        self.assertEqual(self.line(escritorio.NIRI)[1], "~/.config/niri/cfg/teclas.kdl")
        self.write("niri/config.kdl", 'include "cfg/teclas.kdl"\nbinds {\n}\n')
        self.assertEqual(self.line(escritorio.NIRI)[1], "~/.config/niri/config.kdl")

    def test_any_other_desktop_gets_the_command(self):
        self.assertEqual(self.line(escritorio.OTRO), ("'/un sitio/torvis' --interfaz", ""))

    def test_the_terminal_shows_them(self):
        with patch.object(config, "resolve", return_value=(chosen(callar="ninguno"), [])):
            lines = atajos.instructions(escritorio.NIRI)
            self.assertIn("«binds { }», en ~/.config/niri/config.kdl", lines[0])
            self.assertEqual(len(lines), 4)
            self.assertIn("Abrir la ventana: ", atajos.instructions(escritorio.OTRO)[1])
            self.assertEqual(atajos.instructions(escritorio.KDE), [])

    def test_the_page_gives_the_line_and_says_where(self):
        hand = atajos.by_hand(escritorio.SWAY)
        rows = ajustes.atajos({"shortcuts.pausa": "Super+J", "shortcuts.callar": "ninguno"}, lambda key: key, hand)
        self.assertIn("bindsym Mod4+j exec", rows["pausa"]["linea"])
        self.assertEqual(rows["callar"]["linea"], "")
        words = {"shortcuts.hint_file": "{desktop}: {file}"}
        self.assertEqual(ajustes.atajos_pista(hand, lambda key: words.get(key, key)), "Sway: ~/.config/sway/config")
        for desktop, hint in ((escritorio.NIRI, "shortcuts.hint_niri"), (escritorio.OTRO, "shortcuts.hint_other"),
                              (escritorio.KDE, "shortcuts.hint")):
            self.assertEqual(ajustes.atajos_pista(atajos.by_hand(desktop), lambda key: key), hint)


@unittest.skipIf(sys.platform == "win32", "solo en Linux")
class ShortTests(unittest.TestCase):
    def test_the_command_is_the_one_of_this_copy(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, "home", return_value=Path(temp)):
            own, link = Path(temp) / "copia" / "bin", Path(temp) / ".local" / "bin" / "torvis"
            own.mkdir(parents=True)
            link.parent.mkdir(parents=True)
            (own / "torvis").touch()
            with patch.object(sys, "executable", str(own / "python")):
                item = atajos.SHORTCUTS[0]
                self.assertEqual(atajos._short(item), [str(own / "python"), "-m", "torvis", "--interfaz"])
                link.symlink_to(own / "torvis")
                self.assertEqual(atajos._short(item), [str(link), "--interfaz"])
            with patch.object(sys, "executable", "/otra/copia/python"):
                self.assertEqual(atajos._short(item)[0], "/otra/copia/python")


def chosen(**values):
    """Como la configuración: shortcut_<id> → teclas."""
    return {f"shortcut_{name}": keys for name, keys in values.items()}


def tr(key):
    return key + " {keys} {name} {char}" if key.startswith("shortcuts.") else key


class ChosenTests(unittest.TestCase):
    def keys(self, **values):
        return [s.keys.removeprefix("Super+Alt+") for s in atajos.active(chosen(**values))]

    def test_the_users_combination_wins_over_the_default(self):
        self.assertEqual(self.keys(), ["T", "Z", "X", "A"])
        self.assertEqual(self.keys(pausa="Ctrl+Shift+F9", equipo="Super+Alt+M"), ["T", "Ctrl+Shift+F9", "X", "M"])

    def test_a_letter_alone_is_the_one_from_before(self):
        self.assertEqual(self.keys(pausa="Q"), ["T", "Q", "X", "A"])

    def test_repeated_or_wrong_ones_fall_back_and_never_collide(self):
        self.assertEqual(self.keys(pausa="Q", callar="Super+Alt+Q"), ["T", "Q", "X", "A"])
        self.assertEqual(self.keys(pausa="ñ", callar="Alt+Ctrl+K"), ["T", "Z", "X", "A"])
        self.assertEqual(len(set(self.keys(ventana="Z", pausa="Z"))), 4)

    def test_one_can_be_removed(self):
        self.assertEqual([s.id for s in atajos.active(chosen(callar="ninguno"))], ["ventana", "pausa", "equipo"])

    def test_what_would_bother_other_programs_is_refused(self):
        for keys, reason in (("T", "shortcuts.need_modifier"), ("Shift+T", "shortcuts.need_modifier"),
                             ("F5", "shortcuts.need_modifier"), ("Ctrl+C", "shortcuts.common"),
                             ("Alt+F4", "shortcuts.common"), ("Ctrl+Alt+K", ""), ("Super+J", ""),
                             ("Ctrl+F9", ""), ("Ctrl+Shift+1", "")):
            self.assertEqual(atajos.unsuitable(keys), reason, keys)

    def test_each_desktop_gets_it_in_its_own_language(self):
        self.assertEqual(atajos.qt_code("Super+Alt+T"), 0x18000000 + ord("T"))
        self.assertEqual(atajos.qt_code("Ctrl+Shift+F9"), 0x06000000 + 0x01000038)
        self.assertEqual(atajos.gnome_keys("Ctrl+Alt+K"), "<Control><Alt>k")
        self.assertEqual(atajos.gnome_keys("Super+Shift+F9"), "<Super><Shift>F9")
        self.assertEqual(atajos.gnome_keys("Super+Space"), "<Super>space")
        self.assertEqual(atajos.accelerator("<Primary><Alt>k"), atajos.accelerator(atajos.gnome_keys("Ctrl+Alt+K")))
        self.assertEqual(escritorio_windows.key_code("Ctrl+Alt+K"), (3, ord("K")))
        self.assertEqual(escritorio_windows.key_code("Super+Shift+F9"), (12, 0x78))

    def test_applying_a_new_one_moves_the_shortcut(self):
        kde = FakeKde()
        atajos.install(escritorio.KDE, kde)
        with patch.object(config, "resolve", return_value=(chosen(pausa="Ctrl+Alt+K", callar="ninguno"), [])):
            done, busy, failed = atajos.reassign(escritorio.KDE, kde)
        self.assertEqual((busy, failed), ([], []))
        self.assertEqual(kde.keys["pausa"], str(atajos.qt_code("Ctrl+Alt+K")))
        self.assertNotIn("callar", kde.keys)

    @patch.object(atajos.sistema, "WINDOWS", False)
    def test_a_combination_in_use_is_known_before_saving(self):
        kde = FakeKde(taken=[str(atajos.qt_code("Ctrl+Alt+K"))])
        self.assertTrue(atajos.busy("Ctrl+Alt+K", escritorio.KDE, kde))
        self.assertFalse(atajos.busy("Ctrl+Alt+J", escritorio.KDE, kde))
        gnome = FakeGnome(["['<Primary><Alt>k']"])
        self.assertTrue(atajos.busy("Ctrl+Alt+K", escritorio.GNOME, gnome))
        self.assertFalse(atajos.busy("Ctrl+Alt+K", escritorio.NIRI, None), "Niri: no se sabe")

    def test_reassigning_on_an_unsupported_desktop_says_so(self):
        self.assertIsNone(atajos.reassign(escritorio.NIRI, FakeKde()))

    def test_the_config_takes_combinations_and_the_old_letters(self):
        setting = config.BY_KEY["shortcuts.pausa"]
        for good in ("Q", "Ctrl+Alt+K", "Super+F12", "ninguno", "Ctrl+Shift+Space"):
            self.assertEqual(config.check(setting, good, "--set"), good)
        for bad in ("q", "Alt+Ctrl+K", "Ctrl+", "Ctrl+Alt+Ñ", "F13", "Ctrl+Alt+K; rm"):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.check(setting, bad, "--set")


class TypedTests(unittest.TestCase):
    """Lo que se teclea en Ajustes → Atajos."""
    CTRL, SHIFT, ALT, SUPER = 0x04000000, 0x02000000, 0x08000000, 0x10000000

    def test_from_qt_to_a_combination(self):
        self.assertEqual(ajustes.tecleado(ord("K"), self.CTRL | self.ALT), (["Ctrl", "Alt"], "K"))
        self.assertEqual(ajustes.tecleado(0x01000021, self.CTRL), (["Ctrl"], ""), "solo Ctrl: falta la tecla")
        self.assertEqual(ajustes.tecleado(0x01000038, self.SUPER | 0x20000000), (["Super"], "F9"))
        # Ctrl + Mayús + 1 llega como «!»: se sabe por el sitio de la tecla.
        self.assertEqual(ajustes.tecleado(0x21, self.CTRL | self.SHIFT, ajustes.FIRST_DIGIT), (["Ctrl", "Shift"], "1"))
        self.assertEqual(ajustes.tecleado(0xD1, self.CTRL), (["Ctrl"], ""), "la ñ no está en todos los teclados")

    def wrong(self, keys, busy=False, char="", **values):
        saved = {f"shortcuts.{k}": v for k, v in values.items()}
        return ajustes.atajo_mal("pausa", keys, saved, saved, tr, busy=lambda k: busy, writes=lambda k: char)

    def test_each_problem_is_told_at_once(self):
        self.assertEqual(self.wrong("Ctrl+Alt+K"), "")
        self.assertIn("shortcuts.common Ctrl + C", self.wrong("Ctrl+C"))
        self.assertIn("shortcuts.busy", self.wrong("Ctrl+Alt+K", busy=True))
        self.assertIn("shortcuts.writes Ctrl + Alt + Q", self.wrong("Ctrl+Alt+Q", char="@"))
        self.assertIn("shortcut.callar", self.wrong("Ctrl+Alt+K", callar="Ctrl+Alt+K"))
        self.assertEqual(self.wrong("Ctrl+Alt+K", busy=True, pausa="Ctrl+Alt+K"), "", "ocupada por Torvis mismo")

    def test_the_page_shows_the_keys(self):
        rows = ajustes.atajos({"shortcuts.pausa": "Ctrl+Shift+F9", "shortcuts.callar": "ninguno",
                               "shortcuts.equipo": "A"}, lambda key: key)
        self.assertEqual(rows["pausa"], {"teclas": ["Ctrl", "key.shift", "F9"], "serie": False})
        self.assertEqual(rows["callar"], {"teclas": [], "serie": False})
        self.assertTrue(rows["ventana"]["serie"] and rows["equipo"]["serie"])


if __name__ == "__main__":
    unittest.main()
