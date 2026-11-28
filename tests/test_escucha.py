"""Escucha sólida: micrófono abierto una sola vez, modo conversación y ruido."""
import queue
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

import numpy as np

from tests.test_app import FakeAgent, FakeEars
from torvis import cli
from torvis.app import Assistant
from torvis.audio import PauseSwitch, Voice
from torvis.policy import end_requested, hallucinated

LOUD = np.full((480, 1), 0.1, dtype="float32")
QUIET = np.zeros((480, 1), dtype="float32")
OK = types.SimpleNamespace(input_overflow=False)


class FakeStream:
    """Un InputStream con callback: los bloques los empuja la prueba."""

    def __init__(self, callback, opened, **_):
        self.callback = callback
        self.active = False
        opened.append(self)

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.closed = True

    def push(self, block, times=1):
        for _ in range(times):
            self.callback(block, len(block), None, OK)


def voice(silence=0.3):
    """Un Voice sin Whisper ni dispositivo real."""
    v = Voice.__new__(Voice)
    v.opened = []
    v._np = np
    v._sd = types.SimpleNamespace(InputStream=lambda **kw: FakeStream(opened=v.opened, **kw))
    v.threshold = 0.01
    v.device = None
    v.out = lambda *_: None
    v.silence_blocks = max(1, round(silence / 0.03))
    v._stream = None
    v.echo = None
    v.vad = None
    v.ducker = None
    v.near_miss = None
    v.duck_now = False
    v.on_phrase = None
    v._blocks = queue.Queue()
    v._overflow = False
    v.pause = PauseSwitch(out=lambda *_: None, notify=lambda *_: None)
    return v


def speak_later(v, blocks):
    """Cuando record() ya escucha, llega la frase."""
    def run():
        while not v.opened or not v.opened[-1].active or not v._blocks.empty():
            threading.Event().wait(0.01)
        threading.Event().wait(0.05)
        for block, times in blocks:
            v.opened[-1].push(block, times)
    threading.Thread(target=run, daemon=True).start()


class PersistentMicTests(unittest.TestCase):
    def test_the_microphone_opens_once_for_several_phrases(self):
        v = voice()
        for _ in range(2):
            speak_later(v, [(LOUD, 10), (QUIET, 12)])
            self.assertIsNotNone(v.record(timeout=3))
        self.assertEqual(len(v.opened), 1)

    def test_audio_heard_while_nobody_listens_is_discarded(self):
        v = voice()
        speak_later(v, [(LOUD, 10), (QUIET, 12)])
        v.record(timeout=3)
        # Torvis habla: el micrófono lo oye, pero nadie escucha todavía.
        v.opened[0].push(LOUD, 50)
        self.assertIsNone(v.record(timeout=0.3))

    def test_the_level_meter_gets_the_peak_and_the_threshold(self):
        v = voice()
        levels = []
        v.on_level = lambda rms, threshold: levels.append((rms, threshold))
        speak_later(v, [(LOUD, 10), (QUIET, 12)])
        v.record(timeout=3)
        self.assertTrue(levels)
        peak = float(np.sqrt(np.mean(LOUD * LOUD)))
        self.assertAlmostEqual(max(rms for rms, _ in levels), peak, places=4)
        self.assertEqual({threshold for _, threshold in levels}, {v.threshold})

    def test_a_failing_level_meter_never_stops_listening(self):
        v = voice()
        v.on_level = lambda *_: 1 / 0
        speak_later(v, [(LOUD, 10), (QUIET, 12)])
        self.assertIsNotNone(v.record(timeout=3))

    def test_the_backlog_is_bounded(self):
        v = voice()
        v._open()
        v.opened[0].push(QUIET, Voice.BACKLOG + 100)
        self.assertLessEqual(v._blocks.qsize(), Voice.BACKLOG)

    def test_pause_really_closes_the_microphone(self):
        v = voice()
        v._open()
        v.pause.toggle()
        self.assertIsNone(v.record(timeout=0.2))
        self.assertIsNone(v._stream)
        self.assertTrue(v.opened[0].closed)

    def test_a_typed_order_ends_the_wait_while_paused(self):
        """En pausa, una orden escrita en el panel corta la espera sin plazo."""
        v = voice()
        v.pause.toggle()
        typed = []
        threading.Timer(0.2, lambda: typed.append("abre Zen")).start()
        start = time.monotonic()
        self.assertIsNone(v.record(stop=lambda: bool(typed)))
        self.assertLess(time.monotonic() - start, 2)
        self.assertTrue(v.pause.is_paused())   # sigue en pausa

    def test_a_dead_stream_is_reopened(self):
        v = voice()
        v._open()
        v.opened[0].active = False
        v._open()
        self.assertEqual(len(v.opened), 2)

    def test_the_silence_setting_decides_when_a_phrase_ends(self):
        v = voice(silence=1.0)
        # Una pausa de 0.6 s no corta la frase; el silencio de 1 s, sí.
        speak_later(v, [(LOUD, 10), (QUIET, 20), (LOUD, 10), (QUIET, 40)])
        audio = v.record(timeout=3)
        self.assertGreaterEqual(len(audio), 480 * (10 + 20 + 10 + 33))


class PolicyTests(unittest.TestCase):
    def test_closing_phrases(self):
        for text in ("Gracias, eso es todo.", "nada más", "Eso es todo"):
            self.assertTrue(end_requested(text), text)
        self.assertFalse(end_requested("gracias, ahora abre el correo"))

    def test_whisper_phantoms(self):
        for text in ("¡Gracias por ver el video!", "Subtítulos realizados por la comunidad de Amara.org", "..."):
            self.assertTrue(hallucinated(text), text)
        self.assertFalse(hallucinated("abre el navegador"))


class ConversationModeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.printed = []

    def build(self, heard, conversation=8, is_voice=True, music=None):
        ears = FakeEars(heard, is_voice=is_voice)
        agent = FakeAgent(self.temp.name)
        return Assistant(agent, ears, "Andre", out=self.printed.append, conversation=conversation,
                         music_playing=music), ears, agent

    def test_after_an_answer_no_wake_word_is_needed(self):
        assistant, ears, agent = self.build(["Torvis, abre el correo", "y ahora el calendario"])
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo", "y ahora el calendario"])
        self.assertGreater(ears.timeouts[1], 0)

    def test_with_music_playing_every_order_needs_the_name(self):
        assistant, ears, agent = self.build(["Torvis, abre el correo", "y ahora el calendario"],
                                            music=lambda: True)
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo"])
        self.assertIsNone(ears.timeouts[1], "sin ventana de conversación: espera «Torvis»")

    def test_without_music_the_conversation_stays_the_same(self):
        assistant, ears, agent = self.build(["Torvis, abre el correo", "y ahora el calendario"],
                                            music=lambda: False)
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo", "y ahora el calendario"])

    def test_a_bare_wake_word_still_opens_its_window_with_music(self):
        assistant, ears, agent = self.build(["Torvis", "abre el correo"], music=lambda: True)
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo"])

    def test_zero_turns_it_off(self):
        assistant, _, agent = self.build(["Torvis, abre el correo", "y ahora el calendario"], conversation=0)
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo"])

    def test_a_closing_phrase_ends_the_conversation(self):
        assistant, ears, agent = self.build(["Torvis, abre el correo", "gracias, eso es todo", "abre otra cosa"])
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo"])
        self.assertIn("De nada. Aquí estoy si me necesitas.", ears.spoken)
        self.assertIsNone(ears.timeouts[2])

    def test_whisper_phantoms_are_not_orders(self):
        assistant, _, agent = self.build(["Torvis, abre el correo", "Gracias por ver el video."])
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo"])

    def test_text_mode_ignores_conversation_mode(self):
        assistant, ears, _ = self.build(["abre el correo", "otra"], is_voice=False)
        assistant.converse()
        self.assertEqual(ears.timeouts, [None, None, None])


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        with patch("torvis.config.default_name", return_value="Ana"):
            args = cli.parse_args([])
        self.assertEqual((args.silence, args.conversation), (1.0, 8))

    def test_rejects_out_of_range_values(self):
        for argv in (["--silence", "0.1"], ["--silence", "9"], ["--conversation", "-1"],
                     ["--conversation", "90"]):
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                cli.parse_args(argv)


if __name__ == "__main__":
    unittest.main()


class WakeWordVariantsTests(unittest.TestCase):
    def test_whisper_spellings_of_the_name(self):
        from torvis.policy import extract_command
        for text in ("Torvis, qué hora es", "Torbis, qué hora es", "Thorvis qué hora es", "Torviz: qué hora es",
                     "Oye Torvis, qué hora es", "Hola, Torbis, qué hora es",
                     "Torris, qué hora es", "Tolvis, qué hora es"):
            self.assertEqual(extract_command(text), "qué hora es", text)
        for text in ("Tortilla de patatas", "torre", "tórax", "Torrijas, qué hora es"):
            self.assertIsNone(extract_command(text), text)


class FakeOutput:
    """Un OutputStream bloqueante: cada write tarda lo que dura el trozo."""

    def __init__(self, log, samplerate, channels, dtype):
        self.log = log
        self.rate = samplerate
        log.append("open")

    def start(self):
        self.log.append("start")

    def write(self, data):
        self.log.append(len(data))
        time.sleep(len(data) / self.rate)

    def stop(self):
        self.log.append("stop")

    def abort(self):
        self.log.append("abort")

    def close(self):
        self.log.append("close")


def wav_of(seconds, rate=8000):
    import io
    import wave
    data = io.BytesIO()
    with wave.open(data, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"\0\0" * int(seconds * rate))
    return data.getvalue()


class PlaybackTests(unittest.TestCase):
    def speaker(self):
        v = Voice.__new__(Voice)
        v._np = np
        v.log = []
        v._sd = types.SimpleNamespace(OutputStream=lambda **kw: FakeOutput(v.log, **kw))
        v.on_playback = None
        return v

    def test_plays_everything_and_waits_for_the_end(self):
        v = self.speaker()
        v.play(wav_of(0.2))
        self.assertEqual(v.log[:2], ["open", "start"])
        self.assertEqual(v.log[-2:], ["stop", "close"])
        self.assertEqual(sum(x for x in v.log if isinstance(x, int)), 1600)

    def test_stop_from_another_thread_cuts_without_touching_the_stream(self):
        # Antes sd.stop() cerraba el flujo desde el hilo de escucha a la vez
        # que sd.wait() lo cerraba en el de voz, y Torvis se colgaba.
        v = self.speaker()
        threading.Timer(0.1, v.stop).start()
        start = time.monotonic()
        v.play(wav_of(3))
        self.assertLess(time.monotonic() - start, 0.5)
        self.assertEqual(v.log[-2:], ["abort", "close"])
        self.assertEqual(v.log.count("close"), 1)

    def test_a_stop_before_does_not_silence_the_next_phrase(self):
        v = self.speaker()
        v.stop()
        v.play(wav_of(0.1))
        self.assertIn("stop", v.log)

    def test_the_callers_stop_also_cuts(self):
        v = self.speaker()
        cut = threading.Event()
        threading.Timer(0.1, cut.set).start()
        v.play(wav_of(3), stop=cut.is_set)
        self.assertIn("abort", v.log)
