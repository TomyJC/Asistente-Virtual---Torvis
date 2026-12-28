"""Bucle de conversación: escucha, delega en el agente y responde."""
import json
import os
import threading
import time
import traceback
from functools import partial
from pathlib import Path

from .agent import AutoModeUnavailable, Interrupted
from .espera import Espera
from .events import NullBus
from .narrator import Narrator
from .policy import (
    add_position_requested,
    briefing_requested,
    confirmation,
    critical,
    describe,
    end_requested,
    enroll_requested,
    exact,
    extract_command,
    extract_interruption,
    hallucinated,
    hush_requested,
    mentions_wake,
    reset_requested,
    stop_requested,
)
from .storage import atomic_json
from .tareas import MAX_TASKS, Tasks, background_request, cancel_requested

DETACHED = object()   # run_order: la orden siguió en segundo plano
FOLLOWUP_SECONDS = 8      # ventana para continuar tras un «Torvis» a secas
APPROVAL_TIMEOUT = 15     # espera máxima de una confirmación hablada
APPROVAL_SECONDS = 5      # duración máxima de la frase de confirmación
CLICK_TIMEOUT = 120       # espera máxima del clic en lo crítico (discos, arranque, cuentas)
INTERRUPT_SECONDS = 10    # duración máxima de una frase que interrumpe
# Duración máxima de una orden. Antes eran 20 s y un mensaje largo se cortaba
# aunque siguieras hablando; lo normal es que la termine el silencio.
COMMAND_SECONDS = 120
WELL_SAID = "Orden correcta."      # en la bienvenida, al probar a hablarle

# Torvis puede escribir a una tubería, y el usuario necesita ver cada línea
# mientras el agente trabaja: toda la salida va sin tampón.
echo = partial(print, flush=True)


class Assistant:
    """Une el agente con la entrada y salida elegidas (voz o teclado)."""

    def __init__(self, agent, ears, name="usuario", *, verbose=False,
                 text_approvals=False, show_transcripts=False, out=echo, bus=None, history=None,
                 conversation=0, voiceprint=None, notices=(), music_playing=None,
                 interruptible=False, briefing=None):
        self.agent = agent
        self.briefing = briefing   # resumen.Daily o None
        self.ears = ears
        self.name = name
        self.verbose = verbose
        # En modo teclado las confirmaciones son siempre por teclado.
        self.text_approvals = text_approvals or not ears.is_voice
        self.show_transcripts = show_transcripts
        self.out = out
        self.narrator = None   # solo mientras se ejecuta una orden con voz
        self.bus = bus or NullBus()   # estado para el frontend
        # La tarea principal y la reproducción en streaming avanzan en hilos
        # distintos. La reproducción real tiene prioridad sobre «Pensando».
        self.phase = "starting"
        self.playing = False
        self.state_lock = threading.RLock()
        if ears.is_voice:
            ears.on_processing = self.processing_voice
            ears.on_playback = self.playback_changed
            if hasattr(ears, "on_level"):
                ears.on_level = self.bus.level
        self.history = history
        # Modo conversación: segundos que sigue escuchando sin «Torvis» tras
        # cada respuesta. 0 lo desactiva. Solo tiene sentido con voz.
        self.conversation = conversation if ears.is_voice else 0
        # Con música sonando no se abre esa ventana: cada orden pide «Torvis» y
        # la música no baja mientras el usuario habla con otra persona.
        self.music_playing = music_playing or (lambda: False)
        # Interrumpir: mientras Claude trabaja o Torvis habla, un hilo sigue
        # escuchando por si dices «Torvis…». interrupt corta la tarea y la voz;
        # next_command es lo que dijiste después del nombre (None con «para»).
        # Con interruptible=False (el ajuste audio.interrupt) no se escucha
        # durante la tarea ni la para el panel.
        self.interruptible = interruptible
        self.interrupt = threading.Event()
        self.next_command = None
        self.watching = False      # el hilo de interrupción tiene el micrófono
        self.mic_paused = False    # una autorización necesita el micrófono
        self.mic_lock = threading.Lock()
        self.woke = False   # si la última frase empezó por «Torvis»
        # Una orden escrita en el panel se contesta en el panel, sin voz: se
        # escribe cuando no se puede hablar (en clase, en una llamada).
        self.silent = False
        # Huella de voz: {"file": Path, "enabled": bool, "strictness": str}, o
        # None si no está instalado el extra.
        self.voiceprint = voiceprint
        self.notices = list(notices)   # avisos que se dicen al arrancar (el correo caducó…)
        self.current_order = None      # la orden en marcha, para el círculo de la barra
        # Tareas en segundo plano: corren en sus propios procesos de Claude
        # mientras sigues hablando con Torvis; lo que necesitan de ti espera
        # a que Torvis quede libre (attend_tasks).
        self.tasks = Tasks(lambda text, approve, cancel: self.agent.run(
            text, approve, self.out, cancel=cancel, background=True), on_change=self.publish_tasks)
        # Captura y procesamiento comparten la misma secuencia, sin volver a espera
        # mientras se reconoce la voz o se transcribe una frase válida.
        if hasattr(ears, "on_phrase"):
            ears.on_phrase = self.phrase_heard
        self.before_hearing = None

    def set_state(self, phase):
        with self.state_lock:
            self.phase = phase
            self.publish_state()

    def publish_state(self):
        # Una autorización nunca desaparece mientras se pronuncia la pregunta.
        protected = self.phase in {"approval", "enrolling", "stopped"}
        state = "speaking" if self.playing and not protected else self.phase
        self.bus.set_state(state)

    def playback_changed(self, active):
        with self.state_lock:
            self.playing = active
            self.publish_state()

    def processing_voice(self):
        if self.phase not in {"approval", "enrolling"}:
            self.set_state("thinking")

    def say(self, text):
        self.out("Torvis: " + text)
        self.bus.say(text)
        if self.silent:
            return
        if self.ears.is_voice and self.phase not in {"approval", "enrolling"}:
            self.set_state("thinking")
        self.ears.say(text)

    def summary(self, tool, data):
        """Descripción breve para leer en voz alta. El detalle exacto no se recita."""
        title, detail = describe(tool, data)
        if tool == "Bash":
            return str(data.get("description")
                       or "Realizar una operación que necesita autorización")[:240]
        if tool in {"Write", "Edit"}:
            return title + ": " + str(data.get("file_path", ""))[-180:]
        return title + ": " + detail[:180]

    def approve(self, tool, data, task=None):
        """task: el texto de la tarea en segundo plano que pide la autorización."""
        if self.narrator:
            # Terminar lo que se estaba diciendo antes de preguntar: si no, el
            # micrófono oiría a Torvis en vez de la respuesta.
            self.narrator.drain()
        summary = self.summary(tool, data)
        if task:
            summary = f"en la tarea en segundo plano «{task}», {summary}"
        pending = self.agent.state_dir / "ultima-operacion.json"
        atomic_json(pending, {"tool": tool, "input": data})
        self.out("\nNecesito autorización para: " + summary)
        self.out("Detalle de la operación: " + str(pending))
        if self.verbose:
            self.out(json.dumps(data, ensure_ascii=False, indent=2))
        if self.text_approvals:
            try:
                answer = input("¿Lo hago? Escribe sí o no: ")
            except EOFError:
                # Un Ctrl+D en una autorización no autoriza, y no es un fallo
                # de la tarea: se rechaza la acción y se sigue.
                self.out("Sin confirmación: acción rechazada.")
                return False
            return confirmation(answer) is True
        if critical(tool, data):
            return self.approve_by_click(tool, summary, data)
        # La respuesta puede llegar por voz o con un clic en el panel; la
        # primera gana. hear() deja de escuchar en cuanto llega el clic.
        # Interrumpir a Torvis también la responde: con un «no».
        request = self.bus.request_approval(tool, summary, exact(tool, data))
        done = request.done.is_set if request else (lambda: False)
        def clicked():
            return done() or self.interrupt.is_set()
        # El micrófono pasa del hilo de interrupción a la confirmación.
        self.mic_paused = True
        self.mic_lock.acquire()
        self.set_state("approval")
        decision = False
        try:
            self.say("Necesito tu autorización para: " + summary + ". ¿Lo hago?")
            for attempt in range(2):
                if clicked and clicked():
                    break
                self.out("Esperando confirmación por voz…")
                self.ears.duck_now = True   # esperamos tu «sí» o «no»
                try:
                    answer = self.ears.hear(timeout=APPROVAL_TIMEOUT, max_seconds=APPROVAL_SECONDS,
                                            stop=clicked)
                finally:
                    self.ears.duck_now = False
                if clicked and clicked():
                    break
                if answer is None:
                    self.out("Sin confirmación: acción rechazada.")
                    return False
                self.out("Confirmación escuchada: " + answer)
                decision = confirmation(answer)
                if decision is not None:
                    return decision
                decision = False
                if attempt == 0:
                    self.say("No entendí. ¿Sí o no?")
            if self.interrupt.is_set():
                decision = False
                self.approval_cut = True
                self.out("Interrumpido: acción rechazada.")
            elif clicked and clicked():
                decision = request.answer
                self.out("Respuesta desde el panel: " + ("sí" if decision else "no"))
            return decision
        finally:
            self.mic_lock.release()
            self.mic_paused = False
            self.bus.finish_approval(request, decision)
            self.set_state("thinking")

    def approve_by_click(self, tool, summary, data, timeout=CLICK_TIMEOUT, clock=time.monotonic):
        """Lo crítico (formatear, particiones, arranque, cuentas): solo con un clic en
        la ventana. Un «sí» mal oído no puede borrar un disco. Sin ventana, es un no."""
        request = self.bus.request_approval(tool, summary, exact(tool, data))
        if request is None:
            self.say("Eso solo lo hago si lo confirmas con un clic en la ventana de Torvis, y no está abierta. "
                     "No lo hice.")
            return False
        self.set_state("approval")
        decision = False
        try:
            self.say("Necesito tu autorización para: " + summary.split(". Solo lo hago")[0]
                     + ". Esto solo lo confirmas con un clic en la ventana de Torvis.")
            deadline = clock() + timeout
            while not request.done.is_set() and not self.interrupt.is_set() and clock() < deadline:
                request.done.wait(0.1)
            if request.done.is_set():
                decision = request.answer is True
                self.out("Respuesta desde la ventana: " + ("sí" if decision else "no"))
            elif self.interrupt.is_set():
                self.approval_cut = True
                self.out("Interrumpido: acción rechazada.")
            else:
                self.out("Sin clic a tiempo: acción rechazada.")
            return decision
        finally:
            self.bus.finish_approval(request, decision)
            self.set_state("thinking")

    def heard(self, followup_until, wake=False):
        """Devuelve la orden sin el «Torvis» inicial, o None si no hay nada que hacer.

        wake: la ventana viene de un «Torvis» a secas, no del modo conversación;
        se anuncia distinto para que no parezca que la conversación sigue activa."""
        remaining = max(0, followup_until - time.monotonic())
        if self.ears.is_voice:
            self.out("Escuchando…" if not remaining else "Te escucho: di tu orden…" if wake
                     else "Escuchando; no hace falta decir «Torvis»…")
        # Con una ventana abierta Torvis espera tu orden: ahí sí baja la música.
        self.ears.duck_now = bool(remaining)
        self.bus.set_conversation(bool(remaining), wake=wake)
        self.set_state("listening")
        try:
            raw = self.ears.hear(timeout=remaining or None, max_seconds=COMMAND_SECONDS,
                                 stop=lambda: self.bus.enroll_pending() or self.bus.reset_pending()
                                 or self.bus.ask_pending() or self.bus.setting_up() or self.mail_waiting()
                                 or self.tasks_waiting())
        finally:
            self.ears.duck_now = False
            self.bus.set_conversation(False)
        if raw is None:
            return None
        if self.show_transcripts and self.ears.is_voice:
            self.out("Transcripción local: " + raw)
        if self.ears.is_voice and hallucinated(raw):
            return None   # ruido que Whisper convirtió en frase de subtítulos
        command = extract_command(raw)
        self.woke = command is not None or not self.ears.is_voice
        # Sin voz no hace falta decir «Torvis»; con voz, solo durante la ventana.
        if command is None and (not self.ears.is_voice or remaining):
            command = raw
        if command is None or not raw:
            return None
        return command

    def try_out(self):
        """Una frase de prueba en la bienvenida: se enseña lo oído y no se hace nada con ello."""
        try:
            raw = self.ears.hear(max_seconds=COMMAND_SECONDS,
                                 stop=lambda: not self.bus.trying() or self.bus.enroll_pending())
        except EOFError:
            raise
        except Exception as exc:        # sin micrófono, la bienvenida sigue: ahí se elige otro
            self.out(f"Aviso: no pude escuchar ({type(exc).__name__}).")
            time.sleep(1)
            return
        self.ears.near_miss = None      # una prueba no ofrece aprender la voz desde otro sitio
        if raw and not hallucinated(raw) and self.bus.trying():
            named = extract_command(raw) is not None
            self.bus.tried(raw, named)
            # En voz alta, solo si lo dijo bien: a la tele o a otra persona no les contesta.
            if named and self.bus.replying() and not self.silent:
                self.out("Torvis: " + WELL_SAID)
                self.ears.say(WELL_SAID)

    def publish_tasks(self):
        self.bus.set_tasks(self.tasks.public(), self.current_order)

    TASK_REFRESH_SECONDS = 30

    def watch_tasks(self, stop):
        """Actualiza los minutos de las tareas en la tarjeta del panel."""
        while not stop.wait(self.TASK_REFRESH_SECONDS):
            if self.tasks.running():
                self.publish_tasks()

    def tasks_waiting(self):
        """Una tarea en segundo plano pide una autorización o terminó, y no
        estás a mitad de una frase."""
        return self.phase != "hearing" and self.tasks.needs_attention()

    def attend_tasks(self):
        """Pregunta lo que piden las tareas en segundo plano y anuncia las
        que terminaron. Solo desde el bucle principal: tiene el micrófono."""
        while (approval := self.tasks.next_approval()) is not None:
            self.interrupt.clear()   # un «para» anterior no responde esta pregunta
            try:
                decision = self.approve(approval.tool, approval.data, task=approval.task.text)
            except Exception:
                decision = False
            approval.answer(decision)
            self.set_state("listening")
        for task in self.tasks.take_finished():
            ok = task.status == "terminada"
            self.remember(f"(en segundo plano) {task.text}", task.answer, ok=ok)
            if ok:
                self.say(f"Terminé la tarea en segundo plano. {task.answer}")
            else:
                self.say(f"La tarea en segundo plano «{task.text}» no pudo terminar.")

    def start_task(self, text, typed=False):
        """Arranca una tarea en segundo plano y responde al momento."""
        task = self.tasks.start(text)
        if task is None:
            reply = (f"Ya tengo {MAX_TASKS} tareas en segundo plano. Espera a que termine una "
                     "o di «cancela las tareas».")
        else:
            reply = "Vale, lo hago en segundo plano. Te aviso cuando termine."
        if typed:
            self.bus.heard(text)
            self.out("Torvis: " + reply)
            self.bus.say(reply)
        else:
            self.say(reply)

    def cancel_tasks(self):
        count = self.tasks.cancel_all()
        self.say("Cancelé las tareas en segundo plano. Puede haber cambios ya realizados."
                 if count else "No hay tareas en segundo plano.")

    def mail_waiting(self):
        """El aviso del correo está listo y no estás a mitad de una frase."""
        return bool(self.briefing and self.briefing.mail_ready() and self.phase != "hearing")

    def suggest_voiceprint(self):
        """Una sola vez: si se puede reconocer la voz y aún no se configuró."""
        if not (self.ears.is_voice and self.voiceprint and hasattr(self.ears, "record")):
            return
        voiceprint = Path(self.voiceprint["file"])
        flag = voiceprint.with_name("huella-sugerida")
        if voiceprint.exists() or flag.exists():
            return
        try:
            flag.touch()
        except OSError:
            return
        self.say("Consejo: puedo aprender tu voz para no hacer caso a la tele ni a otras personas. "
                 "Cuando quieras, di «Torvis, configura mi voz».")

    POSITION_COOLDOWN = 600   # no volver a ofrecer aprender una posición antes de 10 min

    def offer_position(self):
        """Si se rechazó una frase con «Torvis» que se parecía casi lo bastante
        a tu voz, probablemente eres tú desde otro sitio: se ofrece aprenderla.
        Nunca se aprende sin preguntar: así la tele no se cuela en la huella."""
        miss = getattr(self.ears, "near_miss", None)
        if not miss:
            return
        self.ears.near_miss = None
        now = time.monotonic()
        if now - getattr(self, "last_offer", -self.POSITION_COOLDOWN) < self.POSITION_COOLDOWN:
            return
        self.last_offer = now
        self.say("Creo que eres tú, pero desde ahí no te reconozco bien. "
                 "¿Quieres que aprenda tu voz desde aquí?")
        owner, self.ears.owner = self.ears.owner, None   # desde ahí la huella aún no te reconoce
        self.ears.duck_now = True
        try:
            answer = self.ears.hear(timeout=APPROVAL_TIMEOUT, max_seconds=APPROVAL_SECONDS)
        finally:
            self.ears.owner = owner
            self.ears.duck_now = False
        if answer and confirmation(answer):
            self.enroll(add=True)
        else:
            self.say("De acuerdo.")

    def enroll(self, add=False):
        """Configura la huella de voz: el usuario repite unas frases. Con add,
        suma la posición actual (cama, sofá…) a las que ya había."""
        from . import huella
        if not (self.ears.is_voice and self.voiceprint and hasattr(self.ears, "record")):
            self.say("Para reconocer tu voz hace falta el modo de voz y el complemento de huella "
                     "(uv sync --inexact --extra huella).")
            return
        if add and huella.load(self.voiceprint["file"]) is None:
            add = False   # sin huella previa, «añadir» es configurarla desde cero
        phrases = huella.PHRASES[:3] if add else huella.PHRASES
        total = len(phrases)
        self.set_state("enrolling")
        self.bus.enroll_progress({"step": 0, "total": total})
        previous, self.ears.owner = self.ears.owner, None   # mientras se graba, se oye a cualquiera
        self.ears.duck_now = True   # cada frase de la configuración es para Torvis
        try:
            try:
                huella.ensure_model(out=self.out)
                extractor = huella.Extractor()
            except huella.VoiceprintError as exc:
                self.say(str(exc))
                return
            self.say(f"Vamos a aprender tu voz desde aquí. Te diré {total} frases; repítelas desde "
                     "donde estás, con tu voz de siempre." if add else
                     f"Vamos a configurar tu voz. Te diré {total} frases; repite cada una después "
                     "de mí, con tu voz de siempre y a la distancia habitual.")

            def record(index):
                phrase = phrases[index]
                for attempt in range(3):
                    self.bus.enroll_progress({"step": index + 1, "total": total, "phrase": phrase})
                    self.say(("Frase " + str(index + 1) + ": " if attempt == 0 else "Otra vez: ") + phrase)
                    audio = self.ears.record(timeout=12, max_seconds=15)
                    if audio is None:
                        self.say("No te oí.")
                    elif len(audio) < huella.MIN_SECONDS * huella.RATE:
                        self.say("Fue demasiado corta.")
                    else:
                        return extractor(audio)
                return None

            embeddings = []
            for index in range(total):
                vector = record(index)
                if vector is None:
                    self.say("No pude grabar esa frase. Lo dejamos aquí; tu voz anterior sigue igual. "
                             "Puedes intentarlo otra vez cuando quieras.")
                    return
                embeddings.append(vector)
            voiceprint, odd = huella.enroll(embeddings)
            if odd is not None:
                # Una frase muy distinta de las demás: ruido, otra voz o un corte.
                self.say("Una de las frases sonó distinta. Repítela, por favor.")
                vector = record(odd)
                if vector is not None:
                    embeddings[odd] = vector
                    voiceprint, odd = huella.enroll(embeddings)
            own = sorted(huella.self_scores(embeddings))[1]   # la segunda peor: típica, no un descuido
            huella.save(self.voiceprint["file"], voiceprint, len(embeddings), own, add=add)
            vectors, own = huella.load_record(self.voiceprint["file"])
            self.out(f"Huella guardada: tu voz se parece a sí misma {own:.2f}; umbral "
                     f"{huella.threshold(self.voiceprint.get('strictness', 'media'), own):.2f}.")
            if self.voiceprint.get("enabled", True):
                previous = huella.Verifier(vectors, extractor, self.voiceprint.get("strictness", "media"), own)
            self.bus.enroll_progress({"step": total, "total": total, "done": True})
            self.say(("Listo, ahora también te reconozco desde aquí." if add else "Listo, ya reconozco tu voz.") + (
                " Una frase sonó algo distinta: si alguna vez no te hago caso, vuelve a configurarla."
                if odd is not None else ""))
        finally:
            self.ears.owner = previous
            self.ears.duck_now = False
            self.set_state("listening")

    def phrase_heard(self, started):
        # Lo que oye el hilo de interrupción suele ser el eco de Torvis: no
        # cambia el estado de la barra.
        if self.phase in {"approval", "enrolling"} or self.watching:
            return
        if started:
            self.before_hearing = self.phase
            self.set_state("hearing")
        elif self.before_hearing:
            if self.phase == "hearing":
                self.set_state(self.before_hearing)
            self.before_hearing = None

    def stop_now(self, command=None):
        """Interrumpe la tarea y la voz. command es la orden que sigue (None
        si solo era «para»; "" si fue un «Torvis» a secas)."""
        if self.interrupt.is_set():
            return
        self.next_command = command
        self.interrupt.set()
        narrator = self.narrator
        if narrator:
            narrator.cancelled.set()   # el hilo principal lo cierra; aquí solo se calla
        self.ears.stop()

    def watch_interrupt(self, done):
        """Hilo: mientras se ejecuta una orden, atiende al botón «Parar» del
        panel y, con voz, a cualquier frase que empiece por «Torvis»."""
        def over():
            return done.is_set() or self.interrupt.is_set()

        def from_panel():
            if self.bus.take_interrupt():
                self.out("\nInterrumpido desde el panel.")
                self.stop_now()
            return self.interrupt.is_set()

        while not over():
            if from_panel():
                return
            if not self.ears.is_voice or self.mic_paused:
                done.wait(0.1)
                continue
            if not self.mic_lock.acquire(timeout=0.1):
                continue   # una autorización está usando el micrófono
            try:
                if self.mic_paused or over():
                    continue
                self.watching = True
                raw = self.ears.hear(max_seconds=INTERRUPT_SECONDS,
                                     stop=lambda: over() or self.mic_paused or from_panel())
            except Exception as exc:   # un fallo aquí no puede romper la tarea en curso
                self.out(f"Aviso: dejo de escuchar interrupciones ({type(exc).__name__}).")
                return
            finally:
                self.watching = False
                self.mic_lock.release()
            if raw is None or hallucinated(raw):
                continue
            command = extract_command(raw)
            if command is None:
                # El nombre en medio: su eco y después tu «Torvis…». Si Torvis
                # acaba de decir su propio nombre, es su eco y no cuenta.
                narrator = self.narrator
                if not (narrator and mentions_wake(narrator.said)):
                    command = extract_interruption(raw)
            if command is None:
                continue   # sin «Torvis»: el eco de su propia voz, la tele, otra persona
            if self.show_transcripts:
                self.out("Transcripción local: " + raw)
            self.out(f"\nInterrumpido: «{raw}».")
            self.stop_now(None if hush_requested(command) else command)
            return

    def echo_user(self, text):
        """Lo que dijo el usuario, en el registro. Con teclado ya se ve tras «Tú> »: no se repite."""
        if self.ears.is_voice:
            self.out("Tú: " + text)

    def execute(self, command, typed=False):
        """Ejecuta una orden. Con voz, cada frase suena en cuanto Claude la
        escribe. Ctrl+C aquí cancela la tarea, no cierra Torvis: Agent.run
        termina el proceso de Claude en su finally. Un segundo Ctrl+C mientras
        escucha sí lo cierra, porque llega a converse().

        Mientras tanto se puede interrumpir: «Torvis, para» (o el botón del
        panel) corta la tarea y la voz; «Torvis, <otra orden>» (o «Torvis» a
        secas) calla la voz y deja la orden en curso trabajando en segundo
        plano, y atiende la nueva. Devuelve esa orden siguiente, o None.

        typed: la orden se escribió en el panel; la respuesta va solo al panel."""
        start = time.perf_counter()
        self.interrupt.clear()
        self.next_command = None
        self.approval_cut = False   # «Torvis, …» respondió (con un no) una autorización
        self.bus.take_interrupt()   # un «Parar» viejo no corta esta orden
        self.bus.heard(command)
        self.set_state("thinking")
        self.silent = typed
        narrator = (Narrator(self.ears, self.out, on_sentence=self.bus.say)
                    if self.ears.is_voice and not typed else None)
        self.narrator = narrator
        done = threading.Event()
        watcher = None
        if self.interruptible:
            watcher = threading.Thread(target=self.watch_interrupt, args=(done,), daemon=True)
            watcher.start()
        try:
            return self._execute(command, narrator, start)
        finally:
            done.set()
            if watcher:
                watcher.join()   # el micrófono vuelve libre al bucle principal
            self.narrator = None
            self.silent = False

    def run_order(self, command, narrator):
        """Ejecuta la orden en un hilo y devuelve su respuesta, o DETACHED si
        pasó a segundo plano.

        Este hilo (el principal) se queda con el micrófono: responde las
        autorizaciones que pide la orden y vigila las interrupciones. Con
        «Torvis, para» la corta; con «Torvis, <otra orden>» la deja seguir
        como tarea en segundo plano: calla su voz, sus autorizaciones pasan a
        la cola de las tareas y su resultado se anuncia al terminar."""
        prompt = self.tasks.context() + command
        started = self.tasks.clock()
        cancel, finished, detached = threading.Event(), threading.Event(), threading.Event()
        lock = threading.Lock()
        outcome, pending, holder = {}, [], {}
        waiting = Espera()

        def feed(chunk):
            if narrator and not detached.is_set():
                narrator.feed(chunk)

        def using(tool):
            waiting.using(tool)
            if narrator and not detached.is_set():
                narrator.flush()

        def approve(tool, data):
            if detached.is_set():
                return self.tasks.ask(holder["task"], tool, data)
            request = {"tool": tool, "data": data, "done": threading.Event(), "answer": False}
            with lock:
                pending.append(request)
            while not request["done"].wait(0.05):
                with lock:
                    if detached.is_set() and request in pending:
                        pending.remove(request)
                        break
            else:
                return request["answer"]
            return self.tasks.ask(holder["task"], tool, data)

        def work():
            try:
                outcome["answer"] = self.agent.run(prompt, approve, self.out, on_text=feed, cancel=cancel,
                                                   keep_session=lambda: not detached.is_set(), on_tool=using)
            except BaseException as exc:   # se relanza en el hilo principal
                outcome["error"] = exc
            with lock:
                finished.set()
                adopted = holder.get("task") if detached.is_set() else None
            if adopted is not None:
                self.tasks.complete(adopted, outcome.get("answer", ""), outcome.get("error"))

        def detach():
            with lock:
                if finished.is_set():
                    return False   # ya terminó: solo queda cortar la lectura
                task = self.tasks.adopt(command, cancel=cancel, started=started)
                if task is None:
                    return False   # ya hay demasiadas: se corta como antes
                holder["task"] = task
                detached.set()
                return True

        self.current_order = command
        self.publish_tasks()
        threading.Thread(target=work, daemon=True, name="orden").start()
        try:
            while not finished.wait(0.05):
                with lock:
                    request = pending.pop(0) if pending else None
                if request is not None:
                    try:
                        request["answer"] = self.approve(request["tool"], request["data"]) is True
                    finally:
                        request["done"].set()
                        waiting.spoke()
                    continue
                if self.interrupt.is_set():
                    if self.next_command is not None and not self.approval_cut and detach():
                        return DETACHED
                    cancel.set()
                    finished.wait()
                elif narrator and narrator.speaking():
                    waiting.spoke()
                elif narrator and (text := waiting.due(self.hearing_computer())):
                    narrator.notice(text)
        except KeyboardInterrupt:
            cancel.set()
            finished.wait(5)
            raise
        finally:
            self.current_order = None   # terminó o pasó a ser una tarea: no se cuenta dos veces
            self.publish_tasks()
        if "error" in outcome:
            raise outcome["error"]
        return outcome["answer"]

    def hearing_computer(self):
        """Si Torvis está oyendo lo que suena en el equipo (oido.py)."""
        return bool((getattr(self.bus, "listening", None) or {}).get("active"))

    def _execute(self, command, narrator, start):
        try:
            answer = self.run_order(command, narrator)
            if answer is DETACHED:
                if narrator:
                    narrator.cancel()
                self.out("La orden anterior sigue en segundo plano.")
                self.say("Sigo con lo anterior en segundo plano.")
                return self.next_command
        except Interrupted:
            if narrator:
                narrator.cancel()
            self.remember(command, "Tarea interrumpida.", ok=False)
            self.out("Tarea interrumpida. Puede haber cambios ya realizados.")
            return self.next_command
        except KeyboardInterrupt:
            if narrator:
                narrator.cancel()
            self.ears.stop()
            self.remember(command, "Tarea cancelada.", ok=False)
            self.out("\nTarea cancelada. Pulsa Ctrl+C otra vez para cerrar Torvis.")
            self.say("Tarea cancelada. Puede haber cambios ya realizados.")
            return None
        except Exception as exc:
            if narrator:
                narrator.cancel()
            self.remember(command, f"No pude terminar la tarea ({type(exc).__name__}).", ok=False)
            self.bus.error(str(exc)[:300])
            self.report(exc)
            return None
        self.remember(command, answer)
        if self.verbose:
            self.out(f"Tiempo del agente: {time.perf_counter() - start:.2f} s")
        try:
            # Si llegó texto en streaming ya está dicho (o diciéndose); si no
            # llegó nada, se dice la respuesta completa como antes.
            if not self.interrupt.is_set() and not (narrator and narrator.finish()) \
                    and not self.interrupt.is_set():
                self.say(answer)
        except KeyboardInterrupt:
            # Cortar la lectura no es cancelar: la tarea ya terminó.
            if narrator:
                narrator.cancel()
            self.ears.stop()
            self.out("\nLectura interrumpida.")
            return None
        if self.interrupt.is_set():
            if narrator:
                narrator.cancel()
            self.out("Lectura interrumpida.")
            return self.next_command
        return None

    def remember(self, command, answer, ok=True):
        """Guarda la orden en el historial. Un fallo al guardar no estropea la tarea."""
        if self.history is None:
            return
        try:
            self.history.append(command, answer, ok)
        except OSError as exc:
            self.out(f"Aviso: no pude guardar el historial ({exc}).")

    def report(self, exc):
        log = self.agent.state_dir / "ultimo-error.txt"
        fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(traceback.format_exc())
        self.out("Detalle del error guardado en: " + str(log))
        if self.verbose:
            traceback.print_exc()
        if isinstance(exc, AutoModeUnavailable):
            self.say("El modo automático no está disponible en esta sesión de Claude. "
                     "No cambié los permisos.")
        else:
            self.say("No pude terminar la tarea. Puede haber cambios ya realizados.")

    MIC_CHECK_SECONDS = 15
    DAY_CHECK_SECONDS = 60
    DAY_REFRESH_SECONDS = 5 * 60

    def watch_day(self, stop, clock=time.time, wall=time.time):
        """Mantiene al día la tarjeta «Tu día» del panel: cada pocos minutos,
        y en cuanto vuelve de una suspensión (el reloj saltó). Antes se
        calculaba al arrancar y seguía mostrando un examen ya hecho."""
        last_wall = wall()
        last_refresh = clock()
        while not stop.wait(self.DAY_CHECK_SECONDS):
            now_wall, now = wall(), clock()
            jumped = now_wall - last_wall > self.DAY_CHECK_SECONDS * 2   # el equipo estuvo suspendido
            last_wall = now_wall
            if not (jumped or now - last_refresh >= self.DAY_REFRESH_SECONDS):
                continue
            last_refresh = now
            self.refresh_day()

    def refresh_day(self):
        """Vuelve a calcular la tarjeta, si se está mostrando. Sin voz."""
        if not (self.briefing and self.briefing.last):
            return
        before = self.briefing.last
        items = self.briefing.refresh()
        if items is not None and items != before:
            self.bus.set_day(items, self.briefing.mails)

    def watch_microphone(self, stop):
        """Publica qué micrófono se usa y lo vuelve a mirar cada poco: un
        micrófono USB puede desconectarse y PipeWire pasar a otro sin avisar."""
        while not stop.is_set():
            try:
                self.bus.set_microphone(self.ears.microphone())
            except Exception:
                pass
            stop.wait(self.MIC_CHECK_SECONDS)

    def greet(self):
        """El «Listo, te escucho» y los avisos pendientes; con la bienvenida abierta, al cerrarla."""
        # La primera vez de cada día, el resumen de lo que viene en vez del «listo».
        opening = self.briefing.text() if self.briefing and self.briefing.due() else None
        self.say(f"{opening} Te escucho." if opening else f"Listo, {self.name}. Te escucho.")
        if opening:
            self.bus.set_day(self.briefing.last)
            self.briefing.start_mail()   # el correo llega unos segundos después
        for notice in self.notices:
            self.say(notice)
        self.suggest_voiceprint()

    def converse(self):
        stop_watch = threading.Event()
        if hasattr(self.ears, "microphone"):
            threading.Thread(target=self.watch_microphone, args=(stop_watch,), daemon=True).start()
        if self.briefing:
            threading.Thread(target=self.watch_day, args=(stop_watch,), daemon=True).start()
        threading.Thread(target=self.watch_tasks, args=(stop_watch,), daemon=True).start()
        self.bus.on_cancel_task(self.tasks.cancel)
        greeted = False
        followup_until = 0
        wake_window = False   # la ventana abierta es la de un «Torvis» a secas
        queued = None   # lo que dijiste al interrumpir: se atiende sin volver a escuchar
        try:
            while True:
                if self.bus.take_reset():
                    try:
                        self.agent.reset()
                    except OSError:
                        self.bus.session_reset("No se pudo iniciar una conversación nueva.")
                    else:
                        self.bus.session_reset()
                        followup_until = 0
                mode = self.bus.take_enroll()
                if mode:
                    self.enroll(add=mode == "add")
                # Con la bienvenida abierta, Torvis calla y no atiende: solo graba la huella si se la piden
                # y, en los pasos para probar el micrófono, enseña lo que oye.
                if self.bus.setting_up():
                    self.set_state("listening")
                    if self.ears.is_voice and self.bus.trying():
                        self.try_out()
                    else:
                        time.sleep(0.2)
                    continue
                if not greeted:
                    greeted = True
                    self.greet()
                self.offer_position()
                notice = self.briefing.take_mail() if self.briefing else None
                if notice:
                    self.bus.set_day(self.briefing.last, self.briefing.mails)
                    self.say(notice)
                self.attend_tasks()
                typed = self.bus.take_ask() if queued is None else None
                if typed is not None and background_request(typed):
                    self.out("Tú (escrito): " + typed)
                    self.start_task(background_request(typed), typed=True)
                    continue
                if typed is not None:
                    # Escrita en el panel: va directa al agente. Las frases de
                    # control por voz («adiós», «apágate») no aplican aquí, y
                    # no abre la ventana para seguir hablando.
                    self.out("Tú (escrito): " + typed)
                    queued = self.execute(typed, typed=True)
                    continue
                if queued is not None:
                    command, queued = queued, None
                    self.woke = True
                else:
                    command = self.heard(followup_until, wake=wake_window)
                followup_until = 0
                wake_window = False
                if self.bus.reset_pending():
                    continue
                if command is None:
                    continue
                if not command:
                    # Un «Torvis» a secas: abre una ventana para la orden.
                    if self.ears.is_voice:
                        self.say("Te escucho.")
                        followup_until = time.monotonic() + FOLLOWUP_SECONDS
                        wake_window = True
                    continue
                if end_requested(command):
                    # Cierra la conversación; Torvis sigue esperando su nombre.
                    if self.ears.is_voice:
                        self.say("De nada. Aquí estoy si me necesitas.")
                    continue
                if stop_requested(command):
                    self.say(f"Hasta luego, {self.name}.")
                    break
                if add_position_requested(command):
                    self.enroll(add=True)
                    continue
                if enroll_requested(command):
                    self.enroll()
                    continue
                if self.briefing and briefing_requested(command):
                    self.echo_user(command)
                    self.say(self.briefing.text(mark=False) or "No pude preparar el resumen ahora.")
                    self.bus.set_day(self.briefing.last, self.briefing.mails)
                    continue
                if cancel_requested(command):
                    self.echo_user(command)
                    self.cancel_tasks()
                    continue
                if background_request(command):
                    self.echo_user(command)
                    self.start_task(background_request(command))
                    continue
                if reset_requested(command):
                    self.agent.reset()
                    self.bus.session_reset()
                    self.say("Empezamos una conversación nueva.")
                    continue
                self.echo_user(command)
                queued = self.execute(command)
                if self.interrupt.is_set():
                    continue   # tras «para», silencio: vuelve a esperar «Torvis»
                if self.conversation and not self.music_playing():
                    followup_until = time.monotonic() + self.conversation
        except (KeyboardInterrupt, EOFError):
            self.set_state("stopped")
            self.ears.stop()
            self.out("\nTorvis detenido. Las acciones ya ejecutadas no se deshacen.")
        finally:
            stop_watch.set()
            self.tasks.cancel_all()   # sin Torvis nadie las atendería
