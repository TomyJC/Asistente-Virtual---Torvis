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
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import events
from . import ajustes as opciones
from . import ask_reopen, mensajes
from .estado import Estado, tr, translations

HERE = Path(__file__).resolve().parent
ROBOT = HERE.parent / "robot"
ICON = ROBOT / "torvis-logo.png"


class Puente(QObject):
    """El estado para QML y las acciones del usuario."""

    changed = Signal()
    show_requested = Signal()
    level_changed = Signal()
    notice = Signal(str)
    engine_changed = Signal()
    finished = Signal()          # una orden terminó: ya está en el historial
    askFailed = Signal(str)      # el texto que Torvis no aceptó
    _refused = Signal(object)
    _incoming = Signal(str)      # del hilo lector al hilo de Qt
    _lost = Signal()

    def __init__(self, socket_path=None, request=events.request):
        super().__init__()
        self.path = socket_path
        self.request = request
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
        if event.get("event") == "level":
            # Once por segundo: solo repinta el medidor.
            self.estado.level = (float(event.get("rms") or 0), float(event.get("threshold") or 0))
            self.level_changed.emit()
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
        self.estado.reset_pending = True
        self.changed.emit()
        self._send({"cmd": "reset_conversation"})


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


class Ajustes(QObject):
    """La página de ajustes. Lee y guarda con las mismas órdenes de «torvis»
    que el panel de Noctalia, cada una en su hilo: la ventana no espera."""

    changed = Signal()
    _loaded = Signal(str, object)
    _saved = Signal(object, str)

    def __init__(self, puente, config=None, run=subprocess.run):
        super().__init__()
        self.puente = puente
        self.base = [sys.executable, "-I", "-m", "torvis"] + (["--config", str(config)] if config else [])
        self.run = run
        self.saving = threading.Lock()      # dos --set a la vez se pisarían
        self.data = {}                      # config, options, modelos, eleven
        self.pending = 0
        self.restart = False
        self._loaded.connect(self._on_loaded)
        self._saved.connect(self._on_saved)
        puente.engine_changed.connect(self._reload_config)

    def _torvis(self, *args):
        """La respuesta JSON de una orden, o {"error": …}."""
        try:
            done = self.run([*self.base, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
            return json.loads(done.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return {"error": self.puente.tr("notify.failed")}

    def _load(self, name, *args):
        self.pending += 1
        threading.Thread(target=lambda: self._loaded.emit(name, self._torvis(*args)), daemon=True).start()

    @Slot(str, object)
    def _on_loaded(self, name, reply):
        self.pending -= 1
        if "error" in reply:
            self.puente.notice.emit(str(reply["error"]))
        else:
            first = name == "config" and "config" not in self.data
            self.data[name] = reply
            if first and reply.get("elevenlabs_key_set"):
                self._load("eleven", "--voces-elevenlabs")
        self.changed.emit()

    def _reload_config(self):
        if "config" in self.data:       # si no se abrió la página, no hay nada que refrescar
            self._load("config", "--get-config")

    @Slot()
    def cargar(self):
        """Al abrir la página: puede haber otro micrófono u otra IA conectada."""
        if not self.pending:
            self._load("config", "--get-config")
            self._load("options", "--get-options")
            self._load("modelos", "--modelos-motor")
            self.changed.emit()

    @Property("QVariant", notify=changed)
    def filas(self):
        return opciones.filas(*(self.data.get(k) for k in ("config", "options", "modelos", "eleven")), self.puente.tr)

    @Property(bool, notify=changed)
    def cargando(self):
        return self.pending > 0

    @Property(bool, notify=changed)
    def reiniciar(self):
        return self.restart

    @Slot(str, int)
    def elegir(self, fila, index):
        config = self.data.get("config") or {}
        try:
            value = self.filas[fila]["opciones"][index]["value"]
        except (KeyError, IndexError):
            return
        changes = opciones.cambios(fila, value, config, self.data.get("modelos"))
        if not changes:
            return
        self.data["config"] = {**config, **changes}     # se ve ya; si falla, se vuelve a leer
        self.changed.emit()

        def work():
            with self.saving:
                reply = self._torvis(*(part for k, v in changes.items() for part in ("--set", k, v)))
            self._saved.emit(fila, "" if reply.get("ok") else str(reply.get("error") or "")
                             or self.puente.tr("settings.failed"))
        threading.Thread(target=work, daemon=True).start()

    @Slot(object, str)
    def _on_saved(self, fila, error):
        if error:
            self.puente.notice.emit(error)
            self._reload_config()
        elif fila in opciones.AL_MOMENTO:
            self.puente._send({"cmd": "change_engine"})
        else:
            self.restart = True
            self.changed.emit()

    @Slot()
    def reiniciarTorvis(self):
        """Reinicia el servicio. Esta ventana se cierra con él y el nuevo
        Torvis la vuelve a mostrar."""
        self._service("restart")

    @Slot()
    def detenerTorvis(self):
        """Para el servicio; el menú de aplicaciones lo vuelve a arrancar."""
        self._service("stop")

    def _service(self, verb):
        def systemctl(*args):
            return self.run(["systemctl", "--user", *args], stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=10).returncode == 0
        try:
            if shutil.which("systemctl") and systemctl("is-active", "--quiet", "torvis"):
                if verb == "restart":
                    ask_reopen()
                if systemctl("--no-block", verb, "torvis"):
                    return
        except (OSError, subprocess.TimeoutExpired):
            pass
        self.puente.notice.emit(self.puente.tr("window.service_by_hand"))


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
    parser.add_argument("--config", type=Path, help="El config.toml del Torvis que abre la ventana")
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
    ajustes = Ajustes(puente, args.config)
    conversacion = Conversacion(puente, ajustes._torvis)
    engine.rootContext().setContextProperty("torvis", puente)
    engine.rootContext().setContextProperty("ajustes", ajustes)
    engine.rootContext().setContextProperty("conversacion", conversacion)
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
    conversacion.recargar()
    if not args.oculta or icon is None:
        QTimer.singleShot(0, show)
    result = app.exec()
    del engine      # la ventana antes que el puente: si no, QML lo lee ya borrado
    return result
