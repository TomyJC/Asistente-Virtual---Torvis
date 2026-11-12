"""Órdenes rápidas: frases exactas, sin Claude; lo demás sigue yendo a Claude."""
import tempfile
import time
import unittest

from tests.test_app import FakeAgent, FakeEars
from torvis.app import Assistant
from torvis.multimedia import MediaError
from torvis.rapidas import Quick

PLAYING = {"reproductor": "Spotifast", "estado": "reproduciendo", "titulo": "Pictures of You",
           "artista": "The Cure"}


class FakeMedia:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def control(self, action):
        self.calls.append(("control", action))
        if self.error:
            raise self.error
        return dict(PLAYING, estado="en pausa" if action == "pausar" else "reproduciendo")

    def now_playing(self):
        return PLAYING

    def play(self, text, kind):
        self.calls.append(("play", text, kind))
        return PLAYING


class QuickTests(unittest.TestCase):
    def quick(self, volume="0.60", ok=True, which=True, **media):
        self.commands = []

        def runner(cmd):
            self.commands.append(cmd)
            return ok, f"Volume: {volume}"
        self.media = FakeMedia(**media)
        return Quick(media=self.media, runner=runner, which=lambda name: which,
                     now=lambda: time.struct_time((2026, 11, 11, 13, 5, 0, 2, 315, 0)))

    def test_media_controls(self):
        q = self.quick()
        self.assertEqual(q.handle("Pausa."), "En pausa.")
        self.assertEqual(q.handle("Siguiente canción"), "Suena Pictures of You, de The Cure.")
        self.assertEqual(q.handle("¿Qué suena?"), "Suena Pictures of You, de The Cure.")
        self.assertEqual(self.media.calls, [("control", "pausar"), ("control", "siguiente")])

    def test_play_a_concrete_request(self):
        q = self.quick()
        self.assertEqual(q.handle("Pon Pictures of You"), "Puse Pictures of You, de The Cure.")
        q.handle("Pon música de Soda Stereo")
        q.handle("Reproduce el álbum Disintegration")
        self.assertEqual(self.media.calls, [("play", "pictures of you", "cancion"),
                                            ("play", "soda stereo", "artista"),
                                            ("play", "disintegration", "album")])

    def test_vague_or_compound_requests_go_to_claude(self):
        q = self.quick()
        for text in ("Pon algo tranquilo", "Reproduce una canción", "Pon música",
                     "Pausa y abre el correo", "Pon el volumen bajito", "Pon una alarma a las 7",
                     "Abre el navegador"):
            self.assertIsNone(q.handle(text), text)
        self.assertEqual(self.media.calls, [])

    def test_closing_a_window_is_never_quick(self):
        self.assertIsNone(self.quick().handle("Cierra la ventana"))

    def test_volume(self):
        q = self.quick(volume="0.40")
        self.assertEqual(q.handle("Volumen al 40"), "Volumen al 40 por ciento.")
        self.assertEqual(self.commands[0], ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "40%"])
        q.handle("Sube el volumen")
        self.assertEqual(self.commands[3][-1], "10%+")
        self.assertEqual(q.handle("Volumen al 250"), "Volumen al 40 por ciento.")
        self.assertEqual(self.commands[6][-1], "100%")   # nunca por encima del 100 %

    def test_workspace_by_word_or_number(self):
        q = self.quick()
        self.assertEqual(q.handle("Ve al escritorio tres"), "Escritorio 3.")
        self.assertEqual(q.handle("escritorio 2"), "Escritorio 2.")
        self.assertEqual(self.commands[0], ["niri", "msg", "action", "focus-workspace", "3"])

    def test_a_failed_command_falls_back_to_claude(self):
        self.assertIsNone(self.quick(ok=False).handle("escritorio 2"))

    def test_missing_tools_fall_back_to_claude(self):
        self.assertIsNone(self.quick(which=False).handle("sube el volumen"))

    def test_time_and_date(self):
        q = self.quick()
        self.assertEqual(q.handle("¿Qué hora es?"), "Es la 1:05.")
        self.assertEqual(q.handle("qué día es hoy"), "Hoy es miércoles 11 de noviembre.")

    def test_a_media_error_is_explained(self):
        q = self.quick(error=MediaError("No hay ningún reproductor abierto."))
        self.assertEqual(q.handle("siguiente"), "No hay ningún reproductor abierto.")


class AssistantQuickTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def build(self, heard, quick):
        ears = FakeEars(heard)
        agent = FakeAgent(self.temp.name)
        return Assistant(agent, ears, "Andre", out=lambda *_: None, quick=quick), ears, agent

    def test_a_quick_command_does_not_reach_claude(self):
        quick = Quick(media=FakeMedia(), runner=lambda c: (True, ""), which=lambda n: True)
        assistant, ears, agent = self.build(["Torvis, pausa", "Torvis, abre el correo"], quick)
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el correo"])
        self.assertIn("En pausa.", ears.spoken)

    def test_a_broken_quick_command_goes_to_claude(self):
        class Broken:
            def recognizes(self, command):
                return True

            def handle(self, command):
                raise RuntimeError("roto")
        assistant, _, agent = self.build(["Torvis, pausa"], Broken())
        assistant.converse()
        self.assertEqual(agent.ran, ["pausa"])

    def test_quick_action_publishes_the_command_and_thinking_before_waiting(self):
        from torvis.events import EventBus
        quick = Quick(media=FakeMedia())
        assistant, _, _ = self.build([], quick)
        assistant.bus = EventBus(out=lambda *_: None)
        events = []
        assistant.bus.publish = events.append
        original = quick.media.control
        def control(action):
            self.assertEqual(events[:2], [{"event": "heard", "text": "pausa"},
                                          {"event": "state", "state": "thinking"}])
            return original(action)
        quick.media.control = control
        self.assertTrue(assistant.try_quick("pausa"))


if __name__ == "__main__":
    unittest.main()


class WakeWordForQuickTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def build(self, heard, is_voice=True):
        self.media = FakeMedia()
        quick = Quick(media=self.media, runner=lambda c: (True, ""), which=lambda n: True)
        ears = FakeEars(heard, is_voice=is_voice)
        agent = FakeAgent(self.temp.name)
        self.printed = []
        return Assistant(agent, ears, "Andre", out=self.printed.append, quick=quick, conversation=8), ears, agent

    def test_in_conversation_a_quick_phrase_needs_the_name(self):
        assistant, ears, agent = self.build(["Torvis, abre el correo", "siguiente canción", "¿y el de ayer?"])
        assistant.converse()
        self.assertEqual(self.media.calls, [])                       # la tele no cambia la canción
        self.assertEqual(agent.ran, ["abre el correo", "¿y el de ayer?"])   # la charla sigue
        self.assertGreater(ears.timeouts[2], 0)                       # la ventana sigue abierta

    def test_with_the_name_it_runs(self):
        assistant, ears, _ = self.build(["Torvis, abre el correo", "Torvis, siguiente canción"])
        assistant.converse()
        self.assertEqual(self.media.calls, [("control", "siguiente")])

    def test_after_a_bare_name_it_runs(self):
        assistant, _, _ = self.build(["Torvis", "siguiente canción"])
        assistant.converse()
        self.assertEqual(self.media.calls, [("control", "siguiente")])

    def test_text_mode_needs_no_name(self):
        assistant, _, _ = self.build(["siguiente canción"], is_voice=False)
        assistant.converse()
        self.assertEqual(self.media.calls, [("control", "siguiente")])

    def test_recognizing_runs_nothing(self):
        media = FakeMedia()
        quick = Quick(media=media, runner=lambda c: self.fail("no debe ejecutar"), which=lambda n: True)
        self.assertTrue(quick.recognizes("escritorio 3"))
        self.assertTrue(quick.recognizes("pon pictures of you"))
        self.assertFalse(quick.recognizes("abre el correo"))
        self.assertEqual(media.calls, [])
