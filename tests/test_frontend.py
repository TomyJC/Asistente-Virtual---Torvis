"""Lo que el frontend necesita de Torvis: aprobación con clic, estado,
historial, edición de la configuración, órdenes cortas y el plugin."""
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.test_app import FakeAgent, FakeEars
from torvis import cli, config, service, sistema
from torvis.app import Assistant
from torvis.events import Approval, NullBus
from torvis.history import History

PLUGIN = Path(__file__).resolve().parents[1] / "src" / "torvis" / "noctalia_plugin"


class RecordingBus(NullBus):
    def __init__(self, click=None, delay=0.0):
        self.events = []
        self.click = click        # respuesta que llegará «con un clic»
        self.delay = delay
        self.finished = []

    def set_state(self, state):
        if state != getattr(self, "state", None):
            self.state = state
            self.events.append(("state", state))

    def heard(self, text):
        self.events.append(("heard", text))

    def say(self, text, gap=" "):
        self.events.append(("say", text))

    def request_approval(self, tool, summary, detail=""):
        approval = self.approval = Approval(tool, summary, detail)
        if self.click is not None:
            threading.Timer(self.delay, approval.resolve, args=(self.click,)).start()
        return approval

    def finish_approval(self, approval, answer):
        self.finished.append(answer)


class WaitingEars(FakeEars):
    """Escucha hasta que stop() sea cierto, como el micrófono real."""

    def hear(self, timeout=None, max_seconds=20, stop=None):
        if stop is None:
            return super().hear(timeout, max_seconds)
        deadline = time.monotonic() + (timeout or 5)
        while time.monotonic() < deadline:
            if stop():
                return None
            time.sleep(0.01)
        return None


class ClickApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.printed = []

    def tearDown(self):
        self.temp.cleanup()

    def assistant(self, ears, bus):
        return Assistant(FakeAgent(self.temp.name), ears, out=self.printed.append, bus=bus)

    def test_a_click_answers_while_listening(self):
        for click in (True, False):
            bus = RecordingBus(click=click, delay=0.05)
            started = time.monotonic()
            self.assertIs(self.assistant(WaitingEars([]), bus).approve("Bash", {"command": "x"}), click)
            self.assertLess(time.monotonic() - started, 2, "el clic debe cortar la escucha")
            self.assertEqual(bus.finished, [click])

    def test_the_exact_operation_is_shown_but_not_read_aloud(self):
        bus, ears = RecordingBus(click=True), WaitingEars([])
        self.assistant(ears, bus).approve("Bash", {"command": "rm -r ~/viejo", "description": "Ordenar"})
        self.assertEqual((bus.approval.summary, bus.approval.detail), ("Ordenar", "rm -r ~/viejo"))
        self.assertNotIn("viejo", " ".join(text for kind, text in bus.events if kind == "say"))

    def test_voice_still_works_with_a_frontend(self):
        bus = RecordingBus()
        self.assertTrue(self.assistant(FakeEars(["sí"]), bus).approve("Bash", {"command": "x"}))
        self.assertEqual(bus.finished, [True])

    def test_silence_without_a_click_rejects(self):
        bus = RecordingBus()
        self.assertFalse(self.assistant(FakeEars([None]), bus).approve("Bash", {"command": "x"}))
        self.assertEqual(bus.finished, [False])

    def test_the_state_goes_back_to_thinking(self):
        bus = RecordingBus(click=True)
        self.assistant(WaitingEars([]), bus).approve("Bash", {"command": "x"})
        states = [value for kind, value in bus.events if kind == "state"]
        self.assertEqual(states, ["approval", "thinking"])


class ConversationEventsTests(unittest.TestCase):
    def test_a_turn_is_published_and_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            bus = RecordingBus()
            history = History(Path(directory) / "h.jsonl")
            Assistant(FakeAgent(directory, answer="Son las cinco."), FakeEars(["Torvis, qué hora es"]),
                      out=lambda *_: None, bus=bus, history=history).converse()
            self.assertIn(("heard", "qué hora es"), bus.events)
            self.assertIn(("say", "Son las cinco."), bus.events)
            states = [value for kind, value in bus.events if kind == "state"]
            # El saludo también habla; la respuesta pasa a voz cuando empieza
            # la reproducción y vuelve a pensar mientras termina la tarea.
            self.assertEqual(states, ["thinking", "speaking", "thinking", "listening",
                                      "thinking", "speaking", "thinking", "listening", "stopped"])
            self.assertEqual(states[-1], "stopped")
            entry = history.recent()[0]
            self.assertEqual((entry["you"], entry["torvis"], entry["ok"]),
                             ("qué hora es", "Son las cinco.", True))

    def test_a_failed_task_is_recorded_as_failed(self):
        with tempfile.TemporaryDirectory() as directory:
            history = History(Path(directory) / "h.jsonl")
            Assistant(FakeAgent(directory, error=RuntimeError("se cayó")), FakeEars(["Torvis, haz algo"]),
                      out=lambda *_: None, history=history).converse()
            self.assertFalse(history.recent()[0]["ok"])


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "historial.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_entries_are_private_and_in_order(self):
        history = History(self.path)
        history.append("uno", "1", now=10)
        history.append("dos", "2", now=20)
        self.assertEqual([e["you"] for e in history.recent()], ["uno", "dos"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_disabled_writes_nothing(self):
        History(self.path, enabled=False).append("uno", "1")
        self.assertFalse(self.path.exists())

    def test_it_trims_itself(self):
        history = History(self.path)
        with patch("torvis.history.TRIM_AT", 10), patch("torvis.history.KEEP", 4):
            for i in range(11):
                history.append(str(i), "x")
        self.assertEqual([e["you"] for e in history.recent()], ["7", "8", "9", "10"])

    def test_a_damaged_line_is_skipped(self):
        self.path.write_text('{"you": "bien"}\nbasura\n', encoding="utf-8")
        self.assertEqual(History(self.path).recent(), [{"you": "bien"}])


class SetValueTests(unittest.TestCase):
    TEXT = ('# Mi configuración\nname = "Ana"\n\n[desktop]\n# El navegador\n# browser = "Zen"\n'
            '\n[azure]\nregion = "eastus"\n# rate = "-8%"\n')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config.toml"
        self.path.write_text(self.TEXT, encoding="utf-8")
        self.path.chmod(0o600)

    def tearDown(self):
        self.temp.cleanup()

    def values(self):
        return config.read_file(self.path)[0]

    def test_an_active_line_is_replaced_in_place(self):
        config.set_value("name", "Luis", self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), self.TEXT.replace('name = "Ana"', 'name = "Luis"'))

    def test_a_commented_example_is_uncommented(self):
        config.set_value("desktop.browser", "Firefox", self.path)
        text = self.path.read_text(encoding="utf-8")
        self.assertIn('browser = "Firefox"', text)
        self.assertIn("# El navegador", text)          # el comentario explicativo sigue
        self.assertNotIn('# browser = "Zen"', text)

    def test_a_new_key_goes_into_its_section(self):
        config.set_value("azure.voice", "en-GB-OllieMultilingualNeural", self.path)
        self.assertEqual(self.values()["azure_voice"], "en-GB-OllieMultilingualNeural")
        self.assertEqual(self.values()["azure_region"], "eastus")

    def test_a_missing_section_is_created(self):
        config.set_value("whisper.device", "cpu", self.path)
        self.assertIn('[whisper]\ndevice = "cpu"', self.path.read_text(encoding="utf-8"))

    def test_root_keys_stay_above_the_first_section(self):
        config.set_value("model", "opus", self.path)
        text = self.path.read_text(encoding="utf-8")
        self.assertLess(text.index('model = "opus"'), text.index("[desktop]"))
        self.assertEqual(self.values()["model"], "opus")

    def test_typed_values(self):
        config.set_value("timeout", "900", self.path)
        config.set_value("history.enabled", "false", self.path)
        config.set_value("audio.threshold", "0.01", self.path)
        values = self.values()
        self.assertEqual((values["timeout"], values["history"], values["threshold"]), (900, False, 0.01))

    def test_empty_goes_back_to_the_default(self):
        config.set_value("name", "", self.path)
        self.assertNotIn("name", self.values())
        self.assertIn('# name = "Ana"', self.path.read_text(encoding="utf-8"))

    def test_invalid_values_leave_the_file_untouched(self):
        for key, text in (("whisper.device", "gpu"), ("timeout", "mucho"), ("azure.rate", "rápido"),
                          ("desktop.apps", "firefox; rm -rf ~"), ("no.existe", "x")):
            with self.assertRaises(config.ConfigError, msg=key):
                config.set_value(key, text, self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), self.TEXT)

    def test_the_key_is_never_set_from_the_command_line(self):
        with self.assertRaises(config.ConfigError):
            config.set_value("azure.key", "secreta", self.path)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_the_key_can_come_from_stdin(self):
        with patch("torvis.credentials.save") as save:
            config.set_value("azure.key", "secreta", self.path, from_stdin=True)
        save.assert_called_once_with(self.path, "secreta", "azure_key")
        self.assertEqual(self.values()["azure_key"], "@keyring")
        self.assertNotIn("secreta", self.path.read_text(encoding="utf-8"))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_odd_text_is_escaped(self):
        config.set_value("name", 'Ana "la jefa" \\ López', self.path)
        self.assertEqual(self.values()["name"], 'Ana "la jefa" \\ López')

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_permissions_are_kept(self):
        config.set_value("name", "Luis", self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_works_on_the_generated_template(self):
        other = Path(self.temp.name) / "plantilla.toml"
        config.write_template(other)
        config.set_value("azure.rate", "-12%", other)
        config.set_value("desktop.browser", "Zen", other)
        values = config.read_file(other)[0]
        self.assertEqual((values["azure_rate"], values["browser"]), ("-12%", "Zen"))

    def test_public_values_hide_the_key(self):
        self.path.write_text('[azure]\nkey = "secreta"\n', encoding="utf-8")
        public = config.public_values(self.path)
        self.assertTrue(public["azure_key_set"])
        self.assertNotIn("secreta", json.dumps(public))


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        env = patch.dict(os.environ, {"XDG_STATE_HOME": str(root / "state"),
                                      "XDG_CONFIG_HOME": str(root / "config"),
                                      "XDG_DATA_HOME": str(root / "data"),
                                      "XDG_RUNTIME_DIR": str(root / "run")})
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *argv):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as done:
            cli.parse_args(list(argv))
        return done.exception.code, output.getvalue()

    def test_history_as_json(self):
        state = Path(self.temp.name) / "state" / "torvis"
        state.mkdir(parents=True)
        history = History(state / "historial.jsonl")
        for i in range(3):
            history.append(f"orden {i}", "hecho")
        code, output = self.run_cli("--history", "2")
        self.assertEqual(code, 0)
        self.assertEqual([e["you"] for e in json.loads(output)], ["orden 1", "orden 2"])

    def test_set_several_values_at_once(self):
        code, output = self.run_cli("--set", "name", "Ana", "--set", "azure.rate", "-8%")
        self.assertEqual((code, json.loads(output)), (0, {"ok": True}))
        code, output = self.run_cli("--get-config")
        values = json.loads(output)
        self.assertEqual((values["name"], values["azure.rate"]), ("Ana", "-8%"))

    def test_set_reads_a_secret_from_stdin(self):
        with patch("sys.stdin", io.StringIO("clave-de-prueba\n")), patch("torvis.credentials.save"):
            code, output = self.run_cli("--set", "azure.key", "-")
        self.assertEqual(code, 0)
        self.assertNotIn("clave-de-prueba", output)
        _, output = self.run_cli("--get-config")
        self.assertTrue(json.loads(output)["azure_key_set"])

    def test_set_reports_the_failing_key(self):
        code, output = self.run_cli("--set", "whisper.device", "gpu")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output)["key"], "whisper.device")

    def test_without_torvis_running(self):
        code, output = self.run_cli("--subscribe")
        self.assertEqual((code, json.loads(output)), (1, {"event": "unavailable"}))
        with self.assertRaises(SystemExit) as done:
            cli.parse_args(["--approve", "abc", "si"])
        self.assertIn("no está en marcha", str(done.exception))

    def test_approve_answers_are_checked(self):
        with self.assertRaises(SystemExit) as done:
            cli.parse_args(["--approve", "abc", "quizá"])
        self.assertIn("si", str(done.exception))


class PluginInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dest = Path(self.temp.name) / "noctalia" / "plugins" / "torvis"

    def tearDown(self):
        self.temp.cleanup()

    def test_install_copies_the_plugin_and_the_command(self):
        service.install_noctalia(self.dest, python="/venv/bin/python")
        for name in ("plugin.toml", "service.luau", "widget.luau", "panel.luau", "translations/es.json"):
            self.assertTrue((self.dest / name).exists(), name)
        command = json.loads((self.dest / "torvis-command.json").read_text(encoding="utf-8"))
        self.assertEqual(command, ["/venv/bin/python", "-m", "torvis"])

    def test_reinstall_replaces_our_copy(self):
        service.install_noctalia(self.dest, python="/old")
        (self.dest / "sobrante.luau").write_text("", encoding="utf-8")
        service.install_noctalia(self.dest, python="/new")
        self.assertFalse((self.dest / "sobrante.luau").exists())
        self.assertIn("/new", (self.dest / "torvis-command.json").read_text(encoding="utf-8"))

    def test_a_foreign_folder_is_never_touched(self):
        self.dest.mkdir(parents=True)
        (self.dest / "plugin.toml").write_text('id = "otro/torvis"\n', encoding="utf-8")
        with self.assertRaises(service.ServiceError):
            service.install_noctalia(self.dest)
        self.assertTrue((self.dest / "plugin.toml").exists())


class PluginReloadTests(unittest.TestCase):
    def fake_noctalia(self, listing):
        calls = []

        def run(args, **_kwargs):
            calls.append(args[3:])
            stdout = listing if args[3] == "list" else "ok"
            return type("Result", (), {"returncode": 0, "stdout": stdout})()
        return calls, run

    def test_an_enabled_plugin_is_reloaded(self):
        calls, run = self.fake_noctalia("tomyjc/torvis [local] 1.0.0 enabled\n")
        with patch("torvis.service.shutil.which", return_value="/usr/bin/noctalia"):
            self.assertEqual(service.reload_noctalia_plugin(run), "reloaded")
        self.assertEqual(calls, [["list"], ["disable", "tomyjc/torvis"], ["enable", "tomyjc/torvis"]])

    def test_a_new_plugin_is_enabled(self):
        calls, run = self.fake_noctalia("otro/plugin [community] 1.0.0 enabled\n")
        with patch("torvis.service.shutil.which", return_value="/usr/bin/noctalia"):
            self.assertEqual(service.reload_noctalia_plugin(run), "enabled")
        self.assertEqual(calls, [["list"], ["enable", "tomyjc/torvis"]])

    def test_without_noctalia(self):
        with patch("torvis.service.shutil.which", return_value=None):
            self.assertIsNone(service.reload_noctalia_plugin())


class PluginSourceTests(unittest.TestCase):
    """Comprobaciones estáticas del plugin: un fallo aquí sería un error en
    tiempo de ejecución dentro de Noctalia, donde nadie lo ve."""

    def scripts(self):
        return {path.name: path.read_text(encoding="utf-8") for path in PLUGIN.glob("*.luau")}

    def test_every_translation_key_exists_in_both_languages(self):
        es = json.loads((PLUGIN / "translations" / "es.json").read_text(encoding="utf-8"))
        en = json.loads((PLUGIN / "translations" / "en.json").read_text(encoding="utf-8"))
        self.assertEqual(set(es), set(en))
        used = set()
        for text in self.scripts().values():
            used |= set(re.findall(r'tr\("([a-z_.]+)"', text))
            used |= set(re.findall(r'"(state\.[a-z]+)"', text))
        used = {key for key in used if not key.endswith(".")}   # tr("tab." .. id)
        used |= {"tab.home", "tab.chat", "tab.settings"}
        used |= {f"section.{key}" for key in ("personal", "voice", "listen", "agent", "connectors", "privacy")}
        used |= {f"connectors.group.{key}" for key in ("cuentas", "musica", "estudios", "trabajo", "proyectos",
                                                         "otros")}
        used |= {f"home.hint.{key}" for key in ("offline", "paused", "ready")}
        self.assertEqual(used - set(es), set())

    def test_approval_is_not_reachable_over_ipc(self):
        for name, text in self.scripts().items():
            ipc = text.split("function onIpc", 1)
            if len(ipc) == 2:
                self.assertNotIn("approve", ipc[1], name)

    def test_processes_are_started_with_argument_lists(self):
        """Solo la suscripción usa el shell, y con cada argumento entre comillas."""
        service_script = self.scripts()["service.luau"]
        for call in re.findall(r"runAsync\(([^,]+),", service_script):
            self.assertRegex(call.strip(), r"^(argv\(|\{)")
        self.assertIn("quote(arg)", service_script)

    def test_settings_keys_used_by_the_panel_exist(self):
        panel = self.scripts()["panel.luau"]
        keys = set(re.findall(r'draft\["([a-z_.]+)"\]', panel)) | set(re.findall(r'value\("([a-z_.]+)"\)', panel))
        keys |= set(re.findall(r'(?:input|selectField|choiceField|percentSlider)\("([a-z_.]+)"', panel))
        self.assertEqual(keys - set(config.BY_KEY), set())

    def test_manual_restarts_clear_the_start_limit_first(self):
        """Varios «Reiniciar» seguidos no deben bloquear el servicio."""
        service_script = self.scripts()["service.luau"]
        reset = service_script.index('"reset-failed"')
        verb = service_script.index('request.verb, "torvis"')
        self.assertLess(reset, verb)

    @unittest.skipUnless(shutil.which("noctalia"), "Noctalia no está instalado")
    def test_noctalia_lint(self):
        import subprocess
        result = subprocess.run(["noctalia", "plugins", "lint", str(PLUGIN)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
