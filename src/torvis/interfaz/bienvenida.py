"""La bienvenida para QML: los mismos pasos que en el panel de Noctalia.

Cada paso escribe en el borrador de Ajustes y nada se guarda hasta «Guardar y
empezar», que además reinicia Torvis para usarlo. Que ya se vio queda en
panel.bienvenida, la misma marca del panel.
"""
from PySide6.QtCore import Property, QObject, Signal, Slot

from .. import menu_web

DONE = "panel.bienvenida"
LISTEN = ("mic", "use")         # pasos para probar a hablarle: Torvis enseña lo que oye y no lo hace
REPLY = ("use",)                # y en este dice «Orden correcta»
# Cada paso y lo que toca: «Saltar» descarta esas claves.
STEPS = (
    ("hello", ("name", "desktop.browser")),
    ("ia", ("motor.tipo", "motor.proveedor", "motor.modelo", "model")),
    ("mic", ("audio.device",)),
    ("voice", ("voice.engine", "voice.piper_model", "azure.voice", "azure.rate", "azure.pitch")),
    ("voiceprint", ("audio.voiceprint", "audio.voiceprint_strictness")),
    ("connect", ("moodle.url",)),
    ("use", ()),
    ("done", ()),
)


class Bienvenida(QObject):
    changed = Signal()
    closed = Signal()
    first_time = Signal()       # llegó la configuración y aún no se ha visto

    def __init__(self, ajustes, integraciones):
        super().__init__()
        self.ajustes, self.integraciones = ajustes, integraciones
        self.open = self.known = False
        self.step = 0
        self.before = {}        # lo que ya estaba sin guardar al abrirla
        self.shown, self.told = True, None      # si la ventana se ve, y lo último que se le dijo a Torvis
        self.heard = {}         # lo último que oyó en un paso de prueba
        ajustes.changed.connect(self._on_config)
        ajustes.puente.tried.connect(self._on_tried)

    def _on_config(self):
        """Con la primera configuración se sabe si toca. Después solo se abre a mano."""
        if self.known or self.ajustes.config is None:
            return
        self.known = True
        if self.ajustes.config.get(DONE) is not True:
            self.abrir()
            self.first_time.emit()

    def _tidy(self):
        """Cierra lo que quedara abierto dentro de un paso."""
        self.ajustes.cerrar()
        self.integraciones.cerrar()

    def _go(self, step):
        self.step = max(0, min(len(STEPS) - 1, step))
        self.heard = {}
        self._tidy()
        self.changed.emit()
        if self.open:
            self._tell()

    def _on_tried(self, text, named):
        if self.open and self.paso in LISTEN:
            self.heard = {"texto": text, "nombre": named}
            self.changed.emit()

    def _tell(self):
        """Mientras está abierta y a la vista, Torvis no habla ni atiende: al cerrarla dice «Listo, te
        escucho». Con la ventana oculta en la bandeja a medias, Torvis vuelve a atender."""
        open_ = self.open and self.shown
        now = (open_, open_ and self.paso in LISTEN, open_ and self.paso in REPLY)
        if now != self.told:
            self.told = now
            self.ajustes.puente._send({"cmd": "welcome", "open": open_, "listen": now[1], "reply": now[2]})

    @Slot(bool)
    def ventana(self, shown):
        self.shown = bool(shown)
        if self.known:
            self._tell()

    def _close(self, restarting=False):
        self.open = self.ajustes.guided = False
        self._go(0)
        self.closed.emit()
        if not restarting:          # al reiniciar, el saludo lo da el Torvis nuevo
            self._tell()

    @Slot()
    def abrir(self):
        self.open = self.ajustes.guided = True
        self.before = dict(self.ajustes.draft)
        self._go(0)
        self._tell()

    @Slot()
    def siguiente(self):
        self._go(self.step + 1)

    @Slot()
    def atras(self):
        self._go(self.step - 1)

    @Slot()
    def saltar(self):
        for key in STEPS[self.step][1]:
            self.ajustes.draft.pop(key, None)
        self.ajustes._refresh()
        self._go(self.step + 1)

    @Slot()
    def ahoraNo(self):
        """La cierra sin cambiar nada; solo queda apuntado que ya se vio."""
        if self.ajustes.saving:
            return
        self.ajustes.draft = dict(self.before)
        self.ajustes.error = ""
        self.ajustes._refresh()

        def done(reply):
            if not reply.get("ok"):
                self.ajustes.puente.notice.emit(str(reply.get("error") or self.ajustes.t("settings.failed")))
        self.ajustes._ask(done, "--set", DONE, "true")
        self._close()

    @Slot()
    def terminar(self):
        """Guarda y, si algo cambió, reinicia. Si no se puede guardar, sigue
        abierta con el motivo."""
        changed = bool(self.ajustes.draft) or self.ajustes.restart

        def saved():
            self._close(restarting=changed)
            if changed:
                self.ajustes.reiniciarTorvis()
        extra = {DONE: True}
        if not self.ajustes.windows:        # ya lo vio en el último paso: Torvis no lo avisa al arrancar
            extra[menu_web.SETTING] = self.ajustes._values().get(menu_web.SETTING) is not False
        self.ajustes.guardarCon(extra, saved)

    @Property(bool, notify=changed)
    def abierta(self):
        return self.open

    @Property(str, notify=changed)
    def paso(self):
        return STEPS[self.step][0]

    @Property("QVariant", notify=changed)
    def oido(self):
        return self.heard

    @Property(int, notify=changed)
    def numero(self):
        return self.step + 1

    @Property(int, constant=True)
    def total(self):
        return len(STEPS)

    @Property(bool, notify=changed)
    def ultimo(self):
        return self.step == len(STEPS) - 1
