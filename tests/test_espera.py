"""Lo que Torvis dice mientras una orden larga sigue en marcha."""
import tempfile
import time
import unittest
from unittest.mock import patch

from tests.test_app import FakeAgent, FakeEars
from tests.test_motor_abierto import EngineBase, FakeClient, Reply, call
from torvis.app import Assistant
from torvis.espera import AGAIN, FIRST, STILL, WORKING, Espera
from torvis.events import NullBus
from torvis.narrator import Narrator


class EsperaTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.waiting = Espera(lambda: self.now)

    def after(self, seconds, **more):
        self.now += seconds
        return self.waiting.due(**more)

    def test_a_quick_order_says_nothing_more(self):
        self.assertIsNone(self.after(FIRST - 0.1))

    def test_first_what_it_is_doing_and_then_only_now_and_then(self):
        self.waiting.using("mcp__torvis-navegador__pulsar")
        self.assertIn("navegador", self.after(FIRST))
        self.assertIsNone(self.after(AGAIN[0] - 1))
        self.assertEqual(self.after(1), STILL)
        self.assertIsNone(self.after(AGAIN[1] - 1))
        self.assertEqual(self.after(1), STILL)
        self.assertEqual(self.after(AGAIN[1]), STILL)

    def test_an_unknown_tool_is_not_named(self):
        self.waiting.using("mcp__ext-algo__run")
        self.assertEqual(self.after(FIRST), WORKING)

    def test_after_talking_it_waits_longer(self):
        self.after(3)
        self.waiting.spoke()
        self.assertIsNone(self.after(AGAIN[0] - 1))
        self.assertEqual(self.after(1), STILL)

    def test_it_never_covers_what_it_is_hearing(self):
        self.assertIsNone(self.after(FIRST, hearing=True))
        self.waiting.using("mcp__torvis-oido__leer_escuchado")
        self.assertIsNone(self.after(100))


class NarratorTests(unittest.TestCase):
    def test_what_it_says_before_working_does_not_wait_for_the_end(self):
        ears, shown = FakeEars([]), []
        narrator = Narrator(ears, lambda text: None, on_sentence=lambda text, gap: shown.append(gap + text))
        narrator.feed("Voy a mirar los precios.")
        self.assertEqual(shown, [], "aún puede seguir la frase")
        narrator.flush()
        self.assertEqual(shown, ["Voy a mirar los precios."])
        narrator.feed("El martes es el más barato.")
        self.assertTrue(narrator.finish())
        self.assertEqual(shown[1], "\nEl martes es el más barato.")
        self.assertEqual(ears.spoken, ["Voy a mirar los precios.", "El martes es el más barato."])

    def test_a_notice_is_only_heard_and_does_not_count_as_the_answer(self):
        ears, shown = FakeEars([]), []
        narrator = Narrator(ears, shown.append, on_sentence=lambda text, gap: shown.append(text))
        narrator.notice(WORKING)
        self.assertFalse(narrator.finish(), "la respuesta aún hay que decirla")
        self.assertEqual((ears.spoken, shown), ([WORKING], []))


class EngineTests(EngineBase):
    def test_the_open_engine_tells_which_tool_it_starts(self):
        used = []
        _, agent = self.agent(FakeClient(call("Glob", pattern="*.txt"), Reply("Listo.")))
        agent.run("busca", lambda *a: True, lambda *a: None, on_tool=used.append)
        self.assertEqual(used, ["Glob"])


class OrderTests(unittest.TestCase):
    def said(self, bus=None, seconds=0.4):
        """Lo que se oye en una orden que tarda, con los tiempos reducidos."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ears = FakeEars(["Torvis, busca algo"])
        agent = FakeAgent(temp.name, answer="Aquí está.", stream=[lambda: time.sleep(seconds)])
        with patch("torvis.espera.FIRST", 0.15):
            try:
                Assistant(agent, ears, bus=bus, out=lambda *a: None).converse()
            except EOFError:
                pass
        return ears.spoken

    def test_a_slow_order_is_announced_and_still_answered(self):
        spoken = self.said()
        self.assertIn(WORKING, spoken)
        self.assertLess(spoken.index(WORKING), spoken.index("Aquí está."))
        self.assertEqual(spoken.count(WORKING), 1)

    def test_a_quick_one_is_not(self):
        self.assertNotIn(WORKING, self.said(seconds=0))

    def test_not_while_it_hears_the_computer(self):
        bus = NullBus()
        bus.listening = {"active": True}
        self.assertNotIn(WORKING, self.said(bus))


if __name__ == "__main__":
    unittest.main()
