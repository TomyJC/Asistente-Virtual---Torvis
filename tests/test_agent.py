"""Clasificación de errores y el ciclo completo contra una CLI simulada."""
import json
import sys
import sys as _sys
import tempfile
import threading
import time
import unittest

if _sys.platform == "win32":
    # El Claude falso es un script con #!: Windows no lo ejecuta. Falta un ayudante .exe.
    raise unittest.SkipTest("Solo Linux: el Claude falso es un script con #!")
from datetime import date
from pathlib import Path
from unittest.mock import patch

from torvis.agent import TOOL_ARGUMENT, Agent, AutoModeUnavailable, Interrupted, check_version, failure
from torvis.policy import TOOLS

# Valores que acepta hoy `claude --permission-mode`. "default" era un alias
# heredado y ya no figura en la ayuda de la CLI.
PERMISSION_MODES = {"acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan"}


class FailureTests(unittest.TestCase):
    def test_auto_unavailable_is_typed(self):
        for message in ("Auto permission mode is not available for this account.",
                        "auto mode unsupported on this model",
                        "permission mode auto is not enabled",
                        "Error: option '--permission-mode' argument is invalid"):
            self.assertIsInstance(failure(message, manual=False), AutoModeUnavailable)

    def test_other_errors_are_plain(self):
        for message in ("No space left on device", "ENOENT: no such file", ""):
            error = failure(message, manual=False)
            self.assertIsInstance(error, RuntimeError)
            self.assertNotIsInstance(error, AutoModeUnavailable)

    def test_manual_mode_never_blames_auto(self):
        self.assertNotIsInstance(failure("auto is not available", manual=True), AutoModeUnavailable)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cli = self.root / "fake-claude"
        self.cli.write_text("#!" + sys.executable + "\n" + r'''
import json, pathlib, subprocess, sys
args = sys.argv[1:]
if "--version" in args:
    print("2.1.295 (Claude Code)")
    sys.exit(0)
prompt = sys.stdin.read()
pathlib.Path("last-prompt.txt").write_text(prompt, encoding="utf-8")
# Torvis antepone la fecha y la hora a cada orden (agent.stamp).
assert prompt.startswith("[Ahora: "), prompt
prompt = prompt.split("\n", 1)[1]
pathlib.Path("last-args.json").write_text(json.dumps(args))
SESSION = "ec273721-2037-4ac7-a35a-a0ced0cfd5fd"

def finish(result, is_error=False):
    """Como la CLI real con stream-json: eventos de sistema, el texto a trozos
    y un evento «result» final con la respuesta completa."""
    print(json.dumps({"type": "system", "subtype": "init", "session_id": SESSION}), flush=True)
    for i in range(0, len(result), 4):
        print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
              "delta": {"type": "text_delta", "text": result[i:i + 4]}}}), flush=True)
    print(json.dumps({"type": "result", "session_id": SESSION,
                      "result": result, "is_error": is_error}), flush=True)
    sys.exit(0)

if prompt == "auto unavailable":
    finish("Auto permission mode is not available for this account.", is_error=True)
if prompt == "muy larga":
    print(json.dumps({"type": "result", "subtype": "error_max_turns", "session_id": SESSION, "is_error": True,
                      "errors": ["Reached maximum number of turns (200)"]}), flush=True)
    sys.exit(1)
if prompt in ("avanza", "atascada"):
    import time
    for _ in range(6):
        time.sleep(0.5)
        if prompt == "avanza":
            print(json.dumps({"type": "user", "message": {}}), flush=True)
    finish("hecho")
if prompt == "slow":
    import time
    time.sleep(30)
if prompt == "no result":
    print("not json at all")
    sys.exit(0)
settings = json.loads(args[args.index("--settings") + 1])
hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]
assert hook["onFailure"] == "block"
# Sin consola: en Windows sin Git sería PowerShell, que no entiende las comillas de Bash.
assert hook["command"] == sys.executable and hook["args"][:2] == ["-m", "torvis.hook"], hook
payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
           "tool_input": {"command": "crear archivo de prueba"}}
run = subprocess.run([hook["command"], *hook["args"]], input=json.dumps(payload),
                     capture_output=True, text=True)
verdict = json.loads(run.stdout)
if args[args.index("--permission-mode") + 1] == "auto":
    assert verdict == {}, "PreToolUse must not override auto mode"
    if prompt == "requires permission":
        payload["hook_event_name"] = "PermissionRequest"
        permission_hook = settings["hooks"]["PermissionRequest"][0]["hooks"][0]
        run = subprocess.run([permission_hook["command"], *permission_hook["args"]], input=json.dumps(payload),
                             capture_output=True, text=True)
        decision = json.loads(run.stdout)["hookSpecificOutput"]["decision"]["behavior"]
    else:
        decision = "allow"  # Simulated classifier; no real Claude account in tests.
else:
    decision = verdict["hookSpecificOutput"]["permissionDecision"]
if decision == "allow":
    pathlib.Path("action-executed").write_text("ok", encoding="utf-8")
finish(decision)
''')
        self.cli.chmod(0o700)

    def tearDown(self):
        self.temp.cleanup()

    def agent(self, manual=True, verbose=False):
        return Agent(self.cli, self.root, self.root / "state", timeout=20, manual=manual, verbose=verbose)

    def test_an_interruption_ends_claude_at_once(self):
        """«Torvis, para» no espera a que Claude termine: se le corta."""
        cancel = threading.Event()
        threading.Timer(0.5, cancel.set).start()
        start = time.monotonic()
        with self.assertRaises(Interrupted):
            self.agent(manual=False).run("slow", lambda *_: True, lambda *_: None, cancel=cancel)
        self.assertLess(time.monotonic() - start, 10)

    def test_auto_routine_without_confirmation_or_progress(self):
        def fail_if_called(*args):
            self.fail("Routine auto task must not request confirmation")
        progress = []
        self.assertEqual(self.agent(manual=False).run("normal task", fail_if_called, progress.append), "allow")
        self.assertEqual(progress, [])

    def test_auto_exception_is_refused_without_asking(self):
        """El modo auto no pregunta nunca: si el motor pide una confirmación,
        se rechaza y el usuario no oye ninguna pregunta."""
        def fail_if_called(*args):
            self.fail("El modo auto no debe preguntar")
        self.assertEqual(self.agent(manual=False).run("requires permission", fail_if_called, lambda s: None), "deny")
        self.assertFalse((self.root / "action-executed").exists())

    def test_verbose_opt_in(self):
        progress = []
        self.agent(verbose=True).run("normal", lambda *a: False, progress.append)
        self.assertTrue(any("Herramienta:" in s for s in progress))
        used = []
        self.agent().run("normal", lambda *a: False, lambda s: None, on_tool=used.append)
        self.assertEqual(len(used), 1, "sin el modo detallado también se sabe qué herramienta usa")

    def test_manual_mode_uses_a_documented_permission_mode(self):
        self.agent(manual=True).run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        mode = args[args.index("--permission-mode") + 1]
        self.assertEqual(mode, "manual")
        self.assertIn(mode, PERMISSION_MODES)

    def test_auto_unavailable_surfaces_as_its_own_error(self):
        with self.assertRaises(AutoModeUnavailable):
            self.agent(manual=False).run("auto unavailable", lambda *a: True, lambda s: None)

    def test_a_very_long_order_stops_and_can_be_continued(self):
        agent, chunks = self.agent(), []
        answer = agent.run("muy larga", lambda *a: True, lambda s: None, on_text=chunks.append)
        self.assertIn("«sigue»", answer)
        self.assertIn("«sigue»", "".join(chunks), "si no, no se oye")
        agent.run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertEqual(args[args.index("--resume") + 1], "ec273721-2037-4ac7-a35a-a0ced0cfd5fd")
        self.assertGreaterEqual(int(args[args.index("--max-turns") + 1]), 100)

    def test_the_time_limit_only_counts_without_progress(self):
        agent = self.agent()
        agent.timeout = 1.5
        self.assertEqual(agent.run("avanza", lambda *a: True, lambda s: None), "hecho")
        with self.assertRaises(TimeoutError):
            agent.run("atascada", lambda *a: True, lambda s: None)

    def test_text_streams_while_it_is_generated(self):
        chunks = []
        answer = self.agent().run("prueba", lambda *a: True, lambda s: None, on_text=chunks.append)
        self.assertEqual(answer, "allow")
        self.assertEqual("".join(chunks), "allow")
        self.assertGreater(len(chunks), 1, "el texto debe llegar a trozos, no de golpe")

    def test_streaming_is_requested_from_the_cli(self):
        self.agent().run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertEqual(args[args.index("--output-format") + 1], "stream-json")
        self.assertIn("--include-partial-messages", args)
        self.assertIn("--verbose", args)   # la CLI lo exige con stream-json en -p

    def test_a_missing_result_is_an_error_with_the_raw_output(self):
        with self.assertRaises(RuntimeError) as error:
            self.agent().run("no result", lambda *a: True, lambda s: None)
        self.assertIn("not json at all", str(error.exception))

    def test_the_tool_list_cannot_drift_from_the_policy(self):
        """Lo que recibe Claude y lo que acepta el hook son el mismo conjunto."""
        self.assertEqual(set(TOOL_ARGUMENT.split(",")), TOOLS)
        agent = self.agent()
        agent.run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        # ToolSearch solo se añade si hay herramientas bajo demanda (historial).
        expected = TOOLS | ({"ToolSearch"} if agent.engine.on_demand() else set())
        self.assertEqual(set(args[args.index("--tools") + 1].split(",")), expected)

    def test_memory_is_created_and_survives_a_reset(self):
        agent = self.agent()
        self.assertTrue(agent.memory_file.exists())
        agent.memory_file.write_text("## Sobre ti\n- Se llama Andre.\n", encoding="utf-8")
        agent.reset()
        self.assertIn("Se llama Andre", agent.memory_file.read_text("utf-8"))

    def test_memory_travels_in_the_system_prompt(self):
        agent = self.agent()
        agent.memory_file.write_text("## Sobre ti\n- Prefiere respuestas cortas.\n", encoding="utf-8")
        agent.run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        prompt = args[args.index("--append-system-prompt") + 1]
        self.assertIn("Prefiere respuestas cortas", prompt)

    def test_pending_summary_is_kept_when_the_session_is_resumed(self):
        agent = self.agent()
        agent.pending_file.write_text(json.dumps([
            {"fecha": date.today().isoformat(), "resumen": "Falta terminar la exposición."},
        ]))
        prompts = []
        for resumed in (False, True):
            agent.run("prueba", lambda *a: True, lambda s: None)
            args = json.loads((self.root / "last-args.json").read_text("utf-8"))
            prompt = args[args.index("--append-system-prompt") + 1]
            self.assertIn("Falta terminar la exposición", prompt)
            self.assertIn(str(agent.pending_file), prompt)
            self.assertEqual("--resume" in args, resumed)
            prompts.append(prompt)
        # Idéntico entre órdenes: la caché de prompts lo aprovecha.
        self.assertEqual(prompts[0], prompts[1])

    def test_disabled_history_does_not_offer_pending_storage(self):
        agent = Agent(self.cli, self.root, self.root / "state", recall=False)
        self.assertFalse(agent.pending_file.exists())
        agent.run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        prompt = args[args.index("--append-system-prompt") + 1]
        self.assertNotIn(str(agent.pending_file), prompt)

    def test_the_prompt_uses_the_configured_name(self):
        """--name debe llegar al prompt, no solo al saludo."""
        agent = Agent(self.cli, self.root, self.root / "state", timeout=20, name="Ana")
        agent.run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        prompt = args[args.index("--append-system-prompt") + 1]
        self.assertIn("por voz de Ana", prompt)
        self.assertNotIn("Andre", prompt)

    def test_the_prompt_is_not_frozen_so_edits_take_effect(self):
        """Con la instantánea activada, editar la memoria a mano no surtiría
        efecto hasta empezar otra conversación."""
        agent = self.agent()
        agent.run("prueba", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertEqual(args[args.index("--system-prompt-snapshot") + 1], "off")

    def test_version(self):
        self.assertIn("2.1.295", check_version(self.cli))

    def test_old_version_rejected(self):
        with patch("torvis.motores.claude.subprocess.run") as run:
            run.return_value.stdout = "2.1.100"
            run.return_value.returncode = 0
            with self.assertRaises(RuntimeError):
                check_version(self.cli)

    def test_confirmation_and_resume(self):
        agent = self.agent()
        self.assertEqual(agent.run("prueba", lambda tool, data: True, lambda s: None), "allow")
        self.assertTrue((self.root / "action-executed").exists())
        self.assertEqual(agent.run("siguiente", lambda tool, data: False, lambda s: None), "deny")
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertIn("--resume", args)
        agent.reset()
        self.assertIsNone(agent.session())

    def test_a_background_task_starts_from_a_copy_of_the_conversation(self):
        """Sabe de qué se hablaba (--resume con --fork-session), pero no se
        queda con la conversación. Puede hacer lo mismo que una orden normal."""
        agent = self.agent(manual=False)
        agent.run("prueba", lambda *a: True, lambda s: None)
        saved = (agent.state_dir / "session.json").read_text("utf-8")
        self.assertEqual(agent.run("descarga el material", lambda *a: True, lambda s: None, background=True), "allow")
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertIn("--fork-session", args)
        self.assertEqual(args[args.index("--resume") + 1], json.loads(saved)["session_id"])
        self.assertEqual((agent.state_dir / "session.json").read_text("utf-8"), saved, "la principal no cambia")
        self.assertNotIn("--disallowedTools", args, "nada se le quita: la pantalla va por turnos")
        prompt = (self.root / "last-prompt.txt").read_text("utf-8")
        self.assertIn("[Tarea en segundo plano]", prompt)
        self.assertNotIn("música", prompt, "poner una canción en segundo plano está permitido")
        self.assertTrue(prompt.rstrip().endswith("descarga el material"))
        self.assertEqual(agent.running, set(), "ningún proceso queda como en curso")

    def test_an_order_while_another_continues_the_session_starts_from_a_copy(self):
        """La orden que pasó a segundo plano sigue escribiendo en la sesión
        principal; la siguiente parte de una copia y es la nueva principal."""
        agent = self.agent(manual=False)
        agent.run("prueba", lambda *a: True, lambda s: None)
        cancel = threading.Event()
        worker = threading.Thread(target=lambda: self.assertRaises(
            Interrupted, agent.run, "slow", lambda *a: True, lambda s: None, cancel=cancel,
            keep_session=lambda: False))
        worker.start()
        deadline = time.monotonic() + 10
        while not agent.in_use:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        agent.run("siguiente", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertIn("--fork-session", args)
        cancel.set()
        worker.join(10)
        self.assertEqual(agent.in_use, set())

    def test_an_order_left_in_the_background_does_not_take_the_session(self):
        agent = self.agent(manual=False)
        agent.run("prueba", lambda *a: True, lambda s: None)
        saved = (agent.state_dir / "session.json").read_text("utf-8")
        (agent.state_dir / "session.json").write_text(saved.replace('"context": 0', '"context": 1'))
        before = (agent.state_dir / "session.json").read_text("utf-8")
        agent.run("otra", lambda *a: True, lambda s: None, keep_session=lambda: False)
        self.assertEqual((agent.state_dir / "session.json").read_text("utf-8"), before)

    def test_the_main_order_never_forks(self):
        agent = self.agent(manual=False)
        agent.run("prueba", lambda *a: True, lambda s: None)
        agent.run("siguiente", lambda *a: True, lambda s: None)
        args = json.loads((self.root / "last-args.json").read_text("utf-8"))
        self.assertIn("--resume", args)
        self.assertNotIn("--fork-session", args)
        self.assertNotIn("--disallowedTools", args)

    def test_denial_does_not_execute(self):
        result = self.agent().run("prueba", lambda tool, data: False, lambda s: None)
        self.assertEqual(result, "deny")
        self.assertFalse((self.root / "action-executed").exists())

    def test_missing_confirmation_does_not_execute(self):
        result = self.agent().run("prueba", lambda tool, data: None, lambda s: None)
        self.assertEqual(result, "deny")
        self.assertFalse((self.root / "action-executed").exists())
