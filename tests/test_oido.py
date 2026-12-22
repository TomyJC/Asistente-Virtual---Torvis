import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from torvis import events, hook, oido, oido_mcp, sistema
from torvis.agent import Agent

START, READ = "mcp__torvis-oido__escuchar_equipo", "mcp__torvis-oido__leer_escuchado"


def wait(condition, seconds=5):
    limit = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > limit:
            raise AssertionError("no llegó a tiempo")
        time.sleep(0.01)


class Loud:
    """Detector de mentira: hay voz si el bloque no está en silencio."""

    def is_speech(self, block, active):
        return bool(abs(block).max() > 0.1)


def sound(*parts):
    """capture() de mentira: (segundos, volumen) seguidos, y luego espera."""
    data = b"".join(np.full(int(s * oido.RATE), v, dtype="float32").tobytes() for s, v in parts)
    folder = tempfile.mkdtemp()
    path = Path(folder) / "audio"
    path.write_bytes(data)
    code = "import sys,time;sys.stdout.buffer.write(open(sys.argv[1],'rb').read());sys.stdout.flush();time.sleep(30)"
    return lambda: subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE)


class ListenerTests(unittest.TestCase):
    def listener(self, *parts, transcribe=lambda audio: f"{len(audio) / oido.RATE:.0f} s", **extra):
        self.states = []
        listener = oido.Listener(transcribe, detector=Loud, capture=sound(*parts), changed=self.states.append, **extra)
        self.addCleanup(listener.stop)
        return listener

    def test_phrases_are_split_at_the_pauses_and_kept_in_order(self):
        listener = self.listener((2, 0.5), (1, 0), (3, 0.5), (1, 0))
        listener.start()
        wait(lambda: len(listener.lines) == 2)
        out = listener.read()
        self.assertEqual([line.split("] ")[1] for line in out["texto"].splitlines()], ["3 s", "4 s"])
        self.assertEqual((out["siguiente"], out["pendiente"], out["escuchando"]), (2, False, True))
        self.assertEqual(listener.read(1)["texto"].count("\n"), 0)
        self.assertEqual(listener.read(2)["texto"], "")
        self.assertEqual(self.states[-1]["lines"][-1]["texto"], "4 s")

    def test_a_long_speech_is_not_kept_until_it_ends(self):
        listener = self.listener((60, 0.5))
        listener.start()
        wait(lambda: len(listener.lines) >= 2)

    def test_torvis_does_not_hear_itself(self):
        listener = self.listener((2, 0.5), (1, 0), speaking=lambda: True)
        listener.start()
        time.sleep(0.6)
        self.assertEqual((listener.lines, listener.open), ([], 0))
        self.assertTrue(listener.read()["torvis_habla"])

    def test_stopping_keeps_the_text_until_the_user_clears_it(self):
        listener = self.listener((2, 0.5), (1, 0))
        listener.start()
        wait(lambda: listener.lines)
        process = listener.process
        listener.stop()
        wait(lambda: process.poll() is not None)
        self.assertFalse(listener.state()["active"])
        self.assertTrue(listener.read()["texto"])
        self.assertEqual(listener.start(), 1, "lo nuevo se lee aparte")
        listener.clear()
        self.assertEqual(listener.read()["texto"], "")

    def test_what_the_ai_turns_on_turns_itself_off(self):
        now = [0]
        listener = self.listener((0.1, 0), clock=lambda: now[0])
        listener.start("ia")
        now[0] = oido.IDLE + 1
        wait(lambda: not listener.active)
        listener.start("ia")
        listener.start("usuario")      # ahora es del usuario: sigue
        now[0] *= 2
        time.sleep(0.5)
        self.assertTrue(listener.active)

    def test_a_failure_does_not_lose_the_rest(self):
        answers = iter([ValueError("x"), "bien"])

        def transcribe(audio):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer
        listener = self.listener((1, 0.5), (1, 0), (1, 0.5), (1, 0), transcribe=transcribe)
        listener.start()
        wait(lambda: len(listener.lines) == 2)
        self.assertIn("bien", listener.read()["texto"])

    def test_without_parec_it_explains_what_is_missing(self):
        def missing():
            raise FileNotFoundError
        listener = oido.Listener(str, detector=Loud, capture=missing)
        with self.assertRaisesRegex(RuntimeError, "Windows" if sistema.WINDOWS else "parec"):
            listener.start()
        self.assertFalse(listener.active)

    def test_an_unsure_language_uses_the_one_heard_before(self):
        asked = []

        class Whisper:
            heard = iter([("en", 0.99), ("nn", 0.3), ("es", 0.95)])

            def transcribe(self, audio, language, **options):
                asked.append(language)
                name, sure = (language, 1) if language else next(self.heard)
                return [types.SimpleNamespace(text=name)], types.SimpleNamespace(language=name,
                                                                                 language_probability=sure)
        transcriber = oido.Transcriber(Whisper())
        self.assertEqual([transcriber(None) for _ in range(3)], ["en", "en", "es"])
        self.assertEqual(asked, [None, None, "en", None])


    def test_without_gpu_memory_it_uses_less(self):
        beams = []

        class Whisper:
            def transcribe(self, audio, beam_size, **options):
                beams.append(beam_size)
                if beam_size > 1:
                    raise RuntimeError("CUDA failed with error out of memory")
                return [types.SimpleNamespace(text="hola")], types.SimpleNamespace(language="es",
                                                                                   language_probability=1)
        self.assertEqual(oido.Transcriber(Whisper())(None), "hola")
        self.assertEqual(beams, [5, 1])


class FakeListener:
    active = False

    def __init__(self):
        self.calls = []

    def start(self, by="usuario"):
        self.active = True
        self.calls.append(("start", by))
        return 4

    def stop(self):
        self.active = False

    def toggle(self):
        self.active = not self.active

    def clear(self):
        self.calls.append("clear")

    def read(self, since):
        return {"texto": "hola", "siguiente": since + 1}


class SocketTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "t" / "events.sock"
        self.forbidden = set()
        self.bus = events.EventBus(self.path, forbidden=lambda: self.forbidden).start()
        self.addCleanup(self.bus.stop)

    def ask(self, action, **data):
        return events.request({"cmd": "listen", "action": action, **data}, self.path)

    def test_orders(self):
        self.assertFalse(self.ask("start")["ok"])       # desactivado o sin parec
        self.bus.listener = listener = FakeListener()
        self.assertEqual(self.ask("start"), {"ok": True, "siguiente": 4})
        self.assertEqual(self.ask("read", desde=2), {"ok": True, "texto": "hola", "siguiente": 3})
        if sistema.WINDOWS:
            # En el canal general de Windows no se sabe quién llama: cuenta como la IA,
            # que no puede encender ni borrar. El panel usa su propia ventana (canal.serve_window).
            self.assertFalse(self.ask("toggle")["ok"])
            self.assertFalse(self.ask("clear")["ok"])
            self.assertEqual(listener.calls, [("start", "ia")])
        else:
            self.assertFalse(self.ask("toggle")["active"])
            self.assertTrue(self.ask("clear")["ok"])
            self.assertEqual(listener.calls, [("start", "usuario"), "clear"])
        self.assertFalse(self.ask("read", desde="x")["ok"])

    def test_the_ai_cannot_clear_and_is_recorded_as_the_one_listening(self):
        self.bus.listener = listener = FakeListener()
        self.forbidden = {os.getpid()}
        self.assertTrue(self.ask("start")["ok"])
        self.assertFalse(self.ask("clear")["ok"])
        self.assertEqual(listener.calls, [("start", "ia")])

    def test_the_panel_knows_it_is_listening(self):
        self.bus.set_listening({"active": True, "lines": []})
        self.assertTrue(self.bus.snapshot()["listening"]["active"])


class EarTests(unittest.TestCase):
    def ear(self, *reads, start=None):
        self.now, answers = 0, list(reads)
        self.sent = []

        def ask(payload):
            self.sent.append(payload)
            if payload["action"] != "read":
                return start or {"ok": True, "siguiente": 7}
            read = answers.pop(0) if len(answers) > 1 else answers[0]
            return {"ok": True, "texto": "", "siguiente": 7, "hay_mas": False, "escuchando": True, "silencio": 0,
                    "pendiente": False, "torvis_habla": False, "error": None, **read}

        def sleep(seconds):
            self.now += seconds
        return oido_mcp.Ear(ask, sleep, lambda: self.now)

    def test_it_waits_until_the_audio_ends(self):
        out = self.ear({"pendiente": True}, {"texto": "Hola", "silencio": 1},
                       {"texto": "Hola, adiós", "silencio": 3.2}).read(7, 90)
        self.assertEqual((out["texto"], out["sigue_sonando"]), ("Hola, adiós", False))
        self.assertLess(self.now, 2)

    def test_the_wait_has_a_limit_and_silence_before_playing_is_not_the_end(self):
        out = self.ear({"silencio": 30}).read(7, 9999)
        self.assertGreaterEqual(self.now, oido_mcp.LONGEST_WAIT)
        self.assertEqual(out["texto"], "")

    def test_without_waiting_it_answers_at_once(self):
        self.assertTrue(self.ear({"texto": "va", "silencio": 0}).read(0, 0)["sigue_sonando"])
        self.assertEqual(self.now, 0)

    def test_it_starts_when_torvis_stops_talking(self):
        out = self.ear({"torvis_habla": True}, {"torvis_habla": True}, {}).listen("empezar")
        self.assertEqual((out["escuchando"], out["siguiente"]), (True, 7))
        self.assertGreater(self.now, 0)
        self.assertIn("error", self.ear({}).listen("grabar"))
        self.assertIn("falta", self.ear({}, start={"ok": False, "error": "falta parec"}).listen("empezar")["error"])


class PermissionTests(unittest.TestCase):
    def test_hearing_is_not_asked_in_any_mode(self):
        for mode in ("auto", "manual"):
            for tool, data in ((START, {"accion": "empezar"}), (READ, {"desde": 0})):
                self.assertEqual(hook.decide(tool, data, mode, "PreToolUse", (), set(), set(), set())[0], hook.ALLOW)

    def test_the_connector_only_exists_when_torvis_can_hear(self):
        with tempfile.TemporaryDirectory() as folder:
            for hear in (True, False):
                agent = Agent("claude", folder, Path(folder) / "s", hear=hear)
                self.assertEqual("torvis-oido" in json.loads(agent.mcp_config())["mcpServers"], hear)
                self.assertEqual("leer_escuchado" in agent.system_prompt(), hear)

    def test_the_tools_have_the_names_of_the_gate(self):
        import asyncio
        tools = asyncio.run(oido_mcp.build(oido_mcp.Ear(lambda p: {})).list_tools())
        self.assertEqual({f"mcp__{oido_mcp.SERVER_NAME}__{t.name}" for t in tools}, {START, READ})


class CommandTests(unittest.TestCase):
    def test_the_key_toggles_and_says_so(self):
        from torvis import cli
        with patch("torvis.events.request", return_value={"ok": True, "active": True}) as ask, \
                patch("torvis.cli.notify") as notify, patch("torvis.cli.print_json"), \
                self.assertRaises(SystemExit) as done:
            cli.parse_args(["--escuchar-equipo"])
        self.assertEqual(done.exception.code, 0)
        ask.assert_called_once_with({"cmd": "listen", "action": "toggle"})
        self.assertIn("Escucho", notify.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
