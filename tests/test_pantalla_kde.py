"""La pantalla en KDE: ventanas, privacidad, captura, teclado y permiso."""
import ctypes
import json
import sys as _sys
import tempfile
import types
import unittest

if _sys.platform == "win32":
    raise unittest.SkipTest("Solo Linux: KDE por D-Bus y KWin")
from pathlib import Path
from unittest.mock import patch

from torvis import escritorio, pantalla, pantalla_kde, portal, teclas
from torvis.pantalla import Screen, ScreenError
from torvis.pantalla_kde import Kde, Kwin

try:
    ctypes.CDLL("libxkbcommon.so.0")
    XKB = True
except OSError:
    XKB = False


def window(number, app, title="", rect=(0, 0, 800, 600), **extra):
    return {"id": f"{{{number:08x}-0000}}", "clase": app, "nombre": app, "app": app, "titulo": title, "activa": False,
            "oculta": False, "especial": False, "bloqueo": False, "escritorios": ["a"], "monitor": "DP-1",
            "rect": list(rect), **extra}


class FakeKwin:
    def __init__(self, *windows, locked=False):
        self.locked, self.scripts = locked, []
        self.data = {"ventanas": list(windows),
                     "escritorios": [{"id": "a", "nombre": "Uno"}, {"id": "b", "nombre": "Dos"}],
                     "monitores": [{"nombre": "DP-1", "rect": [0, 0, 1920, 1080], "escala": 1, "escritorio": "a"},
                                   {"nombre": "HDMI-1", "rect": [1920, 0, 1280, 720], "escala": 1.5,
                                    "escritorio": "a"}],
                     "monitor": "DP-1", "puntero": [10, 10]}

    def run(self, source, data=None):
        if source == pantalla_kde.STATE:
            return json.loads(json.dumps(self.data))
        self.scripts.append((source, data))
        return True

    def call(self, path, interface, method, *args, **kwargs):
        return {"GetActive": (self.locked,), "getLayoutsList": ([("latam", "", "")],), "getLayout": (0,)}[method]


class FakeControl:
    def __init__(self, kwin):
        self.kwin, self.done = kwin, []

    def open_input(self):
        pass

    def motion(self, dx, dy):
        self.kwin.data["puntero"][0] += dx
        self.kwin.data["puntero"][1] += dy

    def __getattr__(self, name):
        return lambda *args: self.done.append((name, *args))


def screen(*windows, **options):
    kwin = FakeKwin(*windows, **options)
    control = FakeControl(kwin)
    return Screen(Kde(kwin, control)), kwin, control


KEYS = {"h": (35, ()), "o": (24, ()), "l": (38, ()), "a": (30, ()), "H": (35, (42,)), "\u0301": (26, ()),
        "@": (16, (100,))}


class DesktopTests(unittest.TestCase):
    def setUp(self):
        for target in ("torvis.pantalla_kde.time.sleep", "torvis.pantalla_kde.Kde._no_caps"):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_connector_is_offered_where_it_works(self):
        kde, gnome = {"XDG_CURRENT_DESKTOP": "KDE"}, {"XDG_CURRENT_DESKTOP": "GNOME"}
        with patch("torvis.pantalla.shutil.which", side_effect=lambda p: "/usr/bin/" + p):
            self.assertIs(pantalla.supported(kde), escritorio.KDE)
            self.assertIsNone(pantalla.supported(gnome))      # aunque haya un niri instalado
        with patch("torvis.pantalla.shutil.which", return_value=None):
            self.assertIsNone(pantalla.supported(kde))

    def test_windows_are_described_with_their_desktop(self):
        view, *_ = screen(window(1, "kwrite", "Notas", activa=True), window(2, "firefox", "Web", escritorios=["b"]),
                          window(3, "dolphin", "Fijo", escritorios=[], oculta=True),
                          window(4, "plasmashell", especial=True))
        found = {w["app"]: w for w in view.describe()["ventanas"]}
        self.assertEqual(set(found), {"kwrite", "firefox", "dolphin"})
        self.assertEqual([(found[a]["escritorio"], found[a]["visible"]) for a in ("kwrite", "firefox", "dolphin")],
                         [(1, True), (2, False), (1, False)])
        self.assertEqual(found["kwrite"]["id"], 1)

    def test_passwords_in_any_visible_part_stop_the_capture(self):
        # Ocupa los dos monitores aunque KDE la asigne al primero.
        across = window(1, "org.keepassxc.KeePassXC", rect=(1500, 0, 900, 500))
        view, *_ = screen(across)
        for name in ("DP-1", "HDMI-1"):
            with patch.object(Kde, "grab") as grab, self.assertRaises(ScreenError):
                view.look("monitor", name)
            grab.assert_not_called()
        # El nombre de la clase también cuenta, y minimizada no estorba.
        view, *_ = screen(window(1, "", nombre="ksecretd"))
        with self.assertRaises(ScreenError):
            pantalla.check_privacy(view.desk)
        pantalla.check_privacy(screen(dict(across, oculta=True))[0].desk)

    def test_a_dialog_that_appears_during_the_capture_discards_it(self):
        from PIL import Image
        view, kwin, _ = screen(window(1, "kwrite", activa=True))

        def grab(desk, output=None, geometry=None):
            kwin.data["ventanas"].append(window(2, "org.kde.polkit-kde-authentication-agent-1"))
            return Image.new("RGB", (1920, 1080))
        with patch.object(Kde, "grab", grab), self.assertRaises(ScreenError):
            view.look()

    def test_nothing_is_typed_or_clicked_with_the_screen_locked(self):
        view, _, control = screen(window(1, "kwrite", activa=True), locked=True)
        for action in (lambda: view.type_text("hola"), lambda: view.press("enter"), lambda: view.scroll()):
            with self.assertRaises(ScreenError):
                action()
        self.assertEqual(control.done, [])

    def test_torvis_never_acts_on_its_own_window(self):
        view, _, control = screen(window(1, "kwrite"), window(2, "torvis", activa=True, rect=(100, 100, 400, 400)))
        for action in (lambda: view.type_text("hola"), lambda: view.press("enter")):
            with self.assertRaisesRegex(ScreenError, "Torvis"):
                action()
        capture = view._register("monitor", (0, 0), 1, (1920, 1080))
        with self.assertRaisesRegex(ScreenError, "Torvis"):
            view.click(capture, 200, 200)
        self.assertEqual(control.done, [])
        view.click(capture, 50, 50)     # fuera de ella, sí
        self.assertEqual(control.done, [("button", "izquierdo", 1)])

    def test_a_click_lands_on_the_point_and_a_moved_window_cancels_it(self):
        view, kwin, control = screen(window(1, "kwrite", activa=True))
        capture = view._register("monitor", (1920, 0), 0.5, (640, 360))
        view.click(capture, 100, 50, "derecho", doble=True)
        self.assertEqual((kwin.data["puntero"], control.done), ([2120, 100], [("button", "derecho", 2)]))
        kwin.data["ventanas"][0]["rect"][0] = 30
        with self.assertRaises(ScreenError):
            view.click(capture, 100, 50)

    def test_typing_uses_the_active_layout_and_stops_if_the_window_changes(self):
        view, kwin, control = screen(window(1, "kwrite", activa=True), window(2, "firefox"))
        with patch("torvis.teclas.keyboard", return_value=KEYS) as keyboard:
            view.type_text("Holá", intro=True)
            self.assertEqual(keyboard.call_args.args[:2], ("latam", ""))
            self.assertEqual([d[:3] for d in control.done], [
                                            ("stroke", 35, (42,)), ("stroke", 24, ()), ("stroke", 38, ()),
                                            ("stroke", 26, ()), ("stroke", 30, ()), ("stroke", 28, ())])
            control.done.clear()
            with self.assertRaisesRegex(ScreenError, "日"):
                view.type_text("hola 日")
            self.assertEqual(control.done, [])      # o todo o nada
            view.press("ctrl+@")
            self.assertEqual(control.done, [("stroke", 16, (29, 100))])

            def stroke(*args):
                control.done.append(args)
                kwin.data["ventanas"][0]["activa"], kwin.data["ventanas"][1]["activa"] = False, True
            control.stroke = stroke
            control.done.clear()
            with self.assertRaisesRegex(ScreenError, "Cambió la ventana"):
                view.type_text("hola" * 30)
            self.assertEqual(len(control.done), 40)

    def test_window_actions_only_carry_checked_values(self):
        view, kwin, _ = screen(window(1, "kwrite", activa=True), window(2, "firefox", monitor="HDMI-1"))
        view.windows_action("a_escritorio", 2, "2")
        source, data = kwin.scripts[-1]
        self.assertEqual(data, 2)
        self.assertIn('ventana("{00000002-0000}")', source)
        view.windows_action("ir_monitor", None, "HDMI-1")
        self.assertIn("{00000002-0000}", kwin.scripts[-1][0])
        for args in (("ir_escritorio", None, "3"), ("flotar", 1, None), ("a_monitor", 1, "x"), ("enfocar", 9, None)):
            with self.assertRaises(ScreenError):
                view.windows_action(*args)

    def test_the_capture_is_cropped_leaves_no_trace_and_asks_for_no_notice(self):
        from PIL import Image
        view, *_ = screen(window(1, "kwrite"))
        folders = []

        def spectacle(argv, env, **kwargs):
            self.assertIn("--nonotify", argv)
            folders.append(Path(argv[-1]).parent)
            self.assertEqual({env[f"XDG_{n}_HOME"] for n in ("CONFIG", "DATA", "STATE", "CACHE")}, {str(folders[0])})
            image = Image.new("RGB", (6400, 2160))      # los dos monitores (3200×1080) a escala 2
            image.paste((255, 0, 0), (3840, 0, 6400, 1440))
            image.save(argv[-1])
        with patch("torvis.pantalla_kde.subprocess.run", side_effect=spectacle), patch("torvis.pantalla_kde.require"):
            image = view.desk.grab(output=view.desk.outputs()[1])
        self.assertEqual((image.size, image.getpixel((5, 5)), image.getpixel((1275, 715))),
                         ((1280, 720), (255, 0, 0), (255, 0, 0)))
        self.assertFalse(folders[0].exists())


class CapsLockTests(unittest.TestCase):
    def test_caps_lock_is_noticed(self):
        with tempfile.TemporaryDirectory() as folder:
            led = Path(folder) / "input3::capslock"
            led.mkdir()
            (led / "brightness").write_text("0\n", encoding="utf-8")
            Kde._no_caps(Path(folder))
            (led / "brightness").write_text("1\n", encoding="utf-8")
            with self.assertRaises(ScreenError):
                Kde._no_caps(Path(folder))


class KwinTests(unittest.TestCase):
    def test_only_kwin_can_answer(self):
        """Otro programa podría decir que la ventana enfocada es otra."""
        from jeepney import HeaderFields, MessageType

        def message(sender, key, text, member=pantalla_kde.REPLY):
            header = types.SimpleNamespace(message_type=MessageType.method_call, serial=1, fields={
                HeaderFields.sender: sender, HeaderFields.member: member})
            return types.SimpleNamespace(header=header, body=(key, json.dumps(text)))
        queue = [message(":1.66", "k", "falso"), message(":1.5", "otra", "falso"), message(":1.5", "k", "bueno")]
        kwin = Kwin()
        kwin.conn = types.SimpleNamespace(send=lambda m: None, receive=lambda timeout: queue.pop(0))
        with patch("jeepney.new_method_return"):
            self.assertEqual(kwin._answer(3, ":1.5", "k"), "bueno")


@unittest.skipUnless(XKB, "Requiere libxkbcommon")
class LayoutTests(unittest.TestCase):
    def test_spanish_text_becomes_keys(self):
        keys = teclas.keyboard("latam")
        self.assertEqual((keys["a"], keys["A"], keys["ñ"], keys["@"]),
                         ((30, ()), (30, (42,)), (39, ()), (3, (100,))))
        self.assertEqual(teclas.strokes("á\n", keys), ([(26, ()), (30, ()), (28, ())], []))
        self.assertEqual(teclas.strokes("¿Qué? «ÑANDÚ» {x} \\ ~ ü", keys)[1], [])
        self.assertEqual(teclas.strokes("^`", keys), ([(40, (100,)), (57, ()), (43, (100,)), (57, ())], []))
        self.assertEqual(teclas.strokes("日 ✓日", keys)[1], ["日", "✓"])
        self.assertEqual(teclas.keyboard("us")["@"], (3, (42,)))

    def test_an_unknown_layout_is_empty(self):
        self.assertEqual(teclas.keyboard("no-existe-torvis"), {})


class PortalTests(unittest.TestCase):
    def control(self, start, saved=None):
        store = types.SimpleNamespace(read=lambda: saved, saved=[], save=lambda token: store.saved.append(token))
        control = portal.Control(store, connect=lambda: types.SimpleNamespace(close=lambda: None))
        self.requests, self.calls = [], []

        def request(method, signature, *args, timeout=10):
            self.requests.append((method, args))
            return {"CreateSession": (0, {"session_handle": "/s"}), "SelectDevices": (0, {}), "Start": start}[method]
        control._request = request
        control._call = lambda interface, method, *args: self.calls.append((method, args[-1]))
        return control, store

    def test_the_permission_is_remembered(self):
        control, store = self.control((0, {"devices": 3, "restore_token": "nuevo"}), saved="viejo")
        control.stroke(30, (42,))
        self.assertEqual(self.requests[1][1][1]["restore_token"], ("s", "viejo"))
        self.assertEqual(store.saved, ["nuevo"])
        self.assertEqual([body[2:] for method, body in self.calls if method == "NotifyKeyboardKeycode"],
                         [(42, 1), (30, 1), (30, 0), (42, 0)])
        control.motion(1, 2)
        self.assertEqual(len(self.requests), 3)     # una sola sesión

    def test_without_permission_nothing_is_sent(self):
        for start in ((1, {}), (0, {"devices": portal.KEYBOARD})):
            control, _ = self.control(start)
            with self.assertRaisesRegex(portal.PortalError, "permiso"):
                control.button("izquierdo")
            self.assertEqual([method for method, _ in self.calls], ["Register"])

    def test_if_the_user_cuts_it_torvis_does_not_come_back(self):
        control, _ = self.control((0, {"devices": 3}))
        control.open()

        def closed(*args):
            raise portal.PortalError("sesión cerrada")
        control._call = closed
        for _ in range(2):
            with self.assertRaisesRegex(portal.PortalError, "Se cortó"):
                control.motion(1, 1)
        self.assertEqual(len(self.requests), 3)


if __name__ == "__main__":
    unittest.main()
