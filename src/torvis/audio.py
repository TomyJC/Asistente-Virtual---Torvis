"""Micrófono y voz: captura con detección de actividad, Whisper y reproducción.

Qué motor pone la voz (Piper o Azure) lo decide tts.py; aquí solo se reproduce.
"""
import collections
import io
import queue
import shutil
import subprocess
import threading
import time
import wave
from functools import partial

from .policy import extract_command
from .voz import para_voz

notifier = None      # quién avisa donde no hay notify-send: la ventana (Windows, lo pone cli.run)


def notify(text):
    """Notificación de escritorio. Como servicio no hay terminal: es la única
    forma de ver que Torvis cambió de estado."""
    if notifier:
        notifier(text)
    elif shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "--app-name=Torvis", "Torvis", text],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class PauseSwitch:
    """Pausa del micrófono, conmutada desde un manejador de señal (SIGUSR1).

    El manejador solo cambia el estado; los avisos los da quien escucha, en
    el hilo principal, cuando nota el cambio.
    """

    def __init__(self, out=partial(print, flush=True), notify=notify):
        self.paused = threading.Event()
        self.out = out
        self.notify = notify
        self.announced = False   # último estado avisado: pausado o no

    def toggle(self):
        if self.paused.is_set():
            self.paused.clear()
        else:
            self.paused.set()

    def is_paused(self):
        return self.paused.is_set()

    def wait(self, deadline=None, stop=None):
        """Bloquea mientras esté en pausa. False si se agota el plazo antes o
        si stop() pasa a ser cierto (una orden escrita en el panel)."""
        if self.paused.is_set() and not self.announced:
            self.announced = True
            self.out("En pausa: el micrófono está cerrado.")
            self.notify("En pausa: no escucho.")
        while self.paused.is_set():
            if deadline is not None and time.monotonic() >= deadline:
                return False
            if stop and stop():
                return False
            time.sleep(0.1)
        if self.announced:
            self.announced = False
            self.out("Te escucho de nuevo.")
            self.notify("Te escucho de nuevo.")
        return True


class Voice:
    """Entrada y salida habladas.

    Importa numpy, sounddevice y faster_whisper al construirse, no al
    importar el módulo: en modo --text nunca se instancia y así no se carga
    la GPU ni se abre el dispositivo de audio.
    """

    is_voice = True

    SAMPLE_RATE = 16000
    BLOCK = 480               # 30 ms por bloque
    PRE_ROLL = 10             # bloques previos que se conservan al detectar voz
    MIN_VOICED_BLOCKS = 6     # por debajo de esto es ruido, no una frase
    LEVEL_BLOCKS = 3          # el nivel del micrófono se avisa cada ~90 ms
    SPOKEN_LIMIT = 1800       # la pantalla conserva el texto completo
    BACKLOG = 340             # bloques (~10 s) que se guardan sin nadie escuchando

    def __init__(self, speaker, threshold=0.008, device=None, out=partial(print, flush=True),
                 whisper_model="small", whisper_device="cuda", silence=1.0, echo=None, vad=True,
                 owner=None, ducker=None):
        import numpy as np
        import sounddevice as sd
        from faster_whisper import WhisperModel

        self._np = np
        self._sd = sd
        self.threshold = threshold
        # Silencio que cierra la frase, en bloques de 30 ms.
        self.silence_blocks = max(1, round(silence / 0.03))
        # El micrófono se abre una vez y sigue abierto: abrirlo y cerrarlo en
        # cada frase reconfigura el audio y da un tirón (en juegos se nota).
        # Lo que llega mientras nadie escucha se descarta al empezar a escuchar.
        self._stream = None
        # Micrófono sin eco ni ruido (eco.EchoCancel), si está activado.
        self.echo = echo
        # Huella de voz (huella.Verifier): solo se transcribe lo que dice el usuario.
        self.owner = owner
        # Baja la música mientras hablas (multimedia.Ducker).
        self.ducker = ducker
        self.near_miss = None   # parecido de una frase con «Torvis» rechazada por poco
        # Solo se baja la música cuando Torvis espera que le hables (modo
        # conversación, tras «Torvis» a secas, una autorización…). Al empezar
        # una frase cualquiera no se sabe aún si es para Torvis: cantar o
        # hablar con alguien bajaría la música cada vez.
        self.duck_now = False
        # Aviso al empezar y al terminar de captar una frase (True / False): la
        # barra muestra que Torvis te está oyendo mientras hablas.
        self.on_phrase = None
        self.on_processing = None
        self.on_playback = None
        # Nivel del micrófono para el panel: on_level(rms, umbral), el pico de
        # cada LEVEL_BLOCKS bloques mientras el micrófono está abierto.
        self.on_level = None
        self._level_peak = 0.0
        self._level_blocks = 0
        # Detector de voz humana: sin él, cualquier sonido fuerte abre una frase.
        self.vad = None
        if vad:
            try:
                from .vad import SpeechDetector
                self.vad = SpeechDetector()
            except Exception as exc:
                out(f"Aviso: sin detector de voz ({type(exc).__name__}); uso solo el volumen.")
        self._blocks = queue.Queue()
        self._overflow = False
        self.device = device
        self.out = out
        # En CPU, int8: float16 solo rinde en GPU.
        compute = "float16" if whisper_device == "cuda" else "int8"
        self.whisper = WhisperModel(whisper_model, device=whisper_device, compute_type=compute)
        self.speaker = speaker
        self.pause = PauseSwitch(out)

    def say(self, text):
        # Se limita y se limpia solo la lectura hablada; el texto completo ya
        # está en pantalla.
        text = para_voz(text)
        if not text:
            return
        spoken = text if len(text) <= self.SPOKEN_LIMIT else \
            text[:self.SPOKEN_LIMIT - 200] + ". El resto está en la terminal."
        self.play(self.render(spoken))

    def render(self, text):
        """Texto → WAV. None si el motor falló sin respaldo. Narrator la llama
        desde un hilo mientras otro reproduce la frase anterior."""
        return self.speaker.synthesize(text)

    PLAY_CHUNK = 0.05   # segundos que se escriben de una vez: lo que tarda en callarse

    def play(self, audio, stop=None):
        """Reproduce un WAV. stop() del Voice lo corta desde cualquier hilo, y
        también el stop de la llamada en cuanto sea cierto.

        Solo este hilo toca el flujo de salida. Antes se usaban sd.play,
        sd.wait y sd.stop, que comparten un flujo global: interrumpir desde el
        hilo de escucha lo cerraba a la vez que sd.wait y Torvis se colgaba."""
        generation = getattr(self, "_generation", 0)
        if audio is None:
            return  # El motor falló sin respaldo; el texto ya está en pantalla.
        with wave.open(io.BytesIO(audio), "rb") as wav:
            if wav.getsampwidth() != 2:
                raise RuntimeError(f"Formato de audio de {self.speaker.name} inesperado.")
            channels, rate = wav.getnchannels(), wav.getframerate()
            samples = self._np.frombuffer(wav.readframes(wav.getnframes()), dtype=self._np.int16)
        samples = samples.reshape(-1, channels)

        def cut():
            return getattr(self, "_generation", 0) != generation or bool(stop and stop())

        if cut() or not len(samples):
            return
        step = max(1, int(rate * self.PLAY_CHUNK))
        stream = self._sd.OutputStream(samplerate=rate, channels=channels, dtype="int16")
        stream.start()
        self._playback(True)
        try:
            for start in range(0, len(samples), step):
                if cut():
                    stream.abort()   # se calla ya, sin terminar lo que quede en el búfer
                    return
                stream.write(samples[start:start + step])
            stream.stop()   # espera a que suene lo último
        finally:
            try:
                stream.close()
            finally:
                self._playback(False)

    def _playback(self, active):
        callback = getattr(self, "on_playback", None)
        if callback:
            try:
                callback(active)
            except Exception:
                pass  # el frontend nunca impide reproducir o liberar el audio

    def _capture(self, indata, frames, time_info, status):
        """Hilo de PortAudio: guarda el bloque y descarta el más viejo si sobra."""
        if status.input_overflow:
            self._overflow = True
        self._blocks.put(indata[:, 0].copy())
        while self._blocks.qsize() > self.BACKLOG:
            try:
                self._blocks.get_nowait()
            except queue.Empty:
                break

    def _open(self):
        if self._stream is not None and not self._stream.active:
            self.close()   # micrófono desconectado o flujo caído: se vuelve a abrir
        if self._stream is None:
            stream = self._sd.InputStream(samplerate=self.SAMPLE_RATE, channels=1, dtype="float32",
                                          blocksize=self.BLOCK, device=self.device,
                                          callback=self._capture)
            stream.start()
            self._stream = stream
            if self.echo and not self.echo.attach():
                self.out("Aviso: no pude pasar al micrófono sin eco; uso el micrófono tal cual.")

    def close(self):
        """Cierra el micrófono de verdad (pausa o salida)."""
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def _flush(self):
        """Descarta lo grabado mientras Torvis hablaba o trabajaba."""
        while True:
            try:
                self._blocks.get_nowait()
            except queue.Empty:
                return

    def record(self, timeout=None, max_seconds=20, stop=None):
        """Devuelve el audio de una frase, o None si se agota la espera o si
        stop() pasa a ser cierto (una autorización respondida con un clic)."""
        np = self._np
        pre = collections.deque(maxlen=self.PRE_ROLL)
        frames = []
        active = False
        quiet = voiced = 0
        deadline = time.monotonic() + timeout if timeout is not None else None
        # En pausa el micrófono se cierra: cerrado de verdad, no ignorado.
        if self.pause.is_paused():
            self.close()
        if not self.pause.wait(deadline, stop):
            return None
        self._open()
        self._flush()
        self._overflow = False
        if self.vad:
            self.vad.reset()
        try:
            while True:
                if self.pause.is_paused():
                    self.close()
                    return None   # pausa a mitad de frase: se descarta
                if stop and stop():
                    return None   # clic en el panel
                if deadline and time.monotonic() >= deadline and not active:
                    return None
                try:
                    chunk = self._blocks.get(timeout=0.1)
                except queue.Empty:
                    if not self._stream.active:
                        self._open()   # se cayó el flujo: se reabre y se sigue
                    continue
                if self._overflow:
                    self._overflow = False
                    self.out("Aviso: se perdió un fragmento de audio.")
                loud = self.voice_in(chunk, active)
                self._level(chunk)
                if not active:
                    pre.append(chunk)
                    if loud:
                        active = True
                        frames = list(pre)
                        voiced = 1
                        self._phrase(True)
                        if self.ducker and self.duck_now:
                            self.ducker.duck()   # le estás hablando a Torvis: baja la música
                    continue
                frames.append(chunk)
                if loud:
                    voiced += 1
                    quiet = 0
                else:
                    quiet += 1
                if quiet >= self.silence_blocks or len(frames) * 0.03 >= max_seconds:
                    if voiced < self.MIN_VOICED_BLOCKS:
                        active = False
                        pre.clear()
                        frames = []
                        quiet = voiced = 0
                        if self.ducker:
                            self.ducker.restore()   # era ruido: la música vuelve
                        self._phrase(False)
                        continue
                    audio = np.concatenate(frames)
                    # La fase de cálculo empieza antes de anunciar el fin de
                    # captura, para que la UI no vuelva a espera entre ambas.
                    callback = getattr(self, "on_processing", None)
                    if callback:
                        try:
                            callback()
                        except Exception:
                            pass
                    return audio
        finally:
            if self.ducker:
                self.ducker.restore()   # la música vuelve siempre, pase lo que pase
            if active:
                self._phrase(False)

    def _level(self, chunk):
        callback = getattr(self, "on_level", None)
        if callback is None:
            return
        rms = float(self._np.sqrt(self._np.mean(chunk * chunk)))
        self._level_peak = max(getattr(self, "_level_peak", 0.0), rms)
        self._level_blocks = getattr(self, "_level_blocks", 0) + 1
        if self._level_blocks >= self.LEVEL_BLOCKS:
            peak, self._level_peak, self._level_blocks = self._level_peak, 0.0, 0
            try:
                callback(peak, self.threshold)
            except Exception:
                pass   # el medidor del panel nunca impide escuchar

    def microphone(self):
        """Nombre del micrófono real que se está usando, o None si no se sabe.
        Con el filtro de eco, el que alimenta a «torvis_mic»."""
        if self.echo is not None:
            return self.echo.source()
        try:
            return self._sd.query_devices(self.device, kind="input")["name"]
        except Exception:
            return None

    def _phrase(self, started):
        if self.on_phrase:
            try:
                self.on_phrase(started)
            except Exception:
                pass   # el aviso a la barra nunca impide escuchar

    def voice_in(self, chunk, active):
        """¿Este bloque es voz? Con detector: voz humana y no casi silencio
        (una cuarta parte del umbral, por si el filtro de ruido baja la voz).
        Sin detector: solo el volumen, como antes."""
        rms = float(self._np.sqrt(self._np.mean(chunk * chunk)))
        if self.vad is None:
            return rms >= self.threshold
        speech = self.vad.is_speech(chunk, active)
        return speech and rms >= self.threshold / 4

    def transcribe(self, audio):
        segments, _ = self.whisper.transcribe(
            audio, language="es", beam_size=1, vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt="Torvis. Confirmo. Cancelar.")
        return " ".join(s.text.strip() for s in segments).strip()

    def hear(self, timeout=None, max_seconds=20, stop=None):
        """Escucha una frase y la transcribe. None si se agota la espera."""
        audio = self.record(timeout=timeout, max_seconds=max_seconds, stop=stop)
        if audio is None:
            return None
        if self.owner is not None:
            try:
                accepted, score = self.owner.accepts(audio)
            except Exception as exc:   # un fallo del modelo no deja a Torvis sordo
                self.out(f"Aviso: no pude comprobar la voz ({type(exc).__name__}).")
                accepted, score = True, 1.0
            if not accepted:
                if self.owner.near_miss(audio, score):
                    # Quizá eres tú desde otro sitio: se transcribe para ver si
                    # decía «Torvis», pero no se obedece.
                    if extract_command(self.transcribe(audio)) is not None:
                        self.near_miss = score
                self.out(f"Voz no reconocida (parecido {score:.2f}): no la obedezco.")
                return None
        return self.transcribe(audio)

    def stop(self):
        """Corta lo que esté sonando. Solo avisa: el hilo que reproduce cierra
        su flujo, así nunca hay dos hilos cerrándolo a la vez."""
        self._generation = getattr(self, "_generation", 0) + 1


class Console:
    """Entrada y salida por teclado: el equivalente de Voice en modo --text."""

    is_voice = False

    def __init__(self, out=partial(print, flush=True)):
        self.out = out

    def say(self, text):
        pass  # El bucle ya imprime la respuesta; en modo texto no hay nada más.

    def render(self, text):
        return None

    def play(self, audio, stop=None):
        pass

    def hear(self, timeout=None, max_seconds=20, stop=None):
        return input("Tú> ").strip()

    def stop(self):
        pass
