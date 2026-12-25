"""Tareas de administrador: la terminal, sudo y el resultado, todo simulado."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from torvis import admin, admin_mcp, admin_run, sistema


def root_stat(mode=0o755, uid=0):
    return lambda path: types.SimpleNamespace(st_uid=uid, st_mode=mode)


def which_system(name, path=None):
    return {"pacman": "/usr/bin/pacman", "alacritty": "/usr/bin/alacritty", "sysctl": "/usr/bin/sysctl",
            "juego": "/home/ana/.local/bin/juego"}.get(name)


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.temp.name})
        env.start()
        self.addCleanup(env.stop)
        self.dir = admin.jobs_dir()


@unittest.skipIf(sistema.WINDOWS, "Sudo y terminales de Linux: en Windows va por UAC, ver AdminWindowsTests")
class ProgramTests(Base):
    def test_the_jobs_folder_is_private(self):
        self.assertEqual(self.dir.stat().st_mode & 0o777, 0o700)

    def test_a_system_program_owned_by_root_is_trusted(self):
        with patch("os.path.realpath", side_effect=lambda p: p):
            self.assertEqual(admin.trusted_program("pacman", which_system, root_stat()), "/usr/bin/pacman")

    def test_programs_outside_the_system_or_writable_are_refused(self):
        with patch("os.path.realpath", side_effect=lambda p: p):
            with self.assertRaises(admin.AdminError):
                admin.trusted_program("juego", lambda n, path=None: "/home/ana/.local/bin/juego", root_stat())
            with self.assertRaises(admin.AdminError):
                admin.trusted_program("pacman", which_system, root_stat(mode=0o777))
            with self.assertRaises(admin.AdminError):
                admin.trusted_program("pacman", which_system, root_stat(uid=1000))
            with self.assertRaises(admin.AdminError):
                admin.trusted_program("noexiste", which_system, root_stat())

    def test_the_search_ignores_the_users_path(self):
        seen = []
        with patch("os.path.realpath", side_effect=lambda p: p):
            admin.trusted_program("pacman", lambda n, path=None: seen.append(path) or "/usr/bin/pacman",
                                  root_stat())
        self.assertEqual(seen, [admin.SYSTEM_PATH])

    def test_the_terminal_is_detected_or_chosen(self):
        self.assertEqual(admin.pick_terminal("auto", which_system), "alacritty")
        self.assertIsNone(admin.pick_terminal("kitty", which_system))   # elegida pero no instalada
        self.assertIsNone(admin.pick_terminal("auto", lambda n: None))

    def test_the_windows_console_keeps_its_own_input(self):
        """Con la entrada vacía, lo que se abre cree que no hay consola y los botones no hacen nada."""
        flags = {"CREATE_NEW_CONSOLE": 16, "CREATE_NEW_PROCESS_GROUP": 512}
        with patch.multiple("subprocess", create=True, **flags):
            self.assertEqual(admin.popen_options(admin.WINDOWS_CONSOLE), {"creationflags": 528})
        self.assertEqual(admin.popen_options("kitty")["stdin"], subprocess.DEVNULL)

    def test_the_default_terminal_of_each_desktop_is_found(self):
        for name in ("ptyxis", "kgx", "xfce4-terminal", "mate-terminal", "qterminal", "lxterminal", "cosmic-term"):
            self.assertEqual(admin.pick_terminal("auto", {name: "/usr/bin/" + name}.get), name)

    def test_every_list_of_terminals_is_the_same(self):
        from torvis import config
        from torvis.interfaz import ajustes
        known = ("auto", *(name for name in admin.TERMINALS if name != admin.WINDOWS_CONSOLE))
        self.assertEqual(config.BY_KEY["admin.terminal"].choices, known)
        self.assertEqual(ajustes.ADMIN_TERMINALS, known)
        panel = (Path(admin.__file__).parent / "noctalia_plugin/panel.luau").read_text("utf-8")
        block = re.search(r"ADMIN_TERMINALS = \{(.*?)\}", panel, re.S)[1]
        self.assertEqual(tuple(re.findall(r'"([\w-]+)"', block)), known)

    def test_terminals_get_separate_arguments(self):
        for name, build in admin.TERMINALS.items():
            with self.subTest(terminal=name):
                argv = build(["python", "-m", "torvis.admin_run", "abc"])
                self.assertEqual(argv[-4:], ["python", "-m", "torvis.admin_run", "abc"])

    def test_the_tail_drops_colours_and_progress(self):
        text = "\x1b[1m:: Sincronizando\x1b[0m\r 10%\r 100%\nlisto\n"
        self.assertEqual(admin.tail(text), ":: Sincronizando\n 10%\n 100%\nlisto")


@unittest.skipIf(sistema.WINDOWS, "Sudo y terminales de Linux: en Windows va por UAC, ver AdminWindowsTests")
class RunInTerminalTests(Base):
    def job(self, command=("/usr/bin/pacman", "-S", "discord"), level="normal", warning=""):
        return admin.write_job(list(command), "Instalar Discord", level, warning, self.dir)

    def run_main(self, job_id, status):
        calls, waited, slept = [], [], []

        def spawn(argv, read):
            calls.append(argv)
            return status
        out = StringIO()
        code = admin_run.main([job_id], spawn=spawn, wait_key=lambda: waited.append(1),
                              sleep=slept.append, out=out)
        return code, calls, waited, slept, out.getvalue()

    def test_success_runs_sudo_shows_the_order_and_closes(self):
        job_id = self.job()
        code, calls, waited, slept, shown = self.run_main(job_id, 0)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [["/usr/bin/sudo", "-k", "--", "/usr/bin/pacman", "-S", "discord"]])
        self.assertIn("/usr/bin/pacman -S discord", shown)
        self.assertIn("Instalar Discord", shown)
        self.assertEqual((waited, slept), ([], [admin_run.CLOSE_AFTER]))
        self.assertEqual(json.loads((self.dir / f"{job_id}.resultado").read_text("utf-8"))["codigo"], 0)
        self.assertEqual(int((self.dir / f"{job_id}.pid").read_text("utf-8")), os.getpid())

    def test_a_failure_waits_for_enter(self):
        code, _, waited, slept, _ = self.run_main(self.job(), 1 << 8)   # salida 1
        self.assertEqual((code, waited, slept), (1, [1], []))

    def test_a_warning_is_shown_before_the_password(self):
        job_id = self.job(("/usr/bin/sysctl", "kernel.yama.ptrace_scope=0"), "aviso", "Baja la seguridad.")
        shown = self.run_main(job_id, 0)[4]
        self.assertIn("Ojo: Baja la seguridad.", shown)

    def test_an_unknown_job_runs_nothing(self):
        calls = []
        code = admin_run.main(["../../etc/passwd"], spawn=lambda *a: calls.append(a), wait_key=lambda: None,
                              out=StringIO())
        self.assertEqual((code, calls), (2, []))

    def test_the_log_is_private(self):
        job_id = self.job()

        def spawn(argv, read):
            r, w = os.pipe()
            os.write(w, b"instalando\n")
            os.close(w)
            read(r)
            os.close(r)
            return 0
        admin_run.main([job_id], spawn=spawn, wait_key=lambda: None, sleep=lambda s: None, out=StringIO())
        log = self.dir / f"{job_id}.log"
        self.assertEqual(log.read_text("utf-8"), "instalando\n")
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)


class FakeTerminal:
    """Popen de prueba: «abre» la terminal ejecutando admin_run en un hilo."""

    def __init__(self, status=0, behaviour="run"):
        self.status = status
        self.behaviour = behaviour
        self.argv = None

    def __call__(self, argv, **kwargs):
        self.argv = argv
        self.kwargs = kwargs
        job_id = argv[-1]
        if self.behaviour == "run":
            threading.Thread(target=admin_run.main, args=([job_id],), daemon=True,
                             kwargs={"spawn": lambda a, read: self.status, "wait_key": lambda: None,
                                     "sleep": lambda s: None, "out": StringIO()}).start()
        elif self.behaviour == "closed":
            # La ventana se cerró con la contraseña pedida: proceso muerto, sin resultado.
            dead = subprocess.Popen(["true"])
            dead.wait()
            (admin.jobs_dir() / f"{job_id}.pid").write_text(str(dead.pid))
        return types.SimpleNamespace(poll=lambda: 1 if self.behaviour == "broken" else None)


@unittest.skipIf(sistema.WINDOWS, "Sudo y terminales de Linux: en Windows va por UAC, ver AdminWindowsTests")
class ConnectorTests(Base):
    def order(self, *args, **kwargs):
        with patch("os.path.realpath", side_effect=lambda p: p):
            return admin_mcp.run(*args, which=which_system, stat=root_stat(), directory=self.dir,
                                 start=1, **kwargs)

    def test_a_normal_order_opens_the_terminal_and_reports_success(self):
        terminal = FakeTerminal(0)
        outcome = self.order(["pacman", "-S", "discord"], "Instalar Discord", popen=terminal)
        self.assertEqual(outcome["resultado"], "bien")
        self.assertEqual(terminal.argv[:4], ["alacritty", "--title", admin.TITLE, "-e"])
        self.assertTrue(terminal.kwargs["start_new_session"])
        self.assertEqual(list(self.dir.iterdir()), [], "no quedan restos del trabajo")

    def test_a_failure_is_reported(self):
        outcome = self.order(["pacman", "-S", "noexiste"], "x", popen=FakeTerminal(1 << 8))
        self.assertEqual((outcome["resultado"], outcome["codigo"]), ("error", 1))

    def test_closing_the_window_cancels(self):
        outcome = self.order(["pacman", "-S", "discord"], "x", popen=FakeTerminal(behaviour="closed"))
        self.assertEqual(outcome["resultado"], "cancelado")

    def test_a_terminal_that_never_starts(self):
        outcome = self.order(["pacman", "-S", "discord"], "x", popen=FakeTerminal(behaviour="broken"))
        self.assertEqual(outcome["resultado"], "no_abrio")

    def test_forbidden_orders_never_open_anything(self):
        terminal = FakeTerminal()
        outcome = self.order(["mkfs.ext4", "/dev/sda1"], "x", popen=terminal)
        self.assertEqual(outcome["resultado"], "prohibido")
        self.assertIsNone(terminal.argv)

    def test_a_program_from_the_home_folder_is_refused(self):
        terminal = FakeTerminal()
        outcome = self.order(["juego", "--instalar"], "x", popen=terminal)
        self.assertEqual(outcome["resultado"], "no_valido")
        self.assertIsNone(terminal.argv)

    def test_the_wait_has_a_limit(self):
        ticks = iter(range(0, 10_000, 100))
        (self.dir / ("f" * 32 + ".pid")).write_text(str(os.getpid()))   # sigue vivo
        outcome = admin_mcp.wait_for("f" * 32, types.SimpleNamespace(poll=lambda: None), Path(self.dir),
                                     limit=500, clock=lambda: next(ticks), sleep=lambda s: None)
        self.assertEqual(outcome["resultado"], "tiempo")


class AdminWindowsTests(unittest.TestCase):
    """Lo de Windows: la carpeta de trabajos, los programas del sistema, UAC y las órdenes."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.system = root / "Windows"
        self.program_files = root / "Program Files"
        self.home = root / "Users" / "ana"
        for folder in (self.system / "System32", self.program_files, self.home):
            folder.mkdir(parents=True)
        env = patch.dict(os.environ, {"SystemRoot": str(self.system), "ProgramFiles": str(self.program_files),
                                      "LOCALAPPDATA": str(self.home / "AppData" / "Local")})
        env.start()
        self.addCleanup(env.stop)

    def test_the_jobs_folder_is_in_the_users_local_data(self):
        if not sistema.WINDOWS:
            self.skipTest("Carpeta de trabajos de Windows")
        folder = admin.jobs_dir()
        self.assertEqual(folder, self.home / "AppData" / "Local" / "torvis" / "admin")
        self.assertTrue(folder.is_dir())

    @patch.object(sistema, "WINDOWS", True)
    def test_the_terminal_is_a_new_console_on_windows(self):
        self.assertEqual(admin.pick_terminal("auto", lambda name: None), admin.WINDOWS_CONSOLE)
        # Una de Linux elegida en Ajustes no deja sin funcionar los botones que abren una consola.
        self.assertEqual(admin.pick_terminal("kitty", lambda name: None), admin.WINDOWS_CONSOLE)

    @patch.object(sistema, "WINDOWS", True)
    def test_admin_orders_ask_with_the_windows_prompt(self):
        from torvis import admin_mcp
        launched = []
        def fake_launch(terminal, job_id, popen=None, python=None):
            launched.append(terminal)
            raise OSError(1223, "cancelado")
        directory = self.home / "jobs"
        directory.mkdir()
        with patch.object(admin_mcp, "launch", side_effect=fake_launch):
            outcome = admin_mcp.run([str(self.system / "System32" / "sc.exe"), "query"], "Mirar servicios",
                                    directory=directory, which=lambda name, path=None: None)
        self.assertEqual(launched, ["uac"])
        self.assertEqual(outcome["resultado"], "cancelado")

    def test_a_program_of_windows_is_trusted(self):
        program = self.system / "System32" / "sc.exe"
        program.write_text("x")
        self.assertEqual(admin.trusted_program_windows(str(program)), os.path.normcase(os.path.realpath(program)))

    def test_a_program_from_the_user_folder_is_refused(self):
        program = self.home / "juego.exe"
        program.write_text("x")
        with self.assertRaises(admin.AdminError):
            admin.trusted_program_windows(str(program))

    def test_a_job_with_a_windows_path_is_read(self):
        directory = self.home / "jobs"
        directory.mkdir()
        job_id = admin.write_job([str(self.system / "System32" / "sc.exe"), "query"], "Mirar servicios", "normal",
                                 directory=directory)
        self.assertEqual(admin.read_job(job_id, directory)["comando"][1], "query")

    def test_the_gate_always_asks_before_an_admin_order(self):
        from torvis import hook
        from torvis.policy import ADMIN_TOOL
        for mode in ("manual", "auto"):
            decision, _ = hook.decide(ADMIN_TOOL, {"comando": ["winget", "list"]}, mode)
            self.assertEqual(decision, hook.ASK, mode)

    @patch.object(sistema, "WINDOWS", True)
    def test_a_cancelled_prompt_is_reported_as_cancelled(self):
        from torvis import admin_mcp
        directory = self.home / "jobs"
        directory.mkdir()
        error = OSError(1223, "cancelado")
        error.winerror = 1223
        with patch.object(admin_mcp, "launch", side_effect=error):
            outcome = admin_mcp.run([str(self.system / "System32" / "sc.exe"), "query"], "Mirar servicios",
                                    directory=directory, which=lambda name, path=None: None)
        self.assertEqual(outcome["resultado"], "cancelado")


@unittest.skipUnless(sistema.WINDOWS, "La consola de Windows")
class WindowsConsoleTests(unittest.TestCase):
    def test_what_opens_in_the_console_can_ask(self):
        with tempfile.TemporaryDirectory() as temp:
            answer = Path(temp) / "r"
            code = f"from torvis import sistema; open({str(answer)!r}, 'w').write(str(sistema.is_terminal()))"
            subprocess.Popen([sys.executable, "-c", code], **admin.popen_options(admin.WINDOWS_CONSOLE)).wait(30)
            self.assertEqual(answer.read_text(), "True")


if __name__ == "__main__":
    unittest.main()


class AgentWiringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def agent(self, **kwargs):
        from torvis.agent import Agent
        return Agent("claude", self.root, self.root / "estado", recall=False, **kwargs)

    def test_the_connector_and_the_prompt_go_together(self):
        agent = self.agent(admin_terminal="kitty")
        server = json.loads(agent.mcp_config())["mcpServers"]["torvis-admin"]
        self.assertEqual(server["args"], ["-m", "torvis.admin_mcp", "--terminal", "kitty"])
        self.assertNotIn("alwaysLoad", server)   # bajo demanda: no gasta tokens en cada orden
        prompt = agent.system_prompt()
        self.assertIn("ejecutar_como_admin", prompt)
        self.assertNotIn("prepara y explica el comando", prompt)

    def test_without_the_connector_torvis_explains_the_command(self):
        agent = self.agent(admin=False)
        self.assertNotIn("torvis-admin", json.loads(agent.mcp_config())["mcpServers"])
        self.assertIn("prepara y explica el comando", agent.system_prompt())

    @unittest.skipIf(sistema.WINDOWS, "Usa una orden de Linux (sysctl): ver AdminWindowsTests")
    def test_the_approval_shows_the_order_and_what_it_implies(self):
        from torvis.policy import ADMIN_TOOL, describe
        title, detail = describe(ADMIN_TOOL, {"comando": ["sysctl", "kernel.yama.ptrace_scope=0"]})
        self.assertEqual(title, "Ejecutar como administrador")
        self.assertIn("sysctl kernel.yama.ptrace_scope=0", detail)
        self.assertIn("memoria de otros", detail)
