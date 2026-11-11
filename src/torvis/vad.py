"""Detector de voz humana (Silero VAD) para decidir cuándo grabar.

Sin él, Torvis graba cuando algo suena fuerte: un golpe, el teclado o una
canción abren una «frase» igual que tu voz. Silero da la probabilidad de que
cada fragmento sea voz. Viene con faster-whisper (silero_vad_v6.onnx) y se
ejecuta en CPU en unos 0,1 ms por fragmento de 32 ms.

Se procesa en tiempo real: cada ventana de 512 muestras usa el estado de la
anterior, así que entre frases hay que llamar a reset().
"""
import numpy as np

WINDOW = 512     # muestras a 16 kHz que pide el modelo
CONTEXT = 64     # muestras de la ventana anterior que acompañan a cada una
START = 0.5      # probabilidad para empezar una frase
KEEP = 0.35      # por debajo, cuenta como silencio dentro de una frase


class SpeechDetector:
    def __init__(self, model=None):
        if model is None:
            from faster_whisper.vad import get_vad_model
            model = get_vad_model()
        self.session = model.session
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), dtype="float32")
        self.c = np.zeros((1, 1, 128), dtype="float32")
        self.context = np.zeros((1, CONTEXT), dtype="float32")
        self.pending = np.zeros(0, dtype="float32")
        self.probability = 0.0

    def feed(self, chunk):
        """Añade audio (float32, 16 kHz) y devuelve la última probabilidad de voz."""
        self.pending = np.concatenate([self.pending, np.asarray(chunk, dtype="float32").ravel()])
        while len(self.pending) >= WINDOW:
            window, self.pending = self.pending[:WINDOW][None], self.pending[WINDOW:]
            out, self.h, self.c = self.session.run(
                None, {"input": np.concatenate([self.context, window], 1), "h": self.h, "c": self.c})
            self.context = window[:, -CONTEXT:]
            self.probability = float(np.ravel(out)[0])
        return self.probability

    def is_speech(self, chunk, active):
        """Con histéresis: cuesta más empezar una frase que seguir en ella."""
        return self.feed(chunk) >= (KEEP if active else START)
