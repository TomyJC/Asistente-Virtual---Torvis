import threading
import time
import unittest

from torvis.tareas import MAX_TASKS, RESULT_CHARS, Tasks, background_request, cancel_requested


def wait_until(condition, seconds=2):
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("no llegó a tiempo")
        time.sleep(0.01)


class PhraseTests(unittest.TestCase):
    def test_the_task_is_what_comes_with_the_mark(self):
        cases = {
            "en segundo plano, descarga el material de Moodle": "descarga el material de Moodle",
            "En segundo plano descarga el material": "descarga el material",
            "en paralelo: ordena mis descargas": "ordena mis descargas",
            "mientras tanto, busca vuelos a Cusco": "busca vuelos a Cusco",
            "descarga el material de Moodle en segundo plano": "descarga el material de Moodle",
            "resume este PDF, en paralelo.": "resume este PDF",
        }
        for phrase, task in cases.items():
            self.assertEqual(background_request(phrase), task, phrase)

    def test_ordinary_orders_are_not_tasks(self):
        for phrase in ("pon música de fondo", "qué hora es", "abre el segundo plano del proyecto",
                       "en segundo plano", "", None):
            self.assertIsNone(background_request(phrase), phrase)

    def test_cancelling(self):
        for phrase in ("cancela las tareas", "Cancela la tarea en segundo plano.", "para todas las tareas",
                       "detén las tareas"):
            self.assertTrue(cancel_requested(phrase), phrase)
        for phrase in ("cancela la reunión", "para", "cancela"):
            self.assertFalse(cancel_requested(phrase), phrase)


class TasksTests(unittest.TestCase):
    def test_a_finished_task_waits_to_be_announced_and_is_told_to_the_model_once(self):
        tasks = Tasks(lambda text, approve, cancel: "Descargué 12 archivos.")
        task = tasks.start("descarga el material")
        wait_until(lambda: tasks.needs_attention())
        self.assertEqual(tasks.running(), [])
        self.assertEqual(tasks.take_finished(), [task])
        self.assertEqual(tasks.take_finished(), [])
        self.assertIn("«descarga el material»: terminada. Resultado: Descargué 12 archivos.", tasks.context())
        self.assertEqual(tasks.context(), "", "lo terminado se cuenta una vez")

    def test_running_tasks_are_in_the_context(self):
        gate = threading.Event()
        clock = [100.0]
        tasks = Tasks(lambda text, approve, cancel: gate.wait(2) and "ok", clock=lambda: clock[0])
        tasks.start("ordena las descargas")
        clock[0] += 190
        self.assertIn("«ordena las descargas»: en curso, empezó hace 3 min.", tasks.context())
        gate.set()

    def test_long_results_are_clipped_in_the_context(self):
        tasks = Tasks(lambda text, approve, cancel: "x" * (RESULT_CHARS * 3))
        tasks.start("algo")
        wait_until(tasks.needs_attention)
        self.assertLess(len(tasks.context()), RESULT_CHARS + 200)

    def test_at_most_a_few_at_once(self):
        gate = threading.Event()
        tasks = Tasks(lambda text, approve, cancel: gate.wait(2) and "ok")
        started = [tasks.start(f"tarea {i}") for i in range(MAX_TASKS + 1)]
        self.assertIsNone(started[-1])
        self.assertEqual(len(tasks.running()), MAX_TASKS)
        gate.set()

    def test_an_approval_waits_for_the_main_loop(self):
        answers = []
        tasks = Tasks(lambda text, approve, cancel: answers.append(approve("Bash", {"command": "ls"})) or "ok")
        tasks.start("lista")
        wait_until(tasks.needs_attention)
        approval = tasks.next_approval()
        self.assertEqual((approval.tool, approval.task.text), ("Bash", "lista"))
        approval.answer(True)
        wait_until(lambda: not tasks.running())
        self.assertEqual(answers, [True])

    def test_an_unanswered_approval_is_rejected(self):
        answers = []
        tasks = Tasks(lambda text, approve, cancel: answers.append(approve("Bash", {})) or "ok", approval_wait=0.05)
        tasks.start("lista")
        wait_until(lambda: not tasks.running())
        self.assertEqual(answers, [False])
        self.assertIsNone(tasks.next_approval(), "la pregunta caducada ya no se hace")

    def test_cancel_stops_tasks_and_rejects_their_questions(self):
        answers = []

        def run(text, approve, cancel):
            answers.append(approve("Bash", {}))
            cancel.wait(2)
            raise RuntimeError("cortada")

        tasks = Tasks(run)
        tasks.start("lista")
        wait_until(tasks.needs_attention)
        self.assertEqual(tasks.cancel_all(), 1)
        wait_until(lambda: not tasks.running())
        self.assertEqual(answers, [False])
        self.assertEqual(tasks.take_finished(), [], "una cancelada no se anuncia")

    def test_one_task_can_be_cancelled_and_its_question_dropped(self):
        answers = []

        def run(text, approve, cancel):
            if text == "pregunta":
                answers.append(approve("Bash", {}))
            cancel.wait(2)
            raise RuntimeError("cortada")

        gate = threading.Event()
        tasks = Tasks(run)
        first = tasks.start("pregunta")
        tasks.start("otra")
        wait_until(tasks.needs_attention)
        self.assertEqual([t["espera"] for t in tasks.public()], [True, False], "el panel ve quién espera")
        self.assertTrue(tasks.cancel(first.number))
        wait_until(lambda: len(tasks.running()) == 1)
        self.assertEqual(answers, [False])
        self.assertEqual([t["texto"] for t in tasks.public()], ["otra"])
        self.assertFalse(tasks.cancel(first.number), "ya no está")
        tasks.cancel_all()
        gate.set()

    def test_an_approval_being_asked_still_counts_as_waiting(self):
        tasks = Tasks(lambda text, approve, cancel: approve("Bash", {}) and "ok")
        tasks.start("lista")
        wait_until(tasks.needs_attention)
        approval = tasks.next_approval()
        self.assertFalse(tasks.needs_attention(), "no se pregunta dos veces")
        self.assertTrue(tasks.public()[0]["espera"])
        self.assertIsNone(tasks.next_approval())
        approval.answer(True)
        wait_until(lambda: not tasks.running())

    def test_minutes_for_the_panel(self):
        clock = [0.0]
        gate = threading.Event()
        tasks = Tasks(lambda text, approve, cancel: gate.wait(2) and "ok", clock=lambda: clock[0])
        tasks.start("larga")
        clock[0] = 130
        self.assertEqual(tasks.public()[0]["minutos"], 2)
        gate.set()

    def test_a_failed_task_is_reported_without_details(self):
        def run(text, approve, cancel):
            raise RuntimeError("traza con /ruta/secreta")

        tasks = Tasks(run)
        tasks.start("algo")
        wait_until(tasks.needs_attention)
        task, = tasks.take_finished()
        self.assertEqual(task.status, "falló")
        self.assertNotIn("secreta", task.answer)


if __name__ == "__main__":
    unittest.main()
