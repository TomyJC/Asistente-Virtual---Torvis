"""Las aplicaciones de Windows por sus botones (UI Automation). Con ventanas y un PowerShell de mentira:
nada toca el escritorio de verdad."""
import io
import json
import unittest
from unittest import mock

from torvis import apps_windows, hook, policy
from torvis.apps_windows import AppError, Apps

READ, USE = policy.APP_LOOK, policy.APP_USE

SPOTIFY = {"id": 10, "app_id": "spotify", "title": "Spotify Premium", "is_focused": False, "is_hidden": False}
TORVIS = {"id": 1, "app_id": "torvis", "title": "Torvis", "is_focused": True, "is_hidden": False}
KEEPASS = {"id": 2, "app_id": "keepassxc", "title": "Contraseñas.kdbx - KeePassXC", "is_hidden": False}
NOTES = {"id": 3, "app_id": "notepad", "title": "nota.txt - Bloc de notas", "is_hidden": True}

PAGE = [{"i": 4, "t": "Button", "n": "Reproducir Be Yourself", "st": 2},
        {"i": 5, "t": "Edit", "n": "¿Qué quieres reproducir?", "v": "audioslave"},
        {"i": 6, "t": "Button", "n": "Aleatorio", "st": 1},
        {"i": 7, "t": "Button", "n": "Enviar"},
        {"i": 8, "t": "Edit", "n": "Contraseña", "pw": 1},
        {"i": 9, "t": "CheckBox", "n": "Recordarme", "st": 0},
        {"i": 11, "t": "Edit", "n": "Escribe un mensaje"}]


class Desk:
    def __init__(self, *windows):
        self.list = list(windows)
        self.focused, self.typed, self.pressed, self.clicks = [], [], [], []

    def windows(self):
        return self.list

    def _focus(self, hwnd):
        self.focused.append(hwnd)

    def in_front(self, hwnd):
        return self.focused[-1:] == [hwnd]

    def type_text(self, text, check):
        check()
        self.typed.append(text)

    def press(self, combos, check):
        self.pressed.append(combos)

    def move(self, x, y):
        self.clicks.append((x, y))

    def press_button(self, name, doble=False):
        self.clicks.append(name)


class FakeWorker:
    def __init__(self, *reads, use=None):
        self.reads, self.use, self.asked = list(reads), use or {"hecho": "pulsado"}, []

    def ask(self, request, timeout=None):
        self.asked.append(request)
        if request["op"] == "leer":
            items = self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]
            return {"lectura": f"L{len(self.asked)}", "elementos": items}
        return self.use


def apps(*reads, windows=(SPOTIFY, TORVIS, KEEPASS, NOTES), use=None):
    desk = Desk(*windows)
    return Apps(desk, FakeWorker(*(reads or (PAGE,)), use=use), sleep=lambda s: None), desk


class PickTests(unittest.TestCase):
    def test_without_a_name_the_front_window_that_is_not_torvis(self):
        reader, _ = apps()
        self.assertEqual(reader.pick()["app_id"], "spotify")

    def test_by_app_or_title_even_minimized(self):
        reader, _ = apps()
        self.assertEqual(reader.pick("Bloc de notas")["id"], 3)
        self.assertEqual(reader.pick("10")["id"], 10)
        with self.assertRaisesRegex(AppError, "No veo ninguna ventana «word»"):
            reader.pick("word")

    def test_never_torvis_nor_passwords(self):
        reader, _ = apps()
        with self.assertRaisesRegex(AppError, "ventana de Torvis"):
            reader.pick("torvis")
        with self.assertRaisesRegex(AppError, "contraseñas"):
            reader.pick("keepass")
        reader, _ = apps(windows=(TORVIS,))
        with self.assertRaisesRegex(AppError, "aparte de Torvis"):
            reader.pick()


class ReadTests(unittest.TestCase):
    def test_a_compact_list_with_references_and_real_states(self):
        reader, _ = apps()
        lines = reader.read("spotify")["elementos"]
        self.assertEqual(lines[0], "a4 botón «Reproducir Be Yourself»", "«a medias» de un botón no se dice")
        self.assertEqual(lines[1], "a5 campo «¿Qué quieres reproducir?» = «audioslave»")
        self.assertIn("a6 botón «Aleatorio» [encendido]", lines)
        self.assertIn("a8 campo «Contraseña» [contraseña: la escribe el usuario]", lines)
        self.assertIn("a9 casilla «Recordarme» [sin marcar]", lines)

    def test_search_keeps_only_what_matters(self):
        reader, _ = apps()
        self.assertEqual(reader.read("spotify", buscar="REPRODUCIR")["elementos"],
                         ["a4 botón «Reproducir Be Yourself»", "a5 campo «¿Qué quieres reproducir?» = «audioslave»"])
        self.assertIn("Nada coincide", reader.read("spotify", buscar="zzz")["nota"])

    def test_apps_made_like_a_web_are_asked_again_until_they_describe_themselves(self):
        reader, _ = apps([], [{"i": 1, "t": "Text", "n": "Spotify"}], PAGE)
        self.assertEqual(len(reader.read("spotify")["elementos"]), len(PAGE))
        self.assertEqual(sum(1 for r in reader.worker.asked if r["op"] == "leer"), 3)

    def test_a_minimized_window_is_read_whole(self):
        reader, _ = apps()
        reader.read("bloc de notas")
        self.assertTrue(reader.worker.asked[-1]["todo"])

    def test_a_long_window_comes_in_pieces(self):
        many = [{"i": n, "t": "Button", "n": f"Canción número {n} " + "x" * 60} for n in range(400)]
        reader, _ = apps(many)
        first = reader.read("spotify")
        self.assertIn("desde=", first["sigue"])
        self.assertLessEqual(sum(len(line) + 1 for line in first["elementos"]), apps_windows.PIECE)
        rest = reader.read(desde=len(first["elementos"]))
        self.assertEqual(rest["elementos"][0].split()[0], f"a{len(first['elementos'])}")


class UseTests(unittest.TestCase):
    def test_press_by_reference_checking_the_name(self):
        reader, desk = apps()
        with self.assertRaisesRegex(AppError, "Primero lee"):
            reader.use("a4", "Reproducir Be Yourself")
        reader.read("spotify")
        out = reader.use("a4", "reproducir be yourself")
        self.assertEqual((out["hecho"], out["elemento"]), ("pulsado", "botón «Reproducir Be Yourself»"))
        sent = reader.worker.asked[-1]
        self.assertEqual((sent["i"], sent["nombre"], sent["accion"]), (4, "Reproducir Be Yourself", "pulsar"))
        with self.assertRaisesRegex(AppError, "se llama «Aleatorio», no «Repetir»"):
            reader.use("a6", "Repetir")
        with self.assertRaisesRegex(AppError, "no está en la última lectura"):
            reader.use("a99", "x")

    def test_sending_waits_for_envia_and_the_gate_asks(self):
        reader, _ = apps()
        reader.read("spotify")
        with self.assertRaisesRegex(AppError, "envia=true"):
            reader.use("a7", "Enviar")
        self.assertEqual(reader.use("a7", "Enviar", envia=True)["hecho"], "pulsado")
        for mode in ("manual", "auto"):
            self.assertEqual(hook.decide(USE, {"ref": "a7", "que": "Enviar", "envia": True}, mode)[0], hook.ASK)
            self.assertEqual(hook.decide(USE, {"ref": "a4", "que": "Reproducir"}, mode)[0], hook.ALLOW)
            self.assertEqual(hook.decide(READ, {"ventana": "spotify"}, mode)[0], hook.ALLOW)

    def test_passwords_and_codes_are_typed_by_the_user(self):
        reader, _ = apps()
        reader.read("spotify")
        with self.assertRaisesRegex(AppError, "contraseña"):
            reader.use("a8", "Contraseña", texto="x")
        with self.assertRaisesRegex(AppError, "clave o un código"):
            reader.use("a5", "¿Qué quieres reproducir?", texto="aB3$xK9!mQ2zR7")
        self.assertEqual(hook.decide(USE, {"ref": "a5", "que": "Buscar", "texto": "aB3$xK9!mQ2zR7"})[0], hook.ASK)

    def test_writing_then_enter_searches_freely_but_elsewhere_may_send(self):
        reader, desk = apps(use={"hecho": "escrito"})
        reader.read("spotify")
        reader.use("a5", "¿Qué quieres reproducir?", texto="the cure", intro=True)
        self.assertEqual(desk.pressed, [[((), "Return")]])
        self.assertEqual(reader.worker.asked[-1]["texto"], "the cure")
        reader.worker.use = {"hecho": "escrito"}
        renamed = dict(PAGE[1], n="Buscar")
        reader.items["a5"] = renamed
        reader.use("a5", "Buscar", texto="the cure", intro=True)
        with self.assertRaisesRegex(AppError, "envia=true"):
            reader.use("a11", "Escribe un mensaje", texto="hola", intro=True)
        self.assertEqual(reader.use("a11", "Escribe un mensaje", texto="hola")["hecho"], "escrito",
                         "escribir sin Enter no envía nada")
        data = {"ref": "a11", "que": "Escribe un mensaje", "texto": "hola", "intro": True, "envia": True}
        self.assertEqual(hook.decide(USE, data)[0], hook.ASK)
        self.assertEqual(hook.decide(USE, {**data, "que": "Buscar"})[0], hook.ALLOW)

    def test_what_ui_automation_cannot_do_is_done_by_hand(self):
        reader, desk = apps(use={"hecho": "enfocado"})
        reader.read("spotify")
        with mock.patch.object(Apps, "by_hand") as by_hand:
            self.assertEqual(reader.use("a11", "Escribe un mensaje", texto="hola")["hecho"], "escrito")
        by_hand.assert_called_once()
        self.assertEqual(by_hand.call_args[0][1], "hola")

    def test_errors_from_windows_are_explained(self):
        for answer, message in (({"error": "cambio"}, "cambió"), ({"error": "nombre", "ahora": "Pausar"}, "Pausar"),
                                ({"error": "clave"}, "contraseña"), ({"error": "fallo", "detalle": "x"}, "pantalla")):
            reader, _ = apps(use=answer)
            reader.read("spotify")
            with self.subTest(answer), self.assertRaisesRegex(AppError, message):
                reader.use("a4", "Reproducir Be Yourself")

    def test_the_permission_card_says_what_happens(self):
        self.assertEqual(policy.describe(USE, {"que": "Enviar", "envia": True})[0], "Pulsar «Enviar»")
        title, detail = policy.describe(USE, {"que": "Mensaje", "texto": "hola", "intro": True})
        self.assertEqual(title, "Escribir en «Mensaje»")
        self.assertIn("Enter", detail)


class WorkerTests(unittest.TestCase):
    def test_one_line_per_request_and_a_hung_process_is_replaced(self):
        class Process:
            def __init__(self, lines):
                self.stdin, self.stdout, self.killed = io.BytesIO(), iter(lines), False

            def poll(self):
                return None

            def kill(self):
                self.killed = True
        made = []

        def start():
            made.append(Process([json.dumps({"lectura": "x", "elementos": []}).encode() + b"\n"]))
            return made[-1]
        worker = apps_windows.Worker(start)
        self.assertEqual(worker.ask({"op": "leer"})["lectura"], "x")
        self.assertEqual(json.loads(made[0].stdin.getvalue()), {"op": "leer"})
        with self.assertRaisesRegex(AppError, "no contestó"):
            worker.ask({"op": "leer"}, timeout=0.2)
        self.assertTrue(made[0].killed)
        worker.ask({"op": "leer"})
        self.assertEqual(len(made), 2, "otro PowerShell para la siguiente")


class ConnectorTests(unittest.TestCase):
    def test_the_tools_exist_with_an_app_reader(self):
        import asyncio

        from torvis import pantalla_mcp
        reader, _ = apps()
        server = pantalla_mcp.build(control=True, screen=object(), apps=reader)
        names = {tool.name for tool in asyncio.run(server.list_tools())}
        self.assertLessEqual({"leer_app", "usar_app"}, names)
        names = {tool.name for tool in asyncio.run(pantalla_mcp.build(control=False, screen=object(),
                                                                      apps=reader).list_tools())}
        self.assertIn("leer_app", names)
        self.assertNotIn("usar_app", names, "sin control, solo leer")


if __name__ == "__main__":
    unittest.main()
