"""La ventana de Torvis: Qt Quick (QML) y un icono en la bandeja.

Habla con Torvis solo por el socket de eventos (torvis.events): una conexión
que recibe el estado y, por cada orden del usuario (aprobar, escribir,
pausar…), una petición aparte. Torvis la acepta porque fue él quien arrancó
este proceso (interfaz.Launcher); otra copia no puede aprobar nada.

Si Torvis se cierra, la ventana también: la siguiente la abre el nuevo Torvis.
"""
import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Property, QAbstractListModel, QModelIndex, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import canal, events, sistema
from . import accesible, mensajes
from .bienvenida import Bienvenida
from .estado import Estado, tr, translations
from .integraciones import Integraciones
from .preferencias import Ajustes

HERE = Path(__file__).resolve().parent
ROBOT = HERE.parent / "robot"
ICON = ROBOT / "torvis-logo.png"


class Puente(QObject):
    """El estado para QML y las acciones del usuario."""

    changed = Signal()
    show_requested = Signal()
    approval_asked = Signal()
    level_changed = Signal()
    notice = Signal(str)
    balloon = Signal(str)        # un aviso fuera de la ventana (en Linux los da notify-send)
    engine_changed = Signal()
    tried = Signal(str, bool)    # lo que oyó en la bienvenida, y si empezaba por «Torvis»
    enrolled = Signal()          # terminó de grabar la huella de voz
    finished = Signal()          # una orden terminó: ya está en el historial
    askFailed = Signal(str)      # el texto que Torvis no aceptó
    hidden = Signal()            # el usuario cerró la ventana: Torvis sigue
    _refused = Signal(object)
    _incoming = Signal(str)      # del hilo lector al hilo de Qt
    _lost = Signal()

    def __init__(self, socket_path=None, request=events.request, canal=None):
        super().__init__()
        self.path = socket_path
        self.canal = canal       # canal.Window, donde Torvis no reconoce quién llama por el socket
        self.request = canal.request if canal else request
        self.estado = Estado()
        self.table = translations()
        self.contract = json.loads((ROBOT / "robot.json").read_text(encoding="utf-8"))
        self.previous = ""       # la última respuesta de otra sesión
        self._refused.connect(self._on_refused)
        self._incoming.connect(self._on_line)
        self._lost.connect(self._on_lost)

    # --- conexión

    def start(self):
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            (self.canal or events).subscribe(self._incoming.emit, self.path)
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
        if event.get("event") == "notice":
            self.balloon.emit(str(event.get("text") or ""))
            return
        if event.get("event") == "level":
            # Once por segundo: solo repinta el medidor.
            self.estado.level = (float(event.get("rms") or 0), float(event.get("threshold") or 0))
            self.level_changed.emit()
            return
        if event.get("event") == "tried":
            self.tried.emit(str(event.get("text") or ""), event.get("named") is True)
            return
        if event.get("event") == "engine":
            # El cambio de IA pedido en Ajustes acabó, bien o mal.
            self.notice.emit(tr(self.table, "window.ai_changed", name=event.get("name") or "") if event.get("ok")
                             else str(event.get("error") or self.tr("notify.failed")))
            self.engine_changed.emit()
            return
        if event.get("event") == "session_reset":
            self.notice.emit(self.tr("chat.reset_done") if event.get("ok") else str(event.get("error") or ""))
        had_approval, before = self.estado.approval is not None, self.estado.state
        if self.estado.apply(event):
            self.changed.emit()
            self.level_changed.emit()
        if self.estado.state == "listening" and before in ("speaking", "thinking", "approval"):
            self.finished.emit()
        if before == "enrolling" and self.estado.state != before:
            self.enrolled.emit()
        if self.estado.approval is not None and not had_approval:
            self.approval_asked.emit()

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
            if not reply.get("ok"):
                self._refused.emit(payload)
        threading.Thread(target=work, daemon=True).start()

    @Slot(object)
    def _on_refused(self, payload):
        if payload["cmd"] == "ask":
            self.askFailed.emit(payload["text"])
        elif payload["cmd"] == "reset_conversation":
            self.estado.reset_pending = False
            self.changed.emit()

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

    @Property(bool, notify=changed)
    def resetPending(self):
        return self.estado.reset_pending

    @Property("QVariant", notify=changed)
    def approval(self):
        return self.estado.approval

    @Property(bool, notify=changed)
    def conversation(self):
        return self.estado.conversation

    @Property(bool, notify=changed)
    def wake(self):
        return self.estado.wake

    @Property("QVariantList", notify=changed)
    def tasks(self):
        return self.estado.tasks

    @Property(str, notify=changed)
    def order(self):
        return self.estado.order

    @Property(str, notify=changed)
    def error(self):
        return self.estado.error

    @Property(str, notify=changed)
    def microphone(self):
        return self.estado.microphone

    @Property("QVariant", notify=changed)
    def day(self):
        return self.estado.day

    @Property("QVariant", notify=changed)
    def listening(self):
        return self.estado.listening

    @Property(str, notify=changed)
    def lastAnswer(self):
        return self.estado.last_answer or self.previous

    @Property(float, notify=level_changed)
    def rms(self):
        return self.estado.level[0]

    @Property(float, notify=level_changed)
    def threshold(self):
        return self.estado.level[1]

    @Property("QVariant", constant=True)
    def robot(self):
        return self.contract["states"]

    @Property("QVariantList", constant=True)
    def frames(self):
        return self.contract["frames"]

    @Property(str, constant=True)
    def mono(self):
        """La letra de ancho fijo del sistema: en Windows no hay ninguna que se llame «monospace»."""
        return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()

    @Property(str, constant=True)
    def robotDir(self):
        return QUrl.fromLocalFile(str(ROBOT)).toString()

    # --- acciones

    @Slot(str)
    def listen(self, action):
        self._send({"cmd": "listen", "action": action})

    @Slot(int)
    def cancelTask(self, number):
        self._send({"cmd": "cancel_task", "id": number})

    @Slot(str, result=str)
    def tr(self, key):
        return tr(self.table, key)

    def text(self, key, **values):
        return tr(self.table, key, **values)

    @Slot(bool)
    def enroll(self, add):
        """Grabar la huella de voz: nueva, o añadirla desde otro sitio."""
        self._send({"cmd": "enroll", "mode": "add" if add else "new"})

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
    def cerrada(self):
        self.hidden.emit()

    @Slot()
    def togglePause(self):
        self._send({"cmd": "toggle_pause"})

    @Slot()
    def interrupt(self):
        self._send({"cmd": "interrupt"})

    @Slot()
    def newConversation(self):
        self.estado.reset_pending = True
        self.changed.emit()
        self._send({"cmd": "reset_conversation"})


class Flotante(QObject):
    """Lo que necesita el aviso flotante (Flotante.qml) y QML no sabe."""

    changed = Signal()
    aviso = Signal(str)

    def __init__(self, puente, window, show, platform=None):
        super().__init__()
        self.puente, self.window, self.show = puente, window, show
        # En Wayland una aplicación no elige dónde sale su ventana: allí no se usa.
        self.able = (platform or QGuiApplication.platformName()) in ("windows", "xcb", "offscreen")
        self.said = None         # el turno que ya estaba al empezar a oír otro
        puente.changed.connect(self._heard)
        puente.changed.connect(self.changed)
        window.activeChanged.connect(self.changed)

    def _heard(self):
        if self.puente.state == "hearing":
            self.said = next(iter(self.puente.estado.turns[-1:]), None)

    @Property(bool, constant=True)
    def puede(self):
        return self.able

    @Property(bool, notify=changed)
    def tapado(self):
        """Con la ventana de Torvis delante ya se ve todo en ella."""
        return self.window.isActive()

    @Property(str, notify=changed)
    def texto(self):
        """Lo que contesta, por el final; mientras no contesta, lo que oyó."""
        turns = self.puente.estado.turns
        # Mientras transcribe, el último turno aún es el anterior: esa respuesta ya no viene a cuento.
        if not turns or self.puente.state == "hearing" or self.puente.state == "thinking" and turns[-1] is self.said:
            return ""
        answer = " ".join((turns[-1]["error"] or turns[-1]["respuesta"]).split())
        if not answer:
            return f"«{turns[-1]['orden']}»" if turns[-1]["orden"] else ""
        return answer if len(answer) <= 150 else "…" + answer[-150:].split(" ", 1)[-1]

    @Slot(QObject)
    def colocar(self, pill):
        """Abajo y en el centro de la pantalla donde está el ratón."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        pill.setX(area.x() + (area.width() - pill.width()) // 2)
        pill.setY(area.y() + area.height() - pill.height() - 24)

    @Slot()
    def abrir(self):
        self.show()


class Filas(QAbstractListModel):
    """El historial como lista que solo cambia donde cambia: al llegar una
    respuesta o pedir más, la vista no pierde su sitio."""

    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=None):
        return len(self.rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        return self.rows[index.row()] if index.isValid() and role == Qt.ItemDataRole.UserRole else None

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole: b"fila"}

    def update(self, rows):
        old, new = [json.dumps(row) for row in self.rows], [json.dumps(row) for row in rows]
        for op, a, b, c, d in reversed(difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()):
            if op in ("delete", "replace"):
                self.beginRemoveRows(QModelIndex(), a, b - 1)
                del self.rows[a:b]
                self.endRemoveRows()
            if op in ("insert", "replace"):
                self.beginInsertRows(QModelIndex(), a, a + d - c - 1)
                self.rows[a:a] = rows[c:d]
                self.endInsertRows()


class Conversacion(QObject):
    """Lo que se dice ahora y el historial que guarda Torvis."""

    changed = Signal()
    now_changed = Signal()
    _loaded = Signal(object)

    def __init__(self, puente, torvis):
        super().__init__()
        self.puente = puente
        self.torvis = torvis        # la orden «torvis …» que responde en JSON
        self.entries = []
        self.failed = False
        self.search = ""
        self.shown = mensajes.PAGE
        self.hidden = 0
        self.current = []
        self.model = Filas()
        self._loaded.connect(self._on_loaded)
        puente.changed.connect(self._refresh)
        puente.finished.connect(self.recargar)

    @Slot()
    def recargar(self):
        threading.Thread(target=lambda: self._loaded.emit(self.torvis("--history", str(mensajes.HISTORY))),
                         daemon=True).start()

    @Slot(object)
    def _on_loaded(self, reply):
        self.failed = not isinstance(reply, list)
        if not self.failed:
            self.entries = [e for e in reply if isinstance(e, dict)]
            answers = [e["torvis"] for e in self.entries if e.get("torvis")]
            self.puente.previous = " ".join(str(answers[-1]).split()) if answers else ""
            self.puente.changed.emit()
        self._refresh()

    def _refresh(self):
        estado, tr = self.puente.estado, self.puente.tr
        current = mensajes.now(estado, tr)
        if current != self.current:
            self.current = current
            self.now_changed.emit()
        rows, self.hidden = mensajes.history(self.entries, estado, tr, self.search, self.shown)
        if rows != self.model.rows:
            self.model.update(rows)
        self.changed.emit()

    @Property("QVariantList", notify=now_changed)
    def ahora(self):
        return self.current

    @Property(QObject, constant=True)
    def historial(self):
        return self.model

    @Property(int, notify=changed)
    def ocultas(self):
        return self.hidden

    @Property(str, notify=changed)
    def aviso(self):
        """Lo que se dice cuando no hay historial que enseñar."""
        if self.failed:
            return self.puente.tr("history.failed")
        if self.model.rows or self.current and not self.search:
            return ""
        return self.puente.tr("history.no_results" if self.search else "history.empty")

    @Slot(str)
    def buscar(self, text):
        self.search = text.strip()
        self._refresh()

    @Slot()
    def mostrarMas(self):
        self.shown += mensajes.PAGE
        self._refresh()

    @Slot(str, bool, result="QVariantList")
    def partes(self, text, dark):
        return mensajes.parts(text, dark)

    @Slot(str, result="QVariantList")
    def cortos(self, text):
        return mensajes.inline_code(text)

    @Slot(str)
    def copiar(self, text):
        QGuiApplication.clipboard().setText(text)


def encajar(window, scale=1.0, screen=None):
    """La ventana, tan grande como quepa en su pantalla y centrada donde el escritorio lo permite."""
    screen = screen or window.screen()
    area = screen.availableGeometry()
    # Wayland no dice cuánto ocupa el panel del escritorio: se le deja sitio.
    panel = accesible.PANEL if area == screen.geometry() else 0
    width, height = accesible.cabe((area.width(), area.height() - panel), scale)
    window.setMinimumWidth(min(window.minimumWidth(), width))
    window.setMinimumHeight(min(window.minimumHeight(), height))
    window.resize(width, height)
    window.setPosition(area.x() + (area.width() - width) // 2,
                       area.y() + max(accesible.FRAME[1] // 2, (area.height() - panel - height) // 2))


def avisar_cerrada(puente, icon, mark, run=subprocess.Popen):
    """La primera vez que se cierra la ventana: que se sepa que Torvis sigue escuchando y cómo volver o apagarlo."""
    if mark.exists():
        return False
    try:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.touch()
    except OSError:
        return False        # sin poder apuntarlo, saldría cada vez
    text = puente.tr("window.still_running" if icon is not None else "window.still_running_menu")
    if icon is not None:
        icon.showMessage("Torvis", text)
    elif shutil.which("notify-send"):
        run(["notify-send", "--app-name=Torvis", "Torvis", text], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def tray(app, puente, window, stop=None):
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
    if stop:
        menu.addSeparator()
        menu.addAction(puente.tr("window.stop"), stop)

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
    parser.add_argument("--config", type=Path, help="El config.toml del Torvis que abre la ventana")
    parser.add_argument("--socket", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--canal", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    private = canal.Window.standard() if args.canal else None

    if not os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        QQuickStyle.setStyle("Fusion")     # sigue la paleta (clara u oscura) del sistema
    # El selector de archivos del escritorio, por su portal. Sin esto, PySide
    # solo trae el genérico de Qt, sin traducir.
    if sys.platform == "linux":
        os.environ.setdefault("QT_QPA_PLATFORMTHEME", "xdgdesktopportal")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Torvis")
    app.setDesktopFileName("torvis")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setQuitOnLastWindowClosed(False)

    puente = Puente(args.socket, canal=private)
    engine = QQmlApplicationEngine()
    ajustes = Ajustes(puente, args.config)
    conversacion = Conversacion(puente, ajustes.torvis)
    integraciones = Integraciones(ajustes)
    bienvenida = Bienvenida(ajustes, integraciones)
    engine.rootContext().setContextProperty("torvis", puente)
    engine.rootContext().setContextProperty("ajustes", ajustes)
    engine.rootContext().setContextProperty("integraciones", integraciones)
    engine.rootContext().setContextProperty("bienvenida", bienvenida)
    engine.rootContext().setContextProperty("conversacion", conversacion)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    window = engine.rootObjects()[0]
    icon = tray(app, puente, window, ajustes.detenerTorvis)
    encajar(window, ajustes.letra)
    puente.hidden.connect(lambda: avisar_cerrada(puente, icon, sistema.state_home() / "torvis" / "ventana-cerrada"))
    if icon is None:
        # Sin bandeja, cerrar la ventana la oculta igualmente: Torvis sigue.
        app.setQuitOnLastWindowClosed(False)

    def show():
        window.show()
        window.raise_()
        window.requestActivate()

    def show_in_front():
        sistema.take_focus()        # al terminar el instalador, se quedaba detrás de la carpeta de descargas
        show()
    puente.show_requested.connect(show_in_front)
    flotante = Flotante(puente, window, show)
    engine.rootContext().setContextProperty("flotante", flotante)
    if flotante.able:
        engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Flotante.qml")))
    pill = engine.rootObjects()[-1] if len(engine.rootObjects()) > 1 else None

    def balloon(text):
        if pill is not None and ajustes.flotante:
            flotante.aviso.emit(text)
        elif icon is not None:
            icon.showMessage("Torvis", text)
    puente.balloon.connect(balloon)

    def approval_wanted():
        # La pregunta sale en el aviso flotante; sin él, la ventana se pone delante.
        if pill is None or not pill.property("wanted"):
            show()
    puente.approval_asked.connect(approval_wanted)
    bienvenida.first_time.connect(show_in_front)     # la primera vez, aunque arranque en la bandeja
    window.visibleChanged.connect(bienvenida.ventana)
    if private:
        # Su canal es de un solo Torvis: sin él, la ventana no puede volver a conectar.
        puente._lost.connect(app.quit)
    puente.start()
    conversacion.recargar()
    ajustes.cargar()
    if not args.oculta or icon is None:
        QTimer.singleShot(0, show)
    result = app.exec()
    del engine      # la ventana antes que el puente: si no, QML lo lee ya borrado
    return result
