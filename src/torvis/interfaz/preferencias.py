"""Ajustes para QML: el borrador, las listas y la IA.

Lee y guarda con las mismas órdenes de «torvis» que el panel de Noctalia, cada
una en su hilo: la ventana no espera. Lo cambiado queda en un borrador hasta
Guardar. Las claves nunca pasan por aquí: se escriben en una terminal.
"""
import json
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .. import atajos as teclas
from .. import sistema
from . import accesible, ask_reopen
from . import ajustes as opciones
from . import ia as motores

# Servicios que se conectan pegando su clave en la ventana (el resto entra por su cuenta o su menú).
KEY_FORM = ("groq", "mistral", "deepseek", "compatible", "openai", "openrouter", "gemini", "xai", "anthropic",
            "tavily")

USAGE = "https://chatgpt.com/settings/usage"      # la única página que se abre desde aquí


class Ajustes(QObject):
    changed = Signal()
    ia_changed = Signal()
    _replied = Signal(object, object)

    def __init__(self, puente, config=None, run=subprocess.run):
        super().__init__()
        self.puente = puente
        self.t = puente.text
        self.base = [sys.executable, "-I", "-m", "torvis"] + (["--config", str(config)] if config else [])
        self.run = run
        self.config = self.options = self.eleven = self.models = None
        self.draft = {}
        self.loading, self.again = set(), set()
        self.saving = self.restart = self.previewing = self.changing = self.checking = False
        self.seen = 0.0                 # la última vez que se releyó al volver a la ventana
        self.text_scale = accesible.del_sistema()
        self.error = self.sample = ""
        self.recording = {}             # el atajo que se está tecleando
        self.hand = teclas.by_hand()    # None, si los atajos los pone Torvis
        self.downloads = set()          # voces recién pedidas: aún no salen como descargando
        # La IA: qué pantalla se ve ("", modelos, conectar, formas) y a quién se espera.
        self.view = self.menu = self.only = self.query = self.waiting = self.key_for = ""
        self.shown, self.started = {}, False
        # En la bienvenida se elige servicio y Torvis pone el modelo.
        self.guided, self.choosing = False, ""
        self.data = {}
        self._compute()
        self._replied.connect(lambda done, reply: done(reply))
        puente.engine_changed.connect(self._on_engine)
        puente.enrolled.connect(lambda: self._load("options", "--get-options"))
        self.poll = QTimer(self)
        self.poll.setInterval(2000)
        self.poll.timeout.connect(self._on_poll)

    # --- órdenes

    def _execute(self, args, text=None):
        """La orden, con un pase si Torvis no puede ver de quién viene. Con text, eso va por la
        entrada estándar (lo usa la clave, que no debe aparecer en la línea de órdenes)."""
        private = getattr(self.puente, "canal", None)
        extra = {"env": private.credentials()} if private else {}
        feed = {"input": text} if text is not None else {"stdin": subprocess.DEVNULL}
        return self.run([*self.base, *args], capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=60, **feed, **extra)

    def torvis(self, *args):
        """La respuesta JSON de una orden, o {"error": …}."""
        try:
            done = self._execute(args)
            return json.loads(done.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return {"ok": False, "error": self.puente.tr("notify.failed")}

    def orden(self, *args):
        """Como torvis(), para las órdenes que contestan con texto."""
        try:
            done = self._execute(args)
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False, "error": self.puente.tr("notify.failed")}
        try:
            reply = json.loads(done.stdout)
        except ValueError:
            reply = None
        reply = reply if isinstance(reply, dict) else {}
        if done.returncode == 0 and reply.get("ok") is not False:
            return {**reply, "ok": True}
        return {**reply, "ok": False,
                "error": str(reply.get("error") or done.stderr.strip() or self.puente.tr("notify.failed"))}

    def _ask(self, done, *args, por=None):
        """Pide algo a torvis y llama a done(respuesta) en el hilo de Qt."""
        por = por or self.torvis
        threading.Thread(target=lambda: self._replied.emit(done, por(*args)), daemon=True).start()

    def _load(self, name, *args):
        if name in self.loading:
            self.again.add(name)        # lo que viene puede ser de antes de guardar
            return
        self.loading.add(name)

        def done(reply):
            self.loading.discard(name)
            if name in ("config", "options") and "error" in reply:
                self.puente.notice.emit(str(reply["error"]))
            else:
                setattr(self, name, reply)
            if name == "options":
                self.downloads -= {v["id"] for v in reply.get("voces") or [] if v.get("estado") != "disponible"}
            if name == "config":
                if self.config and self.config.get("elevenlabs_key_set") and self.eleven is None:
                    self._load("eleven", "--voces-elevenlabs")
                self._arrived()
            if name == "models":
                self._choose()
            self._refresh()
            if name in self.again:
                self.again.discard(name)
                self._load(name, *args)
        self._ask(done, *args)

    def _values(self):
        return {**(self.config or {}), **self.draft}

    def _compute(self):
        self.data = opciones.vista(self._values(), self.draft, self.options, self.eleven, self.downloads,
                                   self.puente.tr, self.hand)

    def _refresh(self):
        self._compute()
        busy = self.waiting or any(voice["bajando"] for voice in self.data["voz"]["faltan"])
        if bool(busy) != self.poll.isActive():
            self.poll.start() if busy else self.poll.stop()
        self.changed.emit()
        self.ia_changed.emit()

    def _on_poll(self):
        """Mientras baja una voz o se entra en una cuenta: cómo va."""
        if self.waiting:
            self._load("config", "--get-config")
        else:
            self._load("options", "--get-options")

    @Slot()
    def cargar(self):
        """Al abrir la página: puede haber otro micrófono u otra IA conectada."""
        self.hand = teclas.by_hand()
        self._load("config", "--get-config")
        self._load("options", "--get-options")

    @Slot()
    def alVolver(self):
        """La ventana vuelve a estar delante: pudo entrarse en una cuenta en la terminal o en el navegador."""
        now = time.monotonic()
        if self.config is not None and not self.recording and now - self.seen > 3:
            self.seen = now
            self.cargar()

    # --- borrador

    @Slot(str, "QVariant")
    def cambiar(self, key, value):
        if self.saving or self.config is None:
            return
        # Volver al valor guardado deja de contar como cambio.
        if opciones.igual(value, self.config.get(key)):
            self.draft.pop(key, None)
        else:
            self.draft[key] = value
        self.error = self.sample = ""
        self._refresh()

    # --- atajos: se pulsa «Cambiar» y se teclea la combinación

    @Slot(str)
    def grabarAtajo(self, name):
        if self.saving or self.config is None:
            return
        self.recording = {"id": name, "teclas": [], "error": ""}
        if sistema.WINDOWS:
            self.puente._send({"cmd": "release_shortcuts"})
        self._refresh()

    @Slot(int, int, int)
    def teclaAtajo(self, key, modifiers, scan):
        """Una tecla mientras se graba. Con la combinación completa y libre, queda en el borrador."""
        if not self.recording:
            return
        name = self.recording["id"]
        mods, last = opciones.tecleado(key, modifiers, scan)
        if not last:
            shown = opciones.nombres("+".join(mods), self.puente.tr) if mods else []
            self.recording = {"id": name, "teclas": shown, "error": ""}
            self._refresh()
            return
        keys = "+".join([*mods, last])
        error = opciones.atajo_mal(name, keys, self._values(), self.config, self.puente.tr)
        if error:
            self.recording = {"id": name, "teclas": [], "error": error}
            self._refresh()
            return
        self.dejarAtajo()
        self.cambiar(f"shortcuts.{name}", keys)

    @Slot()
    def dejarAtajo(self):
        if self.recording:
            self.recording = {}
            if sistema.WINDOWS:
                self.puente._send({"cmd": "reload_shortcuts"})
            self._refresh()

    @Slot(str)
    def quitarAtajo(self, name):
        self.cambiar(f"shortcuts.{name}", teclas.NONE)

    @Slot(str)
    def restaurarAtajo(self, name):
        """El de serie, si no lo tiene ya otro."""
        keys = next(item.keys for item in teclas.SHORTCUTS if item.id == name)
        error = opciones.atajo_mal(name, keys, self._values(), self.config, self.puente.tr, busy=lambda keys: False)
        if error:
            self.error = error
            self._refresh()
        else:
            self.cambiar(f"shortcuts.{name}", keys)

    @Property("QVariantMap", notify=changed)
    def atajo(self):
        """El que se está tecleando: {id, teclas, error}; vacío si ninguno."""
        return self.recording

    @Slot(str)
    def elegirVoz(self, value):
        for key, name in opciones.elegir_voz(value, self._values()).items():
            self.cambiar(key, name)

    @Slot()
    def descartar(self):
        self.draft, self.error, self.sample = {}, "", ""
        self._refresh()

    @Slot()
    def guardar(self):
        if self.draft:
            self.guardarCon({})

    def guardarCon(self, extra, then=None):
        """Guarda el borrador y, con él, algo más; then() si salió bien."""
        if self.saving:
            return
        self.error = opciones.problema(self.draft, self.puente.tr)
        if self.error:
            self._refresh()
            return
        saved, self.saving = dict(self.draft), True

        def done(reply):
            self.saving = False
            if reply.get("ok"):
                self.config = {**(self.config or {}), **saved}
                self.draft = {}
                if any(map(opciones.al_momento, saved)) and then is None:
                    self._apply()       # quien pasa then() reinicia Torvis
                if any(key.startswith("shortcuts.") for key in saved):
                    self._ask(lambda reply: self._shortcuts(reply), "--aplicar-atajos", por=self.orden)
                needs_restart = [key for key in saved if not opciones.al_momento(key)]
                self.restart = self.restart or bool(needs_restart)
            else:
                self.error = str(reply.get("error") or self.t("settings.failed"))
            self._refresh()
            if reply.get("ok") and then:
                then()
            self._load("config", "--get-config")
        self._ask(done, *(part for key, value in {**saved, **extra}.items()
                          for part in ("--set", key, opciones.texto(value))))
        self._refresh()

    def _shortcuts(self, reply):
        """Un atajo sin tecla (otro programa lo usa) se dice junto a Guardar."""
        if not reply.get("ok"):
            self.error = str(reply.get("error") or self.t("settings.failed"))
            self._load("config", "--get-config")        # Torvis pudo dejar otras teclas
        self._refresh()

    def _apply(self):
        """Usar ya la IA guardada; el resultado llega como evento."""
        self.changing = True
        self.puente._send({"cmd": "change_engine"})

    def _on_engine(self):
        self.changing = False
        self._load("config", "--get-config")
        self.ia_changed.emit()

    # --- voces

    @Slot()
    def probarVoz(self):
        if self.previewing or self.config is None:
            return
        self.previewing, self.sample = True, ""
        values = self._values()

        def done(reply):
            self.previewing = False
            self.sample = self.t("voice.test_done") if reply.get("ok") else str(
                reply.get("error") or self.t("notify.failed"))
            self._refresh()
        self._ask(done, "--preview-voice", json.dumps({k: opciones.texto(values.get(k)) for k in opciones.VOICE_KEYS}))
        self._refresh()

    @Slot(str)
    def descargarVoz(self, voice):
        def done(reply):
            if not reply.get("ok"):
                self.downloads.discard(voice)
                self.puente.notice.emit(str(reply.get("error") or self.t("notify.failed")))
            self._load("options", "--get-options")
        self.downloads.add(voice)
        self._ask(done, "--voz-descargar", voice)
        self._refresh()

    @Slot()
    def reintentarElevenlabs(self):
        self._load("eleven", "--voces-elevenlabs")

    # --- la IA

    def _go(self, view, menu="", only=""):
        self.view, self.menu, self.only, self.query, self.shown = view, menu, only, "", {}
        self.ia_changed.emit()

    @Slot()
    def verModelos(self, only=""):
        self._go("modelos", only=only)
        self.recargarModelos()

    @Slot()
    def recargarModelos(self):
        self.models = None
        self._load("models", "--modelos-motor")
        self.ia_changed.emit()

    @Slot()
    def verConectar(self):
        self._go("conectar")

    @Slot()
    def volver(self):
        """Atrás: de una espera o de «conectar», a los modelos; de las formas
        de entrar en un servicio, a la lista de servicios."""
        search = self.waiting == "tavily"
        if self.waiting:
            self._stop_waiting()
            self._go("" if search else self.view, self.menu)
        elif self.view == "formas":
            self._go("" if self.guided else "conectar")
        elif self.view == "conectar":
            self.verModelos()

    @Slot()
    def cerrar(self):
        self._stop_waiting()
        self.choosing = ""
        self._go("")

    def _stop_waiting(self):
        if self.waiting in motores.ACCOUNT:
            self._ask(lambda reply: self._load("config", "--get-config"), "--cancelar-ia")
        self.waiting, self.started = "", False

    @Slot(str)
    def buscarModelo(self, text):
        self.query = text
        self.ia_changed.emit()

    @Slot(str, int)
    def verMas(self, provider, limit):
        self.shown = {**self.shown, provider: limit}
        self.ia_changed.emit()

    @Slot(str, str)
    def elegirModelo(self, provider, model):
        for key, value in motores.elegir(provider, model).items():
            self.cambiar(key, value)
        self._go("")

    @Slot(str)
    def favorito(self, identifier):
        def done(reply):
            if reply.get("ok") and self.models:
                self.models = {**self.models, "favoritos": reply.get("favoritos") or []}
                self.ia_changed.emit()
        self._ask(done, "--modelo-favorito", identifier)

    @Slot(str, str, str)
    def conectarClave(self, provider, key, address):
        """Prueba la clave y la guarda. La clave viaja por la entrada estándar del comando, no por
        sus argumentos, y no se guarda en ninguna parte de la ventana."""
        payload = json.dumps({"clave": key, "direccion": address})
        search = provider == "tavily"
        args = ("--clave-busqueda",) if search else ("--clave-ia", provider)
        if self.checking:
            return
        self.checking = True        # probarla tarda unos segundos: el botón lo dice

        def done(reply):
            self.checking = False
            if reply.get("ok"):
                self.key_for = ""
                if search:
                    self.puente.notice.emit(self.t("search.key_saved"))
                    self._apply()           # se usa ya, sin reiniciar
                    self._go("")
                else:
                    self.puente.notice.emit(self.t("engine.key_saved", count=reply.get("modelos", 0)))
                    self._connected(provider)
                self._load("config", "--get-config")
            else:
                self.puente.notice.emit(str(reply.get("error") or self.t("notify.failed")))
            self._refresh()
        self._ask(done, *args, por=lambda *a: self._torvis_input(a, payload))
        self.ia_changed.emit()

    @Slot(str, str, str)
    def guardarClaveVoz(self, service, key, region):
        """La clave de Azure o ElevenLabs, al llavero. Como la de la IA, viaja por la entrada estándar
        de «torvis --set», nunca en sus argumentos. Azure necesita además la región de su recurso."""
        if service not in ("azure", "elevenlabs") or not key.strip():
            return
        args = ["--set", f"{service}.key", "-"]
        if service == "azure" and region.strip():
            args += ["--set", "azure.region", region.strip()]
        name = "Azure" if service == "azure" else "ElevenLabs"

        def done(reply):
            if reply.get("ok"):
                self.puente.notice.emit(self.t("voices.key_saved").replace("{service}", name))
                self.eleven = None          # con otra clave, otras voces
                self._load("config", "--get-config")
            else:
                self.puente.notice.emit(str(reply.get("error") or self.t("notify.failed")))
            self._refresh()
        self._ask(done, *args, por=lambda *a: self._torvis_input(a, key.strip() + "\n"))

    @Slot()
    def cancelarClave(self):
        self.key_for = ""
        self.ia_changed.emit()

    def _torvis_input(self, args, text):
        try:
            return json.loads(self._execute(args, text).stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return {"ok": False, "error": self.puente.tr("notify.failed")}

    @Slot(str)
    def conectar(self, provider):
        if provider in KEY_FORM:       # la clave se pega aquí, no en una terminal
            self.key_for = provider
            self.ia_changed.emit()
            return
        if provider in motores.MENUS:
            self._go("formas", menu=provider)
            return
        # Con una clave ya guardada, o si entra Claude Code en su terminal, no
        # hay cambio que esperar.
        wait = provider not in (*motores.OWN_LOGIN, "ollama") and (
            provider in motores.ACCOUNT or not motores.conectado(provider, self.config or {}))

        def done(reply):
            if not reply.get("ok"):
                if self.waiting == provider:
                    self.waiting = ""
                    if provider == "tavily":
                        self._go("")
                self.puente.notice.emit(str(reply.get("error") or self.t("notify.failed")))
            elif self.waiting == provider:
                self.started = True
            self._refresh()
        if wait:
            self.waiting, self.started = provider, False
            if provider == "tavily":
                self._go("conectar")
        self._ask(done, *(("--conectar-busqueda",) if provider == "tavily" else ("--conectar-ia", provider)))
        self._refresh()

    @Slot()
    def reintentar(self):
        """El navegador no se abrió o se cerró sin entrar: empezar de nuevo, primero cancelando el intento de antes."""
        provider = self.waiting
        if provider not in motores.ACCOUNT:
            return
        self.started = False

        def again(reply):
            if self.waiting == provider:        # nadie canceló entretanto
                self.conectar(provider)
        self._ask(again, "--cancelar-ia")
        self.ia_changed.emit()

    @Slot(str)
    def enTerminal(self, order):
        """Abre una terminal con una de las órdenes que la ventana enseña («torvis --conectar spotify»)."""
        what = motores.para_terminal(order)
        if what is None:
            return

        def done(reply):
            self.puente.notice.emit(self.t("window.terminal_opened") if reply.get("ok")
                                    else str(reply.get("error") or self.t("notify.failed")))
        self._ask(done, "--en-terminal", *what)

    @Slot(str)
    def desconectar(self, provider):
        def done(reply):
            if not reply.get("ok") or reply.get("aviso"):
                self.puente.notice.emit(str(reply.get("aviso") or reply.get("error") or self.t("notify.failed")))
            if reply.get("ok") and (provider == "tavily" or reply.get("activo")):
                if reply.get("activo"):         # era la IA en uso: Torvis vuelve a Claude
                    for key in ("motor.tipo", "motor.proveedor", "motor.modelo"):
                        self.draft.pop(key, None)
                self._apply()
            self._load("config", "--get-config")
        self._ask(done, *(("--desconectar-busqueda",) if provider == "tavily" else ("--desconectar-ia", provider)))

    def _arrived(self):
        """Llegó la configuración: ¿terminó de entrar en lo que se esperaba?"""
        waiting = self.waiting
        account = motores.ACCOUNT.get(waiting)
        if not waiting:
            return
        if account:
            # Manda el estado de este intento, no si ya había una sesión guardada.
            login = motores.acceso(waiting, self.config or {})
            if not self.started or login.get("estado") == "en curso":
                return
            self.waiting, self.started = "", False
            if login.get("estado") == "conectado":
                self._connected(account)
            elif login.get("estado") != "cancelado":
                self.puente.notice.emit(str(login.get("error") or self.t("notify.failed")))
        elif motores.conectado(waiting, self.config or {}):
            self.waiting = ""
            if waiting == "tavily":
                self._apply()
                self._go("")
            else:
                self._connected(waiting)

    def _connected(self, provider):
        """Dentro: directo a sus modelos; si ya era la IA en uso, clave nueva."""
        if motores.en_uso(self.config or {})[0] == provider:
            self._apply()
        if self.guided:
            self.elegirServicio(provider)
        else:
            self.verModelos(provider)

    @Slot(str)
    def elegirServicio(self, provider):
        """En la bienvenida: ese servicio, con el modelo que recomiende."""
        self._go("")
        if provider == "claude":
            self.elegirModelo("claude", "sonnet")
            return
        self.choosing = provider
        self.recargarModelos()

    def _choose(self):
        provider, self.choosing = self.choosing, ""
        if not provider:
            return
        model, error = motores.recomendado(self.models, provider)
        if model:
            self.elegirModelo(provider, model)
        else:
            self.puente.notice.emit(error or self.t("engine.guided_empty"))

    @Slot()
    def verUso(self):
        QDesktopServices.openUrl(QUrl(USAGE))

    # --- propiedades para QML

    @Property("QVariantMap", notify=changed)
    def valores(self):
        return self._values()

    @Property("QVariantMap", notify=changed)
    def borrador(self):
        return self.draft

    @Property("QVariantMap", notify=changed)
    def listas(self):
        return self.data

    @Property(bool, notify=changed)
    def flotante(self):
        """El aviso flotante, mientras el usuario no lo apague."""
        return str(self._values().get("desktop.flotante", True)).lower() != "false"

    @Property(float, notify=changed)
    def letra(self):
        """Cuánto se agranda la letra: lo elegido en Personal o, si no, lo que pide el sistema."""
        return accesible.escala(self._values().get("desktop.letra"), self.text_scale)

    @Property(bool, constant=True)
    def windows(self):
        """Para no ofrecer en Windows lo que solo existe en Linux."""
        return sistema.WINDOWS

    @Property(bool, constant=True)
    def flotantePosible(self):
        return QGuiApplication.platformName() in ("windows", "xcb")

    @Property(bool, notify=changed)
    def lista(self):
        """Si ya llegó la configuración."""
        return self.config is not None

    @Property(int, notify=changed)
    def pendientes(self):
        return len(self.draft)

    @Property(bool, notify=changed)
    def guardando(self):
        return self.saving

    @Property(bool, notify=changed)
    def reiniciar(self):
        return self.restart

    @Property(str, notify=changed)
    def fallo(self):
        return self.error

    @Property(bool, notify=changed)
    def probando(self):
        return self.previewing

    @Property(str, notify=changed)
    def muestra(self):
        return self.sample

    @Property("QVariantMap", notify=ia_changed)
    def ia(self):
        return {**motores.resumen(self._values(), self.draft, self.t), "cambiando": self.changing}

    @Property("QVariantList", notify=ia_changed)
    def guia(self):
        return motores.guia(self._values(), self.t, self.choosing)

    @Property(bool, notify=ia_changed)
    def eligiendo(self):
        return bool(self.choosing)

    @Property(bool, notify=ia_changed)
    def comprobando(self):
        return self.checking

    @Property("QVariantMap", notify=ia_changed)
    def iaVista(self):
        """La pantalla abierta de la IA; sin «vista», la del modelo en uso."""
        if self.key_for:
            return {"vista": "clave", "proveedor": self.key_for, "nombre": motores.nombre(self.key_for, self.t)}
        if self.waiting:
            return {"vista": "espera", "cuenta": self.waiting in motores.ACCOUNT, "empezado": self.started,
                    **motores.espera(self.waiting, self.started, self.config or {}, self.t)}
        if self.view == "modelos":
            title = self.t("engine.pick_from", name=motores.nombre(self.only, self.t)) if self.only \
                else self.t("engine.pick")
            return {"vista": "modelos", "titulo": title, "plan": self.only in motores.CHATGPT,
                    "filas": motores.modelos(self.models, self._values(), self.t, self.query, self.only, self.shown)}
        if self.view in ("conectar", "formas"):
            title = self.t("engine.connect_to", name=motores.nombre(self.menu, self.t)) if self.menu \
                else self.t("engine.connect")
            return {"vista": "conectar", "titulo": title, "nota": "" if self.menu else self.t("engine.connect_hint"),
                    "filas": motores.conectar(self.config or {}, self.models, self.t, self.menu)}
        return {"vista": ""}

    # --- servicio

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
        if getattr(self.puente, "canal", None):
            if verb == "restart":
                ask_reopen()
            self.puente._send({"cmd": verb})
            return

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
        self.puente.notice.emit(self.t("window.service_by_hand"))
