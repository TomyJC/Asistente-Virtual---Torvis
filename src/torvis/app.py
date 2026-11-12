"""Bucle de conversación: escucha, delega en el agente y responde."""
import json
import os
import threading
import time
import traceback
from functools import partial
from pathlib import Path

from .agent import AutoModeUnavailable
from .events import NullBus
from .narrator import Narrator
from .policy import (
    add_position_requested,
    confirmation,
    describe,
    end_requested,
    enroll_requested,
    extract_command,
    hallucinated,
    reset_requested,
    stop_requested,
)
from .storage import atomic_json

FOLLOWUP_SECONDS = 8      # ventana para continuar tras un «Torvis» a secas
APPROVAL_TIMEOUT = 15     # espera máxima de una confirmación hablada
APPROVAL_SECONDS = 5      # duración máxima de la frase de confirmación

# Torvis puede escribir a una tubería, y el usuario necesita ver cada línea
# mientras el agente trabaja: toda la salida va sin tampón.
echo = partial(print, flush=True)


class Assistant:
    """Une el agente con la entrada y salida elegidas (voz o teclado)."""

    def __init__(self, agent, ears, name="usuario", *, verbose=False,
                 text_approvals=False, show_transcripts=False, out=echo, bus=None, history=None,
                 conversation=0, quick=None, voiceprint=None, notices=(), music_playing=None):
        self.agent = agent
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
        # Órdenes rápidas (rapidas.Quick): se resuelven sin consultar a Claude.
        self.quick = quick
        self.woke = False   # si la última frase empezó por «Torvis»
        # Huella de voz: {"file": Path, "enabled": bool, "strictness": str}, o
        # None si no está instalado el extra.
        self.voiceprint = voiceprint
        self.notices = list(notices)   # avisos que se dicen al arrancar (el correo caducó…)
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

    def approve(self, tool, data):
        if self.narrator:
            # Terminar lo que se estaba diciendo antes de preguntar: si no, el
            # micrófono oiría a Torvis en vez de la respuesta.
            self.narrator.drain()
        summary = self.summary(tool, data)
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
        # La respuesta puede llegar por voz o con un clic en el panel; la
        # primera gana. hear() deja de escuchar en cuanto llega el clic.
        request = self.bus.request_approval(tool, summary)
        clicked = request.done.is_set if request else None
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
            if clicked and clicked():
                decision = request.answer
                self.out("Respuesta desde el panel: " + ("sí" if decision else "no"))
            return decision
        finally:
            self.bus.finish_approval(request, decision)
            self.set_state("thinking")

    def heard(self, followup_until):
        """Devuelve la orden sin el «Torvis» inicial, o None si no hay nada que hacer."""
        remaining = max(0, followup_until - time.monotonic())
        if self.ears.is_voice:
            self.out("Escuchando…" if not remaining else "Escuchando; no hace falta decir «Torvis»…")
        # Con una ventana abierta Torvis espera tu orden: ahí sí baja la música.
        self.ears.duck_now = bool(remaining)
        self.bus.set_conversation(bool(remaining))
        self.set_state("listening")
        try:
            raw = self.ears.hear(timeout=remaining or None,
                                 stop=lambda: self.bus.enroll_pending() or self.bus.reset_pending())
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
        if self.phase in {"approval", "enrolling"}:
            return
        if started:
            self.before_hearing = self.phase
            self.set_state("hearing")
        elif self.before_hearing:
            if self.phase == "hearing":
                self.set_state(self.before_hearing)
            self.before_hearing = None

    def try_quick(self, command):
        """True si era una orden rápida y ya se respondió."""
        if not self.quick:
            return False
        start = time.perf_counter()
        try:
            if not self.quick.recognizes(command):
                return False
            self.bus.heard(command)
            self.set_state("thinking")
            reply = self.quick.handle(command)
        except Exception as exc:   # una orden rápida rota no deja a Torvis sin responder
            self.out(f"Aviso: la orden rápida falló ({type(exc).__name__}); se la paso a Claude.")
            return False
        if reply is None:
            return False
        if self.verbose:
            self.out(f"Orden rápida: {time.perf_counter() - start:.2f} s")
        self.remember(command, reply)
        self.say(reply)
        return True

    def execute(self, command):
        """Ejecuta una orden. Con voz, cada frase suena en cuanto Claude la
        escribe. Ctrl+C aquí cancela la tarea, no cierra Torvis: Agent.run
        termina el proceso de Claude en su finally. Un segundo Ctrl+C mientras
        escucha sí lo cierra, porque llega a converse()."""
        start = time.perf_counter()
        self.bus.heard(command)
        self.set_state("thinking")
        narrator = Narrator(self.ears, self.out, on_sentence=self.bus.say) if self.ears.is_voice else None
        self.narrator = narrator
        try:
            answer = self.agent.run(command, self.approve, self.out,
                                    on_text=narrator.feed if narrator else None)
        except KeyboardInterrupt:
            if narrator:
                narrator.cancel()
            self.ears.stop()
            self.remember(command, "Tarea cancelada.", ok=False)
            self.out("\nTarea cancelada. Pulsa Ctrl+C otra vez para cerrar Torvis.")
            self.say("Tarea cancelada. Puede haber cambios ya realizados.")
            return
        except Exception as exc:
            if narrator:
                narrator.cancel()
            self.remember(command, f"No pude terminar la tarea ({type(exc).__name__}).", ok=False)
            self.bus.error(str(exc)[:300])
            self.report(exc)
            return
        finally:
            self.narrator = None
        self.remember(command, answer)
        if self.verbose:
            self.out(f"Tiempo del agente: {time.perf_counter() - start:.2f} s")
        try:
            # Si llegó texto en streaming ya está dicho (o diciéndose); si no
            # llegó nada, se dice la respuesta completa como antes.
            if not (narrator and narrator.finish()):
                self.say(answer)
        except KeyboardInterrupt:
            # Cortar la lectura no es cancelar: la tarea ya terminó.
            if narrator:
                narrator.cancel()
            self.ears.stop()
            self.out("\nLectura interrumpida.")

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
        with os.fdopen(fd, "w") as file:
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

    def watch_microphone(self, stop):
        """Publica qué micrófono se usa y lo vuelve a mirar cada poco: un
        micrófono USB puede desconectarse y PipeWire pasar a otro sin avisar."""
        while not stop.is_set():
            try:
                self.bus.set_microphone(self.ears.microphone())
            except Exception:
                pass
            stop.wait(self.MIC_CHECK_SECONDS)

    def converse(self):
        stop_watch = threading.Event()
        if hasattr(self.ears, "microphone"):
            threading.Thread(target=self.watch_microphone, args=(stop_watch,), daemon=True).start()
        self.say(f"Listo, {self.name}. Te escucho.")
        for notice in self.notices:
            self.say(notice)
        self.suggest_voiceprint()
        followup_until = 0
        called = False   # la ventana abierta viene de un «Torvis» a secas
        try:
            while True:
                if self.bus.take_reset():
                    try:
                        self.agent.reset()
                    except OSError:
                        self.bus.session_reset("No se pudo iniciar una conversación nueva.")
                    else:
                        self.bus.session_reset()
                        followup_until, called = 0, False
                mode = self.bus.take_enroll()
                if mode:
                    self.enroll(add=mode == "add")
                self.offer_position()
                previous_window, was_called = followup_until, called
                command = self.heard(followup_until)
                followup_until, called = 0, False
                if self.bus.reset_pending():
                    continue
                if command is None:
                    continue
                if not command:
                    # Un «Torvis» a secas: abre una ventana para la orden.
                    if self.ears.is_voice:
                        self.say("Te escucho.")
                        followup_until = time.monotonic() + FOLLOWUP_SECONDS
                        called = True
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
                if reset_requested(command):
                    self.agent.reset()
                    self.bus.session_reset()
                    self.say("Empezamos una conversación nueva.")
                    continue
                if self.quick and not (self.woke or was_called) and self.quick.recognizes(command):
                    # Las órdenes rápidas son acciones: piden «Torvis» también
                    # en modo conversación. Una frase suelta de la tele no
                    # cambia la canción. La conversación sigue abierta.
                    self.out(f"Oí «{command}» sin «Torvis»: no lo ejecuto.")
                    followup_until = previous_window
                    continue
                self.out("Tú: " + command)
                if not self.try_quick(command):
                    self.execute(command)
                if self.conversation and not self.music_playing():
                    followup_until = time.monotonic() + self.conversation
        except (KeyboardInterrupt, EOFError):
            self.set_state("stopped")
            self.ears.stop()
            self.out("\nTorvis detenido. Las acciones ya ejecutadas no se deshacen.")
        finally:
            stop_watch.set()
