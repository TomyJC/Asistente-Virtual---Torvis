"""Cuándo Torvis reanuda la conversación y cuándo empieza una nueva."""
import json
import tempfile
import time
import unittest
from datetime import date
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
        value = json.loads(self.agent.session_file.read_text(encoding="utf-8"))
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

    def test_a_conversation_of_another_engine_is_not_resumed(self):
        """Al pasar de ChatGPT a Claude, la CLI fallaba en cada orden con
        «No conversation found with session ID»."""
        class OtherEngine:
            sessions = True

        claude = self.agent.engine
        self.agent.engine = OtherEngine()
        self.saved(context=5_000, ago=60)
        self.assertEqual(self.agent.session(), SESSION)
        self.agent.engine = claude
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
        for n in range(8):
            self.history.append(f"orden {n}", f"respuesta {n}", now=self.now - 3600 + n)
        text = self.agent.recap(now=self.now)
        self.assertIn("hace 59 min", text)
        self.assertIn("orden 7", text)
        self.assertIn("respuesta 2", text)
        self.assertNotIn("orden 1", text, "solo las últimas seis")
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
        value = json.loads(self.agent.session_file.read_text(encoding="utf-8"))
        value["updated"] -= 90 * 60
        self.agent.session_file.write_text(json.dumps(value))
        self.assertEqual(self.agent.session(), SESSION)

    def test_pending_and_recent_history_both_survive_a_restart(self):
        self.history.append("Una orden reciente", "Respuesta reciente", now=time.time())
        self.agent.pending_file.write_text(json.dumps([
            {"fecha": date.today().isoformat(), "resumen": "Falta preparar ejemplos."},
        ]))
        restarted = Agent(self.agent.cli, self.agent.workdir, self.agent.state_dir)
        prompt = restarted.continuity_prompt(previous=None)
        self.assertIn("Falta preparar ejemplos", prompt)
        self.assertIn("Una orden reciente", prompt)

    def test_manual_reset_clears_pending_summary_but_keeps_personal_memory(self):
        self.agent.memory_file.write_text("Prefiere ejemplos.", encoding="utf-8")
        self.agent.pending_file.write_text(json.dumps([
            {"fecha": date.today().isoformat(), "resumen": "Exposición pendiente."},
        ]))
        self.agent.reset()
        self.assertEqual(json.loads(self.agent.pending_file.read_text(encoding="utf-8")), [])
        self.assertNotIn("Exposición pendiente", self.agent.continuity_prompt(None))
        self.assertEqual(self.agent.memory_file.read_text(encoding="utf-8"), "Prefiere ejemplos.")

    def test_the_recap_stays_for_the_whole_renewed_session(self):
        """Lo que pasó al volver de una pausa: a la segunda orden el modelo ya no
        tenía el resumen, porque --append-system-prompt se sustituye cada vez."""
        self.history.append("Llenemos la tabla de particiones", "Falta la fila E", now=time.time() - 1800)
        first = self.agent.continuity_prompt(None)
        self.assertIn("tabla de particiones", first)
        self.agent.remember(SESSION, 2_000)
        # Lo nuevo de la sesión renovada no cambia el contexto con el que empezó.
        self.history.append("¡Aaah!", "¿Qué pasó?", now=time.time())
        restarted = Agent(self.agent.cli, self.agent.workdir, self.agent.state_dir)
        self.assertEqual(restarted.continuity_prompt(SESSION), first)
        restarted.remember(SESSION, 3_000)
        self.assertEqual(restarted.continuity_prompt(SESSION), first)

    def test_a_reset_drops_the_carried_context(self):
        self.history.append("Una orden reciente", "Respuesta", now=time.time())
        self.agent.continuity_prompt(None)
        self.agent.remember(SESSION, 2_000)
        self.agent.reset()
        self.assertEqual(self.agent.saved_carry(), "")
        self.assertNotIn("Una orden reciente", self.agent.continuity_prompt(None))

    def test_history_fallback_also_has_a_total_content_budget(self):
        for _ in range(4):
            self.history.append("x" * 5000, "y" * 5000, now=self.now - 60)
        text = self.agent.recap(now=self.now)
        content = text[text.index("- Usuario:"):].strip()
        self.assertLessEqual(len(content), agent_module.RECAP_BUDGET)
        self.assertIn("Torvis:", content)

    def test_disabled_history_never_loads_existing_pending_entries(self):
        self.agent.recall = False
        self.agent.pending_file.write_text(json.dumps([
            {"fecha": date.today().isoformat(), "resumen": "Privado."},
        ]))
        self.assertEqual(self.agent.continuity_prompt(None), "")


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
