"""Oír lo que suena en el equipo (un vídeo, un ejercicio, una reunión).

Escucha la salida de sonido, no el micrófono, y la transcribe por frases
mientras suena, con el Whisper que Torvis ya tiene cargado: al terminar un
audio el texto está casi listo. Vive en el proceso principal (tiene el modelo);
la IA llega a él por el socket de Torvis (oido_mcp.py) y el usuario, desde el
panel o con una tecla (`torvis --escuchar-equipo`).

El audio nunca se guarda: cada frase se descarta al transcribirla. El texto
está solo en memoria, hasta que el usuario lo borra o Torvis se cierra, y la
barra y el panel muestran siempre que está escuchando.
"""
import os
import queue
import select
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime

from . import sistema

RATE = 16000
BLOCK = 480                 # 30 ms
PAUSE = 0.6                 # silencio (s) que cierra una frase
LONG, LONG_PAUSE = 10, 0.15   # una frase larga se corta en la primera pausa corta
LONGEST = 24                # y como mucho aquí: Whisper trabaja con 30 s
PRE_ROLL = 8                # bloques anteriores a la voz que se conservan
SHORTEST = 0.25             # menos que esto no es una frase
QUIET = 0.0005              # por debajo no suena nada
IDLE = 300                  # si la encendió la IA y deja de leer, se apaga sola
KEEP_CHARS = 400_000        # unas ocho horas de conversación
PIECE = 20_000              # caracteres por lectura
SHOWN = 6                   # frases que ve el panel


def available():
    if sistema.WINDOWS:
        import importlib.util
        return importlib.util.find_spec("soundcard") is not None
    return shutil.which("parec") is not None


class Loopback:
    """Lo que suena en Windows: el bucle de la salida predeterminada (WASAPI),
    con la misma forma que el proceso de parec. .stdout entrega float32 mono a
    16 kHz; poll, terminate y wait son los de un proceso."""

    def __init__(self):
        import soundcard as sc
        self.failure = None
        speaker = sc.default_speaker()
        if speaker is None:
            raise OSError("Windows no tiene una salida de sonido.")
        self.microphone = sc.get_microphone(id=str(speaker.name), include_loopback=True)
        read_end, write_end = os.pipe()
        self.stdout = os.fdopen(read_end, "rb", buffering=0)
        self._out = os.fdopen(write_end, "wb", buffering=0)
        self._stop, self._code = threading.Event(), None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            with self.microphone.recorder(samplerate=RATE, channels=1) as recorder:
                while not self._stop.is_set():
                    block = recorder.record(numframes=RATE // 10)     # 100 ms
                    self._out.write(block.astype("float32").tobytes())
            self._code = 0
        except Exception as exc:
            # Parado a propósito: no es un fallo. Si no, se guarda por qué murió (para el error y el registro).
            self._code = 0 if self._stop.is_set() else 1
            if self._code:
                self.failure = f"{type(exc).__name__}: {exc}"
                print(f"Oído del equipo: se paró por {self.failure}", file=sys.stderr, flush=True)
        finally:
            try:
                self._out.close()
            except OSError:
                pass

    def poll(self):
        return None if self._thread.is_alive() else self._code

    def terminate(self):
        # Cerrar también el lado de lectura: si nadie lee y el pipe está lleno, la
        # escritura fallaría en vez de quedarse esperando para siempre.
        self._stop.set()
        try:
            self.stdout.close()
        except OSError:
            pass

    kill = terminate

    def wait(self, timeout=None):
        self._thread.join(timeout)
        return self._code


def capture():
    """La salida de sonido predeterminada, en 16 kHz mono. Windows: su bucle
    (WASAPI). Linux: parec, que viene con libpulse y sirve con PipeWire y PulseAudio."""
    if sistema.WINDOWS:
        return Loopback()
    from .multimedia import session_env
    return subprocess.Popen(
        ["parec", "--device=@DEFAULT_MONITOR@", "--format=float32le", f"--rate={RATE}", "--channels=1",
         "--latency-msec=60", "--client-name=Torvis", "--stream-name=Escuchar el equipo"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=session_env())


class Transcriber:
    """Whisper en el idioma que suene. Una frase corta no basta para saberlo:
    si duda, vale el de las anteriores."""

    SURE = 0.7

    def __init__(self, whisper, beam=5):
        self.whisper, self.beam = whisper, beam
        self.language = None

    def __call__(self, audio):
        try:
            return self.write(audio)
        except RuntimeError:       # sin memoria en la gráfica (un juego, otra IA): con lo mínimo
            if self.beam == 1:
                raise
            self.beam = 1
            return self.write(audio)

    def write(self, audio):
        def listen(language):
            return self.whisper.transcribe(audio, language=language, beam_size=self.beam,
                                           condition_on_previous_text=False)
        segments, info = listen(None)
        if info.language_probability >= self.SURE:
            self.language = info.language
        elif self.language and info.language != self.language:
            segments, _ = listen(self.language)
        return " ".join(s.text.strip() for s in segments).strip()


class Listener:
    def __init__(self, transcribe, detector=None, capture=capture, speaking=lambda: False, changed=lambda state: None,
                 clock=time.monotonic):
        self.transcribe, self.capture, self.clock = transcribe, capture, clock
        self.detector = detector or self.silero
        self.speaking = speaking      # mientras habla Torvis no se transcribe: se oiría a sí mismo
        self.changed = changed        # changed(state()): para la barra y el panel
        self.lock = threading.RLock()
        self.lines, self.number = [], 0
        self.active, self.by, self.since, self.error = False, None, None, None
        self.process, self.phrases = None, queue.Queue()
        self.open = 0                 # frases oídas que aún no tienen texto
        self.sound = self.asked = 0.0
        threading.Thread(target=self._write, daemon=True).start()

    @staticmethod
    def silero():
        from .vad import SpeechDetector
        return SpeechDetector()

    # Órdenes -----------------------------------------------------------------

    def start(self, by="usuario"):
        with self.lock:
            self.asked = self.clock()
            if self.active:
                if by == "usuario":
                    self.by = by       # ya no se apaga sola
                return self.number
            try:
                self.process = self.capture()
            except OSError:
                if sistema.WINDOWS:
                    raise RuntimeError("No puedo oír el equipo: no encuentro la salida de sonido de Windows.") \
                        from None
                raise RuntimeError("No puedo oír el equipo: falta parec (paquete libpulse o pulseaudio-utils).") \
                    from None
            self.active, self.by, self.error = True, by, None
            self.since, self.sound = datetime.now().strftime("%H:%M"), self.clock()
            threading.Thread(target=self._listen, args=(self.process,), daemon=True).start()
        self.changed(self.state())
        return self.number

    def stop(self, error=None):
        with self.lock:
            if not self.active:
                return
            self.active, self.error = False, error
            process, self.process = self.process, None
        if error:
            # Lo ve el registro de Torvis, no solo el modelo que lo cuenta.
            print(f"Oído del equipo: {error}", file=sys.stderr, flush=True)
        process.terminate()
        self.changed(self.state())

    def toggle(self):
        if self.active:
            self.stop()
        else:
            self.start()

    def clear(self):
        with self.lock:
            self.lines = []
        self.changed(self.state())

    def state(self):
        """Lo que muestran la barra y el panel."""
        with self.lock:
            return {"active": self.active, "by": self.by, "since": self.since, "error": self.error,
                    "lines": [{"hora": when, "texto": text} for _, when, text in self.lines[-SHOWN:]]}

    def read(self, since=0):
        """El texto desde la frase since, y si queda algo por oír."""
        with self.lock:
            self.asked = self.clock()
            text, following = [], max(since, 0)
            size, more = 0, False
            for number, when, line in self.lines:
                if number < since:
                    continue
                if text and size + len(line) > PIECE:
                    more = True
                    break
                text.append(f"[{when}] {line}")
                size += len(line)
                following = number + 1
            return {"texto": "\n".join(text), "siguiente": following, "hay_mas": more, "escuchando": self.active,
                    "silencio": round(self.clock() - self.sound, 1) if self.active else None,
                    "pendiente": self.open > 0, "torvis_habla": bool(self.speaking()), "error": self.error}

    # Captura y texto -----------------------------------------------------------

    def _listen(self, process):
        import numpy as np
        size, data = BLOCK * 4, b""
        detector, before, phrase, quiet = self.detector(), [], [], 0
        started = None

        def close():
            nonlocal phrase, quiet
            if len(phrase) * BLOCK / RATE >= SHORTEST:
                self.phrases.put((started, np.concatenate(phrase)))
            elif phrase:
                with self.lock:
                    self.open -= 1
            phrase, quiet = [], 0

        chunks = None
        if sistema.WINDOWS:
            chunks = queue.Queue()

            def pump():
                try:
                    while True:
                        piece = os.read(process.stdout.fileno(), 65536)
                        chunks.put(piece)
                        if not piece:
                            return
                except (OSError, ValueError):
                    chunks.put(b"")     # cerrado por dentro: es el final, no quedarse esperando

            threading.Thread(target=pump, daemon=True).start()
        try:
            while self.process is process:
                if self.by == "ia" and self.clock() - self.asked > IDLE:
                    self.stop()
                    break
                if chunks is None:
                    ready, _, _ = select.select([process.stdout], [], [], 0.2)
                    if not ready:     # sin nada sonando, la salida puede dormirse
                        if phrase:
                            close()
                        continue
                    chunk = os.read(process.stdout.fileno(), 65536)
                else:
                    # select no sirve con tuberías en Windows: lo lee un hilo.
                    try:
                        chunk = chunks.get(timeout=0.2)
                    except queue.Empty:
                        if phrase:
                            close()
                        continue
                if not chunk:
                    why = getattr(process, "failure", None)
                    self.stop("Se cortó el sonido del equipo. Vuelve a empezar."
                              + (f" ({why})" if why else ""))
                    break
                data += chunk
                while len(data) >= size:
                    block, data = np.frombuffer(data[:size], dtype="float32"), data[size:]
                    if self.speaking():
                        if phrase:
                            close()
                        before = []
                        continue
                    if float(np.sqrt(np.mean(block * block))) > QUIET:
                        self.sound = self.clock()
                    voice = detector.is_speech(block, bool(phrase))
                    if not phrase:
                        before = [*before[-PRE_ROLL:], block]
                        if voice:
                            phrase, before, started = before, [], datetime.now().strftime("%H:%M:%S")
                            with self.lock:
                                self.open += 1
                        continue
                    phrase.append(block)
                    quiet = 0 if voice else quiet + 1
                    length, still = len(phrase) * BLOCK / RATE, quiet * BLOCK / RATE
                    if still >= PAUSE or (length >= LONG and still >= LONG_PAUSE) or length >= LONGEST:
                        close()
        except Exception as exc:
            self.stop(f"No pude seguir escuchando el equipo ({type(exc).__name__}).")
        finally:
            close()
            if process.poll() is None:
                process.terminate()
            process.wait()
            process.stdout.close()

    def _write(self):
        while True:
            when, audio = self.phrases.get()
            try:
                text = self.transcribe(audio)
            except Exception as exc:
                text = f"(no pude transcribir una frase: {type(exc).__name__})"
            with self.lock:
                self.open -= 1
                if text:
                    self.lines.append((self.number, when, text))
                    self.number += 1
                    total = sum(len(line[2]) for line in self.lines)
                    while total > KEEP_CHARS:
                        total -= len(self.lines.pop(0)[2])
            if text:
                self.changed(self.state())
