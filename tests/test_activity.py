"""Los cuatro estados normales siguen la captura, el cálculo y el audio real."""
import io
import tempfile
import threading
import types
import unittest
import wave
from unittest.mock import patch

from tests.test_app import FakeAgent, FakeEars
from tests.test_escucha import LOUD, QUIET, speak_later, voice
from torvis.app import Assistant
from torvis.events import EventBus


def wav_bytes():
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\0\0" * 32)
    return data.getvalue()



def output(wait):
    """sounddevice con un OutputStream falso: wait corre mientras suena lo
    último (stream.stop espera a que termine)."""
    noop = lambda *_: None  # noqa: E731
    stream = types.SimpleNamespace(start=noop, write=noop, abort=noop, close=noop,
                                   stop=lambda: wait())
    return types.SimpleNamespace(OutputStream=lambda **_: stream)

class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bus = EventBus(out=lambda *_: None)
        self.events = []
        self.bus.publish = self.events.append
        self.agent = FakeAgent(self.temp.name)

    def assistant(self, ears, **kwargs):
        return Assistant(self.agent, ears, bus=self.bus, out=lambda *_: None, **kwargs)

    def states(self):
        return [e["state"] for e in self.events if e["event"] == "state"]

    def test_capture_goes_directly_to_thinking_during_transcription(self):
        ears = voice()
        ears.owner = None
        assistant = self.assistant(ears)
        def transcribe(*args, **kwargs):
            self.assertEqual(self.bus.state, "thinking")
            return iter([types.SimpleNamespace(text="Torvis, abre el navegador")]), None
        ears.whisper = types.SimpleNamespace(transcribe=transcribe)
        speak_later(ears, [(LOUD, 10), (QUIET, 12)])
        self.assertEqual(assistant.heard(0), "abre el navegador")
        self.assertEqual(self.states(), ["listening", "hearing", "thinking"])

    def test_silence_does_not_claim_to_be_thinking(self):
        ears = voice()
        assistant = self.assistant(ears)
        assistant.set_state("listening")
        self.assertIsNone(ears.hear(timeout=0.1))
        self.assertEqual(self.states(), ["listening"])

    def test_speaking_only_during_playback_and_cleans_up_on_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                ears = voice()
                assistant = self.assistant(ears)
                def synthesize(text):
                    self.assertEqual(self.bus.state, "thinking")
                    return wav_bytes()
                def wait(fail=fail):
                    self.assertEqual(self.bus.state, "speaking")
                    if fail:
                        raise RuntimeError("dispositivo desconectado")
                ears.speaker = types.SimpleNamespace(name="prueba", synthesize=synthesize)
                ears._sd = output(wait)
                if fail:
                    with self.assertRaises(RuntimeError):
                        assistant.say("respuesta")
                else:
                    assistant.say("respuesta")
                self.assertEqual(self.bus.state, "thinking")
                self.assertFalse(assistant.playing)

    def test_no_audio_does_not_claim_to_be_speaking(self):
        ears = voice()
        ears.speaker = types.SimpleNamespace(synthesize=lambda _: None)
        assistant = self.assistant(ears)
        assistant.say("El motor no pudo sintetizar.")
        self.assertNotIn("speaking", self.states())

    def test_streaming_reports_voice_before_agent_finishes(self):
        ears = voice()
        ears.speaker = types.SimpleNamespace(name="prueba", synthesize=lambda _: wav_bytes())
        started, release = threading.Event(), threading.Event()
        def wait():
            started.set()
            if not release.wait(2):
                raise AssertionError("el agente no liberó la reproducción")
        ears._sd = output(wait)
        assistant = self.assistant(ears)
        def run(command, approve, progress, on_text, **_):
            on_text("La primera frase ya puede escucharse. ")
            self.assertTrue(started.wait(2))
            self.assertEqual(self.bus.state, "speaking")
            # El hilo principal continúa trabajando sin pisar la voz.
            assistant.set_state("thinking")
            self.assertEqual(self.bus.state, "speaking")
            release.set()
            return "La primera frase ya puede escucharse."
        with patch.object(self.agent, "run", side_effect=run):
            assistant.execute("consulta")
        self.assertEqual(self.states(), ["thinking", "speaking", "thinking"])

    def test_approval_stays_visible_during_capture_processing_and_voice(self):
        ears = FakeEars([])
        assistant = self.assistant(ears)
        assistant.set_state("approval")
        assistant.phrase_heard(True)
        assistant.processing_voice()
        assistant.phrase_heard(False)
        assistant.say("¿Lo hago?")
        self.assertEqual(self.states(), ["approval"])

    def test_conversation_window_and_expiry_do_not_add_another_state(self):
        ears = FakeEars(["Torvis", "abre el navegador", None, "sin activación"])
        assistant = self.assistant(ears, conversation=8)
        captures = []
        original = ears.hear
        def hear(**kwargs):
            captures.append((self.bus.state, self.bus.conversation, kwargs["timeout"]))
            return original(**kwargs)
        with patch.object(ears, "hear", side_effect=hear):
            assistant.converse()
        self.assertEqual([active for _, active, _ in captures], [False, True, True, False, False])
        self.assertEqual({state for state, _, _ in captures}, {"listening"})
        self.assertEqual(self.agent.ran, ["abre el navegador"])
        self.assertFalse(self.bus.snapshot()["conversation"])

    def test_closing_conversation_restores_wake_word_wait(self):
        ears = FakeEars(["Torvis, consulta", "gracias, eso es todo", "sin activación"])
        assistant = self.assistant(ears, conversation=8)
        assistant.converse()
        self.assertEqual(self.agent.ran, ["consulta"])
        self.assertIsNone(ears.timeouts[2])
        self.assertFalse(self.bus.snapshot()["conversation"])
