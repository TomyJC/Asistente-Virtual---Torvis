"""Micrófono y voz: captura con detección de actividad, Whisper y Piper."""
import collections
import io
import time
import wave
from functools import partial


class Voice:
    """Entrada y salida habladas.

    Importa numpy, sounddevice, faster_whisper y piper al construirse, no al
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

    def __init__(self, voice_path, threshold=0.008, device=None, out=partial(print, flush=True)):
        import numpy as np
        import sounddevice as sd
        from faster_whisper import WhisperModel
        from piper import PiperVoice

        self._np = np
        self._sd = sd
        self.threshold = threshold
        self.device = device
        self.out = out
        self.whisper = WhisperModel("small", device="cuda", compute_type="float16")
        self.piper = PiperVoice.load(str(voice_path))

    def say(self, text):
        # Se limita solo la lectura hablada; el texto completo ya está en pantalla.
        spoken = text if len(text) <= self.SPOKEN_LIMIT else \
            text[:self.SPOKEN_LIMIT - 200] + ". El resto está en la terminal."
        data = io.BytesIO()
        with wave.open(data, "wb") as out:
            self.piper.synthesize_wav(spoken, out)
        data.seek(0)
        with wave.open(data, "rb") as wav:
            if wav.getsampwidth() != 2:
                raise RuntimeError("Formato de audio de Piper inesperado.")
            audio = self._np.frombuffer(wav.readframes(wav.getnframes()), dtype=self._np.int16)
            self._sd.play(audio.reshape(-1, wav.getnchannels()), wav.getframerate())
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

    def hear(self, timeout=None, max_seconds=20):
        return input("Tú> ").strip()

    def stop(self):
        pass
