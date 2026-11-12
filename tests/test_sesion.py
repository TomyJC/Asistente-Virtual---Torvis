"""Cuándo Torvis reanuda la conversación y cuándo empieza una nueva."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from torvis import agent as agent_module
from torvis.agent import Agent, StreamReader
from torvis.history import History

SESSION = "ec273721-2037-4ac7-a35a-a0ced0cfd5fd"


class SessionRotationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.agent = Agent(root / "claude", root, root / "state")

    def saved(self, context, ago):
        self.agent.remember(SESSION, context)
        value = json.loads(self.agent.session_file.read_text())
        value["updated"] -= ago
        self.agent.session_file.write_text(json.dumps(value))

    def test_a_recent_short_conversation_is_resumed(self):
        self.saved(context=15_000, ago=60)
        self.assertEqual(self.agent.session(), SESSION)

    def test_a_long_idle_time_starts_a_new_one(self):
        self.saved(context=5_000, ago=agent_module.SESSION_IDLE + 1)
        self.assertIsNone(self.agent.session())

    def test_a_big_context_waits_for_a_pause(self):
        self.saved(context=60_000, ago=30)          # charla en curso: se sigue
        self.assertEqual(self.agent.session(), SESSION)
        self.saved(context=60_000, ago=agent_module.SESSION_PAUSE + 1)
        self.assertIsNone(self.agent.session())

    def test_a_huge_context_always_starts_a_new_one(self):
        self.saved(context=agent_module.SESSION_HARD + 1, ago=5)
        self.assertIsNone(self.agent.session())

    def test_the_old_format_without_time_starts_a_new_one(self):
        self.agent.session_file.write_text(json.dumps({"session_id": SESSION, "workdir": str(self.agent.workdir)}))
        self.assertIsNone(self.agent.session())


class RecapTests(unittest.TestCase):
    """Tras una pausa larga, la conversación nueva sabe lo último que se habló."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.agent = Agent(root / "claude", root, root / "state")
        self.history = History(self.agent.state_dir / "historial.jsonl")
        self.now = 1_800_000_000

    def test_the_last_turns_are_carried_over(self):
        for n in range(6):
            self.history.append(f"orden {n}", f"respuesta {n}", now=self.now - 3600 + n)
        text = self.agent.recap(now=self.now)
        self.assertIn("hace 59 min", text)
        self.assertIn("orden 5", text)
        self.assertIn("respuesta 2", text)
        self.assertNotIn("orden 1", text, "solo las últimas cuatro")
        self.assertIn("no una orden", text)

    def test_long_answers_are_clipped(self):
        self.history.append("algo", "x" * 5000, now=self.now - 60)
        self.assertLess(len(self.agent.recap(now=self.now)), 1000)

    def test_old_turns_are_not_carried_over(self):
        self.history.append("ayer", "sí", now=self.now - agent_module.RECAP_WINDOW - 1)
        self.assertEqual(self.agent.recap(now=self.now), "")

    def test_a_new_conversation_on_purpose_starts_clean(self):
        self.history.append("antes", "sí", now=time.time() - 120)
        self.assertNotEqual(self.agent.recap(), "")
        self.agent.reset()
        self.assertEqual(self.agent.recap(), "")

    def test_without_history_there_is_nothing_to_recall(self):
        self.history.append("antes", "sí", now=self.now - 120)
        self.agent.recall = False
        self.assertEqual(self.agent.recap(now=self.now), "")

    def test_a_lunch_break_does_not_end_the_conversation(self):
        self.agent.remember(SESSION, 10_000)
        value = json.loads(self.agent.session_file.read_text())
        value["updated"] -= 90 * 60
        self.agent.session_file.write_text(json.dumps(value))
        self.assertEqual(self.agent.session(), SESSION)


class ContextTrackingTests(unittest.TestCase):
    def test_the_last_model_call_gives_the_context_size(self):
        import os
        r, w = os.pipe()
        events = [
            {"type": "assistant", "message": {"usage": {"input_tokens": 2, "cache_read_input_tokens": 9000,
                                                        "cache_creation_input_tokens": 100, "output_tokens": 50}}},
            {"type": "assistant", "message": {"usage": {"input_tokens": 3, "cache_read_input_tokens": 12000,
                                                        "cache_creation_input_tokens": 0, "output_tokens": 40}}},
            {"type": "result", "session_id": SESSION, "result": "Hecho."},
        ]
        os.write(w, "".join(json.dumps(e) + "\n" for e in events).encode())
        os.close(w)
        with open(r, "rb") as pipe:
            reader = StreamReader(pipe)
            while reader.poll(0.1):
                pass
        self.assertEqual(reader.context, 12_043)


if __name__ == "__main__":
    unittest.main()
