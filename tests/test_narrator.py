"""Lectura en streaming: corte en frases, orden, límite, cancelación y fallos."""
import tempfile
import threading
import time
import unittest

from tests.test_app import FakeAgent, FakeEars
from torvis.app import Assistant
from torvis.narrator import Narrator, split_ready


class SplitTests(unittest.TestCase):
    def test_waits_for_a_complete_sentence(self):
        self.assertEqual(split_ready("Hoy es lunes 2 de novi", 20, 300), (None, "Hoy es lunes 2 de novi"))

    def test_cuts_after_the_end_of_a_sentence(self):
        self.assertEqual(split_ready("Hoy es lunes 2 de noviembre. Mañana", 20, 300),
                         ("Hoy es lunes 2 de noviembre.", " Mañana"))

    def test_a_short_greeting_joins_the_next_sentence(self):
        sentence, _ = split_ready("¡Hola! Hoy es lunes 2 de noviembre. Y", 20, 300)
        self.assertEqual(sentence, "¡Hola! Hoy es lunes 2 de noviembre.")

    def test_decimals_and_versions_do_not_cut(self):
        self.assertEqual(split_ready("La versión 2.1.316 pesa 3.5 GB y", 5, 300)[0], None)

    def test_the_end_needs_a_following_space(self):
        """Sin el espacio no se sabe si «2.» sigue con «5»."""
        self.assertIsNone(split_ready("Cuesta unos veinte euros con 2.", 5, 300)[0])

    def test_a_newline_always_cuts(self):
        self.assertEqual(split_ready("Lista\nuno", 20, 300), ("Lista\n", "uno"))

    def test_a_long_run_without_punctuation_is_cut_at_a_space(self):
        sentence, rest = split_ready("palabra " * 50, 20, 100)
        self.assertLessEqual(len(sentence), 100)
        self.assertTrue(sentence.endswith(" "))
        self.assertEqual(sentence + rest, "palabra " * 50)


class SlowEars(FakeEars):
    """Reproduce despacio, para comprobar el orden y la cancelación."""

    def __init__(self, delay=0.05, fail_on=None):
        super().__init__([])
        self.delay = delay
        self.fail_on = fail_on

    def render(self, text):
        if text == self.fail_on:
            raise RuntimeError("Azure caído y sin respaldo")
        return text

    def play(self, audio, stop=None):
        time.sleep(self.delay)
        if not self.stopped:
            self.spoken.append(audio)


class NarratorTests(unittest.TestCase):
    def setUp(self):
        self.printed = []

    def narrator(self, ears, **kwargs):
        return Narrator(ears, self.printed.append, **kwargs)

    def test_sentences_are_spoken_in_order(self):
        ears = SlowEars()
        narrator = self.narrator(ears)
        for chunk in ["Ya abrí el nave", "gador Zen. Tamb", "ién cambié al escritorio dos."]:
            narrator.feed(chunk)
        self.assertTrue(narrator.finish())
        self.assertEqual(ears.spoken, ["Ya abrí el navegador Zen.", "También cambié al escritorio dos."])
        self.assertEqual(self.printed, ["Torvis: Ya abrí el navegador Zen.",
                                        "        También cambié al escritorio dos."])

    def test_the_panel_gets_the_text_exactly_as_written(self):
        """El código llegaba al panel en una sola línea, sin saltos ni sangría."""
        from torvis.events import EventBus

        text = ("Aquí tienes el ejemplo.  Míralo:\n\n```python\nclass Nodo:\n    def __init__(self, valor):\n"
                "        self.valor = valor\n\n\nprint(Nodo(1).valor); x = 2\n```\n\nListo, ya está.")
        for size in (1, 7, 50, len(text)):
            bus = EventBus()
            narrator = self.narrator(SlowEars(delay=0), on_sentence=bus.say)
            for at in range(0, len(text), size):
                narrator.feed(text[at:at + size])
            narrator.finish()
            self.assertEqual(bus.snapshot()["answer"], text)

    def test_speaking_starts_before_the_text_is_complete(self):
        ears = SlowEars(delay=0)
        narrator = self.narrator(ears)
        narrator.feed("La primera frase ya está completa. Y la segunda aún no")
        deadline = time.monotonic() + 2
        while not ears.spoken and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(ears.spoken, ["La primera frase ya está completa."])
        narrator.finish()

    def test_nothing_streamed_reports_false(self):
        self.assertFalse(self.narrator(SlowEars()).finish())

    def test_the_spoken_limit_ends_with_a_notice_but_the_screen_gets_everything(self):
        ears = SlowEars(delay=0)
        narrator = self.narrator(ears, limit=60)
        for _ in range(5):
            narrator.feed("Esta es una frase de unos cuarenta caracteres. ")
        narrator.finish()
        self.assertTrue(ears.spoken[-1].endswith(Narrator.TAIL), "puede ir en la misma tanda que la anterior")
        self.assertEqual(" ".join(ears.spoken).count(Narrator.TAIL), 1)
        self.assertEqual(len(self.printed), 5)

    def test_cancel_stops_at_once_and_drops_the_rest(self):
        ears = SlowEars(delay=0.2)
        narrator = self.narrator(ears)
        for i in range(5):
            narrator.feed(f"Frase número {i} con texto suficiente. ")
        time.sleep(0.05)
        started = time.monotonic()
        narrator.cancel()
        self.assertLess(time.monotonic() - started, 1)
        self.assertTrue(ears.stopped)
        self.assertLess(len(ears.spoken), 5)

    def test_a_synthesis_failure_skips_that_sentence_only(self):
        ears = SlowEars(delay=0, fail_on="Esta frase falla al sintetizarse.")
        narrator = self.narrator(ears)
        narrator.feed("Esta frase falla al sintetizarse. Esta otra sí se dice bien. ")
        narrator.finish()
        self.assertEqual(ears.spoken, ["Esta otra sí se dice bien."])
        self.assertTrue(any("no pude sintetizar" in line for line in self.printed))

    def test_drain_waits_for_pending_speech_and_keeps_working(self):
        ears = SlowEars(delay=0.1)
        narrator = self.narrator(ears)
        narrator.feed("Primera frase antes de una pregunta.")
        narrator.drain()
        self.assertEqual(ears.spoken, ["Primera frase antes de una pregunta."])
        narrator.feed("Segunda frase después de la pregunta. ")
        narrator.finish()
        self.assertEqual(len(ears.spoken), 2)

    def test_waiting_sentences_go_together_in_one_request(self):
        """Azure limita las peticiones por minuto: no una por frase."""
        rendered = []
        gate = threading.Event()

        class Ears(SlowEars):
            def render(self, text):
                rendered.append(text)
                gate.wait(2)   # la primera tarda: mientras, llegan las demás
                return text

        ears = Ears(delay=0)
        narrator = self.narrator(ears)
        narrator.feed("La primera frase va sola y enseguida. ")
        deadline = time.monotonic() + 2
        while not rendered and time.monotonic() < deadline:
            time.sleep(0.01)
        for i in range(4):
            narrator.feed(f"Luego viene la frase número {i}. ")
        gate.set()
        self.assertTrue(narrator.finish())
        self.assertEqual(rendered[0], "La primera frase va sola y enseguida.")
        self.assertEqual(len(rendered), 2, "las cuatro que esperaban, en una sola petición")
        self.assertEqual(rendered[1], " ".join(f"Luego viene la frase número {i}." for i in range(4)))
        self.assertEqual(len(self.printed), 5, "en pantalla, cada frase por separado")

    def test_a_batch_never_exceeds_its_size(self):
        rendered = []
        gate = threading.Event()

        class Ears(SlowEars):
            def render(self, text):
                rendered.append(text)
                gate.wait(2)
                return text

        narrator = self.narrator(Ears(delay=0))
        narrator.feed("Primera frase que se dice sola. ")
        deadline = time.monotonic() + 2
        while not rendered and time.monotonic() < deadline:
            time.sleep(0.01)
        for i in range(12):
            narrator.feed(f"Esta es la frase de relleno número {i:02d} del texto. ")
        gate.set()
        narrator.finish()
        self.assertTrue(all(len(text) <= Narrator.BATCH_CHARS for text in rendered))
        self.assertEqual(" ".join(rendered[1:]).count("relleno"), 12, "no se pierde ninguna")

    def test_no_threads_are_left_behind(self):
        before = threading.active_count()
        narrator = self.narrator(SlowEars(delay=0))
        narrator.feed("Una frase cualquiera para decir. ")
        narrator.finish()
        self.assertEqual(threading.active_count(), before)


class StreamingAssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.printed = []

    def tearDown(self):
        self.temp.cleanup()

    def build(self, heard, **kwargs):
        ears = FakeEars(heard)
        agent = FakeAgent(self.temp.name, **kwargs)
        return Assistant(agent, ears, "Andre", out=self.printed.append), ears, agent

    def test_streamed_text_is_spoken_once_not_twice(self):
        answer = "Ya abrí el navegador Zen. Y cambié al escritorio dos."
        assistant, ears, _ = self.build(["Torvis, abre Zen"], answer=answer,
                                        stream=["Ya abrí el navegador Zen. ", "Y cambié al escritorio dos."])
        assistant.converse()
        self.assertIn("Ya abrí el navegador Zen.", ears.spoken)
        self.assertIn("Y cambié al escritorio dos.", ears.spoken)
        self.assertNotIn(answer, ears.spoken)

    def test_without_streamed_text_the_whole_answer_is_spoken(self):
        assistant, ears, _ = self.build(["Torvis, abre Zen"], answer="Hecho.")
        assistant.converse()
        self.assertIn("Hecho.", ears.spoken)

    def test_pending_speech_ends_before_an_approval_is_asked(self):
        assistant, ears, agent = self.build(["Torvis, borra la carpeta", "sí"])
        agent.stream = ["Voy a necesitar tu permiso para esto. ",
                        lambda: agent.approve("Bash", {"command": "rm -r x", "description": "Borrar x"})]
        assistant.converse()
        before = ears.spoken.index("Voy a necesitar tu permiso para esto.")
        question = next(i for i, s in enumerate(ears.spoken) if s.startswith("Necesito tu autorización"))
        self.assertLess(before, question)

    def test_ctrl_c_while_streaming_cancels_the_speech_too(self):
        assistant, ears, _ = self.build(["Torvis, tarea larga"], interrupt=True,
                                        stream=["Empiezo a contarte algo bastante largo. "])
        assistant.converse()
        self.assertTrue(ears.stopped)
        self.assertIn("Tarea cancelada. Puede haber cambios ya realizados.", ears.spoken)
