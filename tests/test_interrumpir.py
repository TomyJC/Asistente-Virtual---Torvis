"""Interrumpir a Torvis: «Torvis, para», «Torvis, <otra orden>» y el botón del panel."""
import sys as _sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_events
from tests.test_app import FakeEars
from torvis import config, events
from torvis.agent import Interrupted
from torvis.app import Assistant
from torvis.events import NullBus, from_engine
from torvis.policy import extract_interruption, hush_requested

if _sys.platform == "win32":
    raise unittest.SkipTest(
        "Quién pide algo (panel o IA) se sabe por el PID y el árbol "
        "de procesos: en Windows no se decide todavía (events.py)")


class TalkingEars(FakeEars):
    """El hilo principal oye la cola de siempre; el hilo de interrupción oye
    `interruptions` (tras `delay`) y, sin nada más, espera a que lo paren."""

    def __init__(self, heard, interruptions=(), delay=0.2, is_voice=True):
        super().__init__(heard, is_voice=is_voice)
        self.interruptions = list(interruptions)
        self.delay = delay
        self.halt = threading.Event()
        self.long = set()   # frases que tardan en decirse y se pueden cortar

    def hear(self, timeout=None, max_seconds=20, stop=None):
        if threading.current_thread() is threading.main_thread():
            if stop and stop():
                return None
            return super().hear(timeout, max_seconds, stop)
        if self.interruptions and not self.halt.wait(self.delay):
            return self.interruptions.pop(0)
        while not (stop and stop()):
            time.sleep(0.01)
        return None

    def play(self, audio, stop=None):
        super().play(audio, stop)
        if audio in self.long:
            self.halt.wait(3)

    def stop(self):
        super().stop()
        self.halt.set()


class SlowAgent:
    """Tarda hasta `seconds` en contestar, salvo que lo interrumpan."""

    def __init__(self, state_dir, seconds=3, answer="Hecho."):
        self.state_dir = Path(state_dir)
        self.seconds = seconds
        self.answer = answer
        self.ran = []
        self.steps = []   # pasos intermedios (como pedir una autorización)

    def run(self, command, approve, progress, on_text=None, cancel=None, keep_session=None, background=False):
        self.ran.append(command)
        for step in self.steps:
            step(approve)
        if cancel.wait(self.seconds if command == "tarea larga" else 0):
            raise Interrupted()
        return self.answer

    def reset(self):
        pass


class PanelBus(NullBus):
    def __init__(self):
        self.pressed = threading.Event()

    def take_interrupt(self):
        if self.pressed.is_set():
            self.pressed.clear()
            return True
        return False


class InterruptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.printed = []

    def build(self, heard, interruptions=(), bus=None, is_voice=True, **agent):
        ears = TalkingEars(heard, interruptions, is_voice=is_voice)
        slow = SlowAgent(self.temp.name, **agent)
        assistant = Assistant(slow, ears, "Andre", out=self.printed.append, bus=bus, interruptible=True)
        return assistant, ears, slow

    def test_torvis_para_cuts_the_task_and_says_nothing_else(self):
        assistant, ears, agent = self.build(["Torvis, tarea larga"], ["Torvis, para"])
        start = time.monotonic()
        assistant.converse()
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(agent.ran, ["tarea larga"])
        self.assertTrue(ears.stopped)
        self.assertNotIn("Hecho.", ears.spoken)
        self.assertTrue(any("Tarea interrumpida" in line for line in self.printed))

    def test_a_new_order_leaves_the_one_in_progress_working(self):
        """«Torvis, <otra orden>» no corta lo que estaba haciendo: sigue en
        segundo plano y Torvis atiende lo nuevo."""
        assistant, ears, agent = self.build(["Torvis, tarea larga"], ["Torvis, pon música"])
        assistant.converse()
        self.assertEqual(agent.ran[0], "tarea larga")
        self.assertEqual(agent.ran[1].splitlines()[-1], "pon música")
        self.assertIn("«tarea larga»: en curso", agent.ran[1], "la nueva orden sabe que sigue la otra")
        self.assertIn("Sigo con lo anterior en segundo plano.", ears.spoken)
        self.assertFalse(any("Tarea interrumpida" in line for line in self.printed))

    def test_the_order_left_behind_is_announced_when_it_ends(self):
        assistant, ears, agent = self.build([], ["Torvis, pon música"], seconds=0.6)
        self.assertEqual(assistant.execute("tarea larga"), "pon música")
        self.assertEqual([task.text for task in assistant.tasks.running()], ["tarea larga"])
        deadline = time.monotonic() + 3
        while not assistant.tasks.needs_attention():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        assistant.attend_tasks()
        self.assertIn("Terminé la tarea en segundo plano. Hecho.", ears.spoken)
        self.assertEqual(ears.spoken.count("Hecho."), 0, "su respuesta no se leyó encima de la nueva")

    def test_its_questions_wait_in_the_task_queue(self):
        assistant, ears, agent = self.build([], ["Torvis, pon música"], seconds=0)
        answers = []
        asked = threading.Event()

        def ask(approve):
            asked.wait(2)   # pregunta ya en segundo plano
            answers.append(approve("Bash", {"description": "Lista"}))

        agent.steps.append(ask)
        original = assistant.tasks.adopt

        def adopt(*args, **kwargs):
            task = original(*args, **kwargs)
            asked.set()
            return task

        assistant.tasks.adopt = adopt
        assistant.execute("tarea larga")
        deadline = time.monotonic() + 3
        while not assistant.tasks.needs_attention():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        approval = assistant.tasks.next_approval()
        self.assertEqual(approval.task.text, "tarea larga")
        approval.answer(True)
        deadline = time.monotonic() + 3
        while not answers:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        self.assertEqual(answers, [True])

    def test_a_bare_name_keeps_it_working_and_waits_for_the_order(self):
        assistant, ears, agent = self.build(["Torvis, tarea larga", "abre el correo"], ["Torvis"])
        assistant.converse()
        self.assertIn("Te escucho.", ears.spoken)
        self.assertEqual(agent.ran[0], "tarea larga")
        self.assertEqual(agent.ran[1].splitlines()[-1], "abre el correo")

    def test_phrases_without_the_name_do_not_interrupt(self):
        # El eco de su propia voz, la tele u otra persona: no llevan «Torvis».
        assistant, ears, agent = self.build(["Torvis, tarea larga"], ["eso es para mañana"], seconds=0.5)
        assistant.converse()
        self.assertEqual(agent.ran, ["tarea larga"])
        self.assertIn("Hecho.", ears.spoken)

    def test_it_can_be_cut_while_reading_the_answer(self):
        assistant, ears, agent = self.build(["Torvis, qué hora es"], ["Torvis, calla"])
        ears.long.add("Hecho.")
        start = time.monotonic()
        assistant.converse()
        self.assertLess(time.monotonic() - start, 2.5)
        self.assertIn("Lectura interrumpida.", self.printed)

    def test_the_panel_button_works_without_voice(self):
        bus = PanelBus()
        assistant, _, agent = self.build(["tarea larga"], bus=bus, is_voice=False)
        threading.Timer(0.2, bus.pressed.set).start()
        start = time.monotonic()
        assistant.converse()
        self.assertLess(time.monotonic() - start, 2)
        self.assertTrue(any("Tarea interrumpida" in line for line in self.printed))

    def test_an_old_press_does_not_cut_the_next_order(self):
        bus = PanelBus()
        bus.pressed.set()   # se pulsó cuando no había nada que parar
        assistant, ears, agent = self.build(["Torvis, qué hora es"], bus=bus)
        assistant.converse()
        self.assertIn("Hecho.", ears.spoken)

    def test_interrupting_an_approval_rejects_it(self):
        bus = PanelBus()
        assistant, ears, agent = self.build(["Torvis, tarea larga"], bus=bus)
        answers = []
        def ask(approve):
            threading.Timer(0.2, bus.pressed.set).start()
            answers.append(approve("Bash", {"description": "Borrar la carpeta"}))
        agent.steps.append(ask)
        ears.queue.append("no debería oírse")   # el «sí» no llega: se pulsa Parar antes
        with patch.object(ears, "hear", wraps=ears.hear) as hear:
            def slow_main(timeout=None, max_seconds=20, stop=None):
                if threading.current_thread() is threading.main_thread() and max_seconds == 5:
                    while not stop():
                        time.sleep(0.01)
                    return None
                return TalkingEars.hear(ears, timeout, max_seconds, stop)
            hear.side_effect = slow_main
            assistant.converse()
        self.assertEqual(answers, [False])
        self.assertTrue(assistant.interrupt.is_set())

    def test_without_the_setting_nothing_listens_during_the_task(self):
        ears = TalkingEars(["Torvis, tarea larga"], ["Torvis, para"])
        agent = SlowAgent(self.temp.name, seconds=0.3)
        Assistant(agent, ears, "Andre", out=self.printed.append).converse()
        self.assertEqual(ears.interruptions, ["Torvis, para"])   # nadie la oyó


    def test_the_name_after_its_own_echo_still_interrupts(self):
        # El micrófono capta el final de su voz y después tu «Torvis, para».
        assistant, ears, agent = self.build(["Torvis, tarea larga"],
                                            ["las direcciones coinciden. Torvis, para"])
        start = time.monotonic()
        assistant.converse()
        self.assertLess(time.monotonic() - start, 2)
        self.assertNotIn("Hecho.", ears.spoken)

    def test_its_own_name_in_its_own_echo_does_not_interrupt(self):
        assistant, ears, agent = self.build(["Torvis, qué hora es"],
                                            ["dime Torvis, configura mi voz"])
        answer = "Dime Torvis, configura mi voz, cuando quieras.\n"

        def run(command, approve, progress, on_text=None, cancel=None):
            on_text(answer)   # lo dice mientras sigue trabajando
            if cancel.wait(0.6):
                raise Interrupted()
            return answer

        agent.run = run
        assistant.converse()
        self.assertFalse(any("Interrumpido" in line for line in self.printed))


class InterruptionPhraseTests(unittest.TestCase):
    def test_takes_what_follows_the_last_name(self):
        self.assertEqual(extract_interruption("Torvis, para"), "para")
        self.assertEqual(extract_interruption("coinciden las dos. Torbis, calla"), "calla")
        self.assertEqual(extract_interruption("y luego torvis"), "")
        self.assertIsNone(extract_interruption("eso es para mañana"))
        self.assertIsNone(extract_interruption("los motores torvisco"))


class HushWordsTests(unittest.TestCase):
    def test_words_that_only_stop(self):
        for text in ("para", "Cállate.", "basta", "silencio", "cancela", "ya está"):
            self.assertTrue(hush_requested(text), text)
        for text in ("para mañana pon una alarma", "abre el correo", ""):
            self.assertFalse(hush_requested(text), text)


class InterruptSocketTests(unittest.TestCase):
    setUp = test_events.BusTests.setUp
    tearDown = test_events.BusTests.tearDown

    def request(self):
        return events.request({"cmd": "interrupt"}, self.path)

    def test_only_when_there_is_something_to_stop(self):
        self.bus.set_state("listening")
        self.assertFalse(self.request()["ok"])
        self.assertFalse(self.bus.take_interrupt())
        for state in ("thinking", "speaking", "approval"):
            self.bus.set_state(state)
            self.assertTrue(self.request()["ok"], state)
            self.assertTrue(self.bus.take_interrupt())
            self.assertFalse(self.bus.take_interrupt())

    def test_claude_cannot_interrupt_itself(self):
        self.bus.set_state("thinking")
        with patch("torvis.events.from_engine", return_value=True):
            self.assertFalse(self.request()["ok"])
        self.assertFalse(self.bus.take_interrupt())

    def test_from_engine_follows_the_process_tree(self):
        parents = {30: 20, 20: 10, 10: 1}
        def session(pid):
            return pid
        self.assertTrue(from_engine(30, {10}, parent=parents.get, session=session))
        self.assertTrue(from_engine(30, {30}, parent=parents.get, session=session))
        self.assertFalse(from_engine(30, {99}, parent=parents.get, session=session))
        self.assertFalse(from_engine(30, set(), parent=parents.get, session=session))


class SettingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "config.toml"

    def test_interrupt_is_on_by_default_and_can_be_turned_off(self):
        self.path.write_text("", encoding="utf-8")
        values, _ = config.resolve(self.path, {})
        self.assertIs(values.get("interrupt_voice", True), True)
        self.path.write_text("[audio]\ninterrupt = false\n", encoding="utf-8")
        values, _ = config.resolve(self.path, {})
        self.assertIs(values["interrupt_voice"], False)

    def test_the_old_quick_setting_warns_but_does_not_stop_torvis(self):
        self.path.write_text("[quick]\nenabled = true\n", encoding="utf-8")
        values, warnings = config.resolve(self.path, {})
        self.assertNotIn("quick", values)
        self.assertTrue(any("quick.enabled" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
