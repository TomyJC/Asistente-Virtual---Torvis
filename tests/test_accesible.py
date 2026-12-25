"""La ventana, para cualquiera: que quepa, que se lea y que se llegue a todo con el teclado."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from torvis import admin, cli, config, mcp_propios, sistema
from torvis.interfaz import accesible, ajustes, ia
from torvis.motores import modelos

SRC = Path(__file__).resolve().parents[1] / "src"
QML = SRC / "torvis/interfaz/qml"


class SizeTests(unittest.TestCase):
    def test_the_window_fits_a_laptop_with_zoom(self):
        for area in ((1280, 672), (1097, 578), (911, 464), (1920, 1040)):       # 1080p al 150, 175 y 1366×768 al 150 %
            width, height = accesible.cabe(area)
            self.assertLessEqual((width, height), (area[0], area[1]))
            self.assertLessEqual(height + accesible.FRAME[1], area[1], area)
        self.assertEqual(accesible.cabe((1920, 1040)), accesible.BASE)
        self.assertGreater(accesible.cabe((1920, 1040), 1.3), accesible.BASE)

    def test_the_text_size_is_the_chosen_one_or_the_systems(self):
        self.assertEqual(accesible.escala("130", 2.0), 1.3)
        self.assertEqual(accesible.escala("auto", 1.25), 1.25)
        self.assertEqual((accesible.escala("auto", 0.5), accesible.escala("auto", 9)), (1.0, 2.0))
        self.assertEqual(accesible.escala(None, 1.0), 1.0)

    @unittest.skipIf(sistema.WINDOWS, "Escritorios de Linux")
    def test_each_desktop_is_asked_its_own_way(self):
        def size(desktop, answer):
            asked = []
            found = accesible.del_sistema({"XDG_CURRENT_DESKTOP": desktop}, lambda *c: asked.append(c) or answer)
            return found, asked[0]
        self.assertEqual(size("ubuntu:GNOME", "1.25")[0], 1.25)
        self.assertIn("org.cinnamon.desktop.interface", size("X-Cinnamon", "1.5")[1])
        found, asked = size("KDE", "Noto Sans,13,-1,5,400")
        self.assertEqual((found, asked[0]), (1.3, "kreadconfig6"))
        for desktop in ("KDE", "GNOME", ""):        # sin el programa o con una respuesta rara, la de serie
            self.assertEqual(size(desktop, "")[0], 1.0)
            self.assertEqual(size(desktop, "x,y")[0], 1.0)

    def test_the_setting_applies_at_once(self):
        self.assertEqual(config.BY_KEY["desktop.letra"].choices, ajustes.LETRA)
        self.assertTrue(ajustes.al_momento("desktop.letra"))


class TerminalButtonTests(unittest.TestCase):
    """«Abrir la terminal»: nadie copia y pega órdenes, y el botón no sirve para otra cosa."""

    def test_only_the_orders_the_window_shows(self):
        self.assertEqual(ia.para_terminal("torvis --conectar spotify"), ["spotify"])
        self.assertEqual(ia.para_terminal("torvis md login"), ["moodle"])
        self.assertEqual(ia.para_terminal("torvis --mcp-secreto notas CLAVE"), ["mcp", "notas", "CLAVE"])
        for other in ("rm -r x", "torvis --set name x", "torvis --conectar google", ""):
            self.assertIsNone(ia.para_terminal(other), other)

    def test_the_list_is_closed_here_too(self):
        self.assertEqual(cli.terminal_order(["spotify"]), ["--conectar", "spotify"])
        self.assertEqual(cli.terminal_order(["moodle"]), ["md", "login"])
        entry = {"id": "notas", "tipo": "local"}
        with mock.patch.object(mcp_propios, "find", lambda name: entry if name == "notas" else None), \
                mock.patch.object(mcp_propios, "secret_names", return_value=["CLAVE"]):
            self.assertEqual(cli.terminal_order(["mcp", "notas", "CLAVE"]), ["--mcp-secreto", "notas", "CLAVE"])
            self.assertIsNone(cli.terminal_order(["mcp", "notas", "--set"]))
            self.assertIsNone(cli.terminal_order(["mcp", "otro", "CLAVE"]))
        for bad in (["--set"], ["spotify", "x"], ["md"], []):
            self.assertIsNone(cli.terminal_order(bad))

    def run_it(self, what, tty=False, panel=True, claude=False, main=None):
        said, opened = [], []
        with mock.patch.object(mcp_propios, "from_claude", return_value=claude), \
                mock.patch.object(mcp_propios, "from_panel", return_value=panel), \
                mock.patch.object(sistema, "is_terminal", return_value=tty), \
                mock.patch.object(sistema, "set_console_title"), \
                mock.patch.object(cli.config, "resolve", return_value=({"admin_terminal": "auto"}, None)), \
                mock.patch.object(modelos, "in_terminal", lambda args, title, *_: opened.append((args, title))), \
                mock.patch.object(cli, "print_json", said.append), mock.patch.object(cli, "echo", said.append), \
                mock.patch.object(cli, "main", main or mock.Mock(return_value=0)), \
                mock.patch("builtins.input", return_value=""):
            return cli.run_in_terminal(what), said, opened

    def test_from_the_window_it_opens_a_terminal(self):
        code, said, opened = self.run_it(["spotify"])
        self.assertEqual((code, said), (0, [{"ok": True}]))
        self.assertEqual(opened, [(["--en-terminal", "spotify"], modelos.TITLE)])   # la pantalla no la captura

    def test_not_for_claude_nor_for_anyone_else(self):
        for options in ({"claude": True}, {"panel": False}, {"claude": True, "tty": True}):
            code, said, opened = self.run_it(["spotify"], **options)
            self.assertEqual((code, said[0]["ok"], opened), (1, False, []), options)

    def test_in_the_terminal_it_runs_and_a_failure_can_be_read(self):
        order = mock.Mock(side_effect=SystemExit("No instalé nada."))
        code, said, opened = self.run_it(["spotify"], tty=True, main=order)
        order.assert_called_once_with(["--conectar", "spotify"])
        self.assertEqual((code, said, opened), (1, ["No instalé nada."], []))

    def test_every_new_terminal_gets_separate_arguments(self):
        for name in ("xfce4-terminal", "mate-terminal", "qterminal", "lxterminal", "terminator", "cosmic-term"):
            argv = admin.TERMINALS[name](["/bin/x", "con espacio"])
            self.assertEqual((argv[0], argv[-2:]), (name, ["/bin/x", "con espacio"]))


WINDOW = r"""
import json, os, subprocess, sys
from pathlib import Path
from PySide6.QtCore import QRect, QRectF, Qt, QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from torvis.interfaz import ventana as v
app = QApplication([])
config = {"panel.bienvenida": True, "motor.tipo": "claude", "model": "sonnet"}
calls = []
def run(argv, **_):
    calls.append(argv[4:])
    return subprocess.CompletedProcess(argv, 0, json.dumps(config if argv[4] == "--get-config" else {"ok": True}), "")
sent = []
puente = v.Puente(request=lambda payload, path: sent.append(payload) or {"ok": True})
page = v.Ajustes(puente, run=run)
page.text_scale = float(sys.argv[3])
chat = v.Conversacion(puente, page.torvis)
integ = v.Integraciones(page)
welcome = v.Bienvenida(page, integ)      # con su nombre: si no, Python la borra y QML la pierde
engine = QQmlApplicationEngine()
for name, item in dict(torvis=puente, ajustes=page, integraciones=integ, bienvenida=welcome, conversacion=chat).items():
    engine.rootContext().setContextProperty(name, item)
engine.load(QUrl.fromLocalFile(str(Path(v.HERE) / "qml/Main.qml")))
window = engine.rootObjects()[0]
window.show(); window.resize(int(sys.argv[1]), int(sys.argv[2]))
page.cargar()
QTest.qWait(400)
puente._on_line(json.dumps({"event": "snapshot", "state": "listening"}))

def walk(item):
    for child in item.childItems():
        if child.isVisible():
            yield child
            yield from walk(child)
def buttons():
    return {str(i.property("text")): i for i in walk(window.contentItem()) if i.inherits("QQuickButton")}
def box(item):
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
out = {}
puente._on_line(json.dumps({"event": "approval", "id": "1", "tool": "Bash", "summary": "Borrar todo. " * 80,
                            "detail": "rm x\n" * 60}))
exact = window.findChild(v.QObject, "operacion")
whole = lambda: "Borrar todo. " * 80 in exact.property("contentItem").childItems()[0].property("text")
for _ in range(100):        # hasta que esté dibujada: en un equipo lento tarda más
    if whole():
        break
    QTest.qWait(50)
QTest.qWait(100)
out["entero"] = whole()
found = buttons()
out["aprobar"] = all(box(found[puente.tr(k)]).bottom() <= window.height() for k in ("approval.yes", "approval.no"))
bar = next(i for i in walk(exact) if i.inherits("QQuickScrollBar"))
out["tapado"] = box(exact.property("contentItem").childItems()[0]).right() > box(bar).left()
puente._on_line(json.dumps({"event": "approval_done", "id": "1"}))
window.setProperty("tab", "settings")
QTest.qWait(150)
settings = next(i for i in walk(window.contentItem()) if i.metaObject().className().startswith("Ajustes_"))
settings.setProperty("section", "listen")
QTest.qWait(200)
window.requestActivate()
hidden, seen = [], 0
for _ in range(40):
    QTest.keyClick(window, Qt.Key.Key_Tab)
    QTest.qWait(5)
    item, view = window.activeFocusItem(), None
    parent = item.parentItem() if item else None
    while parent is not None and view is None:
        view = parent if parent.inherits("QQuickFlickable") else None
        parent = parent.parentItem()
    if view is not None:
        seen += 1
        if not box(view).adjusted(0, -2, 0, 2).contains(box(item)):
            hidden.append([item.metaObject().className(), str(box(item)), str(box(view))])
out["vistos"], out["ocultos"] = seen, hidden
# La clave a medio pegar sigue ahí tras ir a copiarla al navegador y volver.
settings.setProperty("section", "agent")
page.conectar("groq")
QTest.qWait(150)
field = next(i for i in walk(settings) if i.inherits("QQuickTextField")
             and "clave" in i.property("placeholderText").lower())
field.setProperty("text", "gsk_mitad")
page.seen = -10.0
before = calls.count(["--get-config"])
page.alVolver()
QTest.qWait(400)
out["releida"] = calls.count(["--get-config"]) > before
out["clave"] = field.isVisible() and field.property("text")
page.cancelarClave()
stop = buttons().get(puente.tr("service.stop"))
if stop is not None:        # en la más baja deja su sitio a la página; sigue en la bandeja
    stop.click()
    QTest.qWait(50)
    out["detener"] = stop.property("text") == puente.tr("window.stop_sure") and ["stop"] not in calls
print(json.dumps(out)); sys.stdout.flush(); os._exit(0)
"""


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "sin PySide6")
class WindowTests(unittest.TestCase):
    """La ventana de verdad, en el tamaño más pequeño y con la letra grande."""

    def look(self, width, height, scale):
        with tempfile.TemporaryDirectory() as home:
            # En Windows, sin pantalla Qt no tiene letras y nada mide lo que debe.
            screen = "windows" if sistema.WINDOWS else "offscreen"
            env = {**os.environ, "LANG": "es_ES.UTF-8", "LC_ALL": "es_ES.UTF-8",
                   "QT_QPA_PLATFORM": screen, "QT_QUICK_BACKEND": "software", "HOME": home,
                   "XDG_RUNTIME_DIR": home, "PYTHONPATH": str(SRC), "QT_QUICK_CONTROLS_STYLE": "Fusion",
                   "PYTHONIOENCODING": "utf-8"}
            done = subprocess.run([sys.executable, "-c", WINDOW, str(width), str(height), str(scale)], env=env,
                                  capture_output=True, text=True, encoding="utf-8", timeout=60)
        errors = "\n".join(line for line in done.stderr.splitlines() if ".qml:" not in line)
        self.assertTrue(done.stdout.strip(), errors)
        return json.loads(done.stdout)

    def test_everything_is_within_reach(self):
        for size in ((340, 360, 1), (380, 440, 1.5), (760, 614, 1)):
            with self.subTest(size=size):
                out = self.look(*size)
                self.assertTrue(out["aprobar"], "«Sí» y «No» siempre a la vista, por larga que sea la pregunta")
                self.assertTrue(out["entero"], "lo recortado se lee entero debajo")
                self.assertFalse(out["tapado"], "la barra no tapa el final de las líneas")
                self.assertGreater(out["vistos"], 5)
                self.assertEqual(out["ocultos"], [], "con Tab, lo enfocado se ve")
                self.assertEqual((out["releida"], out["clave"]), (True, "gsk_mitad"))
                self.assertEqual(out.get("detener"), True if size == (760, 614, 1) else None,
                                 "«Detener» pide un segundo toque")

    def test_closing_it_says_once_that_torvis_goes_on(self):
        from torvis.interfaz.ventana import avisar_cerrada
        puente, icon = mock.Mock(tr=lambda key: key), mock.Mock()
        with tempfile.TemporaryDirectory() as home:
            mark = Path(home) / "torvis" / "ventana-cerrada"
            self.assertTrue(avisar_cerrada(puente, icon, mark))
            self.assertFalse(avisar_cerrada(puente, icon, mark))
        icon.showMessage.assert_called_once_with("Torvis", "window.still_running")


class WindowsOnlyTests(unittest.TestCase):
    def test_what_only_exists_on_linux_is_not_offered_there(self):
        self.assertIn('AjusteLista { visible: !ajustes.windows; key: "admin.terminal"',
                      (QML / "AjustesAsistente.qml").read_text("utf-8"))
        self.assertIn('AjusteSiNo { visible: !ajustes.windows; key: "audio.echo_cancel"',
                      (QML / "AjustesEscucha.qml").read_text("utf-8"))

    def test_no_text_has_a_fixed_size(self):
        """Todo pasa por Tema.px: si no, la letra grande del sistema lo deja pequeño."""
        for path in QML.glob("*.qml"):
            for line in path.read_text("utf-8").splitlines():
                if "pixelSize:" in line:
                    self.assertIn("pixelSize: Tema.px(", line, path.name)


if __name__ == "__main__":
    unittest.main()
