"""El bucle de conversación: activación, ventana de continuación y autorizaciones."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import sistema
from torvis.agent import AutoModeUnavailable
from torvis.app import Assistant
from torvis.events import NullBus


class FakeEars:
    """Entrada y salida de prueba. Agotar la cola termina el bucle, igual que
    un Ctrl+D en modo teclado."""

    def __init__(self, heard, is_voice=True):
        self.is_voice = is_voice
        self.queue = list(heard)
        self.spoken = []
        self.timeouts = []
        self.stopped = False
        self.on_playback = None

    def say(self, text):
        self.play(text)

    def render(self, text):
        return text

    def play(self, audio, stop=None):
        if self.on_playback:
            self.on_playback(True)
        try:
            self.spoken.append(audio)
        finally:
            if self.on_playback:
                self.on_playback(False)

    def hear(self, timeout=None, max_seconds=20, stop=None):
        self.timeouts.append(timeout)
        if not self.queue:
            raise EOFError
        return self.queue.pop(0)

    def stop(self):
        self.stopped = True


class FakeAgent:
    def __init__(self, state_dir, answer="Hecho.", error=None, interrupt=False, stream=None):
        self.state_dir = Path(state_dir)
        self.answer = answer
        self.error = error
        self.interrupt = interrupt
        self.stream = stream   # trozos de texto que llegan antes de terminar
        self.ran = []
        self.resets = 0
        self.background = []          # tareas en segundo plano
        self.background_asks = False  # la tarea pide una autorización
        self.background_answer = "Descargué 12 archivos."

    def run(self, command, approve, progress, on_text=None, background=False, cancel=None, keep_session=None,
            on_tool=None):
        if background:
            self.background.append(command)
            if self.background_asks:
                if not approve("Bash", {"command": "ls", "description": "lista"}):
                    return "No me dejaste."
            return self.background_answer
        self.ran.append(command)
        self.approve = approve
        for chunk in self.stream or []:
            if callable(chunk):
                chunk()          # un paso intermedio, como pedir autorización
            elif on_text:
                on_text(chunk)
        if self.interrupt:
            raise KeyboardInterrupt
        if self.error:
            raise self.error
        return self.answer

    def reset(self):
        self.resets += 1


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.printed = []

    def tearDown(self):
        self.temp.cleanup()

    def build(self, heard, is_voice=True, **kwargs):
        ears = FakeEars(heard, is_voice=is_voice)
        agent = FakeAgent(self.temp.name, **kwargs)
        return Assistant(agent, ears, "Andre", out=self.printed.append), ears, agent

    def test_voice_requires_the_wake_word(self):
        assistant, _, agent = self.build(["abre el navegador"])
        assistant.converse()
        self.assertEqual(agent.ran, [])

    def test_voice_runs_an_activated_order(self):
        assistant, _, agent = self.build(["Torvis, abre el navegador"])
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el navegador"])

    def test_bare_wake_word_opens_a_followup_window(self):
        assistant, ears, agent = self.build(["Torvis", "abre el navegador"])
        assistant.converse()
        self.assertIn("Te escucho.", ears.spoken)
        # La segunda escucha llega con plazo: dentro de la ventana no hace
        # falta repetir «Torvis».
        self.assertIsNone(ears.timeouts[0])
        self.assertGreater(ears.timeouts[1], 0)
        self.assertEqual(agent.ran, ["abre el navegador"])

    def test_the_wake_window_is_not_announced_as_a_conversation(self):
        """Con el modo conversación apagado, la ventana tras un «Torvis» a
        secas se anuncia como «di tu orden», no como conversación activa."""
        windows = []
        assistant, _, _ = self.build(["Torvis", "abre el navegador", "qué hora es"])  # conversación: 0
        assistant.bus.set_conversation = lambda active, wake=False: windows.append((active, wake))
        assistant.converse()
        self.assertIn((True, True), windows)
        self.assertNotIn((True, False), windows, "sin modo conversación no hay ventana de conversación")
        self.assertIn("Te escucho: di tu orden…", self.printed)
        self.assertNotIn("Escuchando; no hace falta decir «Torvis»…", self.printed)

    def test_followup_window_does_not_persist(self):
        assistant, ears, agent = self.build(["Torvis", "abre el navegador", "y ahora esto"])
        assistant.converse()
        # Tras consumir la ventana, la tercera frase vuelve a necesitar «Torvis».
        self.assertEqual(agent.ran, ["abre el navegador"])
        self.assertIsNone(ears.timeouts[2])

    def test_text_mode_needs_no_wake_word(self):
        assistant, _, agent = self.build(["abre el navegador"], is_voice=False)
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el navegador"])

    def test_typed_orders_are_not_echoed_twice(self):
        """El teclado ya muestra lo escrito tras «Tú> »: no se repite como «Tú: …»."""
        assistant, _, _ = self.build(["abre el navegador"], is_voice=False)
        assistant.converse()
        self.assertFalse([line for line in self.printed if line.startswith("Tú: ")], self.printed)

    def test_spoken_orders_are_echoed(self):
        assistant, _, _ = self.build(["Torvis, abre el navegador"])
        assistant.converse()
        self.assertIn("Tú: abre el navegador", self.printed)

    def test_text_mode_has_no_followup_chatter(self):
        assistant, ears, agent = self.build([""], is_voice=False)
        assistant.converse()
        self.assertNotIn("Te escucho.", ears.spoken)
        self.assertEqual(agent.ran, [])

    def test_stop_ends_the_conversation(self):
        assistant, ears, agent = self.build(["Torvis, apágate", "Torvis, abre el navegador"])
        assistant.converse()
        self.assertEqual(agent.ran, [])
        self.assertIn("Hasta luego, Andre.", ears.spoken)

    def test_reset_starts_a_new_conversation(self):
        assistant, _, agent = self.build(["Torvis, nueva conversación"])
        assistant.converse()
        self.assertEqual(agent.resets, 1)
        self.assertEqual(agent.ran, [])

    def test_answer_is_printed_and_spoken(self):
        assistant, ears, _ = self.build(["Torvis, abre el navegador"], answer="Ya abrí el navegador.")
        assistant.converse()
        self.assertIn("Ya abrí el navegador.", ears.spoken)
        self.assertIn("Torvis: Ya abrí el navegador.", self.printed)

    def test_ctrl_c_during_a_task_cancels_it_and_keeps_listening(self):
        assistant, ears, agent = self.build(["Torvis, tarea larga", "Torvis, otra"], interrupt=True)
        assistant.converse()
        self.assertEqual(agent.ran, ["tarea larga", "otra"])
        self.assertIn("Tarea cancelada. Puede haber cambios ya realizados.", ears.spoken)

    def test_ctrl_c_while_speaking_only_cuts_the_reading(self):
        assistant, ears, agent = self.build(["Torvis, abre el navegador", "Torvis, otra"])
        spoken = ears.say
        def say(text):
            if text == "Hecho." and not ears.stopped:
                raise KeyboardInterrupt
            spoken(text)
        ears.say = say
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el navegador", "otra"])
        self.assertIn("\nLectura interrumpida.", self.printed)
        self.assertNotIn("Tarea cancelada. Puede haber cambios ya realizados.", ears.spoken)

    def test_ctrl_c_while_listening_closes_torvis(self):
        assistant, ears, agent = self.build([])
        ears.hear = lambda **kw: (_ for _ in ()).throw(KeyboardInterrupt)
        assistant.converse()
        self.assertTrue(ears.stopped)
        self.assertEqual(agent.ran, [])

    def build_typed(self, typed, heard=(), **kwargs):
        """Un bus con órdenes escritas en el panel, que se entregan una a una."""
        class TypingBus(NullBus):
            def __init__(self):
                self.typed = list(typed)
                self.said = []
            def ask_pending(self):
                return bool(self.typed)
            def take_ask(self):
                return self.typed.pop(0) if self.typed else None
            def say(self, text, gap=" "):
                self.said.append(text)
        bus = TypingBus()
        ears = FakeEars(list(heard))
        agent = FakeAgent(self.temp.name, **kwargs)
        assistant = Assistant(agent, ears, "Andre", out=self.printed.append, bus=bus)
        return assistant, ears, agent, bus

    def test_a_typed_order_runs_without_the_wake_word_and_answers_silently(self):
        assistant, ears, agent, bus = self.build_typed(["abre el navegador"], answer="Ya abrí el navegador.",
                                                       stream=["Ya abrí ", "el navegador."])
        assistant.converse()
        self.assertEqual(agent.ran, ["abre el navegador"])
        self.assertIn("Ya abrí el navegador.", bus.said)   # en el panel…
        self.assertNotIn("Ya abrí el navegador.", ears.spoken)   # …pero sin voz
        self.assertIn("Tú (escrito): abre el navegador", self.printed)

    def test_voice_answers_still_speak_after_a_typed_order(self):
        assistant, ears, agent, _ = self.build_typed(["primera"], heard=["Torvis, segunda"], answer="Hecho.")
        assistant.converse()
        self.assertEqual(agent.ran, ["primera", "segunda"])
        self.assertEqual(ears.spoken.count("Hecho."), 1)

    def test_typed_text_is_not_a_voice_control_phrase(self):
        """Escribir «apágate» en el panel no cierra Torvis: va al agente."""
        assistant, ears, agent, _ = self.build_typed(["apágate"], heard=["Torvis, abre Zen"])
        assistant.converse()
        self.assertEqual(agent.ran, ["apágate", "abre Zen"])
        self.assertNotIn("Hasta luego, Andre.", ears.spoken)

    def test_ctrl_d_stops_the_audio_device(self):
        assistant, ears, _ = self.build([])
        assistant.converse()
        self.assertTrue(ears.stopped)


class LongPhraseTests(unittest.TestCase):
    def test_a_long_order_is_not_cut_at_twenty_seconds(self):
        """Lo normal es que una orden la termine el silencio; el tope es alto."""
        from torvis.app import COMMAND_SECONDS
        limits = []

        class Ears(FakeEars):
            def hear(self, timeout=None, max_seconds=20, stop=None):
                limits.append(max_seconds)
                return super().hear(timeout, max_seconds, stop)

        with tempfile.TemporaryDirectory() as temp:
            Assistant(FakeAgent(temp), Ears(["Torvis, abre el navegador"]), "Ana", out=lambda *_: None).converse()
        self.assertGreaterEqual(COMMAND_SECONDS, 90)
        self.assertEqual(limits[0], COMMAND_SECONDS)


class MicrophoneWatchTests(unittest.TestCase):
    def test_the_microphone_in_use_reaches_the_bus(self):
        import threading
        stop = threading.Event()
        seen = []

        class Bus:
            def set_microphone(self, name):
                seen.append(name)
                stop.set()

        ears = FakeEars([])
        ears.microphone = lambda: "Micrófono USB"
        with tempfile.TemporaryDirectory() as temp:
            assistant = Assistant(FakeAgent(temp), ears, "Ana", out=lambda *_: None)
            assistant.bus = Bus()
            assistant.watch_microphone(stop)
        self.assertEqual(seen, ["Micrófono USB"])

    def test_a_failing_lookup_does_not_stop_the_watch(self):
        import threading
        stop = threading.Event()
        ears = FakeEars([])

        def broken():
            stop.set()
            raise OSError("pw-dump falló")

        ears.microphone = broken
        with tempfile.TemporaryDirectory() as temp:
            Assistant(FakeAgent(temp), ears, "Ana", out=lambda *_: None).watch_microphone(stop)


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.printed = []

    def tearDown(self):
        self.temp.cleanup()

    def build(self, answers, **kwargs):
        ears = FakeEars(answers)
        agent = FakeAgent(self.temp.name)
        return Assistant(agent, ears, out=self.printed.append, **kwargs), ears

    def test_spoken_yes_authorizes(self):
        assistant, _ = self.build(["sí, confirmo"])
        self.assertTrue(assistant.approve("Bash", {"command": "x", "description": "Crear carpeta"}))

    def test_spoken_no_rejects(self):
        assistant, _ = self.build(["cancelar"])
        self.assertFalse(assistant.approve("Bash", {"command": "x"}))

    def test_two_ambiguous_answers_reject(self):
        assistant, ears = self.build(["tal vez", "no sé si confirmo"])
        self.assertFalse(assistant.approve("Bash", {"command": "x"}))
        self.assertIn("No entendí. ¿Sí o no?", ears.spoken)

    def test_ambiguous_then_yes_authorizes(self):
        assistant, _ = self.build(["tal vez", "adelante"])
        self.assertTrue(assistant.approve("Bash", {"command": "x"}))

    def test_silence_rejects(self):
        assistant, _ = self.build([None])
        self.assertFalse(assistant.approve("Bash", {"command": "x"}))

    def test_the_exact_operation_is_recorded_for_review(self):
        import json
        assistant, _ = self.build(["cancelar"])
        assistant.approve("Bash", {"command": "rm -rf /tmp/x", "description": "Borrar"})
        saved = json.loads((Path(self.temp.name) / "ultima-operacion.json").read_text("utf-8"))
        self.assertEqual(saved, {"tool": "Bash", "input": {"command": "rm -rf /tmp/x",
                                                           "description": "Borrar"}})

    def test_the_spoken_summary_hides_the_raw_command(self):
        assistant, ears = self.build(["cancelar"])
        assistant.approve("Bash", {"command": "rm -rf /tmp/x", "description": "Borrar una carpeta"})
        self.assertTrue(any("Borrar una carpeta" in s for s in ears.spoken))
        self.assertFalse(any("rm -rf" in s for s in ears.spoken))

    def test_end_of_input_rejects_instead_of_failing(self):
        """Ctrl+D en la pregunta no autoriza, y no debe romper la tarea."""
        assistant, _ = self.build([], text_approvals=True)
        with patch("builtins.input", side_effect=EOFError):
            self.assertFalse(assistant.approve("Bash", {"command": "x"}))

    def test_text_approvals_use_the_keyboard(self):
        assistant, ears = self.build(["sí"], text_approvals=True)
        with patch("builtins.input", return_value="sí"):
            self.assertTrue(assistant.approve("Bash", {"command": "x"}))
        self.assertEqual(ears.spoken, [])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.printed = []

    def tearDown(self):
        self.temp.cleanup()

    def report(self, error):
        ears = FakeEars([])
        agent = FakeAgent(self.temp.name, error=error)
        assistant = Assistant(agent, ears, out=self.printed.append)
        try:
            raise error
        except Exception as exc:
            assistant.report(exc)
        return ears, Path(self.temp.name) / "ultimo-error.txt"

    def test_auto_unavailable_gets_its_own_message(self):
        ears, _ = self.report(AutoModeUnavailable("auto no disponible"))
        self.assertTrue(any("modo automático no está disponible" in s for s in ears.spoken))

    def test_other_errors_warn_about_partial_changes(self):
        ears, _ = self.report(RuntimeError("se cayó"))
        self.assertTrue(any("Puede haber cambios ya realizados" in s for s in ears.spoken))

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_the_log_keeps_the_whole_traceback(self):
        _, log = self.report(RuntimeError("se cayó"))
        contenido = log.read_text("utf-8")
        self.assertIn("Traceback", contenido)
        self.assertIn("RuntimeError: se cayó", contenido)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)


class BackgroundTaskTests(unittest.TestCase):
    """«Torvis, en segundo plano, …»: la tarea corre aparte y Torvis sigue
    atendiendo; su pregunta y su resultado se dicen al quedar libre."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.printed = []

    def build(self, heard):
        ears = FakeEars(heard)
        agent = FakeAgent(self.temp.name, answer="Son las cinco.")
        return Assistant(agent, ears, "Andre", out=self.printed.append), ears, agent

    def finish(self, assistant):
        deadline = time.monotonic() + 2
        while assistant.tasks.running() or not assistant.tasks.needs_attention():
            if time.monotonic() > deadline:
                raise AssertionError("la tarea no terminó")
            time.sleep(0.01)

    def test_the_task_runs_apart_and_the_conversation_goes_on(self):
        assistant, ears, agent = self.build(["Torvis, en segundo plano, descarga el material de Moodle",
                                             "Torvis, qué hora es"])
        assistant.converse()
        self.assertEqual(agent.background, ["descarga el material de Moodle"])
        self.assertEqual(agent.ran[-1].splitlines()[-1], "qué hora es", "la conversación sigue")
        self.assertIn("Vale, lo hago en segundo plano. Te aviso cuando termine.", ears.spoken)

    def test_the_result_is_announced_when_torvis_is_free(self):
        assistant, ears, agent = self.build([])
        assistant.start_task("descarga el material")
        self.finish(assistant)
        assistant.attend_tasks()
        self.assertIn("Terminé la tarea en segundo plano. Descargué 12 archivos.", ears.spoken)
        # Y la conversación principal lo sabe, por si preguntas.
        self.assertIn("Descargué 12 archivos.", assistant.tasks.context() or "(ya contado)")

    def test_the_main_order_carries_what_the_tasks_are_doing(self):
        assistant, ears, agent = self.build([])
        assistant.start_task("descarga el material")
        self.finish(assistant)
        assistant.attend_tasks()
        assistant.execute("cómo va lo de Moodle")
        self.assertIn("Tareas en segundo plano", agent.ran[-1])
        self.assertIn("Descargué 12 archivos.", agent.ran[-1])

    def test_a_task_asks_through_the_main_loop(self):
        assistant, ears, agent = self.build(["sí"])
        agent.background_asks = True
        assistant.start_task("lista mis archivos")
        deadline = time.monotonic() + 2
        while not assistant.tasks.needs_attention():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        assistant.attend_tasks()
        self.assertTrue(any("en la tarea en segundo plano «lista mis archivos»" in text for text in ears.spoken))
        self.finish(assistant)
        assistant.attend_tasks()
        self.assertIn("Terminé la tarea en segundo plano. Descargué 12 archivos.", ears.spoken)

    def test_the_bar_knows_how_many_tasks_are_running(self):
        published = []
        assistant, ears, agent = self.build([])
        assistant.bus.set_tasks = lambda tasks, order=None: published.append(tasks)
        assistant.start_task("descarga el material")
        self.finish(assistant)
        self.assertIn([{"id": 1, "texto": "descarga el material", "minutos": 0, "espera": False}], published)
        self.assertEqual(published[-1], [], "al terminar, el círculo desaparece")

    def test_the_bar_counts_the_order_in_progress_too(self):
        published = []
        assistant, ears, agent = self.build(["Torvis, qué hora es"])
        assistant.bus.set_tasks = lambda tasks, order=None: published.append(order)
        assistant.converse()
        self.assertIn("qué hora es", published)
        self.assertIsNone(published[-1], "al terminar ya no cuenta")

    def test_cancelling_by_voice(self):
        assistant, ears, agent = self.build(["Torvis, cancela las tareas"])
        assistant.converse()
        self.assertIn("No hay tareas en segundo plano.", ears.spoken)
        self.assertEqual(agent.ran, [])


class WelcomeQuietTests(unittest.TestCase):
    def test_during_the_welcome_it_neither_greets_nor_listens_and_greets_when_it_ends(self):
        class SetupBus(NullBus):
            def __init__(self):
                self.left = 3           # tres vueltas con la bienvenida abierta
            def setting_up(self):
                self.left -= 1
                return self.left >= 0
        ears = FakeEars(["Torvis, abre el navegador"])
        heard_while_setting_up = []
        real_hear = ears.hear

        def hear(*args, **kwargs):
            heard_while_setting_up.append(bus.left >= 0)
            return real_hear(*args, **kwargs)
        ears.hear = hear
        bus = SetupBus()
        with tempfile.TemporaryDirectory() as folder, patch("torvis.app.time.sleep"):
            agent = FakeAgent(folder)
            Assistant(agent, ears, "Andre", out=lambda *_: None, bus=bus).converse()
        self.assertEqual(ears.spoken[0], "Listo, Andre. Te escucho.")
        self.assertNotIn(True, heard_while_setting_up, "no escucha órdenes mientras se configura")
        self.assertEqual(agent.ran, ["abre el navegador"])

    def test_in_the_step_to_practice_it_says_when_an_order_is_right(self):
        class PracticeBus(NullBus):
            def setting_up(self):
                return bool(ears.queue)
            trying = setting_up
            def replying(self):
                return True
        ears = FakeEars(["baja el volumen", "Torvis, baja el volumen", None, "fin"])
        with tempfile.TemporaryDirectory() as folder, patch("torvis.app.time.sleep"):
            agent = FakeAgent(folder)
            Assistant(agent, ears, "Andre", out=lambda *_: None, bus=PracticeBus()).converse()
        self.assertEqual(ears.spoken.count("Orden correcta."), 1, "a quien no dice «Torvis» no le contesta")
        self.assertEqual(agent.ran, [])

    def test_in_the_steps_to_try_it_shows_what_it_heard_and_does_nothing(self):
        class TryBus(NullBus):
            def __init__(self):
                self.shown = []
            def setting_up(self):
                return bool(ears.queue)
            trying = setting_up
            def tried(self, text, named):
                self.shown.append((text, named))
        ears = FakeEars(["Torvis, apágate", OSError("sin micrófono"), "baja el volumen", None, "fin"])
        real_hear = ears.hear

        def hear(*args, **kwargs):
            heard = real_hear(*args, **kwargs)
            if isinstance(heard, Exception):
                raise heard
            return heard
        ears.hear, bus = hear, TryBus()
        with tempfile.TemporaryDirectory() as folder, patch("torvis.app.time.sleep"):
            agent = FakeAgent(folder)
            Assistant(agent, ears, "Andre", out=lambda *_: None, bus=bus).converse()
        self.assertEqual(bus.shown, [("Torvis, apágate", True), ("baja el volumen", False)])
        self.assertNotIn("Orden correcta.", ears.spoken, "en el paso del micrófono no habla")
        self.assertEqual(agent.ran, [])
