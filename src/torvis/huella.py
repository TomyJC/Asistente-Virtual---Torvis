"""Huella de voz: reconocer al usuario para ignorar otras voces (la tele, otras
personas).

Al configurarla, el usuario lee unas frases; de cada una se saca un vector
de 256 números (WeSpeaker ResNet34, por sherpa-onnx) y la huella es su media.
Después, cada frase grabada se compara con la huella antes de transcribirla:
si no se parece lo bastante, se descarta.

Solo se guarda el vector, no las grabaciones, y nunca sale del equipo
(~/.local/state/torvis/huella.json). El modelo (~25 MB) se descarga la
primera vez que se configura la voz y se comprueba su SHA-256.
"""
import hashlib
import importlib.util
import json
import os
import time
import urllib.request
from pathlib import Path

import numpy as np

from .storage import atomic_json

FILENAME = "huella.json"
MODEL = "wespeaker_en_voxceleb_resnet34_LM.onnx"
MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + MODEL)
MODEL_SHA256 = "e9848563da86f263117134dfd7ad63c92355b37de492b55e325400c9d9c39012"
RATE = 16000

# Parecido mínimo (coseno) con la huella para aceptar una frase. Medido con
# este modelo y dos voces de Piper (más parecidas entre sí que dos personas):
# la misma voz da 0.80-0.92 incluso en frases de 0.9 s; la otra, 0.44-0.63.
STRICTNESS = {"baja": 0.50, "media": 0.60, "alta": 0.70}
# Si las frases del usuario se parecen poco entre sí (micrófono lejos, eco),
# el umbral baja hasta su propio parecido menos este margen, sin pasar de FLOOR:
# así no se le deja fuera a él.
MARGIN = 0.12
FLOOR = 0.45
SHORT_SECONDS = 1.2    # una frase muy corta («sí») da una huella menos fiable…
SHORT_RELIEF = 0.05    # …así que se le exige algo menos
MIN_SECONDS = 1.0      # en la configuración, cada frase debe durar al menos esto
CONSISTENCY = 0.55     # parecido mínimo de cada frase con las demás al configurar

PHRASES = (
    "Torvis, pon música tranquila y baja un poco el volumen.",
    "Mañana tengo que revisar el correo de la universidad.",
    "Abre el navegador y busca el clima para esta tarde.",
    "Me gustaría escuchar la siguiente canción de la lista.",
    "Recuerda que el viernes tengo una reunión a las cinco.",
)


class VoiceprintError(Exception):
    """Un fallo que se explica al usuario con palabras sencillas."""


def available():
    return importlib.util.find_spec("sherpa_onnx") is not None


def data_dir():
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "torvis"


def model_path():
    return data_dir() / MODEL


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_model(out=print, urlopen=urllib.request.urlopen):
    """Descarga el modelo si falta y comprueba que sea el esperado."""
    path = model_path()
    if path.exists():
        if sha256(path) == MODEL_SHA256:
            return path
        path.unlink()   # dañado o alterado: se vuelve a bajar
    path.parent.mkdir(parents=True, exist_ok=True)
    out("Descargo el modelo de reconocimiento de voz (unos 25 MB)…")
    partial = path.with_suffix(".part")
    try:
        with urlopen(MODEL_URL, timeout=60) as response, open(partial, "wb") as file:
            while block := response.read(1 << 20):
                file.write(block)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise VoiceprintError(f"No pude descargar el modelo de voz ({type(exc).__name__}).") from None
    if sha256(partial) != MODEL_SHA256:
        partial.unlink(missing_ok=True)
        raise VoiceprintError("El modelo de voz descargado no es el esperado; no lo uso.")
    partial.replace(path)
    return path


def unit(vector):
    vector = np.asarray(vector, dtype="float32")
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm else vector


class Extractor:
    """Audio (float32, 16 kHz) → huella de una frase."""

    def __init__(self, path=None):
        import sherpa_onnx
        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(path or model_path()), num_threads=2, provider="cpu")
        if not config.validate():
            raise VoiceprintError("El modelo de voz no es válido.")
        self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)

    def __call__(self, audio):
        stream = self.extractor.create_stream()
        stream.accept_waveform(RATE, np.asarray(audio, dtype="float32"))
        stream.input_finished()
        return unit(self.extractor.compute(stream))


def self_scores(vectors):
    """Parecido de cada frase con la media de las demás: lo que dará la voz
    del usuario en uso real, con su micrófono y su cuarto."""
    vectors = [unit(v) for v in vectors]
    return [float(v @ unit(np.mean([w for j, w in enumerate(vectors) if j != i], axis=0)))
            for i, v in enumerate(vectors)]


def enroll(embeddings):
    """La huella a partir de las frases leídas. Devuelve (huella, la frase
    que no encaja o None): una frase muy distinta de las demás suele ser
    ruido, otra persona o una lectura cortada, y conviene repetirla."""
    if len(embeddings) < 3:
        raise VoiceprintError("Hacen falta al menos tres frases.")
    scores = self_scores(embeddings)
    worst = int(np.argmin(scores))
    return unit(np.mean([unit(e) for e in embeddings], axis=0)), (worst if scores[worst] < CONSISTENCY else None)


def save(path, vector, samples, own=None):
    """own: el parecido típico de la voz del usuario consigo misma."""
    atomic_json(path, {"model": MODEL, "vector": [round(float(v), 6) for v in vector],
                       "samples": samples, "own": None if own is None else round(float(own), 4),
                       "created": int(time.time())})
    os.chmod(path, 0o600)


def load(path):
    """La huella guardada, o None si no hay o no vale para este modelo."""
    record = load_record(path)
    return None if record is None else record[0]


def load_record(path):
    """(huella, parecido propio o None), o None."""
    try:
        value = json.loads(Path(path).read_text())
        if value.get("model") != MODEL:
            return None
        vector = unit(value["vector"])
        own = value.get("own")
        return (vector, float(own) if own is not None else None) if vector.shape == (256,) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def threshold(strictness, own=None):
    base = STRICTNESS.get(strictness, STRICTNESS["media"])
    if own is None:
        return base
    return max(FLOOR, min(base, own - MARGIN))


class Verifier:
    """Decide si una frase grabada es del usuario."""

    def __init__(self, voiceprint, extractor, strictness="media", own=None):
        self.voiceprint = unit(voiceprint)
        self.extractor = extractor
        self.threshold = threshold(strictness, own)

    def score(self, audio):
        return float(self.extractor(audio) @ self.voiceprint)

    def accepts(self, audio):
        """(aceptada, parecido)."""
        score = self.score(audio)
        needed = self.threshold - (SHORT_RELIEF if len(audio) < SHORT_SECONDS * RATE else 0)
        return score >= needed, score
