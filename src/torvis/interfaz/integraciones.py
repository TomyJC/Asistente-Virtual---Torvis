"""Integraciones para QML: cuentas, navegador, Moodle y servidores MCP.

Usa la configuración que ya lee Ajustes y las mismas órdenes de «torvis» que
el panel de Noctalia. Lo que se enciende o conecta aquí se guarda al momento,
sin borrador, y Torvis lo usa al reiniciar. Las claves que se pegan aquí
(la app de Spotify, las de un MCP propio) van al llavero por la entrada
estándar de «torvis», nunca en sus argumentos; los inicios de sesión, en el
navegador.
"""
import json

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from .. import escritorio, pantalla
from . import conectores


class Integraciones(QObject):
    changed = Signal()

    def __init__(self, ajustes):
        super().__init__()
        self.ajustes = ajustes
        self.t = ajustes.t
        self.in_niri, self.screen = escritorio.detect() is escritorio.NIRI, pantalla.available()
        self.view = ""              # "", cuenta, navegador, moodle, elegir o mcp
        self.opened = 0             # cambia al abrir o cerrar: una respuesta tardía no toca otro diálogo
        self.busy = False
        self.account, self.level, self.managing = "", "", False
        self.form, self.tools, self.error = conectores.formulario(), None, ""
        # El inicio de sesión en curso: a quién se espera y si ya empezó.
        self.waiting, self.started = "", False
        self.notice = ""
        self.account_view, self.browser_view = {}, conectores.vista_navegador({})
        self.moodle_view = conectores.vista_moodle({}, False, self.t)
        self.mcp_view = self._mcp()
        self.poll = QTimer(self)
        self.poll.setInterval(2000)
        self.poll.timeout.connect(lambda: ajustes._load("config", "--get-config"))
        ajustes.changed.connect(self._on_config)

    @property
    def config(self):
        return self.ajustes.config or {}

    # --- lo común

    def _mcp(self):
        waiting = bool(self.form["id"]) and self.waiting == "mcp:" + self.form["id"]
        return conectores.vista_mcp(self.config, self.form, self.tools, self.busy, waiting, self.error, self.t)

    def _refresh(self):
        # Solo se recalcula el diálogo abierto: el que se cierra conserva lo suyo.
        if self.view == "cuenta":
            row = conectores.paquete(self.config, self.account)
            if row:
                self.account_view = conectores.vista_cuenta(row, self.level, self.waiting == self.account,
                                                            self.managing, self.t)
            else:
                self.view = ""
        elif self.view == "navegador":
            self.browser_view = conectores.vista_navegador(self.config)
        elif self.view == "moodle":
            self.moodle_view = conectores.vista_moodle(self.config, self.waiting == "moodle", self.t)
        elif self.view == "mcp":
            self.mcp_view = self._mcp()
        if bool(self.waiting) != self.poll.isActive():
            self.poll.start() if self.waiting else self.poll.stop()
        self.changed.emit()

    def _on_config(self):
        self._check_login()
        self._refresh()

    def _go(self, view):
        self.view, self.busy, self.error = view, False, ""
        self.opened += 1
        self._refresh()

    def _run(self, done, *args, secret=None):
        """Una orden que cambia algo: si falla, lo dice; si no, vuelve a leer
        la configuración. secret va como JSON por la entrada estándar."""
        opened, self.busy = self.opened, True

        def replied(reply):
            if opened == self.opened:
                self.busy = False
            if not reply["ok"]:
                self._say(reply["error"])
            done(reply)
            self.ajustes._load("config", "--get-config")
            self._refresh()
        self.ajustes._ask(replied, *args, por=self.ajustes.orden if secret is None else self._with_input(secret))
        self._refresh()

    def _with_input(self, secret):
        text = json.dumps(secret)

        def por(*args):
            reply = self.ajustes._torvis_input(args, text)
            reply = reply if isinstance(reply, dict) else {}
            return {**reply, "ok": reply.get("ok") is True,
                    "error": str(reply.get("error") or self.t("notify.failed"))}
        return por

    def _say(self, text):
        self.ajustes.puente.notice.emit(str(text))

    def _restart(self):
        """Torvis lee los conectores al arrancar: lo cambiado pide reiniciar."""
        self.ajustes.restart = True
        self.ajustes._refresh()

    def _use(self, key, identifier, on):
        ids = conectores.con(conectores.activos(self.config, key), identifier, on)

        def done(reply):
            if reply["ok"]:
                # Ya, sin esperar a la lectura: el siguiente cambio parte de esta lista.
                self.ajustes.config = {**self.config, key: ids}
                self._restart()
        self._run(done, "--set", key, ",".join(ids))

    @Slot(str, str)
    def abrir(self, view, identifier):
        self.notice = ""
        if view == "propio":
            self.gestionarMcp(identifier)
            return
        if view == "cuenta":
            row = conectores.paquete(self.config, identifier) or {}
            self.account, self.level = identifier, ""
            self.managing = conectores.sesion(row).get("connected") is True
        self._go(view)

    @Slot()
    def cerrar(self):
        self._go("")

    @Slot(str, bool)
    def usarMcp(self, identifier, on):
        self._use("importar.usar", identifier, on)

    # --- inicio de sesión: el navegador va por su cuenta

    def _login(self, waiting, *args, secret=None):
        self.waiting, self.started = waiting, False

        def done(reply):
            if self.waiting != waiting:
                return
            if not reply["ok"]:
                self.waiting = ""
                return
            # Una lectura pedida después de empezar: la que ya venía de camino
            # puede traer cómo acabó el intento anterior.
            self.ajustes._ask(fresh, "--get-config")

        def fresh(config):
            if self.waiting == waiting:
                self.started = True
                if "error" not in config:
                    self.ajustes.config = config
                self.ajustes._refresh()
        self._run(done, *args, secret=secret)

    def _check_login(self):
        waiting = self.waiting
        if not waiting or not self.started:
            return
        mcp = waiting.removeprefix("mcp:") if waiting.startswith("mcp:") else ""
        if waiting == "moodle":
            login = conectores._dict(self.config.get("moodle_login"))
        else:
            row = conectores.propio(self.config, mcp) if mcp else conectores.paquete(self.config, waiting) or {}
            login = conectores.acceso(row)
        if login.get("estado") == "en curso":
            return
        self.waiting, done = "", login.get("estado") == "conectado"
        if mcp:
            if done and self.form["id"] == mcp and isinstance(login.get("herramientas"), list):
                self.tools = login["herramientas"]
        elif waiting != "moodle":
            self.managing = not done
        if done:
            self.ajustes.restart = True
            # Fuera de esta señal: la está atendiendo ahora mismo.
            QTimer.singleShot(0, self.ajustes._refresh)
        elif self.view != ("mcp" if mcp else "moodle" if waiting == "moodle" else "cuenta"):
            # El error solo se dice aparte si no está abierto el diálogo que lo muestra.
            self._say(login.get("error") or self.t("mcp.login_failed"))

    # --- cuentas del catálogo

    @Slot(str)
    def elegirNivel(self, level):
        if level in conectores.LEVELS:
            self.level = level
            self._refresh()

    @Slot()
    def conectarCuenta(self):
        row = conectores.paquete(self.config, self.account) or {}
        if not row.get("ventana", row.get("panel")) or self.account == "spotify" or self.waiting:
            return
        level = self.level or str(conectores.sesion(row).get("level") or row.get("nivel") or "leer")
        self._login(self.account, "--conectar", self.account, "--segundo-plano", "--nivel", level)

    @Slot(str, str)
    def conectarSpotify(self, client_id, client_secret):
        """La app de Spotify del usuario: por la entrada estándar, al llavero."""
        if self.account != "spotify" or self.waiting or not (client_id.strip() and client_secret.strip()):
            return
        self._login("spotify", "--conectar", "spotify", "--segundo-plano",
                    secret={"client_id": client_id.strip(), "client_secret": client_secret.strip()})

    @Slot()
    def abrirPanelSpotify(self):
        """La única página que se abre desde aquí: donde se crea la app de Spotify."""
        from .. import spotify_cuenta
        QDesktopServices.openUrl(QUrl(spotify_cuenta.DASHBOARD))

    @Slot()
    def desconectarCuenta(self):
        opened = self.opened

        def done(reply):
            if reply["ok"]:
                self._restart()
                if opened == self.opened:
                    self._go("")
        self._run(done, "--desconectar", self.account)

    @Slot(bool)
    def usarCuenta(self, on):
        self._use("catalogo.activos", self.account, on)

    # --- Moodle: su ventana de inicio de sesión va por su cuenta

    @Slot()
    def iniciarMoodle(self):
        if self.config.get("moodle.url") and not self.waiting:
            self._login("moodle", "--moodle-login", "--segundo-plano")

    @Slot()
    def cerrarMoodle(self):
        self._run(lambda reply: reply["ok"] and self._restart(), "--moodle-logout")

    # --- navegador

    @Slot()
    def prepararNavegador(self):
        self._run(lambda reply: reply["ok"] and self._restart(), "--conectar-navegador")

    @Slot()
    def quitarNavegador(self):
        self._run(lambda reply: reply["ok"] and self._restart(), "--desconectar-navegador")

    @Slot()
    def instalarNavegador(self):
        self._run(lambda reply: None, "--instalar-navegador")

    # --- servidores MCP propios

    def _form(self, form):
        self.form, self.tools = form, None
        self._go("mcp")

    @Slot(bool)
    def nuevoMcp(self, remote):
        self._form(conectores.formulario(remote=remote))

    @Slot(str)
    def gestionarMcp(self, identifier):
        own = conectores.propio(self.config, identifier.removeprefix("torvis.")).get("propio")
        if isinstance(own, dict):
            self.notice = ""
            self._form(conectores.formulario(own))

    @Slot(str, "QVariant")
    def editar(self, key, value):
        if self.busy or key not in ("nombre", "comando", "args", "variables", "url", "clave", "cabeceras"):
            return
        self.form = {**self.form, key: value}
        if key != "nombre":
            self.tools = None
        if key == "url" and not self.form["id"]:
            self.form["oauth"] = False      # otro servicio: se vuelve a ver qué pide
        self.error = ""
        self._refresh()

    @Slot(QUrl)
    def elegirPrograma(self, url):
        self.editar("comando", url.toLocalFile())

    @Slot(str, bool)
    def usarHerramienta(self, name, on):
        self.form = {**self.form, "desactivadas": conectores.con(self.form["desactivadas"], name, not on)}
        self._refresh()

    def _mcp_run(self, done, flag):
        opened, self.busy, self.error = self.opened, True, ""
        definition = conectores.definicion(self.form)

        def replied(reply):
            here = opened == self.opened
            if here:
                self.busy = False
                if not reply["ok"]:
                    self._mcp_failed(reply)
            elif not reply["ok"]:
                self._say(reply["error"])
            if reply["ok"]:
                done(reply, definition, here)
            self._refresh()
        self.ajustes._ask(replied, flag, json.dumps(definition), por=self.ajustes.orden)
        self._refresh()

    def _mcp_failed(self, reply):
        if reply.get("oauth") and self.form["remoto"]:
            # No es un fallo: el servicio pide iniciar sesión.
            self.form = {**self.form, "oauth": True, "clave": False}
        else:
            self.error = reply["error"]

    @Slot()
    def comprobarMcp(self):
        def done(reply, definition, here):
            if here:
                self.tools = reply.get("herramientas") or []
        self._mcp_run(done, "--mcp-comprobar")

    @Slot()
    def guardarMcp(self):
        login = self.form["oauth"] and not self.form["id"]

        def done(reply, definition, here):
            identifier = str(reply.get("id") or "")
            self._use("importar.usar", "torvis." + identifier, True)
            if here and login:
                self.form = {**self.form, "id": identifier}
                self.busy = False
                self.iniciarSesion()
                return
            names = definition.get("cabeceras") or definition.get("variables") or []
            if here and names:
                # Se queda abierto: sus claves se escriben aquí mismo.
                self.form = {**self.form, "id": identifier}
                self.notice = ""
                self._refresh()
                return
            self.notice = self.t("mcp.secret_pending" if names else "mcp.saved")
            if here:
                self._go("")
        self._mcp_run(done, "--mcp-guardar")

    @Slot(str, str)
    def guardarSecreto(self, name, value):
        """Una clave de un MCP propio: por la entrada estándar, al llavero."""
        identifier = self.form["id"]
        if not identifier or not value.strip():
            return

        def done(reply):
            if reply["ok"]:
                self._say(self.t("mcp.secret_saved", name=name))
                self._restart()
        self._run(done, "--mcp-secreto", identifier, name, secret={"valor": value.strip()})

    @Slot()
    def iniciarSesion(self):
        if self.form["id"] and not self.waiting:
            self._login("mcp:" + self.form["id"], "--mcp-login", self.form["id"])

    @Slot()
    def cancelarSesion(self):
        self.waiting = ""
        self._run(lambda reply: None, "--mcp-login-cancelar", self.form["id"])

    @Slot()
    def eliminarMcp(self):
        identifier, opened = self.form["id"], self.opened

        def done(reply):
            if reply["ok"]:
                if self.waiting == "mcp:" + identifier:
                    self.waiting = ""
                self._use("importar.usar", "torvis." + identifier, False)
                if opened == self.opened:
                    self._go("")
        self._run(done, "--mcp-borrar", identifier)

    # --- propiedades para QML

    @Property(str, notify=changed)
    def vista(self):
        return self.view

    @Property(bool, notify=changed)
    def ocupado(self):
        return self.busy

    @Property("QVariantMap", notify=changed)
    def cuenta(self):
        return self.account_view

    @Property("QVariantMap", notify=changed)
    def moodle(self):
        return self.moodle_view

    @Property("QVariantMap", notify=changed)
    def navegador(self):
        return self.browser_view

    @Property("QVariantMap", notify=changed)
    def mcp(self):
        return self.mcp_view

    @Property("QVariantList", notify=changed)
    def explorar(self):
        return conectores.explorar(self.config, self.t)

    @Property("QVariantList", notify=changed)
    def incluido(self):
        return conectores.incluido(self.config, self.in_niri, self.screen, self.t)

    @Property("QVariantList", notify=changed)
    def importados(self):
        return conectores.importados(self.config)

    @Property("QVariantList", notify=changed)
    def conectadas(self):
        return conectores.conectadas(self.config, self.t)

    @Property(str, notify=changed)
    def aviso(self):
        return self.notice

    @Property(bool, notify=changed)
    def esperando(self):
        """Si hay un inicio de sesión a medias en el navegador."""
        return bool(self.waiting)

    @Property(bool, constant=True)
    def niri(self):
        """Si es Niri: cambiar de escritorio o mover ventanas solo es seguro ahí."""
        return self.in_niri

    @Property(bool, constant=True)
    def pantallaDisponible(self):
        return self.screen
