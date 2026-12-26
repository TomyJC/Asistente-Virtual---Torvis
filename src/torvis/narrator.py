"""Lectura en streaming: dice cada frase mientras el agente escribe la siguiente.

El texto llega en trozos sueltos («Hoy es l», «unes 2 de novi»…). Narrator los
junta en frases y las pasa a dos hilos: uno sintetiza la frase siguiente
mientras el otro reproduce la actual. Así la primera frase suena en cuanto
está escrita, en vez de esperar a la respuesta completa.
"""
import queue
import re
import threading

from .voz import Limpiador

# Un final de frase seguido de espacio. «2.5» o «v2.1» no cortan: les sigue
# un dígito, no un espacio.
BOUNDARY = re.compile(r"[.!?…;:](?=\s)|\n")


def split_ready(buffer, min_chars, max_chars):
    """Devuelve (frase lista, resto). La frase es None si aún no hay una."""
    for match in BOUNDARY.finditer(buffer):
        if match.end() >= min_chars or match.group() == "\n":
            return buffer[:match.end()], buffer[match.end():]
    if len(buffer) > max_chars:
        # Una frase larguísima sin puntuación: se corta en la última coma o
        # espacio para no dejar callado a Torvis.
        cut = max(buffer.rfind(", ", 0, max_chars), buffer.rfind(" ", 0, max_chars))
        if cut > 0:
            return buffer[:cut + 1], buffer[cut + 1:]
    return None, buffer


class Narrator:
    MIN_CHARS = 20      # «¡Hola!» sola suena a corte; se junta con la siguiente
    MAX_CHARS = 300
    # Las frases que ya esperan se sintetizan juntas, hasta este tamaño: Azure
    # limita las peticiones por minuto (HTTP 429) y una petición por frase lo
    # superaba en una respuesta larga, que acababa a trozos con la voz de Piper.
    # La primera va sola, para que Torvis empiece a hablar cuanto antes.
    BATCH_CHARS = 400
    TAIL = "El resto está en la terminal."

    def __init__(self, ears, out, limit=1800, on_sentence=None):
        self.ears = ears
        self.out = out
        self.limit = limit
        self.on_sentence = on_sentence   # el frontend recibe cada frase y lo que la separa
        self.gap = ""   # espacios y saltos desde la frase anterior
        self.buffer = ""
        self.clean = Limpiador()   # el formato no se dice; en pantalla, sí
        self.spoken_chars = 0
        self.truncated = False
        self.started = False
        self.said = ""   # lo que va diciendo: su eco no debe contar como «Torvis»
        self.cancelled = threading.Event()
        self.texts = queue.Queue()
        self.audio = queue.Queue()
        self.pending = 0
        self.idle = threading.Condition()
        self.threads = [threading.Thread(target=self._synthesize, daemon=True),
                        threading.Thread(target=self._play, daemon=True)]
        for thread in self.threads:
            thread.start()

    # Hilo principal ---------------------------------------------------------

    def feed(self, delta):
        """Recibe un trozo de texto del agente."""
        if self.cancelled.is_set():
            return
        self.buffer += delta
        while True:
            sentence, self.buffer = split_ready(self.buffer, self.MIN_CHARS, self.MAX_CHARS)
            if sentence is None:
                return
            self._emit(sentence)

    def flush(self):
        """Dice ya lo que hay escrito, aunque falte saber si la frase sigue: la IA va a usar una
        herramienta, y «Voy a mirar los precios» no puede esperar a que termine."""
        text, self.buffer = self.buffer, ""
        if text.strip():
            self._emit(text)
        if "\n" not in self.gap:
            self.gap = "\n"    # lo que venga después es otro mensaje

    def speaking(self):
        return self.pending > 0 or bool(self.buffer.strip())

    def notice(self, text):
        """Un aviso de Torvis mientras trabaja: solo en voz alta. No es parte de la respuesta, así que
        no va al panel ni cuenta como dicho en finish()."""
        if self.cancelled.is_set():
            return
        self.said += " " + text
        with self.idle:
            self.pending += 1
        self.texts.put(text)

    def drain(self):
        """Espera a que se haya dicho todo lo pendiente, sin cerrar los hilos.
        Se usa antes de una autorización: el micrófono no debe oír a Torvis."""
        self.flush()
        with self.idle:
            while self.pending and not self.cancelled.is_set():
                self.idle.wait(0.1)   # con tiempo límite: Ctrl+C sigue llegando

    def finish(self):
        """Dice lo que quede y cierra los hilos. True si se dijo algo."""
        self.drain()
        self._close()
        return self.started

    def cancel(self):
        """Corta la voz al instante y descarta lo pendiente."""
        self.cancelled.set()
        self.ears.stop()
        self._close()

    def _emit(self, text):
        raw, text = text, text.strip()
        if not text:
            self.gap += raw
            return
        gap = self.gap + raw[:len(raw) - len(raw.lstrip())]
        self.gap = raw[len(raw.rstrip()):]
        self.out(("Torvis: " if not self.started else "        ") + text)
        if self.on_sentence:
            self.on_sentence(text, gap=gap)
        self.started = True
        self.said += " " + text
        if self.truncated:
            return   # en pantalla, sí; en voz, ya se avisó
        text = self.clean(text)
        if not text:
            return   # una línea de solo formato o dentro de un bloque de código
        if self.spoken_chars + len(text) > self.limit:
            self.truncated = True
            text = self.TAIL
        self.spoken_chars += len(text)
        with self.idle:
            self.pending += 1
        self.texts.put(text)

    def _close(self):
        self.texts.put(None)
        for thread in self.threads:
            while thread.is_alive():
                thread.join(0.1)

    # Hilos de trabajo -------------------------------------------------------

    def _done(self):
        with self.idle:
            self.pending -= 1
            self.idle.notify_all()

    def _batch(self, first):
        """La siguiente tanda de frases: la que llega y las que ya esperan,
        sin pasar de BATCH_CHARS. (frases, ¿se acabó?)."""
        text = self.texts.get() if self._carry is None else self._carry
        self._carry = None
        if text is None:
            return [], True
        parts = [text]
        while not first:
            try:
                following = self.texts.get_nowait()
            except queue.Empty:
                break
            if following is None:
                return parts, True
            if len(" ".join(parts)) + 1 + len(following) > self.BATCH_CHARS:
                self._carry = following
                break
            parts.append(following)
        return parts, False

    def _synthesize(self):
        self._carry = None
        first = True
        while True:
            parts, ended = self._batch(first)
            if parts:
                audio = None
                if not self.cancelled.is_set():
                    try:
                        audio = self.ears.render(" ".join(parts))
                    except Exception as exc:
                        self.out(f"Aviso: no pude sintetizar una frase ({exc}).")
                self.audio.put((audio, len(parts)))
                first = False
            if ended:
                break
        self.audio.put(None)

    def _play(self):
        while (item := self.audio.get()) is not None:
            audio, count = item
            try:
                if audio is not None and not self.cancelled.is_set():
                    self.ears.play(audio, stop=self.cancelled.is_set)
            except Exception as exc:
                self.out(f"Aviso: no pude reproducir una frase ({exc}).")
            finally:
                for _ in range(count):
                    self._done()
