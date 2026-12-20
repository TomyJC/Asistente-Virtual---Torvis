"""La ventana de Torvis: Qt Quick (QML) y un icono en la bandeja.

Habla con Torvis solo por el socket de eventos (torvis.events): una conexión
que recibe el estado y, por cada orden del usuario (aprobar, escribir,
pausar…), una petición aparte. Torvis la acepta porque fue él quien arrancó
este proceso (interfaz.Launcher); otra copia no puede aprobar nada.

Si Torvis se cierra, la ventana también: la siguiente la abre el nuevo Torvis.
"""
import argparse
import json
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import events
from .estado import Estado, tr, translations

HERE = Path(__file__).resolve().parent
ICON = HERE.parent / "robot" / "torvis-logo.png"


class Puente(QObject):
    """El estado para QML y las acciones del usuario."""

    changed = Signal()
    show_requested = Signal()
    notice = Signal(str)
    _incoming = Signal(str)      # del hilo lector al hilo de Qt
    _lost = Signal()

    def __init__(self, socket_path=None, request=events.request):
        super().__init__()
        self.path = socket_path
        self.request = request
        self.estado = Estado()
        self.table = translations()
        self._incoming.connect(self._on_line)
        self._lost.connect(self._on_lost)

    # --- conexión

    def start(self):
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            events.subscribe(self._incoming.emit, self.path)
        except OSError:
            pass
        self._lost.emit()

    @Slot(str)
    def _on_line(self, line):
        try:
            event = json.loads(line)
        except ValueError:
            return
        if event.get("event") == "show_interface":
            self.show_requested.emit()
            return
        had_approval = self.estado.approval is not None
        if self.estado.apply(event):
            self.changed.emit()
        if self.estado.approval is not None and not had_approval:
            self.show_requested.emit()

    @Slot()
    def _on_lost(self):
        self.estado.disconnected()
        self.changed.emit()
        QApplication.quit()

    def _send(self, payload):
        """Una petición en otro hilo: la ventana no se congela si Torvis tarda."""
        def work():
            try:
                reply = self.request(payload, self.path)
            except OSError:
                reply = {"ok": False, "error": self.tr("chat.ask_offline")}
            if not reply.get("ok") and reply.get("error"):
                self.notice.emit(str(reply["error"]))
        threading.Thread(target=work, daemon=True).start()

    # --- propiedades para QML

    @Property(str, notify=changed)
    def state(self):
        return self.estado.shown

    @Property(bool, notify=changed)
    def connected(self):
        return self.estado.connected

    @Property(bool, notify=changed)
    def paused(self):
        return self.estado.paused

    @Property(bool, notify=changed)
    def busy(self):
        return self.estado.busy

    @Property(bool, notify=changed)
    def canAsk(self):
        return self.estado.can_ask

    @Property("QVariantList", notify=changed)
    def turns(self):
        return list(self.estado.turns)

    @Property("QVariant", notify=changed)
    def approval(self):
        return self.estado.approval

    # --- acciones

    @Slot(str, result=str)
    def tr(self, key):
        return tr(self.table, key)

    @Slot(bool)
    def answer(self, yes):
        approval = self.estado.approval
        if approval:
            self._send({"cmd": "approve", "id": approval["id"], "answer": bool(yes)})

    @Slot(str, result=bool)
    def ask(self, text):
        text = text.strip()
        if not text or not self.estado.can_ask:
            return False
        self._send({"cmd": "ask", "text": text})
        return True

    @Slot()
    def togglePause(self):
        self._send({"cmd": "toggle_pause"})

    @Slot()
    def interrupt(self):
        self._send({"cmd": "interrupt"})

    @Slot()
    def newConversation(self):
        self._send({"cmd": "reset_conversation"})


def tray(app, puente, window):
    """Icono en la bandeja si el escritorio la tiene (GNOME, solo con una
    extensión de AppIndicator). Sin bandeja, la ventana se reabre con
    «torvis --interfaz» o desde el menú de aplicaciones."""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    icon = QSystemTrayIcon(QIcon(str(ICON)), app)
    menu = QMenu()
    menu.addAction(puente.tr("action.expand"), window.show)
    pause = menu.addAction(puente.tr("action.pause"), puente.togglePause)
    menu.addAction(puente.tr("action.interrupt"), puente.interrupt)

    def refresh():
        pause.setText(puente.tr("action.resume" if puente.paused else "action.pause"))
        icon.setToolTip("Torvis · " + puente.tr("state." + puente.state))
    puente.changed.connect(refresh)
    refresh()
    icon.setContextMenu(menu)
    icon.activated.connect(lambda reason: window.setVisible(not window.isVisible())
                           if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    icon.show()
    return icon


def main(argv=None):
    parser = argparse.ArgumentParser(prog="torvis.interfaz", description="La ventana de Torvis.")
    parser.add_argument("--oculta", action="store_true", help="Arrancar solo en la bandeja")
    # Para probar la ventana contra un Torvis de pruebas. Conectarse a otro
    # socket no da permisos: aprobar depende de quién arrancó este proceso.
    parser.add_argument("--socket", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    if not os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        QQuickStyle.setStyle("Fusion")     # sigue la paleta (clara u oscura) del sistema
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Torvis")
    app.setDesktopFileName("torvis")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setQuitOnLastWindowClosed(False)

    puente = Puente(args.socket)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("torvis", puente)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    window = engine.rootObjects()[0]
    icon = tray(app, puente, window)
    if icon is None:
        # Sin bandeja, cerrar la ventana la oculta igualmente: Torvis sigue.
        app.setQuitOnLastWindowClosed(False)

    def show():
        window.show()
        window.raise_()
        window.requestActivate()
    puente.show_requested.connect(show)
    puente.start()
    if not args.oculta or icon is None:
        QTimer.singleShot(0, show)
    result = app.exec()
    del engine      # la ventana antes que el puente: si no, QML lo lee ya borrado
    return result
