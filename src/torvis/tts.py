"""Síntesis de voz: Piper en local; Azure y ElevenLabs en la nube, con Piper
de respaldo.

Cada motor convierte texto en un WAV completo (bytes). Reproducirlo es cosa de
audio.Voice, así que cambiar de motor no toca el micrófono ni el altavoz.
"""
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from functools import partial
from xml.sax.saxutils import escape, quoteattr

from . import sistema

DEFAULT_AZURE_VOICE = "es-ES-AlvaroNeural"
DEFAULT_LANGUAGE = "es-ES"
ADJUSTMENT = re.compile(r"[+-]?\d{1,2}%")   # -8%, +5%, 0%


class PiperSpeaker:
    """Voz local. Carga el modelo al construirse."""

    name = "Piper"

    def __init__(self, model_path):
        from piper import PiperVoice
        from piper.phonemize_espeak import ESPEAK_DATA_DIR
        self.voice = PiperVoice.load(str(model_path), espeak_data_dir=sistema.plain_path(ESPEAK_DATA_DIR))

    def synthesize(self, text):
        data = io.BytesIO()
        with wave.open(data, "wb") as out:
            self.voice.synthesize_wav(text, out)
        return data.getvalue()


class VoiceAuthError(RuntimeError):
    """Un servicio de voz rechaza la clave (o se acabó el saldo): reintentar no
    sirve de nada en esta sesión."""


class AzureAuthError(VoiceAuthError):
    """La clave o la región no valen: reintentar no sirve de nada."""


class AzureSpeaker:
    """Voz neuronal de Azure por la API REST. Solo biblioteca estándar.

    Se envía el texto que se va a decir; nada más. La clave viaja en la
    cabecera, nunca en la dirección.
    """

    name = "Azure"
    # PCM sin cabecera: la cabecera WAV la pone wav() con los tamaños reales,
    # en vez de fiarse de la que manda el servicio.
    FORMAT = "raw-24khz-16bit-mono-pcm"
    RATE = 24000

    # Ante un HTTP 429 (demasiadas peticiones) se espera lo que pida Azure, con
    # tope, y se reintenta: mejor una pausa corta que cambiar a la voz de Piper
    # a mitad de respuesta. La síntesis va por delante de la reproducción, así
    # que casi siempre la espera no se nota.
    BUSY_RETRIES = 2
    BUSY_WAIT = 1.5      # sin Retry-After
    BUSY_MAX_WAIT = 4.0

    def __init__(self, key, region, voice=DEFAULT_AZURE_VOICE, timeout=10,
                 language=None, rate="0%", pitch="0%", sleep=time.sleep):
        if not key or not region:
            raise ValueError("Faltan la clave o la región de Azure Speech.")
        # La región forma parte del nombre de host: solo letras y números.
        if not re.fullmatch(r"[a-z0-9]+", region):
            raise ValueError(f"Región de Azure no válida: {region!r} (por ejemplo, westeurope).")
        self.key = key
        self.url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        # Torvis habla español: una voz española conserva su variante (es-MX)
        # y una de otro idioma (en-GB-OllieMultilingualNeural) lee en es-ES.
        voice_locale = "-".join(voice.split("-")[:2])
        if language is None:
            language = voice_locale if voice_locale.startswith("es-") else DEFAULT_LANGUAGE
        if not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", language):
            raise ValueError(f"Idioma no válido: {language!r} (por ejemplo, es-ES).")
        for value in (rate, pitch):
            if not ADJUSTMENT.fullmatch(value):
                raise ValueError(f"Ajuste no válido: {value!r} (por ejemplo, -8%).")
        self.voice = voice
        self.timeout = timeout
        self.language = language
        self.rate = rate
        self.pitch = pitch
        self.sleep = sleep

    def ssml(self, text):
        body = escape(text)
        if self.rate.lstrip("+-") != "0%" or self.pitch.lstrip("+-") != "0%":
            body = f"<prosody rate={quoteattr(self.rate)} pitch={quoteattr(self.pitch)}>{body}</prosody>"
        # Una voz de otro idioma necesita que se le diga en qué idioma está el
        # texto; si no, lo lee con la pronunciación de su idioma.
        if not self.voice.startswith(self.language + "-"):
            body = f"<lang xml:lang={quoteattr(self.language)}>{body}</lang>"
        return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
                f"xml:lang={quoteattr(self.language)}>"
                f"<voice name={quoteattr(self.voice)}>{body}</voice></speak>")

    def busy_wait(self, error):
        """Segundos que esperar tras un 429: los del Retry-After, con tope."""
        return busy_wait(error, self.BUSY_WAIT, self.BUSY_MAX_WAIT)

    def synthesize(self, text):
        request = urllib.request.Request(self.url, data=self.ssml(text).encode("utf-8"), headers={
            "Ocp-Apim-Subscription-Key": self.key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": self.FORMAT,
            "User-Agent": "torvis",
        })
        for attempt in range(self.BUSY_RETRIES + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    pcm = response.read()
                break
            except urllib.error.HTTPError as error:
                if error.code in (401, 403):
                    raise AzureAuthError(f"Azure rechazó la clave o la región (HTTP {error.code}).") from None
                if error.code == 429 and attempt < self.BUSY_RETRIES:
                    self.sleep(self.busy_wait(error))
                    continue
                raise RuntimeError(f"Azure respondió HTTP {error.code}.") from None
        if not pcm:
            raise RuntimeError("Azure devolvió un audio vacío.")
        return wav(pcm, self.RATE)


def busy_wait(error, default, top):
    try:
        wait = float((error.headers or {}).get("Retry-After") or default)
    except (TypeError, ValueError):
        wait = default
    return min(max(wait, 0.2), top)


class ElevenLabsSpeaker:
    """Voz de ElevenLabs (de pago) por su API REST. Solo biblioteca estándar.

    Se envía el texto que se va a decir; nada más. La clave viaja en la
    cabecera xi-api-key, nunca en la dirección. La voz va en la ruta, así que
    solo se aceptan letras y números.
    """

    name = "ElevenLabs"
    URL = "https://api.elevenlabs.io/v1/text-to-speech/"
    # WAV y no PCM sin cabecera: la documentación no dice cómo vienen las
    # muestras del PCM, y el WAV lo declara (se comprueba al leerlo).
    FORMAT = "wav_24000"
    MODELS = ("eleven_flash_v2_5", "eleven_multilingual_v2")
    BUSY_RETRIES = 2
    BUSY_WAIT = 1.5
    BUSY_MAX_WAIT = 4.0

    def __init__(self, key, voice, model="eleven_flash_v2_5", timeout=10, sleep=time.sleep):
        if not key:
            raise ValueError("Falta la clave de ElevenLabs.")
        if not voice or not re.fullmatch(r"[A-Za-z0-9]{1,64}", voice):
            raise ValueError("Elige una voz de ElevenLabs en Ajustes → Voz.")
        if model not in self.MODELS:
            raise ValueError(f"Modelo de ElevenLabs no válido: {model!r}.")
        self.key, self.voice, self.model = key, voice, model
        self.timeout, self.sleep = timeout, sleep

    def body(self, text):
        data = {"text": text, "model_id": self.model}
        # multilingual_v2 no admite language_code; flash lo usa para leer en español.
        if self.model != "eleven_multilingual_v2":
            data["language_code"] = "es"
        return json.dumps(data).encode("utf-8")

    @staticmethod
    def refusal(error):
        """Por qué rechazó la petición, sin repetir lo que diga el servicio."""
        try:
            detail = json.loads(error.read(4096) or b"{}").get("detail")
        except (ValueError, OSError, AttributeError):
            detail = None
        status = detail.get("status") if isinstance(detail, dict) else None
        if status == "quota_exceeded":
            return "se acabaron los caracteres de tu plan de ElevenLabs"
        return f"ElevenLabs rechazó la clave (HTTP {error.code})"

    def synthesize(self, text):
        url = self.URL + self.voice + "?" + urllib.parse.urlencode({"output_format": self.FORMAT})
        request = urllib.request.Request(url, data=self.body(text), headers={
            "xi-api-key": self.key,
            "Content-Type": "application/json",
            "Accept": "audio/wav",
            "User-Agent": "torvis",
        })
        for attempt in range(self.BUSY_RETRIES + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    audio = response.read()
                break
            except urllib.error.HTTPError as error:
                if error.code in (401, 402, 403):
                    raise VoiceAuthError(self.refusal(error).capitalize() + ".") from None
                if error.code == 429 and attempt < self.BUSY_RETRIES:
                    self.sleep(busy_wait(error, self.BUSY_WAIT, self.BUSY_MAX_WAIT))
                    continue
                raise RuntimeError(f"ElevenLabs respondió HTTP {error.code}.") from None
        try:
            with wave.open(io.BytesIO(audio), "rb") as source:
                if source.getsampwidth() != 2 or source.getnchannels() not in (1, 2):
                    raise ValueError
                return wav(source.readframes(source.getnframes()), source.getframerate(),
                           source.getnchannels())
        except (wave.Error, ValueError, EOFError):
            raise RuntimeError("ElevenLabs devolvió un audio que no se puede leer.") from None


def wav(pcm, rate, channels=1):
    """Envuelve PCM de 16 bits en un WAV."""
    data = io.BytesIO()
    with wave.open(data, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return data.getvalue()


class FallbackSpeaker:
    """Usa el motor principal y, si falla, el de respaldo.

    Un fallo de red se reintenta en la frase siguiente; uno de credenciales
    desactiva el principal para el resto de la sesión. Sin respaldo devuelve
    None: esa frase no se dice, pero Torvis sigue y el texto está en pantalla.
    """

    def __init__(self, primary, fallback=None, out=partial(print, flush=True)):
        self.primary = primary
        self.fallback = fallback
        self.out = out
        self.disabled = False
        self.warned = False

    @property
    def name(self):
        if self.disabled:
            return self.fallback.name if self.fallback else "ninguna"
        return self.primary.name

    def synthesize(self, text):
        if not self.disabled:
            try:
                audio = self.primary.synthesize(text)
                self.warned = False
                return audio
            except Exception as exc:
                then = f"Uso {self.fallback.name}" if self.fallback else "Sigo sin voz"
                if isinstance(exc, VoiceAuthError):
                    self.disabled = True
                    self.out(f"Aviso: {exc} {then} el resto de la sesión.")
                elif not self.warned:
                    self.out(f"Aviso: {self.primary.name} no respondió ({exc}). {then}.")
                    self.warned = True
        return self.fallback.synthesize(text) if self.fallback else None
