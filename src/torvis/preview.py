"""Muestra de voz sin guardar ajustes, cargar Whisper ni abrir el micrófono."""
import io
import wave

from . import config
from .tts import AzureSpeaker, PiperSpeaker

VOICE_KEYS = frozenset({"voice.engine", "voice.piper_model", "azure.voice", "azure.region",
                        "azure.language", "azure.rate", "azure.pitch"})
SAMPLE = "Esta es una muestra de mi voz. Puedes ajustar la velocidad y el tono."


def settings(changes, path=None):
    """El borrador solo admite ajustes públicos de voz, nunca credenciales."""
    if not isinstance(changes, dict) or changes.keys() - VOICE_KEYS:
        raise config.ConfigError("La muestra solo admite preferencias públicas de voz.")
    values, _ = config.resolve(path, environ={})
    for key, text in changes.items():
        if not isinstance(text, str):
            raise config.ConfigError("Cada preferencia de la muestra debe ser un texto.")
        setting = config.BY_KEY[key]
        if text == "":
            value = setting.default
        else:
            value = config.check(setting, config.parse_value(setting, text), "muestra de voz")
        values[setting.dest] = value
    return values


def play(audio):
    """Reproduce el WAV por la salida del sistema, sin capturar entrada."""
    import numpy as np
    import sounddevice as sd

    with wave.open(io.BytesIO(audio), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise ValueError("La muestra no tiene formato PCM de 16 bits.")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
        sd.play(samples.reshape(-1, wav.getnchannels()), wav.getframerate())
        sd.wait()


def speak(changes, path=None):
    """Prueba el motor elegido sin respaldo silencioso que falsee la muestra."""
    values = settings(changes, path)
    engine = values["tts"]
    if engine == "auto":
        engine = "azure" if values["azure_key"] else "piper"
    if engine == "azure":
        if not values["azure_key"] or not values["azure_region"]:
            raise config.ConfigError("Configura la clave y la región de Azure antes de probar su voz.")
        speaker = AzureSpeaker(values["azure_key"], values["azure_region"], values["azure_voice"],
                               language=values["azure_lang"], rate=values["azure_rate"], pitch=values["azure_pitch"])
    else:
        from .cli import find_voice
        speaker = PiperSpeaker(find_voice(values["voice"]))
    play(speaker.synthesize(SAMPLE))
    return engine
