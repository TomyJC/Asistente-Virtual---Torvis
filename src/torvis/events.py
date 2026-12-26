"""Bus de eventos local: el estado de Torvis para los frontends (el plugin de
Noctalia y la interfaz propia, torvis.interfaz).

Socket Unix de flujo en $XDG_RUNTIME_DIR/torvis/events.sock, dentro de una
carpeta 0700. Cada cliente manda una línea JSON con "cmd":

  {"cmd": "subscribe"}                              un snapshot y luego un evento por línea
  {"cmd": "approve", "id": "...", "answer": true}   responde {"ok": ...}
  {"cmd": "toggle_pause"}                           responde {"ok": true}
  {"cmd": "from_panel"}                             ¿quien pregunta desciende del panel o de la ventana?
  {"cmd": "listen", "action": "..."}                oír el equipo: start, stop, toggle, read o clear
  {"cmd": "ask", "text": "..."}                     una orden escrita; responde {"ok": ...}
  {"cmd": "show_interface"}                         abre la interfaz propia (o la muestra)

Solo se aceptan procesos del mismo usuario (SO_PEERCRED). Aprobar y escribir
una orden exigen además que quien lo pide descienda de un frontend de
confianza y no del proceso de Claude: si no, Claude podría aprobarse a sí mismo
una acción ejecutando `torvis --approve`, o darse órdenes con `torvis --ask`.

Frontends de confianza: Noctalia, por el nombre de su programa, y la interfaz
propia, que es Python y no se distingue por el nombre. A esa la arranca este
mismo Torvis (trust_frontend), que guarda su PID y su hora de inicio: una copia
que arranque otro proceso (Claude incluido) no es de confianza.

Un fallo aquí nunca debe tumbar a Torvis: el frontend es un extra.
"""
import json
import os
import secrets
import sys
import threading
import time
import uuid
from functools import partial
from pathlib import Path

from . import canal, sistema
from .policy import preview

MAX_LINE = 64 * 1024
MAX_ASK = 2000   # caracteres de una orden escrita; una orden por voz rara vez pasa de 300
WINDOW = object()   # quien habla por el canal privado de la ventana
PASS_SECONDS = 60
SHOW = {"event": "show_interface"}
TRUSTED_FRONTENDS = {"noctalia"}


def socket_path():
    return sistema.runtime_home() / "torvis" / "events.sock"


# --- Origen de una petición -------------------------------------------------

def parent_of(pid):
    """PPID leído de /proc. El nombre del proceso va entre paréntesis y puede
    contener espacios o paréntesis, así que se corta por el último «)»."""
    if sistema.WINDOWS:
        # Windows no reasigna los hijos al morir el padre: el PPID sigue apuntando a quien los lanzó.
        return sistema.parent_of(pid)
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    fields = stat.rsplit(")", 1)[1].split()
    return int(fields[1]) if len(fields) > 1 else None


def start_of(pid):
    """Hora de inicio del proceso (en tics desde el arranque): con el PID,
    lo identifica aunque el PID se reutilice."""
    if sistema.WINDOWS:
        return sistema.started_at(pid)
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    fields = stat.rsplit(")", 1)[1].split()
    return int(fields[19]) if len(fields) > 19 else None


def exe_of(pid):
    try:
        return os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        return None


def approval_allowed(peer_pid, forbidden, parent=parent_of, exe=exe_of, session=sistema.session_of,
                     own=(), start=start_of):
    """True si el proceso desciende de un frontend de confianza y de ningún
    proceso prohibido (el de Claude). Se mira también la sesión: Claude corre en
    su propia sesión y sus hijos la heredan salvo que hagan setsid.

    own son los frontends que arrancó este Torvis, como pares (PID, inicio)."""
    own = {pid: began for pid, began in own if pid and began is not None}
    forbidden = {p for p in forbidden if p}
    if not sistema.WINDOWS:     # Windows no tiene sesiones: lo que cuenta es el árbol de procesos
        try:
            if forbidden and session(peer_pid) in forbidden:
                return False
        except OSError:
            return False
    trusted = False
    pid, seen = peer_pid, set()
    while pid and pid > 1 and pid not in seen and len(seen) < 64:
        if pid in forbidden:
            return False
        seen.add(pid)
        if exe(pid) in TRUSTED_FRONTENDS or pid in own and start(pid) == own[pid]:
            trusted = True
        pid = parent(pid)
    return trusted


def from_engine(peer_pid, forbidden, parent=parent_of, session=sistema.session_of):
    """True si la petición viene del proceso de Claude o de uno de sus hijos."""
    forbidden = {p for p in forbidden if p}
    if not forbidden:
        return False
    if not sistema.WINDOWS:
        try:
            if session(peer_pid) in forbidden:
                return True
        except OSError:
            return True
    pid, seen = peer_pid, set()
    while pid and pid > 1 and pid not in seen and len(seen) < 64:
        if pid in forbidden:
            return True
        seen.add(pid)
        pid = parent(pid)
    return False


# Estados en los que hay algo que interrumpir.
BUSY = {"thinking", "speaking", "approval"}


# --- Autorizaciones pendientes ----------------------------------------------

class Approval:
    def __init__(self, tool, summary, detail=""):
        self.id = uuid.uuid4().hex
        self.tool = tool
        self.summary = summary
        self.detail = detail        # la operación exacta: se ve, no se lee en voz alta
        self.answer = None
        self.done = threading.Event()

    def resolve(self, answer):
        """La primera respuesta gana (voz o clic); las siguientes se ignoran."""
        if self.done.is_set():
            return False
        self.answer = answer is True
        self.done.set()
        return True

    def public(self):
        short, more = preview(self.detail)
        return {"id": self.id, "tool": self.tool, "summary": self.summary, "detail": self.detail,
                "preview": short, "more": more}


class NullBus:
    """Sin frontend: los mismos métodos, sin efecto."""

    def start(self):
        return self

    def stop(self):
        pass

    def set_state(self, state):
        pass

    def set_conversation(self, active, wake=False):
        pass

    def heard(self, text):
        pass

    def say(self, text, gap=" "):
        pass

    def error(self, text):
        pass

    def request_approval(self, tool, summary, detail=""):
        return None

    def finish_approval(self, approval, answer):
        pass

    def enroll_pending(self):
        return False

    def setting_up(self):
        return False

    def trying(self):
        return False

    def replying(self):
        return False

    def tried(self, text, named):
        pass

    def take_enroll(self):
        return None

    def enroll_progress(self, info):
        pass

    def reset_pending(self):
        return False

    def take_reset(self):
        return False

    def session_reset(self, error=None):
        pass

    def level(self, rms, threshold):
        pass

    def set_microphone(self, name):
        pass

    def set_tasks(self, tasks, order=None):
        pass

    def on_cancel_task(self, handler):
        pass

    def set_listening(self, state):
        pass

    def take_interrupt(self):
        return False

    def ask_pending(self):
        return False

    def take_ask(self):
        return None

    def set_day(self, items, mails=()):
        pass


class EventBus(NullBus):
    def __init__(self, path=None, pause=None, forbidden=lambda: (), out=partial(print, flush=True)):
        self.path = Path(path or socket_path())
        self.pause = pause                 # PauseSwitch o None
        self.forbidden = forbidden         # PIDs que no pueden aprobar (Claude)
        self.out = out
        self.lock = threading.Lock()
        self.subscribers = []
        self.state = "starting"
        self.last_heard = ""
        self.answer = []                   # frases de la respuesta en curso
        self.approval = None
        self.paused = False
        self.enroll = threading.Event()   # el panel pidió configurar la voz
        self.enroll_mode = "new"
        # La bienvenida está abierta: Torvis no habla ni atiende hasta que termine (sí graba la huella).
        self.welcome_open = False
        self.welcome_listen = False         # en un paso para probar el micrófono: oye, pero no hace nada
        self.welcome_reply = False          # y, además, dice en voz alta si estuvo bien dicho
        self.setup_until = 0.0              # al arrancar sin bienvenida hecha, hasta que la ventana confirme
        self.reset_requested = threading.Event()
        self.interrupt_requested = threading.Event()   # el panel o una tecla piden parar
        self.ask_lock = threading.Lock()
        self.ask_text = None               # orden escrita en el panel, aún sin atender
        self.last_error = None
        self.conversation = False
        self.wake = False                  # la ventana es la de un «Torvis» a secas
        self.tasks = []                    # tareas en segundo plano en curso
        self.order = None                  # la orden que se está haciendo ahora
        self.change_engine = None          # pasa a la IA guardada (lo pone cli.run)
        self.cancel_task = None            # cancela una tarea (lo pone el asistente)
        self.listener = None               # oido.Listener, si Torvis puede oír el equipo (lo pone cli.run)
        self.listening = None              # su estado, para la barra y el panel
        self.microphone = None             # micrófono real en uso, si se sabe
        self.day = None                    # el resumen del día, para la tarjeta del panel
        self.frontends = {}                # interfaces que arrancó este Torvis: PID → inicio
        self.window_ready = False          # la ventana que arrancó este Torvis ya recibe avisos
        self.show_pending = False          # le pidieron mostrarse antes de eso
        self.show_interface = None         # abre o muestra la interfaz propia (lo pone cli.run)
        self.reload_shortcuts = None       # vuelve a poner los atajos (Windows, lo pone cli.run)
        self.release_shortcuts = None      # los suelta un momento, para teclear uno nuevo en Ajustes
        self.finish = None                 # cierra Torvis, y con True lo vuelve a arrancar (lo pone cli.run)
        self.passes = {}                   # pases vigentes de la ventana → cuándo caducan
        self.server = None
        self.running = False
        self.thread = None

    # Frontends propios --------------------------------------------------------

    def trust_frontend(self, pid):
        """Confía en una interfaz que acaba de arrancar este Torvis."""
        self.window_ready = self.show_pending = False
        began = start_of(pid)
        if began is not None:
            with self.lock:
                self.frontends[pid] = began

    def forget_frontend(self, pid):
        with self.lock:
            self.frontends.pop(pid, None)

    def show_window(self):
        """Que la ventana se muestre. Si aún está cargando (al abrir Torvis desde el menú, lo normal),
        el aviso se perdía y no salía nada: se le repite en cuanto se conecte."""
        with self.lock:
            self.show_pending = not self.window_ready
        self.publish(SHOW)

    def from_frontend(self, pid):
        """Si la petición viene de un frontend de confianza y no de Claude."""
        if pid is WINDOW:
            return True
        if pid is None:
            return False
        with self.lock:
            own = tuple(self.frontends.items())
        return approval_allowed(pid, set(self.forbidden()), own=own)

    # Ciclo de vida -----------------------------------------------------------

    def start(self):
        try:
            server = canal.listen(self.path)
        except OSError as exc:
            self.out(f"Aviso: sin frontend; no pude abrir {self.path} ({exc}).")
            return self
        self.server = server
        self.running = True
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(1)
        with self.lock:
            for conn in self.subscribers:
                conn.close()
            self.subscribers = []
        if self.server:
            self.server.close()

    # Estado que publica Torvis ----------------------------------------------

    def snapshot(self):
        return {"event": "snapshot", "state": self.state, "paused": self.paused,
                "heard": self.last_heard, "answer": "".join(self.answer),
                "approval": self.approval.public() if self.approval else None,
                "error": self.last_error, "reset_pending": self.reset_pending(),
                "conversation": self.conversation, "wake": self.wake, "tasks": self.tasks,
                "order": self.order, "microphone": self.microphone, "day": self.day,
                "listening": self.listening}

    def publish(self, event):
        line = (json.dumps(event, ensure_ascii=False) + "\n").encode()
        with self.lock:
            alive = []
            for conn in self.subscribers:
                try:
                    conn.sendall(line)
                    alive.append(conn)
                except OSError:
                    conn.close()
            self.subscribers = alive

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.publish({"event": "state", "state": state})

    def set_conversation(self, active, wake=False):
        """Torvis escucha sin pedir su nombre. wake: es la ventana corta tras
        un «Torvis» a secas (espera tu orden), no el modo conversación."""
        active = bool(active)
        wake = active and bool(wake)
        if (self.conversation, self.wake) != (active, wake):
            self.conversation, self.wake = active, wake
            self.publish({"event": "conversation", "active": active, "wake": wake})

    def heard(self, text):
        self.last_heard = text
        self.answer = []
        self.last_error = None
        self.publish({"event": "heard", "text": text})

    def say(self, text, gap=" "):
        """Una frase de la respuesta. gap es lo que la separa de la anterior:
        sin sus saltos y su sangría, el código llegaba en una sola línea."""
        self.answer.append(gap + text if self.answer else text)
        self.publish({"event": "say", "text": text, "gap": gap})

    def error(self, text):
        self.last_error = text
        self.publish({"event": "error", "text": text})

    def level(self, rms, threshold):
        """Nivel del micrófono para el medidor del panel. Llega unas once veces
        por segundo: sin nadie suscrito no se envía nada."""
        with self.lock:     # quien acaba de recibir su foto ya cuenta
            if not self.subscribers:
                return
        self.publish({"event": "level", "rms": round(float(rms), 5), "threshold": threshold})

    def set_day(self, items, mails=()):
        """El resumen del día: lo que viene y los correos importantes (remitente
        y asunto de Gmail). Son datos para mostrar, nunca órdenes."""
        self.day = {"items": list(items or [])[:10],
                    "correos": [{"de": m.get("de", ""), "asunto": m.get("asunto", "")} for m in (mails or [])][:5]}
        self.publish({"event": "day", **self.day})

    def notice(self, text):
        """Un aviso corto fuera de la conversación, donde no hay notify-send (Windows)."""
        self.publish({"event": "notice", "text": str(text)})

    def set_microphone(self, name):
        if name != self.microphone:
            self.microphone = name
            self.publish({"event": "microphone", "name": name})

    def set_listening(self, state):
        """Si oye lo que suena en el equipo, y las últimas frases (oido.py)."""
        self.listening = state
        self.publish({"event": "listening", **state})

    def on_change_engine(self, handler):
        """handler(): empieza a cambiar de IA; el resultado llega como evento."""
        self.change_engine = handler

    def on_cancel_task(self, handler):
        """handler(número) -> bool: cancela una tarea en segundo plano."""
        self.cancel_task = handler

    def set_tasks(self, tasks, order=None):
        """Las tareas en segundo plano en curso, [{"texto": …}], y la orden
        que Torvis hace ahora (su texto, o None). La barra cuenta todo en un
        círculo sobre el icono."""
        tasks = [{"id": int(task.get("id") or 0), "texto": str(task.get("texto", ""))[:200],
                  "minutos": max(0, int(task.get("minutos") or 0)), "espera": bool(task.get("espera"))}
                 for task in tasks]
        order = str(order)[:200] if order else None
        if (tasks, order) != (self.tasks, self.order):
            self.tasks, self.order = tasks, order
            self.publish({"event": "tasks", "tasks": tasks, "order": order})

    def reset_pending(self):
        return self.reset_requested.is_set()

    def take_reset(self):
        if not self.reset_pending():
            return False
        self.reset_requested.clear()
        return True

    def take_interrupt(self):
        if not self.interrupt_requested.is_set():
            return False
        self.interrupt_requested.clear()
        return True

    def ask_pending(self):
        return self.ask_text is not None

    def take_ask(self):
        """La orden escrita pendiente, o None. Cada orden se entrega una vez."""
        with self.ask_lock:
            text, self.ask_text = self.ask_text, None
        return text

    def session_reset(self, error=None):
        if error is None:
            self.last_heard = ""
            self.answer = []
            self.last_error = None
        self.publish({"event": "session_reset", "ok": error is None, "error": error})

    def request_approval(self, tool, summary, detail=""):
        approval = Approval(tool, summary, detail)
        self.approval = approval
        self.publish({"event": "approval", **approval.public()})
        return approval

    def finish_approval(self, approval, answer):
        if approval is None:
            return
        approval.resolve(answer)
        if self.approval is approval:
            self.approval = None
        self.publish({"event": "approval_done", "id": approval.id, "answer": approval.answer})

    # Servidor -----------------------------------------------------------------

    def enroll_pending(self):
        return self.enroll.is_set()

    SETUP_GRACE = 120

    def begin_setup(self, clock=None):
        """Al arrancar sin la bienvenida hecha: callado mientras se abre. Si ninguna ventana la abre
        en SETUP_GRACE segundos (Torvis sin ventana, o el panel cerrado), habla como siempre."""
        self.setup_until = (clock or time.monotonic)() + self.SETUP_GRACE

    def setting_up(self, clock=None):
        return self.welcome_open or (clock or time.monotonic)() < self.setup_until

    def trying(self):
        """La bienvenida está en un paso para probar a hablarle."""
        return self.welcome_listen and self.setting_up()

    def replying(self):
        return self.welcome_reply and self.trying()

    def tried(self, text, named):
        """Lo que oyó en ese paso, y si empezaba por «Torvis». Solo se enseña."""
        self.publish({"event": "tried", "text": text.strip().rstrip(".")[:200], "named": bool(named)})

    def take_enroll(self):
        """El modo pedido («new» o «add»), o None si no hay petición."""
        if not self.enroll.is_set():
            return None
        self.enroll.clear()
        return self.enroll_mode

    def enroll_progress(self, info):
        self.publish({"event": "enroll", **info})

    def _serve(self):
        while self.running:
            self._watch_pause()
            try:
                conn = self.server.accept(0.25)
            except (OSError, ValueError):
                return
            if conn is not None:
                threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _watch_pause(self):
        """La pausa la cambia un manejador de señal: aquí se nota y se publica,
        fuera del manejador."""
        paused = bool(self.pause and self.pause.is_paused())
        if paused != self.paused:
            self.paused = paused
            self.publish({"event": "paused", "paused": paused})

    def _handle(self, conn):
        keep = False
        try:
            pid, uid = canal.caller(conn)
            if pid is not None and not sistema.WINDOWS and uid != os.getuid():
                return
            conn.settimeout(2)
            request = self._read_request(conn)
            if request is None:
                return
            if request.get("cmd") == "subscribe":
                self._subscribe(conn, pid in self.frontends)
                keep = True
            else:
                conn.sendall((json.dumps(self._answer(pid, request), ensure_ascii=False) + "\n").encode())
        except OSError:
            pass
        finally:
            if not keep:
                conn.close()

    def _subscribe(self, conn, window=False):
        with self.lock:
            conn.sendall((json.dumps(self.snapshot(), ensure_ascii=False) + "\n").encode())
            if window:
                if self.show_pending:
                    conn.sendall((json.dumps(SHOW) + "\n").encode())
                self.window_ready, self.show_pending = True, False
            self.subscribers.append(conn)

    def serve_window(self, source, sink):
        """La ventana que acaba de arrancar este Torvis, por su canal privado."""
        self.window_ready = self.show_pending = False
        canal.serve_window(source, sink, lambda request: self._answer(WINDOW, request),
                           partial(self._subscribe, window=True))

    def _from_engine(self, pid):
        """Si lo pide la IA. Quien no se sabe quién es, cuenta como ella."""
        return pid is not WINDOW and (pid is None or from_engine(pid, set(self.forbidden())))

    def _pass(self):
        """Un secreto de un minuto para las órdenes que ejecuta la ventana."""
        now, secret = time.monotonic(), secrets.token_urlsafe(32)
        with self.lock:
            self.passes = {k: v for k, v in self.passes.items() if v > now}
            self.passes[secret] = now + PASS_SECONDS
        return secret

    def _valid_pass(self, secret):
        if not isinstance(secret, str):
            return False
        now = time.monotonic()
        with self.lock:
            valid = [k for k, v in self.passes.items() if v > now]
        return any(secrets.compare_digest(k.encode(), secret.encode()) for k in valid)

    def _answer(self, pid, request):
        """La respuesta a una petición. pid es quien la hace, WINDOW si es la
        ventana por su canal privado o None si no se sabe."""
        command = request.get("cmd")
        if command == "approve":
            return self._approve(pid, request)
        elif command == "ask":
            return self._ask(pid, request)
        elif command == "toggle_pause" and self.pause:
            self.pause.toggle()
            return {"ok": True}
        elif command == "from_panel":
            # «torvis --conectar-ia» lo pregunta: solo dice si quien llama
            # desciende de la ventana que arrancó este Torvis.
            return {"ok": self.from_frontend(pid) or self._valid_pass(request.get("pase"))}
        elif command == "pase":
            if pid is not WINDOW:
                return {"ok": False, "error": "solo desde la ventana de Torvis"}
            return {"ok": True, "pase": self._pass()}
        elif command in ("restart", "stop"):
            # Donde no hay systemd, la ventana se lo pide al propio Torvis.
            if not self.from_frontend(pid):
                return {"ok": False, "error": "solo desde el panel de Torvis"}
            if self.finish is None:
                return {"ok": False, "error": "Torvis no puede hacerlo desde aquí."}
            self.finish(command == "restart")
            return {"ok": True}
        elif command == "enroll":
            # Grabar la huella cambia a quién escucha Torvis: solo desde el
            # panel, nunca desde Claude (igual que aprobar).
            if self.from_frontend(pid):
                self.enroll_mode = "add" if request.get("mode") == "add" else "new"
                self.enroll.set()
                return {"ok": True}
            else:
                return {"ok": False, "error": "solo desde el panel de Torvis o por voz"}
        elif command == "welcome":
            # Que Torvis calle mientras se configura: solo desde el panel o la ventana.
            if not self.from_frontend(pid):
                return {"ok": False, "error": "solo desde el panel de Torvis"}
            # Con «seconds», callado ese rato salvo que se renueve: el panel de Noctalia no avisa al
            # ocultarse, así que la renueva mientras se ve. Sin él, hasta que la ventana la cierre.
            seconds = request.get("seconds")
            timed = isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and 0 < seconds <= 600
            opened = request.get("open") is True
            self.welcome_open = opened and not timed
            self.welcome_listen = opened and request.get("listen") is True
            self.welcome_reply = self.welcome_listen and request.get("reply") is True
            self.setup_until = time.monotonic() + seconds if opened and timed else 0.0
            return {"ok": True}
        elif command == "interrupt":
            # Parar es inofensivo: vale desde el panel, una tecla de Niri o
            # la terminal, pero no desde el propio Claude.
            if self._from_engine(pid):
                reply = {"ok": False, "error": "Claude no puede interrumpir a Torvis"}
            elif self.state not in BUSY:
                reply = {"ok": False, "error": "Torvis no está haciendo nada ahora."}
            else:
                self.interrupt_requested.set()
                reply = {"ok": True}
            return reply
        elif command == "cancel_task":
            # Como parar: inofensivo, pero no desde el propio Claude.
            number = request.get("id")
            if self._from_engine(pid):
                reply = {"ok": False, "error": "Claude no puede cancelar tareas"}
            elif not isinstance(number, int) or isinstance(number, bool) or self.cancel_task is None:
                reply = {"ok": False, "error": "tarea no válida"}
            elif not self.cancel_task(number):
                reply = {"ok": False, "error": "Esa tarea ya terminó."}
            else:
                reply = {"ok": True}
            return reply
        elif command == "show_interface":
            # Abrir la interfaz es inofensivo (aprobar sigue siendo cosa
            # del usuario dentro de ella), pero no desde el propio Claude.
            # Un desconocido (Windows) sí: es quien vuelve a pulsar el icono.
            if pid is not None and self._from_engine(pid):
                reply = {"ok": False, "error": "Claude no puede abrir la interfaz"}
            elif self.show_interface is None:
                reply = {"ok": False, "error": "Esta instalación no tiene la interfaz propia."}
            else:
                reply = self.show_interface()
            return reply
        elif command == "reload_shortcuts":
            # Solo relee la configuración, pero no es cosa de la IA.
            if self._from_engine(pid) or self.reload_shortcuts is None:
                return {"ok": False, "error": "Torvis no pone atajos aquí."}
            return {"ok": True, "avisos": self.reload_shortcuts()}
        elif command == "release_shortcuts":
            if self._from_engine(pid) or self.release_shortcuts is None:
                return {"ok": False, "error": "Torvis no pone atajos aquí."}
            self.release_shortcuts()
            return {"ok": True}
        elif command == "listen":
            return self._listen(pid, request)
        elif command == "change_engine":
            # Decide a quién van las órdenes del usuario: solo desde el
            # panel, nunca desde la IA que está trabajando.
            if not self.from_frontend(pid):
                reply = {"ok": False, "error": "solo desde el panel de Torvis"}
            elif self.change_engine is None:
                reply = {"ok": False, "error": "Torvis aún está arrancando."}
            else:
                self.change_engine()
                reply = {"ok": True, "running": True}
            return reply
        elif command == "reset_conversation":
            if not self.from_frontend(pid):
                reply = {"ok": False, "error": "solo desde el panel de Torvis o por voz"}
            elif (self.state != "listening" or self.paused or self.approval or self.enroll_pending()
                  or (self.pause and self.pause.is_paused())):
                reply = {"ok": False, "error": "Espera a que Torvis esté en reposo y reanuda la escucha."}
            elif self.reset_pending():
                reply = {"ok": False, "error": "Ya hay una conversación nueva pendiente."}
            else:
                self.reset_requested.set()
                reply = {"ok": True, "pending": True}
            return reply
        else:
            return {"ok": False, "error": "orden desconocida"}

    def _read_request(self, conn):
        data = b""
        while b"\n" not in data and len(data) < MAX_LINE:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
        try:
            request = json.loads(data.split(b"\n", 1)[0] or b"null")
        except ValueError:
            return None
        return request if isinstance(request, dict) else None

    def _approve(self, pid, request):
        approval = self.approval
        if approval is None or request.get("id") != approval.id:
            return {"ok": False, "error": "no hay ninguna autorización pendiente con ese id"}
        if not isinstance(request.get("answer"), bool):
            return {"ok": False, "error": "answer debe ser true o false"}
        if not self.from_frontend(pid):
            self.out("Aviso: se rechazó una aprobación que no venía del panel.")
            return {"ok": False, "error": "solo se aprueba desde el panel de Torvis o por voz"}
        approval.resolve(request["answer"])
        return {"ok": True}

    def _listen(self, pid, request):
        """Oír el equipo. Lo enciende el usuario (panel, tecla) o la IA; si fue
        la IA, se apaga solo cuando deja de leer. Borrar, solo el usuario."""
        listener, action = self.listener, request.get("action")
        if listener is None:
            return {"ok": False, "error": "Torvis no puede oír el equipo: está desactivado en Ajustes o falta parec."}
        engine = self._from_engine(pid)
        since = request.get("desde", 0)
        try:
            if action == "start":
                return {"ok": True, "siguiente": listener.start("ia" if engine else "usuario")}
            if action == "stop":
                listener.stop()
            elif action == "toggle" and not engine:
                listener.toggle()
            elif action == "clear" and not engine:
                listener.clear()
            elif action == "read" and isinstance(since, int) and not isinstance(since, bool):
                out = listener.read(since)
                # Para saber qué recibe la IA cuando pregunta por lo escuchado (se ve en el registro).
                trozos = out.get("texto", "").count("\n") + 1 if out.get("texto") else 0
                print(f"Lectura del equipo (desde {since}, IA={engine}): {trozos} trozos, "
                      f"escuchando={out.get('escuchando')}, error={out.get('error')}", file=sys.stderr, flush=True)
                return {"ok": True, **out}
            else:
                return {"ok": False, "error": "orden no válida"}
        except RuntimeError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "active": listener.active}

    def _ask(self, pid, request):
        """Una orden escrita en el panel. Pasa por la misma cola y la misma
        política de permisos que la voz. En pausa también se acepta: la pausa
        cierra el micrófono, no el asistente. Mientras Torvis trabaja, no: la
        orden se perdería o cortaría la tarea en curso sin que se note."""
        if not self.from_frontend(pid):
            self.out("Aviso: se rechazó una orden escrita que no venía del panel.")
            return {"ok": False, "error": "solo se escribe a Torvis desde su panel"}
        text = request.get("text")
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "La orden está vacía."}
        text = text.strip()
        if len(text) > MAX_ASK:
            return {"ok": False, "error": f"La orden es demasiado larga (máximo {MAX_ASK} caracteres)."}
        with self.ask_lock:
            if (self.state != "listening" or self.approval or self.enroll_pending()
                    or self.reset_pending() or self.ask_text is not None):
                return {"ok": False, "error": "Torvis está ocupado. Espera a que termine o pulsa Parar."}
            self.ask_text = text
        return {"ok": True}


# --- Cliente (lo usa el plugin a través de la línea de órdenes) ---------------

def connect(path=None, timeout=2):
    return canal.connect(path or socket_path(), timeout)


def request(payload, path=None):
    """Envía una orden y devuelve la respuesta."""
    with connect(path) as conn:
        conn.sendall((json.dumps(payload) + "\n").encode())
        data = b""
        while b"\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
    return json.loads(data.split(b"\n", 1)[0] or b"{}")


def subscribe(write, path=None):
    """Copia los eventos a write() línea a línea hasta que Torvis se cierre."""
    with connect(path) as conn:
        conn.sendall(b'{"cmd": "subscribe"}\n')
        conn.settimeout(None)
        buffer = b""
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                return
            buffer += chunk
            *lines, buffer = buffer.split(b"\n")
            for line in lines:
                if line.strip():
                    write(line.decode("utf-8", errors="replace"))
