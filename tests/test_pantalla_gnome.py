"""La pantalla en GNOME: la extensión, privacidad, captura, teclado y permiso."""
import json
import os
import subprocess
import sys as _sys
import tempfile
import types
import unittest

if _sys.platform == "win32":
    raise unittest.SkipTest("Solo Linux: GNOME por D-Bus y su extensión")
from pathlib import Path
from unittest.mock import patch

from torvis import escritorio, pantalla, pantalla_gnome, portal, service
from torvis.pantalla import Screen, ScreenError
from torvis.pantalla_gnome import Extension, Gnome


def window(number, app, title="", rect=(0, 0, 800, 600), **extra):
    return {"id": str(number), "clase": app, "nombre": app, "app": app, "titulo": title, "activa": False,
            "oculta": False, "especial": False, "bloqueo": False, "escritorios": ["0"], "monitor": "DP-1",
            "rect": list(rect), **extra}


class FakeExtension:
    def __init__(self, *windows, **extra):
        self.actions = []
        self.data = {"ventanas": list(windows),
                     "escritorios": [{"id": "0", "nombre": "Uno"}, {"id": "1", "nombre": "Dos"}],
                     "monitores": [{"nombre": "DP-1", "rect": [0, 0, 1280, 720], "escala": 1, "escritorio": "0"},
                                   {"nombre": "HDMI-1", "rect": [1280, 0, 800, 600], "escala": 1, "escritorio": "0"}],
                     "monitor": "DP-1", "puntero": [10, 10], "mayusculas": False, "dialogos": [], "vista": False,
                     "bloqueada": False, "teclado": {"distribucion": "es+dvorak", "opciones": "ctrl:nocaps"}, **extra}

    def ask(self, method, signature=None, body=()):
        if method == "Estado":
            return json.dumps(self.data)
        self.actions.append(body)
        return body[1] != "9"


class FakeControl:
    def __init__(self, extension, *streams):
        self.extension, self.done, self.resets = extension, [], 0
        self.streams = list(streams) or [(5, (0, 0), (1280, 720)), (6, (1280, 0), (800, 600))]
        self.after_reset = None
        self.wall = None

    def reset(self):
        self.resets += 1
        self.streams = self.after_reset or self.streams

    def open(self):
        pass

    open_input = open

    def motion(self, dx, dy):
        pointer = self.extension.data["puntero"]
        x, y = pointer[0] + dx, pointer[1] + dy
        if self.wall and pointer[1] < 32 and pointer[0] < self.wall <= x:
            x = self.wall - 1
        pointer[:] = x, y

    def __getattr__(self, name):
        return lambda *args: self.done.append((name, *args))


def screen(*windows, streams=(), **options):
    extension = FakeExtension(*windows, **options)
    control = FakeControl(extension, *streams)
    return Screen(Gnome(extension, control)), extension, control


class DesktopTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("torvis.pantalla_portal.time.sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_connector_needs_the_extension(self):
        gnome = {"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_DATA_HOME": folder}), \
                patch("torvis.pantalla.shutil.which", side_effect=lambda p: "/usr/bin/" + p):
            self.assertIsNone(pantalla.supported(gnome))
            service.install_gnome()
            self.assertIs(pantalla.supported(gnome), escritorio.GNOME)

    def test_system_dialogs_and_the_lock_screen_stop_everything(self):
        for state in ({"dialogos": ["AuthenticationDialog password"]}, {"dialogos": ["AccessDialog auth"]},
                      {"dialogos": ["NetworkSecretDialog password"]}, {"bloqueada": True}):
            view, _, control = screen(window(1, "editor", activa=True), **state)
            for action in (view.look, view.scroll, lambda v=view: v.type_text("hola"), lambda v=view: v.press("enter")):
                with patch.object(Gnome, "grab") as grab, self.assertRaises(ScreenError):
                    action()
                grab.assert_not_called()
            self.assertEqual(control.done, [])
        pantalla.check_control(screen(dialogos=["RunDialog"])[0].desk)

    def test_the_overview_shows_the_windows_of_every_desktop(self):
        hidden = window(1, "org.keepassxc.KeePassXC", escritorios=["1"])
        pantalla.check_privacy(screen(hidden)[0].desk)
        with self.assertRaises(ScreenError):
            pantalla.check_privacy(screen(hidden, vista=True)[0].desk)

    def test_opening_the_overview_cancels_a_click(self):
        view, extension, control = screen(window(1, "editor", activa=True))
        capture = view._register("monitor", (0, 0), 1, (1280, 720))
        extension.data["vista"] = True
        with self.assertRaises(ScreenError):
            view.click(capture, 50, 50)
        self.assertEqual(control.done, [])

    def test_the_layout_comes_with_its_variant_and_options(self):
        view, extension, _ = screen()
        self.assertEqual(view.desk.layout(), ("es", "dvorak", "ctrl:nocaps"))
        extension.data["mayusculas"] = True
        with self.assertRaisesRegex(ScreenError, "Mayús"):
            view.desk._no_caps()

    def test_accents_get_time_to_arrive_in_order(self):
        view, _, control = screen(window(1, "editor", activa=True))
        keys = {"e": (18, ()), "s": (31, ()), "t": (20, ()), "a": (30, ()), "\u0301": (26, ())}
        with patch("torvis.teclas.keyboard", return_value=keys):
            view.type_text("estát")
        slow = [d[1] for d in control.done if d[0] == "stroke" and d[3] == Gnome.PAUSE_DEAD]
        self.assertEqual(slow, [20, 30])      # la de antes de la tecla muerta y la que la completa

    def test_the_pointer_goes_around_the_barrier_of_the_top_bar(self):
        view, extension, control = screen()
        control.wall = 1280
        view.desk.move(1900, 9)
        self.assertEqual(extension.data["puntero"], [1900, 9])

    def test_window_actions(self):
        view, extension, _ = screen(window(1, "editor", activa=True), window(9, "otra"))
        view.windows_action("a_escritorio", 1, "2")
        view.windows_action("ir_escritorio", None, "1")
        self.assertEqual(extension.actions, [("a_escritorio", "1", "2"), ("ir_escritorio", "", "1")])
        for args in (("ir_escritorio", None, "3"), ("flotar", 1, None), ("enfocar", 9, None)):
            with self.assertRaises(ScreenError):
                view.windows_action(*args)

    def test_the_capture_joins_monitors_of_different_scale(self):
        from PIL import Image
        view, *_ = screen()
        frames = {5: Image.new("RGB", (1920, 1080), (255, 0, 0)), 6: Image.new("RGB", (800, 600), (0, 0, 255))}
        with patch.object(Gnome, "_frame", lambda desk, node: frames[node]), patch("torvis.pantalla_gnome.require"):
            image = view.desk.grab(geometry=(1180, 100, 200, 50))
        self.assertEqual((image.size, image.getpixel((99, 5)), image.getpixel((100, 5))),
                         ((200, 50), (255, 0, 0), (0, 0, 255)))

    def test_a_monitor_that_is_not_shared_is_asked_for_once(self):
        from PIL import Image
        both = [(5, (0, 0), (1280, 720)), (6, (1280, 0), (800, 600))]
        for after, resets in ((both, 1), (None, 2)):
            view, _, control = screen(streams=both[:1])
            control.after_reset = after
            with patch.object(Gnome, "_frame", return_value=Image.new("RGB", (800, 600))), \
                    patch("torvis.pantalla_gnome.require"):
                view.desk.grab(output=view.desk.outputs()[0])
                self.assertEqual(control.resets, 0)
                if after:
                    view.desk.grab(output=view.desk.outputs()[1])
                else:
                    with self.assertRaisesRegex(ScreenError, "no está compartido"):
                        view.desk.grab(output=view.desk.outputs()[1])
            self.assertEqual(control.resets, resets)

    def test_the_frame_never_touches_the_disk_and_its_descriptor_is_closed(self):
        import io

        from PIL import Image
        view, _, control = screen()
        read, write = os.pipe()
        os.close(write)
        control.remote = lambda: read
        png = io.BytesIO()
        Image.new("RGB", (4, 4)).save(png, "PNG")

        def gst(argv, pass_fds, **kwargs):
            self.assertEqual((argv[3:5], argv[-2:], pass_fds), ([f"fd={read}", "path=5"], ["fdsink", "fd=1"], [read]))
            return types.SimpleNamespace(stdout=png.getvalue(), stderr=b"")
        with patch("torvis.pantalla_gnome.subprocess.run", side_effect=gst):
            self.assertEqual(view.desk._frame(5).size, (4, 4))
        with self.assertRaises(OSError):
            os.fstat(read)


class ExtensionTests(unittest.TestCase):
    def test_without_an_answer_it_says_why(self):
        for locked, text in ((True, "bloqueada"), (False, "--install-gnome")):
            extension = Extension()

            def call(path, interface, method, *args, locked=locked, **kwargs):
                if method == "GetActive":
                    return (locked,)
                raise ScreenError("nadie contesta")
            extension.call = call
            with self.assertRaisesRegex(ScreenError, text):
                extension.ask("Estado")

    def test_it_only_offers_windows(self):
        """Cualquier programa de la sesión puede llamarla: ni capturas ni teclado."""
        source = (Path(pantalla_gnome.__file__).with_name("gnome_extension") / "extension.js").read_text("utf-8")
        self.assertEqual(source.count("<method name="), 2)
        for word in ("Screenshot", "VirtualInputDevice", "create_virtual_device", "Clipboard"):
            self.assertNotIn(word, source)

    def test_install_replaces_only_ours(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / service.GNOME_UUID
            service.install_gnome(dest)
            (dest / "sobra.js").write_text("", encoding="utf-8")
            service.install_gnome(dest)
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["extension.js", "metadata.json"])
            self.assertEqual(json.loads((dest / "metadata.json").read_text("utf-8"))["uuid"], dest.name)
            (dest / "metadata.json").write_text('{"uuid": "otra@x"}', encoding="utf-8")
            with self.assertRaises(service.ServiceError):
                service.install_gnome(dest)

    def test_enabling_keeps_the_other_extensions(self):
        for current, expected in (("@as []", "['torvis@tomyjc']"), ("['otra@x']", "['otra@x', 'torvis@tomyjc']"),
                                  ("['torvis@tomyjc']", None), ("basura(", False)):
            calls = []

            def run(argv, current=current, calls=calls, **kwargs):
                calls.append(argv)
                return subprocess.CompletedProcess(argv, 0, stdout=current)
            self.assertEqual(service.enable_gnome(run), expected is not False)
            self.assertEqual(calls[1][-1] if len(calls) > 1 else None, expected or None)


class PortalTests(unittest.TestCase):
    def control(self, start):
        store = types.SimpleNamespace(read=lambda: "viejo", save=lambda token: None, forgotten=0)

        def forget():
            store.forgotten += 1
        store.forget = forget
        control = portal.Control(store, connect=lambda: types.SimpleNamespace(close=lambda: None), screen=True)
        self.requests, self.calls = [], []

        def request(method, signature, *args, timeout=10, interface="RemoteDesktop"):
            self.requests.append(f"{interface}.{method}")
            return {"CreateSession": (0, {"session_handle": "/s"}), "Start": start}.get(method, (0, {}))
        control._request = request
        control._call = lambda interface, method, *args: self.calls.append(method)
        return control, store

    STREAMS = [(7, {"position": ("(ii)", (0, 0)), "size": ("(ii)", (800, 600))})]

    def test_one_permission_covers_the_image_and_the_input(self):
        control, store = self.control((0, {"devices": 3, "streams": self.STREAMS}))
        control.motion(1, 1)
        self.assertEqual(control.streams, [(7, (0, 0), (800, 600))])
        self.assertEqual(self.requests, ["RemoteDesktop.CreateSession", "RemoteDesktop.SelectDevices",
                                         "ScreenCast.SelectSources", "RemoteDesktop.Start"])

    def test_sharing_without_input_allows_looking_and_asks_again_to_type(self):
        control, store = self.control((0, {"streams": self.STREAMS}))
        control.open()
        with self.assertRaisesRegex(portal.PortalError, "interacción remota"):
            control.stroke(30)
        self.assertEqual((store.forgotten, control.session, self.calls), (1, None, ["Register"]))

    def test_without_a_monitor_there_is_no_permission(self):
        for start in ((1, {}), (0, {"devices": 3})):
            with self.assertRaisesRegex(portal.PortalError, "ver la pantalla"):
                self.control(start)[0].open()


if __name__ == "__main__":
    unittest.main()
