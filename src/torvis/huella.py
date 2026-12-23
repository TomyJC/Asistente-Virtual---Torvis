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

from . import sistema
from .storage import atomic_json

FILENAME = "huella.json"
MODEL = "wespeaker_en_voxceleb_resnet34_LM.onnx"
MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + MODEL)
# El publicado hoy y el de antes del 7 de diciembre de 2026 (quien ya lo tiene no lo baja otra vez).
MODEL_SHA256 = ("ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b",
                "e9848563da86f263117134dfd7ad63c92355b37de492b55e325400c9d9c39012")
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
    return sistema.data_home() / "torvis"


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
        if sha256(path) in MODEL_SHA256:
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
    if sha256(partial) not in MODEL_SHA256:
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


MAX_POSITIONS = 4   # escritorio, cama, sofá…: con más, la más antigua se olvida


def save(path, vector, samples, own=None, add=False):
    """Guarda la huella de una posición. Con add, se suma a las que ya había
    (tu voz desde otro punto del cuarto); si no, las reemplaza.
    own: el parecido típico de la voz del usuario consigo misma."""
    position = {"vector": [round(float(v), 6) for v in vector], "samples": samples,
                "own": None if own is None else round(float(own), 4), "created": int(time.time())}
    positions = (load_raw(path) if add else []) + [position]
    atomic_json(path, {"model": MODEL, "positions": positions[-MAX_POSITIONS:]})
    os.chmod(path, 0o600)


def load_raw(path):
    """Las posiciones guardadas tal cual, también del formato de una sola."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(value, dict) or value.get("model") != MODEL:
        return []
    if "positions" in value:
        return [p for p in value["positions"] if isinstance(p, dict)]
    return [{k: value.get(k) for k in ("vector", "samples", "own", "created")}] if "vector" in value else []


def load_positions(path):
    """[(huella, parecido propio o None), …], o None si no hay ninguna válida."""
    positions = []
    for raw in load_raw(path):
        try:
            vector = unit(raw["vector"])
            own = raw.get("own")
            if vector.shape == (256,):
                positions.append((vector, float(own) if own is not None else None))
        except (KeyError, TypeError, ValueError):
            continue
    return positions or None


def load(path):
    """La huella de la primera posición, o None si no hay o no vale para este modelo."""
    positions = load_positions(path)
    return None if positions is None else positions[0][0]


def load_record(path):
    """([huellas], parecido propio más bajo o None), o None."""
    positions = load_positions(path)
    if positions is None:
        return None
    owns = [own for _, own in positions if own is not None]
    return [vector for vector, _ in positions], (min(owns) if owns else None)


def threshold(strictness, own=None):
    base = STRICTNESS.get(strictness, STRICTNESS["media"])
    if own is None:
        return base
    return max(FLOOR, min(base, own - MARGIN))


NEAR = 0.15   # parecido hasta este margen por debajo del umbral: quizá eres tú desde otro sitio


class Verifier:
    """Decide si una frase grabada es del usuario. Con varias posiciones,
    basta con parecerse a una: cada sitio del cuarto suena distinto."""

    def __init__(self, voiceprints, extractor, strictness="media", own=None):
        voiceprints = np.asarray(voiceprints, dtype="float32")
        self.voiceprints = [unit(v) for v in (voiceprints if voiceprints.ndim == 2 else [voiceprints])]
        self.extractor = extractor
        self.threshold = threshold(strictness, own)

    def score(self, audio):
        vector = self.extractor(audio)
        return max(float(vector @ v) for v in self.voiceprints)

    def needed(self, audio):
        return self.threshold - (SHORT_RELIEF if len(audio) < SHORT_SECONDS * RATE else 0)

    def accepts(self, audio):
        """(aceptada, parecido)."""
        score = self.score(audio)
        return score >= self.needed(audio), score

    def near_miss(self, audio, score):
        """¿Rechazada pero cerca? Probablemente el usuario desde otra posición."""
        return self.needed(audio) - NEAR <= score < self.needed(audio)
