"""Huella de voz: configurarla, guardarla, reconocer al usuario e ignorar a otros."""
import io
import json
import os
import sys as _sys
import tempfile
import unittest

if _sys.platform == "win32":
    raise unittest.SkipTest(
        "Simula el UID de Linux que pide el panel (os.getuid)")
from pathlib import Path
from unittest.mock import patch

import numpy as np

from tests.test_app import FakeAgent, FakeEars
from torvis import events, huella, sistema
from torvis.app import Assistant

ME = huella.unit(np.r_[np.ones(128), np.zeros(128)])
OTHER = huella.unit(np.r_[np.zeros(128), np.ones(128)])


def near(base, noise=0.3, seed=0):
    return huella.unit(base + np.random.default_rng(seed).normal(0, noise / 16, 256))


class FakeExtractor:
    """La «grabación» es un vector: el extractor lo devuelve tal cual."""

    def __call__(self, audio):
        return huella.unit(audio[:256])


def clip(vector, seconds=2.0):
    audio = np.zeros(int(seconds * huella.RATE), dtype="float32")
    audio[:256] = vector
    return audio


class EnrollTests(unittest.TestCase):
    def test_the_voiceprint_is_the_mean_of_consistent_phrases(self):
        vector, odd = huella.enroll([near(ME, seed=i) for i in range(5)])
        self.assertIsNone(odd)
        self.assertGreater(float(vector @ ME), 0.95)

    def test_an_odd_phrase_is_pointed_out(self):
        _, odd = huella.enroll([near(ME, seed=0), near(ME, seed=1), OTHER, near(ME, seed=3), near(ME, seed=4)])
        self.assertEqual(odd, 2)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_save_and_load_keep_only_the_vector_privately(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / huella.FILENAME
            huella.save(path, ME, 5)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            saved = json.loads(path.read_text("utf-8"))
            self.assertEqual(set(saved), {"model", "positions"})
            self.assertEqual(set(saved["positions"][0]), {"vector", "samples", "own", "created"})
            self.assertGreater(float(huella.load(path) @ ME), 0.999)

    def test_a_voiceprint_from_another_model_is_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / huella.FILENAME
            path.write_text(json.dumps({"model": "otro.onnx", "vector": ME.tolist()}))
            self.assertIsNone(huella.load(path))


class VerifierTests(unittest.TestCase):
    def verifier(self, strictness="media"):
        return huella.Verifier(ME, FakeExtractor(), strictness)

    def test_me_yes_others_no(self):
        self.assertTrue(self.verifier().accepts(clip(near(ME)))[0])
        self.assertFalse(self.verifier().accepts(clip(OTHER))[0])

    def test_short_phrases_need_a_bit_less(self):
        borderline = huella.unit(ME * 0.57 + OTHER * np.sqrt(1 - 0.57 ** 2))   # parecido 0.57
        self.assertFalse(self.verifier().accepts(clip(borderline, 2.0))[0])
        self.assertTrue(self.verifier().accepts(clip(borderline, 0.6))[0])   # un «sí»

    def test_strictness_levels(self):
        borderline = huella.unit(ME * 0.65 + OTHER * np.sqrt(1 - 0.65 ** 2))
        self.assertTrue(self.verifier("media").accepts(clip(borderline))[0])
        self.assertFalse(self.verifier("alta").accepts(clip(borderline))[0])


class AdaptiveThresholdTests(unittest.TestCase):
    def test_a_steady_voice_keeps_the_fixed_threshold(self):
        self.assertEqual(huella.threshold("media", own=0.9), 0.60)

    def test_a_varying_voice_lowers_it_but_not_below_the_floor(self):
        self.assertAlmostEqual(huella.threshold("media", own=0.66), 0.54)
        self.assertEqual(huella.threshold("alta", own=0.3), huella.FLOOR)


class ModelDownloadTests(unittest.TestCase):
    def test_a_wrong_download_is_rejected_and_removed(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"XDG_DATA_HOME": temp}):
            with self.assertRaises(huella.VoiceprintError):
                huella.ensure_model(out=lambda *_: None, urlopen=lambda *a, **k: io.BytesIO(b"no es el modelo"))
            self.assertEqual(list((Path(temp) / "torvis").iterdir()), [])


class HearTests(unittest.TestCase):
    def voice(self, audio):
        from tests.test_escucha import voice
        v = voice()
        v.record = lambda **kw: audio
        v.transcribe = lambda a: "Torvis, siguiente canción"
        v.owner = huella.Verifier(ME, FakeExtractor())
        return v

    def test_my_voice_is_transcribed(self):
        self.assertEqual(self.voice(clip(near(ME))).hear(), "Torvis, siguiente canción")

    def test_another_voice_is_dropped_before_whisper(self):
        v = self.voice(clip(OTHER))
        v.transcribe = lambda a: self.fail("no debe transcribir otra voz")
        self.assertIsNone(v.hear())


class EnrollEars(FakeEars):
    def __init__(self, recordings, heard=()):
        super().__init__(list(heard))
        self.recordings = list(recordings)
        self.owner = None

    def record(self, timeout=None, max_seconds=20, stop=None):
        return self.recordings.pop(0) if self.recordings else None


class GuidedSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / huella.FILENAME
        for name, value in (("ensure_model", lambda out: None), ("Extractor", FakeExtractor)):
            patcher = patch.object(huella, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_setup(self, recordings, heard=("Torvis, configura mi voz",)):
        ears = EnrollEars(recordings, heard)
        assistant = Assistant(FakeAgent(self.temp.name), ears, "Andre", out=lambda *_: None,
                              voiceprint={"file": self.file, "enabled": True, "strictness": "media"})
        assistant.converse()
        return ears

    def test_five_phrases_save_the_voiceprint_and_turn_it_on(self):
        ears = self.run_setup([clip(near(ME, seed=i)) for i in range(5)])
        self.assertIsNotNone(huella.load(self.file))
        self.assertIsInstance(ears.owner, huella.Verifier)
        self.assertIn("Listo, ya reconozco tu voz.", ears.spoken)
        self.assertTrue(any(s.startswith("Frase 5:") for s in ears.spoken))

    def test_an_odd_phrase_is_asked_again(self):
        recordings = [clip(near(ME, seed=0)), clip(near(ME, seed=1)), clip(OTHER),
                      clip(near(ME, seed=3)), clip(near(ME, seed=4)), clip(near(ME, seed=5))]
        ears = self.run_setup(recordings)
        self.assertIn("Una de las frases sonó distinta. Repítela, por favor.", ears.spoken)
        self.assertIn("Listo, ya reconozco tu voz.", ears.spoken)

    def test_too_short_is_repeated(self):
        ears = self.run_setup([clip(near(ME), seconds=0.5)] + [clip(near(ME, seed=i)) for i in range(5)])
        self.assertIn("Fue demasiado corta.", ears.spoken)
        self.assertIsNotNone(huella.load(self.file))

    def test_silence_gives_up_and_keeps_the_previous_voiceprint(self):
        huella.save(self.file, OTHER, 5)
        ears = self.run_setup([clip(near(ME))])   # una frase y después nada
        self.assertGreater(float(huella.load(self.file) @ OTHER), 0.999)
        self.assertTrue(any("Lo dejamos aquí" in s for s in ears.spoken))

    def test_without_the_add_on_it_explains_how_to_install(self):
        ears = EnrollEars([], ["Torvis, configura mi voz"])
        Assistant(FakeAgent(self.temp.name), ears, "Andre", out=lambda *_: None).converse()
        self.assertTrue(any("--extra huella" in s for s in ears.spoken))


class PanelRequestTests(unittest.TestCase):
    def test_only_the_panel_can_ask_for_a_new_voiceprint(self):
        bus = events.EventBus(path=Path(tempfile.mkdtemp()) / "s.sock", out=lambda *_: None)
        conn = type("C", (), {"sent": b"", "sendall": lambda self, d: setattr(self, "sent", self.sent + d),
                              "settimeout": lambda self, t: None, "close": lambda self: None})()
        for allowed in (False, True):
            with patch("torvis.canal.caller", return_value=(1, getattr(os, "getuid", lambda: 0)())), \
                    patch.object(bus, "_read_request", return_value={"cmd": "enroll"}), \
                    patch("torvis.events.approval_allowed", return_value=allowed):
                bus._handle(conn)
            self.assertEqual(bus.take_enroll(), "new" if allowed else None)


if __name__ == "__main__":
    unittest.main()


class PositionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / huella.FILENAME

    def test_adding_keeps_the_previous_positions(self):
        huella.save(self.file, ME, 5, own=0.85)
        huella.save(self.file, OTHER, 3, own=0.7, add=True)
        vectors, own = huella.load_record(self.file)
        self.assertEqual(len(vectors), 2)
        self.assertEqual(own, 0.7)   # el umbral se adapta a la posición más difícil

    def test_a_new_setup_replaces_them(self):
        huella.save(self.file, ME, 5)
        huella.save(self.file, OTHER, 5, add=True)
        huella.save(self.file, ME, 5)
        self.assertEqual(len(huella.load_record(self.file)[0]), 1)

    def test_only_the_latest_positions_are_kept(self):
        for _ in range(huella.MAX_POSITIONS + 2):
            huella.save(self.file, ME, 3, add=True)
        self.assertEqual(len(huella.load_record(self.file)[0]), huella.MAX_POSITIONS)

    def test_the_old_single_format_still_loads(self):
        self.file.write_text(json.dumps({"model": huella.MODEL, "vector": ME.tolist(), "own": 0.85}))
        vectors, own = huella.load_record(self.file)
        self.assertEqual((len(vectors), own), (1, 0.85))

    def test_matching_any_position_is_enough(self):
        verifier = huella.Verifier([ME, OTHER], FakeExtractor())
        self.assertTrue(verifier.accepts(clip(near(OTHER)))[0])

    def test_a_near_miss_is_recognized(self):
        verifier = huella.Verifier(ME, FakeExtractor())
        audio = clip(ME)
        self.assertTrue(verifier.near_miss(audio, 0.50))
        self.assertFalse(verifier.near_miss(audio, 0.30))   # demasiado lejos: otra persona
        self.assertFalse(verifier.near_miss(audio, 0.65))   # aceptada, no es un casi-acierto


class OfferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / huella.FILENAME
        huella.save(self.file, ME, 5, own=0.85)
        for name, value in (("ensure_model", lambda out: None), ("Extractor", FakeExtractor)):
            patcher = patch.object(huella, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_with(self, heard, recordings=()):
        ears = EnrollEars(recordings, heard)
        ears.near_miss = 0.5   # una frase con «Torvis» rechazada por poco
        assistant = Assistant(FakeAgent(self.temp.name), ears, "Andre", out=lambda *_: None,
                              voiceprint={"file": self.file, "enabled": True, "strictness": "media"})
        assistant.converse()
        return ears

    def test_saying_yes_learns_this_position(self):
        ears = self.run_with(["sí"], [clip(near(OTHER, seed=i)) for i in range(3)])
        self.assertTrue(any("¿Quieres que aprenda tu voz desde aquí?" in s for s in ears.spoken))
        self.assertIn("Listo, ahora también te reconozco desde aquí.", ears.spoken)
        self.assertEqual(len(huella.load_record(self.file)[0]), 2)

    def test_saying_no_changes_nothing(self):
        ears = self.run_with(["no"])
        self.assertIn("De acuerdo.", ears.spoken)
        self.assertEqual(len(huella.load_record(self.file)[0]), 1)

    def test_the_phrase_adds_a_position_by_hand(self):
        ears = EnrollEars([clip(near(OTHER, seed=i)) for i in range(3)], ["Torvis, aprende mi voz desde aquí"])
        Assistant(FakeAgent(self.temp.name), ears, "Andre", out=lambda *_: None,
                  voiceprint={"file": self.file, "enabled": True}).converse()
        self.assertEqual(len(huella.load_record(self.file)[0]), 2)
        self.assertTrue(any(s.startswith("Frase 3:") for s in ears.spoken))
        self.assertFalse(any(s.startswith("Frase 4:") for s in ears.spoken))   # tres frases, no cinco


class SuggestionTests(unittest.TestCase):
    def test_the_tip_is_said_once(self):
        with tempfile.TemporaryDirectory() as temp:
            spoken = []
            for _ in range(2):
                ears = EnrollEars([], [])
                Assistant(FakeAgent(temp), ears, "Andre", out=lambda *_: None,
                          voiceprint={"file": Path(temp) / huella.FILENAME}).converse()
                spoken.append(any("configura mi voz" in s for s in ears.spoken))
            self.assertEqual(spoken, [True, False])
