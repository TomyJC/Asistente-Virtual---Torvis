"""Bus de eventos: suscripción, órdenes, y quién puede aprobar."""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import events, sistema
from torvis.audio import PauseSwitch
from torvis.events import EventBus, approval_allowed


class Reader:
    """Un suscriptor de prueba que acumula las líneas recibidas."""

    def __init__(self, path):
        self.lines = []
        self.conn = events.connect(path)
        self.conn.sendall(b'{"cmd": "subscribe"}\n')
        self.conn.settimeout(0.1)
        self.buffer = b""

    def wait_for(self, predicate, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for event in self.events():
                if predicate(event):
                    return event
            try:
                chunk = self.conn.recv(65536)
                if not chunk:
                    break
                self.buffer += chunk
                *done, self.buffer = self.buffer.split(b"\n")
                self.lines += [json.loads(line) for line in done if line.strip()]
            except TimeoutError:
                pass
        raise AssertionError(f"no llegó el evento esperado; llegaron {self.lines}")

    def events(self):
        return list(self.lines)

    def close(self):
        self.conn.close()


class BusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "torvis" / "events.sock"
        self.pause = PauseSwitch(lambda *_: None, lambda *_: None)
        self.printed = []
        self.bus = EventBus(self.path, pause=self.pause, out=self.printed.append).start()

    def tearDown(self):
        self.bus.stop()
        self.temp.cleanup()

    def subscriber(self):
        reader = Reader(self.path)
        self.addCleanup(reader.close)
        reader.wait_for(lambda e: e["event"] == "snapshot")
        return reader

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_the_socket_is_private(self):
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.parent.stat().st_mode & 0o777, 0o700)

    def test_a_subscriber_gets_a_snapshot_then_live_events(self):
        self.bus.set_state("listening")
        reader = self.subscriber()
        self.assertEqual(reader.events()[0]["state"], "listening")
        self.bus.heard("qué hora es")
        self.bus.say("Son las cinco.")
        self.bus.set_state("speaking")
        reader.wait_for(lambda e: e.get("state") == "speaking")
        kinds = [e["event"] for e in reader.events()]
        self.assertEqual(kinds, ["snapshot", "heard", "say", "state"])

    def test_the_snapshot_carries_the_current_conversation(self):
        self.bus.heard("abre Zen")
        self.bus.say("Ya abrí Zen.")
        snapshot = self.subscriber().events()[0]
        self.assertEqual((snapshot["heard"], snapshot["answer"]), ("abre Zen", "Ya abrí Zen."))

    def test_the_wake_window_is_told_apart_from_a_conversation(self):
        reader = self.subscriber()
        self.bus.set_conversation(True, wake=True)
        reader.wait_for(lambda e: e["event"] == "conversation" and e["active"] and e["wake"])
        self.assertTrue(self.subscriber().events()[0]["wake"])
        self.bus.set_conversation(True)
        reader.wait_for(lambda e: e["event"] == "conversation" and e["active"] and not e["wake"])
        self.bus.set_conversation(False, wake=True)
        reader.wait_for(lambda e: e["event"] == "conversation" and not e["active"] and not e["wake"])

    def test_background_tasks_are_published(self):
        reader = self.subscriber()
        public = {"id": 2, "texto": "descarga el material", "minutos": 3, "espera": True}
        self.bus.set_tasks([{**public, "otro": "no sale"}])
        reader.wait_for(lambda e: e["event"] == "tasks" and e["tasks"] == [public])
        self.assertEqual(self.subscriber().events()[0]["tasks"], [public])
        self.bus.set_tasks([], "pon música")
        reader.wait_for(lambda e: e["event"] == "tasks" and e["order"] == "pon música")
        self.assertEqual(self.subscriber().events()[0]["order"], "pon música")

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_a_task_is_cancelled_from_outside_claude(self):
        cancelled = []
        self.bus.on_cancel_task(lambda number: cancelled.append(number) or number == 2)
        self.assertEqual(events.request({"cmd": "cancel_task", "id": 2}, self.path), {"ok": True})
        self.assertFalse(events.request({"cmd": "cancel_task", "id": 7}, self.path)["ok"], "ya terminó")
        for bad in ("2", None, True, 2.5):
            self.assertFalse(events.request({"cmd": "cancel_task", "id": bad}, self.path)["ok"], bad)
        with patch("torvis.events.from_engine", return_value=True):
            self.assertFalse(events.request({"cmd": "cancel_task", "id": 2}, self.path)["ok"])
        self.assertEqual(cancelled, [2, 7])

    def test_pause_changes_are_published(self):
        reader = self.subscriber()
        self.pause.toggle()   # como lo haría el manejador de SIGUSR1
        reader.wait_for(lambda e: e["event"] == "paused" and e["paused"] is True)

    def test_toggle_pause_command(self):
        self.assertEqual(events.request({"cmd": "toggle_pause"}, self.path), {"ok": True})
        self.assertTrue(self.pause.is_paused())

    def test_unknown_commands_and_garbage_are_harmless(self):
        self.assertFalse(events.request({"cmd": "rm -rf"}, self.path)["ok"])
        with events.connect(self.path) as conn:
            conn.sendall(b"esto no es json\n")
        self.assertEqual(events.request({"cmd": "toggle_pause"}, self.path), {"ok": True})

    def test_the_level_is_sent_only_to_subscribers(self):
        published = []
        self.bus.publish = published.append
        self.bus.level(0.02, 0.005)
        self.assertEqual(published, [])   # nadie mira: no se envía nada
        del self.bus.publish
        reader = self.subscriber()
        self.bus.level(0.0234567, 0.005)
        event = reader.wait_for(lambda e: e["event"] == "level")
        self.assertEqual((event["rms"], event["threshold"]), (0.02346, 0.005))

    def test_a_subscriber_counts_as_soon_as_it_has_its_snapshot(self):
        class Slow(list):       # entre enviar la foto y apuntarlo pasa un momento
            def append(self, item):
                time.sleep(0.02)
                super().append(item)
        self.bus.subscribers = Slow()
        reader = self.subscriber()
        self.bus.level(0.02, 0.005)
        reader.wait_for(lambda e: e["event"] == "level")

    def test_the_microphone_is_published_once_and_kept_in_the_snapshot(self):
        reader = self.subscriber()
        self.bus.set_microphone("Micrófono USB")
        self.bus.set_microphone("Micrófono USB")
        self.bus.set_microphone(None)   # se desconectó
        reader.wait_for(lambda e: e["event"] == "microphone" and e["name"] is None)
        names = [e["name"] for e in reader.events() if e["event"] == "microphone"]
        self.assertEqual(names, ["Micrófono USB", None])
        self.bus.set_microphone("Audio interno")
        self.assertEqual(self.subscriber().events()[0]["microphone"], "Audio interno")

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_a_dead_subscriber_is_dropped(self):
        reader = self.subscriber()
        reader.close()
        for _ in range(3):
            self.bus.say("hola")
        self.assertEqual(self.bus.subscribers, [])


class ApprovalOverSocketTests(BusTests):
    def approve(self, approval_id, answer=True):
        return events.request({"cmd": "approve", "id": approval_id, "answer": answer}, self.path)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_a_trusted_click_resolves_the_approval(self):
        approval = self.bus.request_approval("Bash", "Borrar la carpeta Viaje")
        with patch("torvis.events.approval_allowed", return_value=True):
            self.assertEqual(self.approve(approval.id, False), {"ok": True})
        self.assertTrue(approval.done.is_set())
        self.assertFalse(approval.answer)

    def test_an_untrusted_process_cannot_approve(self):
        """Este proceso de prueba no desciende de Noctalia: como Claude desde Bash."""
        approval = self.bus.request_approval("Bash", "Borrar la carpeta Viaje")
        reply = self.approve(approval.id)
        self.assertFalse(reply["ok"])
        self.assertFalse(approval.done.is_set())
        self.assertTrue(any("se rechazó" in line for line in self.printed))

    def test_the_id_must_match(self):
        self.bus.request_approval("Bash", "x")
        with patch("torvis.events.approval_allowed", return_value=True):
            self.assertFalse(self.approve("otro-id")["ok"])

    def test_the_answer_must_be_a_boolean(self):
        approval = self.bus.request_approval("Bash", "x")
        with patch("torvis.events.approval_allowed", return_value=True):
            reply = events.request({"cmd": "approve", "id": approval.id, "answer": "sí"}, self.path)
        self.assertFalse(reply["ok"])

    def test_the_first_answer_wins(self):
        approval = self.bus.request_approval("Bash", "x")
        approval.resolve(False)            # por voz
        with patch("torvis.events.approval_allowed", return_value=True):
            self.approve(approval.id, True)   # clic tardío
        self.assertFalse(approval.answer)

    def test_approval_events_are_published(self):
        reader = self.subscriber()
        approval = self.bus.request_approval("Bash", "Borrar x", "cd /tmp\nrm x")
        self.bus.finish_approval(approval, True)
        reader.wait_for(lambda e: e["event"] == "approval_done")
        approval_event = next(e for e in reader.events() if e["event"] == "approval")
        self.assertEqual(approval_event["summary"], "Borrar x")
        self.assertEqual((approval_event["detail"], approval_event["preview"], approval_event["more"]),
                         ("cd /tmp\nrm x", "cd /tmp ⏎ rm x", False))
        self.assertIsNone(self.bus.approval)


class AskOverSocketTests(BusTests):
    """Órdenes escritas en el panel."""

    def ask(self, text, trusted=True):
        with patch("torvis.events.approval_allowed", return_value=trusted):
            return events.request({"cmd": "ask", "text": text}, self.path)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_a_typed_order_is_queued_once_and_trimmed(self):
        self.bus.set_state("listening")
        self.assertEqual(self.ask("  abre el navegador \n"), {"ok": True})
        self.assertTrue(self.bus.ask_pending())
        self.assertEqual(self.bus.take_ask(), "abre el navegador")
        self.assertIsNone(self.bus.take_ask())
        self.assertFalse(self.bus.ask_pending())

    def test_claude_cannot_type_orders(self):
        """Este proceso de prueba no desciende de Noctalia: como Claude desde Bash."""
        self.bus.set_state("listening")
        reply = events.request({"cmd": "ask", "text": "borra mis documentos"}, self.path)
        self.assertFalse(reply["ok"])
        self.assertIsNone(self.bus.take_ask())
        self.assertTrue(any("orden escrita" in line for line in self.printed))

    def test_empty_long_or_malformed_orders_are_refused(self):
        self.bus.set_state("listening")
        for text in ("", "   ", None, 42, "x" * (events.MAX_ASK + 1)):
            with self.subTest(text=text):
                self.assertFalse(self.ask(text)["ok"])
        self.assertIsNone(self.bus.take_ask())

    def test_a_busy_torvis_refuses_typed_orders(self):
        self.bus.set_state("thinking")
        self.assertFalse(self.ask("abre Zen")["ok"])
        self.bus.set_state("listening")
        self.bus.request_approval("Bash", "x")
        self.assertFalse(self.ask("abre Zen")["ok"])
        self.bus.approval = None
        self.bus.reset_requested.set()
        self.assertFalse(self.ask("abre Zen")["ok"])
        self.assertIsNone(self.bus.take_ask())

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_only_one_typed_order_waits_at_a_time(self):
        self.bus.set_state("listening")
        self.assertTrue(self.ask("primera")["ok"])
        self.assertFalse(self.ask("segunda")["ok"])
        self.assertEqual(self.bus.take_ask(), "primera")

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_a_paused_torvis_still_takes_typed_orders(self):
        """La pausa cierra el micrófono, no el asistente."""
        self.bus.set_state("listening")
        self.pause.toggle()
        self.assertTrue(self.ask("qué tengo mañana")["ok"])


class TrustTests(unittest.TestCase):
    """Árbol de procesos simulado: pid -> (padre, ejecutable)."""

    TREE = {
        900: (1, "systemd"),
        500: (900, "noctalia"),
        501: (500, "sh"),
        502: (501, "python3"),        # torvis --approve lanzado por el panel
        700: (900, "python3"),        # Torvis
        701: (700, "claude"),         # Claude Code
        702: (701, "bash"),
        703: (702, "python3"),        # torvis --approve lanzado por Claude
        800: (900, "noctalia"),
        801: (701, "noctalia"),       # Claude arrancando su propio noctalia
    }

    def allowed(self, pid, forbidden=(701,), session=None):
        return approval_allowed(pid, set(forbidden),
                                parent=lambda p: self.TREE.get(p, (None,))[0],
                                exe=lambda p: self.TREE.get(p, (None, None))[1],
                                session=session or (lambda p: p))

    def test_a_click_from_noctalia_is_allowed(self):
        self.assertTrue(self.allowed(502))

    def test_claude_and_its_children_are_refused(self):
        self.assertFalse(self.allowed(703))
        self.assertFalse(self.allowed(701))

    def test_a_noctalia_started_by_claude_is_still_refused(self):
        self.assertFalse(self.allowed(801))

    @unittest.skipIf(sistema.WINDOWS, "Sesiones de Linux: en Windows no se desprenden los hijos, el árbol basta")
    def test_claudes_session_is_refused_even_if_reparented(self):
        """Un hijo de Claude que se desprende del árbol sigue en su sesión."""
        self.assertFalse(self.allowed(502, session=lambda p: 701))

    def test_a_process_outside_noctalia_is_refused(self):
        self.assertFalse(self.allowed(700))

    def test_cycles_and_unknown_pids_end(self):
        self.assertFalse(self.allowed(12345))
        loop = {10: (11, "x"), 11: (10, "y")}
        self.assertFalse(approval_allowed(10, set(), parent=lambda p: loop[p][0],
                                          exe=lambda p: loop[p][1], session=lambda p: p))

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_the_real_proc_parser(self):
        self.assertEqual(events.parent_of(os.getpid()), os.getppid())
        self.assertIsNone(events.parent_of(2 ** 22 + 12345))


class ClientTests(unittest.TestCase):
    def test_no_torvis_means_an_os_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(OSError):
                events.request({"cmd": "toggle_pause"}, Path(directory) / "nada.sock")

    def test_subscribe_copies_lines_until_torvis_closes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "t" / "events.sock"
            bus = EventBus(path).start()
            lines = []
            thread = threading.Thread(target=events.subscribe, args=(lines.append, path), daemon=True)
            thread.start()
            deadline = time.monotonic() + 3
            while not lines and time.monotonic() < deadline:
                time.sleep(0.02)
            bus.stop()
            thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(json.loads(lines[0])["event"], "snapshot")

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_a_socket_of_another_user_would_be_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "t" / "events.sock"
            bus = EventBus(path).start()
            self.addCleanup(bus.stop)
            with patch("torvis.events.os.getuid", return_value=os.getuid() + 1):
                conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                conn.settimeout(2)
                conn.connect(str(path))
                try:
                    conn.sendall(b'{"cmd": "toggle_pause"}\n')
                    reply = conn.recv(100)
                except (BrokenPipeError, ConnectionResetError):
                    reply = b""        # cerrada antes de escribir o sin leer: también es un rechazo
                self.assertEqual(reply, b"")   # sin respuesta
                conn.close()


class DayTests(BusTests):
    def test_the_day_is_published_and_kept_in_the_snapshot(self):
        reader = self.subscriber()
        self.bus.set_day([{"dia": "mañana", "texto": "examen de Redes"}],
                         [{"de": "Marina", "asunto": "Cambio de aula", "fragmento": "no viaja", "direccion": "x"}])
        event = reader.wait_for(lambda e: e["event"] == "day")
        self.assertEqual(event["correos"], [{"de": "Marina", "asunto": "Cambio de aula"}])
        self.assertEqual(self.subscriber().events()[0]["day"]["items"][0]["texto"], "examen de Redes")


class ClearListener:
    """Lo mínimo de oír el equipo que necesita el bus: registra lo que le piden."""
    active = False

    def __init__(self):
        self.calls = []

    def clear(self):
        self.calls.append("clear")

    def stop(self):
        pass


@unittest.skipUnless(sistema.WINDOWS, "Windows: procesos de verdad y tuberías con PID")
class WindowsCallerTests(unittest.TestCase):
    """Quién pide algo, por el PID de la tubería y el árbol de padres: el usuario
    desde su terminal sí; lo que lanza el motor (la IA) y sus hijos, no."""

    CHILD = ("import json, sys\nfrom pathlib import Path\nfrom torvis import events\n"
             "print(json.dumps(events.request({'cmd': 'listen', 'action': 'clear'}, Path(sys.argv[1]))), flush=True)\n")
    ENGINE = ("import subprocess, sys\nsys.stdin.readline()\n"
              "subprocess.run([sys.executable, sys.argv[2], sys.argv[1]], stdout=sys.stdout, check=False)\n")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "t" / "events.sock"
        self.forbidden = set()
        self.listener = ClearListener()
        self.bus = EventBus(self.path, forbidden=lambda: self.forbidden).start()
        self.bus.listener = self.listener
        self.addCleanup(self.bus.stop)
        (self.folder / "child.py").write_text(self.CHILD, encoding="utf-8")
        (self.folder / "engine.py").write_text(self.ENGINE, encoding="utf-8")
        self.env = {**os.environ, "PYTHONPATH": str(Path(events.__file__).resolve().parents[1]),
                    "PYTHONIOENCODING": "utf-8"}

    def test_the_user_can_clear_from_its_own_terminal(self):
        reply = events.request({"cmd": "listen", "action": "clear"}, self.path)
        self.assertTrue(reply.get("ok"), reply)
        self.assertEqual(self.listener.calls, ["clear"])

    def test_a_program_started_by_the_engine_cannot_clear(self):
        import subprocess
        import sys
        engine = subprocess.Popen([sys.executable, str(self.folder / "engine.py"), str(self.path),
                                   str(self.folder / "child.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", env=self.env)
        self.forbidden = {engine.pid}            # el motor, como lo ve Torvis (Agent.running)
        out, _ = engine.communicate("go\n", timeout=60)
        self.assertFalse(json.loads(out.strip().splitlines()[-1]).get("ok"), out)
        self.assertEqual(self.listener.calls, [])


class WelcomeTests(unittest.TestCase):
    """Con la bienvenida abierta, Torvis no habla ni atiende."""

    def test_the_window_opens_and_closes_it(self):
        bus = EventBus()
        self.assertFalse(bus.setting_up())
        self.assertTrue(bus._answer(events.WINDOW, {"cmd": "welcome", "open": True})["ok"])
        self.assertTrue(bus.setting_up())
        self.assertTrue(bus._answer(events.WINDOW, {"cmd": "welcome", "open": False})["ok"])
        self.assertFalse(bus.setting_up())

    def test_the_noctalia_panel_renews_it_and_hidden_it_expires(self):
        bus = EventBus()
        with patch.object(events.time, "monotonic", return_value=100.0):
            self.assertTrue(bus._answer(events.WINDOW, {"cmd": "welcome", "open": True, "seconds": 60})["ok"])
            self.assertTrue(bus.setting_up())
        with patch.object(events.time, "monotonic", return_value=161.0):
            self.assertFalse(bus.setting_up(), "el panel se ocultó y ya no la renueva")
        for seconds in (0, -5, 10_000, True, "60"):        # sin un plazo válido, hasta que se cierre
            bus._answer(events.WINDOW, {"cmd": "welcome", "open": True, "seconds": seconds})
            self.assertTrue(bus.welcome_open, seconds)
        bus._answer(events.WINDOW, {"cmd": "welcome", "open": False, "seconds": 60})
        self.assertFalse(bus.setting_up())

    def test_it_only_tries_the_microphone_while_a_step_asks_for_it(self):
        bus = EventBus()
        sent = []
        bus.publish = sent.append
        ask = lambda **more: bus._answer(events.WINDOW, {"cmd": "welcome", **more})      # noqa: E731
        for more, expected in (({"open": True}, False), ({"open": True, "listen": True}, True),
                               ({"open": True, "listen": "sí"}, False), ({"open": False, "listen": True}, False)):
            ask(**more)
            self.assertIs(bus.trying(), expected, more)
            self.assertFalse(bus.replying())
        ask(open=True, reply=True)
        self.assertFalse(bus.replying(), "solo contesta si además escucha")
        ask(open=True, listen=True, reply=True)
        self.assertTrue(bus.replying())
        with patch.object(events.time, "monotonic", return_value=100.0):
            ask(open=True, listen=True, seconds=60)
            self.assertTrue(bus.trying())
        with patch.object(events.time, "monotonic", return_value=161.0):
            self.assertFalse(bus.trying(), "el panel se ocultó: el micrófono no sigue abierto")
        bus.tried("a" * 500, True)
        bus.tried("Baja el volumen.", False)
        self.assertEqual(sent, [{"event": "tried", "text": "a" * 200, "named": True},
                                {"event": "tried", "text": "Baja el volumen", "named": False}])

    def test_at_startup_it_waits_for_the_window_but_not_forever(self):
        now = [100.0]
        clock = lambda: now[0]      # noqa: E731
        bus = EventBus()
        bus.begin_setup(clock)
        self.assertTrue(bus.setting_up(clock))
        now[0] += bus.SETUP_GRACE + 1         # sin ventana que la abra: habla como siempre
        self.assertFalse(bus.setting_up(clock))
        bus.begin_setup(clock)
        bus._answer(events.WINDOW, {"cmd": "welcome", "open": True})
        now[0] += 10 * bus.SETUP_GRACE        # abierta: hasta que se cierre, tarde lo que tarde
        self.assertTrue(bus.setting_up(clock))
