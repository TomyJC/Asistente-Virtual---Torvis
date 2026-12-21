"""Muestra de voz sin guardar ajustes, cargar Whisper ni abrir el micrófono."""
import io
import os
import wave

from . import config, sistema
from .tts import AzureSpeaker, ElevenLabsSpeaker, PiperSpeaker

VOICE_KEYS = frozenset({"voice.engine", "voice.piper_model", "azure.voice", "azure.region",
                        "azure.language", "azure.rate", "azure.pitch", "elevenlabs.voice", "elevenlabs.model"})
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


def play_detached(audio):
    """Reproduce en un proceso hijo y vuelve en seguida.

    Noctalia corta las órdenes a los pocos segundos (su resultado trae
    timedOut), y síntesis más reproducción pasan de 5 s: la voz sonaba y el
    panel avisaba de un fallo. El hijo suelta la salida estándar, para que
    Noctalia no espere a que termine de sonar, y abre el audio después del
    fork, nunca antes.
    """
    if sistema.WINDOWS:
        play(audio)      # la ventana sí espera
        return
    if sistema.fork():
        return
    try:
        sistema.go_background()
        play(audio)
        code = 0
    except BaseException:
        code = 1
    os._exit(code)


def speak(changes, path=None, detach=False):
    """Prueba el motor elegido sin respaldo silencioso que falsee la muestra.

    Los errores de configuración y de síntesis llegan aquí siempre; con
    detach solo la reproducción queda en segundo plano."""
    values = settings(changes, path)
    engine = values["tts"]
    if engine == "auto":
        engine = "azure" if values["azure_key"] else "piper"
    if engine == "elevenlabs":
        if not values["elevenlabs_key"]:
            raise config.ConfigError("Guarda tu clave de ElevenLabs antes de probar su voz.")
        try:
            speaker = ElevenLabsSpeaker(values["elevenlabs_key"], values["elevenlabs_voice"],
                                        values["elevenlabs_model"])
        except ValueError as exc:
            raise config.ConfigError(str(exc)) from None
    elif engine == "azure":
        if not values["azure_key"] or not values["azure_region"]:
            raise config.ConfigError("Configura la clave y la región de Azure antes de probar su voz.")
        speaker = AzureSpeaker(values["azure_key"], values["azure_region"], values["azure_voice"],
                               language=values["azure_lang"], rate=values["azure_rate"], pitch=values["azure_pitch"])
    else:
        from .cli import find_voice
        speaker = PiperSpeaker(find_voice(values["voice"]))
    audio = speaker.synthesize(SAMPLE)
    (play_detached if detach else play)(audio)
    return engine
