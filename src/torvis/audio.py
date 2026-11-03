"""Micrófono y voz: captura con detección de actividad, Whisper y reproducción.

Qué motor pone la voz (Piper o Azure) lo decide tts.py; aquí solo se reproduce.
"""
import collections
import io
import time
import wave
from functools import partial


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
    SILENCE_BLOCKS = 24       # silencio que cierra la frase (~0,7 s)
    MIN_VOICED_BLOCKS = 6     # por debajo de esto es ruido, no una frase
    SPOKEN_LIMIT = 1800       # la pantalla conserva el texto completo

    def __init__(self, speaker, threshold=0.008, device=None, out=partial(print, flush=True),
                 whisper_model="small", whisper_device="cuda"):
        import numpy as np
        import sounddevice as sd
        from faster_whisper import WhisperModel

        self._np = np
        self._sd = sd
        self.threshold = threshold
        self.device = device
        self.out = out
        # En CPU, int8: float16 solo rinde en GPU.
        compute = "float16" if whisper_device == "cuda" else "int8"
        self.whisper = WhisperModel(whisper_model, device=whisper_device, compute_type=compute)
        self.speaker = speaker

    def say(self, text):
        # Se limita solo la lectura hablada; el texto completo ya está en pantalla.
        spoken = text if len(text) <= self.SPOKEN_LIMIT else \
            text[:self.SPOKEN_LIMIT - 200] + ". El resto está en la terminal."
        self.play(self.render(spoken))

    def render(self, text):
        """Texto → WAV. None si el motor falló sin respaldo. Narrator la llama
        desde un hilo mientras otro reproduce la frase anterior."""
        return self.speaker.synthesize(text)

    def play(self, audio):
        if audio is None:
            return  # El motor falló sin respaldo; el texto ya está en pantalla.
        with wave.open(io.BytesIO(audio), "rb") as wav:
            if wav.getsampwidth() != 2:
                raise RuntimeError(f"Formato de audio de {self.speaker.name} inesperado.")
            samples = self._np.frombuffer(wav.readframes(wav.getnframes()), dtype=self._np.int16)
            self._sd.play(samples.reshape(-1, wav.getnchannels()), wav.getframerate())
            self._sd.wait()

    def record(self, timeout=None, max_seconds=20):
        """Devuelve el audio de una frase, o None si se agota la espera."""
        np = self._np
        pre = collections.deque(maxlen=self.PRE_ROLL)
        frames = []
        active = False
        quiet = voiced = 0
        deadline = time.monotonic() + timeout if timeout is not None else None
        with self._sd.InputStream(samplerate=self.SAMPLE_RATE, channels=1, dtype="float32",
                                  blocksize=self.BLOCK, device=self.device) as stream:
            while True:
                if deadline and time.monotonic() >= deadline and not active:
                    return None
                chunk, overflow = stream.read(self.BLOCK)
                if overflow:
                    self.out("Aviso: se perdió un fragmento de audio.")
                chunk = chunk[:, 0].copy()
                loud = float(np.sqrt(np.mean(chunk * chunk))) >= self.threshold
                if not active:
                    pre.append(chunk)
                    if loud:
                        active = True
                        frames = list(pre)
                        voiced = 1
                    continue
                frames.append(chunk)
                if loud:
                    voiced += 1
                    quiet = 0
                else:
                    quiet += 1
                if quiet >= self.SILENCE_BLOCKS or len(frames) * 0.03 >= max_seconds:
                    if voiced < self.MIN_VOICED_BLOCKS:
                        active = False
                        pre.clear()
                        frames = []
                        quiet = voiced = 0
                        continue
                    return np.concatenate(frames)

    def transcribe(self, audio):
        segments, _ = self.whisper.transcribe(
            audio, language="es", beam_size=1, vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt="Torvis es mi asistente. Confirmo. Cancelar.")
        return " ".join(s.text.strip() for s in segments).strip()

    def hear(self, timeout=None, max_seconds=20):
        """Escucha una frase y la transcribe. None si se agota la espera."""
        audio = self.record(timeout=timeout, max_seconds=max_seconds)
        return None if audio is None else self.transcribe(audio)

    def stop(self):
        self._sd.stop()


class Console:
    """Entrada y salida por teclado: el equivalente de Voice en modo --text."""

    is_voice = False

    def __init__(self, out=partial(print, flush=True)):
        self.out = out

    def say(self, text):
        pass  # El bucle ya imprime la respuesta; en modo texto no hay nada más.

    def render(self, text):
        return None

    def play(self, audio):
        pass

    def hear(self, timeout=None, max_seconds=20):
        return input("Tú> ").strip()

    def stop(self):
        pass
