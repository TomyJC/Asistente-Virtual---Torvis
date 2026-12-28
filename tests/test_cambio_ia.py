"""Cambiar de IA sin reiniciar: el socket, el agente y quién puede pedirlo."""
import io
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_events
from torvis import cli, events
from torvis.agent import Agent
from torvis.motores import Resultado
from torvis.motores.claude import ClaudeEngine

SESSION = "ec273721-2037-4ac7-a35a-a0ced0cfd5fd"


class Engine:
    sessions = True
    client = None

    def __init__(self, name="uno", hold=False):
        self.name, self.stopped = name, False
        self.started, self.go = threading.Event(), threading.Event()
        if not hold:
            self.go.set()

    def system_prompt(self):
        return ""

    def run(self, turn):
        self.started.set()
        self.go.wait(5)
        return Resultado(self.name, SESSION, 10)

    def stop(self):
        self.stopped = True


class Other(Engine):
    pass


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.first = Engine(hold=True)
        self.agent = Agent(root / "claude", root, root / "state", engine=lambda agent: self.first)


class SwapTests(Base):
    def test_what_is_running_finishes_with_its_own_ai(self):
        answers = []
        order = threading.Thread(target=lambda: answers.append(self.agent.run("hola", None)))
        order.start()
        self.first.started.wait(5)
        new = Other("dos")
        self.agent.change_engine(new)
        self.assertEqual(self.agent.run("otra", None), "dos")
        self.assertFalse(self.first.stopped, "aún trabaja")
        self.agent.session_file.unlink()
        self.first.go.set()
        order.join(5)
        self.assertEqual(answers, ["uno"])
        self.assertTrue(self.first.stopped)
        self.assertFalse(self.agent.session_file.exists(), "el motor nuevo no puede continuar esa conversación")

    def test_an_idle_one_is_closed_at_once(self):
        new = Engine("dos")
        self.agent.change_engine(new)
        self.assertTrue(self.first.stopped)
        self.agent.stop_engines()
        self.assertTrue(new.stopped)


class ChangerTests(Base):
    def change(self, build=None, args=None, **patches):
        done, results = threading.Event(), []

        def publish(result):
            results.append(result)
            done.set()
        args = args or SimpleNamespace(engine="abierto", engine_provider="groq", engine_model="m", model=None,
                                       engine_permissions="normal")
        with patch.object(cli, "parse_args", return_value=args), patch.object(cli, "echo"), \
                patch.object(cli, "state_dir", return_value=self.agent.state_dir), \
                patch.object(cli, "build_engine", **(build or {"return_value": lambda agent: Other("dos")})), \
                patch.object(cli, "find_claude", **patches.get("claude", {"return_value": "/bin/claude"})), \
                patch.object(cli, "check_version"):
            cli.engine_changer(self.agent, [], publish)()
            self.assertTrue(done.wait(5))
        return results[0]

    def test_the_saved_one_is_used_from_now_on(self):
        self.assertEqual(self.change(), {"ok": True, "name": "Groq"})
        self.assertIsInstance(self.agent.engine, Other)
        self.assertFalse(self.agent.never_ask)

    def test_back_to_claude(self):
        args = SimpleNamespace(engine="claude", model="opus", engine_permissions="sin_preguntar")
        self.assertTrue(self.change({"return_value": None}, args)["ok"])
        self.assertIsInstance(self.agent.engine, ClaudeEngine)
        self.assertEqual((self.agent.cli, self.agent.model), ("/bin/claude", "opus"))
        self.assertTrue(self.agent.never_ask, "el modo de permisos cambia a la vez, sin reiniciar")

    def test_if_it_fails_at_the_end_the_permissions_stay_too(self):
        args = SimpleNamespace(engine="claude", model="opus", engine_permissions="sin_preguntar")
        with patch.object(cli, "engine_warnings", side_effect=RuntimeError("raro")):
            self.assertFalse(self.change({"return_value": None}, args)["ok"])
        self.assertFalse(self.agent.never_ask)
        self.assertIs(self.agent.engine, self.first)

    def test_if_it_cannot_be_used_the_previous_one_stays(self):
        for error in (SystemExit("Groq no está conectado."), RuntimeError("raro"), SystemExit(2)):
            with self.subTest(error):
                result = self.change({"side_effect": error})
                self.assertFalse(self.agent.never_ask)
                self.assertFalse(result["ok"])
                self.assertTrue(result["error"])
                self.assertIs(self.agent.engine, self.first)
                self.assertFalse(self.first.stopped)


class SocketTests(unittest.TestCase):
    setUp = test_events.BusTests.setUp
    tearDown = test_events.BusTests.tearDown

    def test_only_the_panel_can_ask_for_it(self):
        asked = []
        self.bus.on_change_engine(lambda: asked.append(1))
        for allowed in (False, True):
            with patch("torvis.events.approval_allowed", return_value=allowed):
                self.assertIs(events.request({"cmd": "change_engine"}, self.path)["ok"], allowed)
        self.assertEqual(asked, [1])

    def test_with_torvis_stopped_there_is_nothing_to_change(self):
        with patch.object(events, "request", side_effect=OSError), redirect_stdout(io.StringIO()) as out, \
                self.assertRaises(SystemExit) as caught:
            cli.parse_args(["--aplicar-ia"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn('"running": false', out.getvalue())


if __name__ == "__main__":
    unittest.main()
