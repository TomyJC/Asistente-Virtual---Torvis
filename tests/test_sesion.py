"""Cuándo Torvis reanuda la conversación y cuándo empieza una nueva."""
import json
import tempfile
import unittest
from pathlib import Path

from torvis import agent as agent_module
from torvis.agent import Agent, StreamReader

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
