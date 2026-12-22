"""Nueva conversación desde el panel: cola autenticada y confirmación real."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tests import test_events
from tests.test_app import FakeAgent, FakeEars
from torvis import cli, events, sistema
from torvis.app import Assistant
from torvis.events import EventBus


class ResetSocketTests(unittest.TestCase):
    setUp = test_events.BusTests.setUp
    tearDown = test_events.BusTests.tearDown
    subscriber = test_events.BusTests.subscriber

    def reset_request(self):
        return events.request({"cmd": "reset_conversation"}, self.path)

    def test_reset_requires_the_trusted_frontend(self):
        self.bus.set_state("listening")
        with patch("torvis.events.approval_allowed", return_value=False):
            self.assertFalse(self.reset_request()["ok"])
        self.assertFalse(self.bus.reset_pending())

    @unittest.skipIf(sistema.WINDOWS, "Modelo por PID del canal general: en Windows la ventana usa tuberías")
    def test_reset_waits_for_idle_and_does_not_duplicate(self):
        with patch("torvis.events.approval_allowed", return_value=True):
            for state in ("starting", "thinking", "speaking", "hearing", "approval", "enrolling"):
                self.bus.set_state(state)
                self.assertFalse(self.reset_request()["ok"], state)
            self.bus.set_state("listening")
            self.pause.paused.set()
            self.bus._watch_pause()
            self.assertFalse(self.reset_request()["ok"])
            self.pause.paused.clear()
            self.bus._watch_pause()
            self.assertEqual(self.reset_request(), {"ok": True, "pending": True})
            self.assertFalse(self.reset_request()["ok"])
        self.assertTrue(self.bus.take_reset())
        self.assertFalse(self.bus.take_reset())

    def test_reset_completion_clears_only_the_current_turn(self):
        self.bus.heard("petición anterior")
        self.bus.say("respuesta anterior")
        self.bus.error("error anterior")
        reader = self.subscriber()
        self.assertEqual(reader.events()[0]["error"], "error anterior")
        self.bus.session_reset()
        reader.wait_for(lambda e: e["event"] == "session_reset")
        self.assertEqual(self.bus.snapshot()["answer"], "")
        self.assertIsNone(self.bus.snapshot()["error"])


class ResetLoopTests(unittest.TestCase):
    def test_reset_is_processed_by_the_assistant_without_an_agent_prompt(self):
        with tempfile.TemporaryDirectory() as temp:
            bus = EventBus(out=lambda *_: None)
            published = []
            bus.publish = published.append
            bus.reset_requested.set()
            agent = FakeAgent(temp)
            Assistant(agent, FakeEars([]), bus=bus, out=lambda *_: None).converse()
        self.assertEqual(agent.resets, 1)
        self.assertEqual(agent.ran, [])
        self.assertIn({"event": "session_reset", "ok": True, "error": None}, published)

    def test_reset_failure_does_not_claim_success(self):
        with tempfile.TemporaryDirectory() as temp:
            bus = EventBus(out=lambda *_: None)
            bus.reset_requested.set()
            published = []
            bus.publish = published.append
            agent = FakeAgent(temp)
            with patch.object(agent, "reset", side_effect=OSError("sin permiso")):
                Assistant(agent, FakeEars([]), bus=bus, out=lambda *_: None).converse()
        completion = next(e for e in published if e["event"] == "session_reset")
        self.assertFalse(completion["ok"])
        self.assertTrue(completion["error"])

    def test_reset_interrupts_idle_capture_before_dispatching_a_voice_command(self):
        bus = EventBus(out=lambda *_: None)
        ears = FakeEars([])
        def hear(**kwargs):
            bus.reset_requested.set()
            self.assertTrue(kwargs["stop"]())
            return "Torvis, abre el navegador"
        with tempfile.TemporaryDirectory() as temp:
            agent = FakeAgent(temp)
            with patch.object(ears, "hear", side_effect=[None, EOFError()]):
                # La cola existe antes de la primera captura y se consume una vez.
                bus.reset_requested.set()
                Assistant(agent, ears, bus=bus, out=lambda *_: None).converse()
            self.assertEqual(agent.ran, [])
            self.assertEqual(agent.resets, 1)
            with patch.object(ears, "hear", side_effect=hear):
                Assistant(agent, ears, bus=bus, out=lambda *_: None).heard(0)

    def test_cli_cancels_one_background_task(self):
        for reply, code in (({"ok": True}, 0), ({"ok": False, "error": "Esa tarea ya terminó."}, 1)):
            output = io.StringIO()
            with patch("torvis.cli.events.request", return_value=reply) as request, redirect_stdout(output):
                with self.assertRaises(SystemExit) as exc:
                    cli.parse_args(["--cancel-task", "3"])
            self.assertEqual(exc.exception.code, code)
            request.assert_called_once_with({"cmd": "cancel_task", "id": 3})
        with patch("torvis.cli.events.request", side_effect=OSError):
            with self.assertRaisesRegex(SystemExit, "no está en marcha"):
                cli.parse_args(["--cancel-task", "3"])

    def test_cli_reports_rejection_and_unavailable_service(self):
        for reply, code in (({"ok": True, "pending": True}, 0), ({"ok": False, "error": "ocupado"}, 1)):
            output = io.StringIO()
            with patch("torvis.cli.events.request", return_value=reply) as request, redirect_stdout(output):
                with self.assertRaises(SystemExit) as exc:
                    cli.parse_args(["--reset-conversation"])
            self.assertEqual(exc.exception.code, code)
            self.assertEqual(json.loads(output.getvalue()), reply)
            request.assert_called_once_with({"cmd": "reset_conversation"})
        with patch("torvis.cli.events.request", side_effect=OSError):
            with self.assertRaisesRegex(SystemExit, "no está en marcha"):
                cli.parse_args(["--reset-conversation"])
