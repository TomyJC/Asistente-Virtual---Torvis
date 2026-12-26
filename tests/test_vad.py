"""Detector de voz: la voz abre una frase; golpes, teclado, tonos y ruido no."""
import unittest
import wave
from pathlib import Path

import numpy as np

from torvis import sistema
from torvis.vad import SpeechDetector

RATE = 16000
BLOCK = 480


def speech():
    with wave.open(str(Path(__file__).parent / "fixtures" / "voz.wav")) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype("float32") / 32768


def blocks(audio):
    return [audio[i:i + BLOCK] for i in range(0, len(audio) - BLOCK + 1, BLOCK)]


def share(detector, audio):
    """Fracción de bloques que el detector toma por voz."""
    detector.reset()
    hits = [detector.is_speech(b, active=False) for b in blocks(audio)]
    return sum(hits) / len(hits)


class SpeechDetectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sistema.load_runtime()      # como al arrancar Torvis: un Windows nuevo no trae Visual C++
        cls.detector = SpeechDetector()
        rng = np.random.default_rng(0)
        t = np.arange(RATE * 2) / RATE
        clicks = np.zeros(RATE * 2, dtype="float32")
        for start in range(0, len(clicks), 2400):    # teclado: golpes secos cada 150 ms
            clicks[start:start + 80] = rng.normal(0, 0.3, 80)
        cls.noises = {
            "ruido blanco": rng.normal(0, 0.05, RATE * 2).astype("float32"),
            "teclado": clicks,
            "acorde": (0.1 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 277 * t)
                              + np.sin(2 * np.pi * 330 * t))).astype("float32"),
        }

    def test_speech_is_detected(self):
        self.assertGreater(share(self.detector, speech()), 0.4)

    def test_loud_noises_are_not_speech(self):
        for name, audio in self.noises.items():
            self.assertLess(share(self.detector, audio), 0.1, name)

    def test_blocks_of_any_size_are_accepted(self):
        self.detector.reset()
        self.detector.feed(np.zeros(100, dtype="float32"))
        self.assertEqual(len(self.detector.pending), 100)
        self.detector.feed(np.zeros(500, dtype="float32"))
        self.assertEqual(len(self.detector.pending), 88)   # 600 - 512

    def test_hysteresis(self):
        class Fixed:
            class session:
                @staticmethod
                def run(_, inputs):
                    return np.array([0.4]), inputs["h"], inputs["c"]
        detector = SpeechDetector(model=Fixed)
        self.assertFalse(detector.is_speech(np.zeros(512, "float32"), active=False))
        self.assertTrue(detector.is_speech(np.zeros(512, "float32"), active=True))


if __name__ == "__main__":
    unittest.main()
