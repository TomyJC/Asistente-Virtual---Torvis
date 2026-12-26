"""Las aplicaciones de Linux por sus botones (AT-SPI). Con un bus y un escritorio de mentira: nada
toca el escritorio de verdad."""
import itertools
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from torvis import apps_linux, sistema
from torvis.apps_linux import ACTIVE, CHECKED, EDITABLE, ENABLED, EXPANDABLE, FOCUSED, MANAGES, PRESSED, SELECTED
from torvis.apps_linux import SHOWING as SEEN
from torvis.apps_windows import AppError

FRAME, BUTTON, TOGGLE, LABEL, ENTRY, PASSWORD, CHECK, COMBO, MENU, CELL, LIST, PANEL = \
    23, 43, 62, 29, 79, 40, 7, 11, 35, 56, 31, 39


class Node:
    ids = itertools.count(1)

    def __init__(self, role, name="", *kids, actions=(), states=(), text=None, description="", hidden=False,
                 selection=False, focus=False, label=None, blank=False, count=None):
        self.role, self.name, self.kids, self.actions = role, name, list(kids), list(actions)
        self.states = {ENABLED, *(() if hidden else (SEEN,)), *states}
        self.text, self.description, self.selection, self.focus = text, description, selection, focus
        self.label, self.blank, self.count = label, blank, count
        self.path, self.done = f"/n/{next(self.ids)}", []
        for kid in self.kids:
            kid.parent = self

    def all(self):
        yield self
        for kid in self.kids:
            yield from kid.all()

    def answer(self, interface, member, args):
        interface = interface.removeprefix("org.a11y.atspi.")
        if member == "Get":
            value = {"Name": self.name, "Description": self.description, "CurrentValue": 40.0,
                     "ChildCount": len(self.kids) if self.count is None else self.count}[args[1]]
            return (("s", value),)
        if member == "GetRole":
            return (self.role,)
        if member == "GetState":
            number = sum(1 << s for s in self.states)
            return ([number & 0xffffffff, number >> 32],)
        if member == "GetInterfaces":
            has = ["Accessible", "Component", "Action", *(["Selection"] if self.selection else []),
                   *(["Text", "EditableText"] if self.text is not None else [])]
            return (["org.a11y.atspi." + i for i in has],)
        if member == "GetChildren":
            return ([(":1.5", k.path) for k in self.kids],)
        if member == "GetActions":
            return ([("" if self.blank else a, "", "") for a in self.actions],)
        if member == "GetName":
            return (self.actions[args[0]],)
        if member == "GetRelationSet":
            return ([(2, [(":1.5", self.label.path)])] if self.label else [],)
        if member == "GetText":
            return (self.text,)
        if member == "SetTextContents":
            self.text = args[0]
            return (True,)
        if member == "GrabFocus":
            if self.focus:
                self.states.add(FOCUSED)
            return (self.focus,)
        if member == "SelectChild":
            self.kids[args[0]].states.add(SELECTED)
            return (True,)
        if member == "DoAction":
            self.done.append(self.actions[args[0]])
            self.states ^= {CHECKED if self.role == CHECK else PRESSED}
            return (True,)
        raise AssertionError((interface, member))


class Bus:
    """apps: (nombre, proceso, [ventanas]). late: solo aparece con la accesibilidad encendida."""

    def __init__(self, *apps, late=()):
        self.apps, self.late, self.on, self.switched = list(apps), list(late), False, []

    def enabled(self, value=None):
        if value is not None:
            self.on = value
            self.switched.append(value)
            if value:
                self.apps, self.late = self.apps + self.late, []
        return self.on

    def many(self, calls, timeout=None):
        return [self.one(*call) for call in calls]

    def one(self, name, path, interface, member, signature=None, args=()):
        if name == "org.a11y.atspi.Registry":
            return ([(f":2.{n}", "/app") for n in range(len(self.apps))],)
        if member == "GetConnectionUnixProcessID":
            return (self.apps[int(args[0][3:])][1],)
        if path == "/app":
            title, _, frames = self.apps[int(name[3:])]
            return (("s", title),) if member == "Get" else ([(":1.5", f.path) for f in frames],)
        if path == apps_linux.NULL:
            return None
        found = next((n for _, _, frames in self.apps for f in frames for n in f.all() if n.path == path), None)
        return found.answer(interface, member, args) if found else None


class Screen:
    """Lo que pantalla.Niri (o KDE, o GNOME) le da a apps_linux.Desk."""

    def __init__(self, *windows, layers=()):
        self.list, self.blocked, self.typed, self.pressed = list(windows), list(layers), [], []

    def windows(self):
        return self.list

    def layers(self):
        return self.blocked

    def prepare(self):
        pass

    def act(self, accion, window=None, destino=None):
        for w in self.list:
            w["is_focused"] = w is window

    def type_text(self, text, check):
        check()
        self.typed.append(text)

    def press(self, combos, check):
        check()
        self.pressed.append(combos)


def window(title="Notas", app="org.prueba.Notas", pid=7, ident=1, focused=False):
    return {"id": ident, "title": title, "app_id": app, "pid": pid, "is_focused": focused}


def opened(*nodes, windows=None, layers=(), late=False, title="Notas"):
    frame = Node(FRAME, title, *nodes)
    app = ("notas", 7, [frame])
    bus = Bus(late=[app]) if late else Bus(app)
    screen = Screen(*(windows or [window()]), layers=layers)
    clock = itertools.count(step=0.1)
    worker = apps_linux.Worker(bus, sleep=lambda s: None, clock=lambda: next(clock))
    return apps_linux.Apps(apps_linux.Desk(screen, lambda s: None), worker, lambda s: None), screen, bus


def ref(reader, name):
    return next(r for r, item in reader.items.items() if item["n"] == name)


class FindTests(unittest.TestCase):
    def test_what_is_already_shown_needs_nothing_switched_on(self):
        reader, _, bus = opened(Node(BUTTON, "Abrir", actions=["Pulsar"]))
        self.assertEqual(reader.read("notas")["elementos"], ["a1 botón «Abrir»"])
        self.assertEqual(bus.switched, [])

    def test_a_qt_app_is_woken_up_and_the_desktop_left_as_it_was(self):
        reader, _, bus = opened(Node(BUTTON, "Abrir", actions=["Press"]), late=True)
        self.assertEqual(reader.read("notas")["elementos"], ["a1 botón «Abrir»"])
        self.assertEqual(bus.switched, [True, False])

    def test_if_the_user_has_it_on_it_stays_on(self):
        reader, _, bus = opened(windows=[window(pid=99, title="Otra")])
        bus.on = True
        self.assertIn("no describe", reader.read()["nota"])
        self.assertEqual((bus.on, bus.switched), (True, []))

    def test_it_is_switched_off_even_if_reading_fails(self):
        reader, _, bus = opened(windows=[window(pid=99, title="Otra")])
        reader.worker.sleep = lambda s: (_ for _ in ()).throw(AppError("se cortó"))
        with self.assertRaises(AppError):
            reader.read()
        self.assertEqual(bus.switched, [True, False])

    def test_by_process_or_by_title_and_never_by_guess(self):
        match = apps_linux.Worker.match
        one, two = ("n1", "Notas", "notas", 7, False), ("n2", "Notas", "notas", 7, True)
        other = ("n3", "Fotos", "fotos", 8, False)
        self.assertEqual(match([one, other], {"pid": 7, "titulo": "Cambiando…"}), [one])
        self.assertEqual(match([one, other], {"pid": 50, "titulo": "Fotos"}), [other], "en su caja (Flatpak)")
        self.assertEqual(match([one, other], {"pid": 50, "titulo": "Banco"}), [])
        same = {"pid": 7, "titulo": "Notas", "app": "org.prueba.Notas"}
        self.assertEqual(match([one, two], same), [one, two])
        self.assertEqual(match([one, two], {**same, "delante": True}), [two])

    def test_two_equal_windows_are_told_apart_by_the_user(self):
        reader, _, bus = opened()
        bus.apps.append(("notas", 7, [Node(FRAME, "Notas")]))
        with self.assertRaisesRegex(AppError, "enfoca antes"):
            reader.read("notas")

    def test_never_torvis_passwords_nor_a_locked_screen(self):
        reader, *_ = opened(windows=[window(app="torvis", title="Torvis")])
        with self.assertRaisesRegex(AppError, "ventana de Torvis"):
            reader.read("torvis")
        # Ni aunque otra ventana se llame igual: la de Torvis no está entre las que se buscan.
        bus = Bus(("Torvis", 7, [Node(FRAME, "Notas", Node(BUTTON, "Permitir", actions=["Press"]))]))
        self.assertEqual(apps_linux.Worker(bus).frames(), [])
        reader, _, bus = opened(Node(BUTTON, "Copiar", actions=["Press"]))
        bus.apps[0] = ("KeePassXC", *bus.apps[0][1:])
        with self.assertRaisesRegex(AppError, "contraseñas"):
            reader.read("notas")
        for layer in ("lockscreen", "KeyringDialog password"):
            reader, *_ = opened(Node(BUTTON, "Abrir"), layers=[{"output": "X", "namespace": layer}])
            with self.assertRaisesRegex(Exception, "contraseña"):
                reader.read("notas")


class ReadTests(unittest.TestCase):
    def test_gtk_doubles_are_shown_once(self):
        reader, *_ = opened(
            Node(BUTTON, "Menú", Node(TOGGLE, "Menú", actions=["Pulsar"])),
            Node(BUTTON, "Guardar", Node(LABEL, "Guardar"), actions=["Pulsar"]),
            Node(COMBO, "Rojo", Node(TOGGLE, "Rojo", actions=["Pulsar"]), states=[EXPANDABLE]),
            Node(CELL, "", Node(LABEL, "fotos"), Node(LABEL, "12 archivos")),
            Node(TOGGLE, "Negrita", actions=["Pulsar"], states=[PRESSED]), Node(LABEL, "Listo \ue5cd"))
        self.assertEqual(reader.read()["elementos"], [
            "a1 botón «Menú»", "a2 botón «Guardar»", "a3 lista «Rojo» [plegado]", "a4 elemento «fotos · 12 archivos»",
            "a5 botón «Negrita» [encendido]", "a6 texto «Listo»"])

    def test_names_from_the_description_the_label_or_the_row(self):
        label = Node(LABEL, "Correo")
        reader, *_ = opened(label, Node(ENTRY, "", text="a@b.c", label=label, states=[EDITABLE]),
                            Node(BUTTON, "", description="Cerrar la ventana", actions=["Pulsar"]),
                            Node(CELL, "Wi-Fi", Node(130, "", actions=["Conmutar"], states=[CHECKED])))
        self.assertEqual(reader.read()["elementos"], [
            "a1 texto «Correo»", "a2 campo «Correo» = «a@b.c»", "a3 botón «Cerrar la ventana»",
            "a4 casilla «Wi-Fi» [marcada]"])

    def test_a_password_is_never_read_nor_written(self):
        secret = Node(PASSWORD, "Clave", text="hola", states=[EDITABLE])
        covered = Node(ENTRY, "PIN", text="●●●●", states=[EDITABLE])
        reader, *_ = opened(secret, covered)
        lines = reader.read()["elementos"]
        self.assertEqual(lines, ["a1 campo «Clave» [contraseña: la escribe el usuario]",
                                 "a2 campo «PIN» [contraseña: la escribe el usuario]"])
        for name in ("Clave", "PIN"):
            with self.assertRaisesRegex(AppError, "contraseña"):
                reader.use(ref(reader, name), name, "1234")
        # Aunque pase a taparse después de leerla.
        late = Node(ENTRY, "Código", text="", states=[EDITABLE])
        reader, *_ = opened(late)
        reader.read()
        late.text = "••••"
        with self.assertRaisesRegex(AppError, "contraseña"):
            reader.use("a1", "Código", "hola")

    def test_what_is_out_of_sight_only_if_asked_or_if_nothing_is_in_sight(self):
        nodes = (Node(BUTTON, "Abrir", actions=["Pulsar"]), Node(MENU, "Exportar", actions=["Pulsar"], hidden=True))
        reader, *_ = opened(*nodes)
        self.assertEqual(len(reader.read()["elementos"]), 1)
        self.assertEqual(len(reader.read(todo=True)["elementos"]), 2)
        reader, *_ = opened(Node(BUTTON, "Crear", actions=["press"], hidden=True))
        self.assertEqual(reader.read()["elementos"], ["a1 botón «Crear»"])

    def test_an_endless_list_is_not_walked(self):
        cells = [Node(CELL, f"c{n}") for n in range(3)]
        reader, *_ = opened(Node(LIST, "Archivos", *cells, states=[MANAGES], selection=True))
        self.assertEqual(len(reader.read()["elementos"]), 3)
        reader, *_ = opened(Node(LIST, "Hoja", *cells, states=[MANAGES], count=2 ** 31 - 1), Node(BUTTON, "Suma"))
        self.assertEqual(reader.read()["elementos"], ["a1 botón «Suma»"])

    def test_a_web_like_app_opened_without_the_option_says_how(self):
        hollow = Node(PANEL)
        hollow.path = apps_linux.NULL
        reader, *_ = opened(hollow)
        self.assertIn(apps_linux.ELECTRON, reader.read()["nota"])

    @unittest.skipIf(sistema.WINDOWS, "Enlaces de /proc")
    def test_one_that_does_not_even_appear_is_known_by_its_files(self):
        with tempfile.TemporaryDirectory() as home:
            app, proc = Path(home) / "app", Path(home) / "proc"
            app.mkdir()
            (proc / "7").mkdir(parents=True)
            (proc / "7" / "exe").symlink_to(app / "Discord")
            self.assertFalse(apps_linux.like_a_web(7, proc))
            (app / "chrome_100_percent.pak").touch()
            self.assertTrue(apps_linux.like_a_web(7, proc))
            self.assertFalse(apps_linux.like_a_web(8, proc))
        self.assertFalse(apps_linux.like_a_web(None))
        reader, _, bus = opened()
        bus.apps = []
        with mock.patch.object(apps_linux, "like_a_web", return_value=True):
            self.assertIn(apps_linux.ELECTRON, reader.read("notas")["nota"])
            reader.window["app_id"] = "code"      # con la opción cambiaría el editor
            self.assertNotIn(apps_linux.ELECTRON, reader.nothing({"cerrada": True}))


class UseTests(unittest.TestCase):
    def test_only_the_action_of_pressing(self):
        press = apps_linux.press_action
        self.assertEqual(press(["Pulsar"]), 0)
        self.assertEqual(press(["SetFocus", "Press"]), 1)
        self.assertEqual(press(["showContextMenu", "press"]), 1)
        self.assertIsNone(press(["row.eject", "row.format"]), "órdenes del programa, no")
        self.assertIsNone(press(["buffer.delete-line"]))
        self.assertIsNone(press(["ShowMenu"]))
        self.assertEqual(press(["ShowMenu"], menu=True), 0)
        self.assertIsNone(press(["Increase", "Decrease", "SetFocus"]))

    def test_press_mark_and_open_a_menu(self):
        button, box = Node(BUTTON, "Abrir", actions=["Pulsar"]), Node(CHECK, "Avisar", actions=["Toggle"])
        inner = Node(TOGGLE, "Menú", actions=["Pulsar"])
        web = Node(BUTTON, "Crear", actions=["press", "showContextMenu"], blank=True)
        reader, screen, _ = opened(button, box, Node(BUTTON, "Menú", inner), web)
        reader.read()
        self.assertEqual(reader.use(ref(reader, "Abrir"), "Abrir")["hecho"], "pulsado")
        self.assertFalse(screen.list[0]["is_focused"], "un botón se pulsa sin traer la ventana")
        self.assertEqual(reader.use(ref(reader, "Avisar"), "Avisar")["estado"], "marcada")
        self.assertEqual(reader.use(ref(reader, "Menú"), "Menú")["hecho"], "desplegado")
        self.assertTrue(screen.list[0]["is_focused"], "el menú de una ventana de detrás se cierra solo")
        reader.use(ref(reader, "Crear"), "Crear")
        self.assertEqual((button.done, inner.done, web.done), (["Pulsar"], ["Pulsar"], ["press"]))

    def test_a_menu_that_takes_a_moment_to_say_it_opened(self):
        inner = Node(TOGGLE, "Menú", actions=["Pulsar"])
        reader, _, bus = opened(Node(BUTTON, "Menú", inner))
        reader.read()
        real, late = inner.answer, itertools.count()
        inner.answer = lambda i, m, a: ([1 << ENABLED | 1 << SEEN, 0],) if m == "GetState" and next(late) < 4 \
            else real(i, m, a)
        self.assertEqual(reader.use("a1", "Menú")["hecho"], "desplegado")

    def test_what_changed_since_the_reading_is_not_touched(self):
        button = Node(BUTTON, "Responder", actions=["Pulsar"])
        row = Node(CELL, "", Node(LABEL, "Ana"))
        reader, _, bus = opened(button, Node(LIST, "", row, selection=True))
        reader.read()
        button.name, row.kids[0].name = "Eliminar cuenta", "Luis"
        with self.assertRaisesRegex(AppError, "ahora se llama «Eliminar cuenta»"):
            reader.use("a1", "Responder")
        with self.assertRaisesRegex(AppError, "cambió"):
            reader.use("a2", "Ana")
        bus.apps.clear()
        with self.assertRaisesRegex(AppError, "cambió"):
            reader.use("a1", "Responder")
        self.assertEqual(button.done, [])

    def test_sending_still_waits_for_the_users_word(self):
        send = Node(BUTTON, "Enviar", actions=["Pulsar"])
        reader, *_ = opened(send)
        reader.read()
        with self.assertRaisesRegex(AppError, "envia=true"):
            reader.use("a1", "Enviar")
        self.assertEqual(send.done, [])
        reader.use("a1", "Enviar", envia=True)
        self.assertEqual(send.done, ["Pulsar"])

    def test_enter_goes_by_keyboard_with_the_cursor_there(self):
        entry = Node(ENTRY, "Buscar", text="", actions=["Activar"], states=[EDITABLE], focus=True)
        reader, screen, _ = opened(entry)
        reader.read()
        reader.use("a1", "Buscar", "audioslave", intro=True)
        # GTK ofrece «Activar» en los campos y contesta que sí, pero no hace nada.
        self.assertEqual((entry.text, entry.done, screen.pressed), ("audioslave", [], [[([], "Return")]]))
        self.assertTrue(screen.list[0]["is_focused"])

    def test_a_field_that_only_takes_keys_is_typed(self):
        entry = Node(ENTRY, "Nombre", states=[EDITABLE], focus=True)
        reader, screen, _ = opened(entry)
        reader.read()
        self.assertEqual(reader.use("a1", "Nombre", "Bóveda ñ")["hecho"], "escrito")
        self.assertEqual(screen.typed, ["Bóveda ñ"])

    def test_without_the_cursor_there_nothing_is_typed(self):
        reader, screen, _ = opened(Node(ENTRY, "Nombre", states=[EDITABLE]))
        reader.read()
        with self.assertRaisesRegex(AppError, "cursor"):
            reader.use("a1", "Nombre", "hola")
        # Dice que sí, pero el cursor sigue en otro sitio.
        entry = Node(ENTRY, "Nombre", states=[EDITABLE], focus=True)
        reader, screen, _ = opened(entry)
        reader.read()
        reader.worker.focused = lambda number: False
        with self.assertRaisesRegex(AppError, "cursor"):
            reader.use("a1", "Nombre", "hola")
        self.assertEqual(screen.typed, [])

    def test_a_row_is_chosen_and_opened_only_if_the_list_has_the_cursor(self):
        def files(**options):
            rows = Node(LIST, "", Node(CELL, "Fotos"), Node(CELL, "Música"), selection=True, **options)
            reader, screen, _ = opened(rows)
            reader.read()
            return reader, screen, rows
        reader, screen, rows = files(focus=True)
        self.assertEqual(reader.use(ref(reader, "Música"), "Música")["hecho"], "elegido")
        self.assertIn(SELECTED, rows.kids[1].states)
        reader.use(ref(reader, "Música"), "Música", intro=True)
        self.assertEqual(len(screen.pressed), 1)
        reader, screen, rows = files()
        with self.assertRaisesRegex(AppError, "Quedó elegido.*por su ruta"):
            reader.use(ref(reader, "Fotos"), "Fotos", intro=True)
        self.assertEqual(screen.pressed, [])

    def test_the_front_window_is_known_by_its_state(self):
        reader, _, bus = opened(windows=[window(focused=True)])
        bus.apps = [("notas", 7, [Node(FRAME, "Notas", Node(BUTTON, "Vieja")),
                                  Node(FRAME, "Notas", Node(BUTTON, "Nueva"), states=[ACTIVE])])]
        self.assertEqual(reader.read()["elementos"], ["a1 botón «Nueva»"])


if __name__ == "__main__":
    unittest.main()
