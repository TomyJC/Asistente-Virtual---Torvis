"""Los atajos de teclado: libres, sin pisar los del usuario y reversibles."""
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from torvis import atajos, escritorio, service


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


if __name__ == "__main__":
    unittest.main()
