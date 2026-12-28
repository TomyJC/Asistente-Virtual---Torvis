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

    @patch.object(sistema, "WINDOWS", True)
    def test_the_gate_decides_like_on_linux(self):
        """Decisión del dueño (27 de diciembre de 2026): lo habitual no se pregunta (lo confirman el aviso de
        Windows y Enter en la consola), lo que baja la seguridad o borra, sí, y lo que destroza el equipo, nunca."""
        from torvis import hook
        from torvis.policy import ADMIN_TOOL
        for command, want in ((INSTALL, hook.ALLOW), (["sc", "query", "Spooler"], hook.ALLOW),
                              (["sc", "stop", "WinDefend"], hook.ASK), (["del", "C:\\Users\\ana\\a.txt"], hook.ASK),
                              (["diskpart"], hook.DENY), (["format", "E:"], hook.DENY),
                              (["net", "user", "x", "y", "/add"], hook.DENY), (["cmd", "/c", "dir"], hook.DENY),
                              ([*INSTALL, "--override", "x"], hook.DENY), (["winget", "list"], hook.DENY)):
            for mode in ("manual", "auto"):
                with self.subTest(command=command, mode=mode):
                    self.assertEqual(hook.decide(ADMIN_TOOL, {"comando": command}, mode)[0], want)
        # Una orden de winget mal escrita se corrige; no se le dice al usuario que la haga a mano.
        why = hook.decide(ADMIN_TOOL, {"comando": ["winget", "install", "firefox"]})[1]
        self.assertIn("--id", why)
        self.assertIn("Corrige", why)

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


REAL_WINGET = r"C:\Program Files\WindowsApps\Microsoft.DesktopAppInstaller_1.30.320.0_x64__8wekyb3d8bbwe\winget.exe"
WINGET_ENV = {"LOCALAPPDATA": r"C:\Users\ana\AppData\Local", "ProgramW6432": r"C:\Program Files",
              "ProgramFiles": r"C:\Program Files"}
INSTALL = ["winget", "install", "--id", "Mozilla.Firefox", "--exact", "--source", "winget"]


def app_link(target, package="Microsoft.DesktopAppInstaller_8wekyb3d8bbwe",
             app="Microsoft.DesktopAppInstaller_8wekyb3d8bbwe!winget"):
    """Los bytes de un alias de ejecución de Windows, como los da FSCTL_GET_REPARSE_POINT."""
    body = (3).to_bytes(4, "little") + "\0".join([package, app, target, "0"]).encode("utf-16-le") + b"\0\0"
    return admin.APPEXECLINK.to_bytes(4, "little") + len(body).to_bytes(2, "little") + b"\0\0" + body


class WingetProgramTests(unittest.TestCase):
    """El winget de verdad: el destino del alias de tu carpeta, dentro del paquete de Microsoft."""

    def program(self, target, isfile=lambda path: True):
        def read_link(alias):
            self.assertEqual(alias, r"C:\Users\ana\AppData\Local\Microsoft\WindowsApps\winget.exe")
            return target
        return admin.winget_program(WINGET_ENV, read_link=read_link, isfile=isfile)

    def test_the_alias_is_read(self):
        self.assertEqual(admin.parse_app_link(app_link(REAL_WINGET)), REAL_WINGET)
        self.assertIsNone(admin.parse_app_link(b"\x0c\x00\x00\xa0" + b"\0" * 20))   # un enlace corriente
        self.assertIsNone(admin.parse_app_link(b""))

    def test_the_winget_of_microsoft_is_used(self):
        self.assertEqual(self.program(REAL_WINGET), REAL_WINGET)
        arm = REAL_WINGET.replace("_x64_", "_arm64_")
        self.assertEqual(self.program(arm), arm)

    def test_anything_else_is_refused(self):
        for target in (
            None,                                                               # no hay alias
            r"C:\Users\ana\AppData\Local\Microsoft\WindowsApps\winget.exe",     # un winget.exe suelto
            r"C:\Users\ana\Descargas\winget.exe",
            REAL_WINGET.replace("8wekyb3d8bbwe", "otroeditor00"),               # otro editor
            REAL_WINGET.replace("DesktopAppInstaller", "Otro"),                 # otro paquete
            REAL_WINGET.replace("winget.exe", "cmd.exe"),
            REAL_WINGET.replace(r"WindowsApps\Microsoft", r"WindowsApps\..\..\Users\ana\Microsoft"),
            REAL_WINGET.replace(r"C:\Program Files", r"D:\Program Files"),
            REAL_WINGET.replace("winget.exe", r"x\winget.exe"),
        ):
            with self.subTest(target=target), self.assertRaises(admin.AdminError):
                self.program(target)
        with self.assertRaises(admin.AdminError):
            self.program(REAL_WINGET, isfile=lambda path: False)                # el destino no existe

    @unittest.skipUnless(sistema.WINDOWS, "Lee el alias real de winget")
    def test_the_real_winget_of_this_computer(self):
        try:
            found = admin.winget_program()
        except admin.AdminError:
            self.skipTest("winget no está instalado")
        self.assertTrue(found.lower().endswith("winget.exe") and "8wekyb3d8bbwe" in found.lower())


@patch.object(sistema, "WINDOWS", True)
class WingetRunTests(unittest.TestCase):
    """winget corre como usuario normal, en una consola donde se ve el paquete y se pulsa Enter."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_winget_opens_a_normal_console_not_the_administrator_prompt(self):
        launched = []

        def fake_launch(terminal, job_id, popen=None, python=None):
            launched.append((terminal, json.loads((self.dir / f"{job_id}.json").read_text("utf-8"))))
            raise OSError(1223, "cancelado")
        with patch.object(admin_mcp, "launch", side_effect=fake_launch), \
                patch.object(admin, "winget_program", return_value=REAL_WINGET):
            admin_mcp.run(INSTALL, "Instalar Firefox", directory=self.dir)
        terminal, job = launched[0]
        self.assertEqual(terminal, admin.WINDOWS_CONSOLE)
        self.assertEqual(job["comando"], [REAL_WINGET, *INSTALL[1:]])
        self.assertEqual((job["elevado"], job["enter"]), (False, True))

    def test_what_torvis_did_not_ask_waits_for_enter(self):
        """El aviso de Windows no dice qué se va a hacer: la consola lo muestra y espera. Si Torvis ya lo
        preguntó (aviso) o el usuario eligió «No preguntar nunca», no se le pide un paso más."""
        jobs = []

        def fake_launch(terminal, job_id, popen=None, python=None):
            jobs.append((terminal, json.loads((self.dir / f"{job_id}.json").read_text("utf-8"))["enter"]))
            raise OSError(1223, "cancelado")
        with patch.object(admin_mcp, "launch", side_effect=fake_launch), \
                patch.object(admin, "trusted_program", return_value="sc.exe"), \
                patch.object(admin, "winget_program", return_value=REAL_WINGET):
            for command, never_ask in ((["sc", "query"], False), (["sc", "query"], True),
                                       (["sc", "stop", "WinDefend"], False), (INSTALL, True)):
                admin_mcp.run(command, "x", directory=self.dir, never_ask=never_ask)
        self.assertEqual(jobs, [("uac", True), ("uac", False), ("uac", False), (admin.WINDOWS_CONSOLE, True)])

    def test_a_refused_winget_opens_nothing(self):
        with patch.object(admin_mcp, "launch") as launch, \
                patch.object(admin, "winget_program", return_value=REAL_WINGET):
            outcome = admin_mcp.run([*INSTALL, "--override", "/S"], "x", directory=self.dir)
        self.assertEqual(outcome["resultado"], "no_valido")
        self.assertIn("Corrige", outcome["que_decir"])
        launch.assert_not_called()

    def test_without_the_real_winget_nothing_runs(self):
        with patch.object(admin_mcp, "launch") as launch, \
                patch.object(admin, "winget_program", side_effect=admin.AdminError("No encuentro winget.")):
            outcome = admin_mcp.run(INSTALL, "x", directory=self.dir)
        self.assertEqual(outcome["resultado"], "no_valido")
        launch.assert_not_called()

    def run_console(self, answer, elevated=False, command=None, enter=True):
        command = command or [REAL_WINGET, *INSTALL[1:]]
        job_id = admin.write_job(command, "Instalar Firefox", "normal", directory=self.dir, elevated=elevated,
                                 enter=enter)
        calls, out = [], StringIO()

        def wait_key():
            if isinstance(answer, BaseException):
                raise answer
            return answer
        with patch.object(admin, "jobs_dir", return_value=self.dir):
            code = admin_run.main([job_id], spawn=lambda argv, copy: calls.append(argv) or 0, wait_key=wait_key,
                                  sleep=lambda s: None, out=out)
        return code, calls, out.getvalue(), (self.dir / f"{job_id}.resultado").exists()

    def test_the_console_shows_the_package_and_waits_for_enter(self):
        code, calls, shown, finished = self.run_console("")
        self.assertEqual((code, finished), (0, True))
        self.assertEqual(calls, [[REAL_WINGET, *INSTALL[1:]]])
        self.assertIn("Instalar: Mozilla.Firefox", shown)
        self.assertIn("Pulsa Enter", shown)
        self.assertIn("permisos normales", shown)
        self.assertNotIn("es de administrador", shown)

    def test_no_or_closing_the_console_runs_nothing(self):
        for answer in ("no", "N", EOFError()):
            with self.subTest(answer=answer):
                code, calls, shown, finished = self.run_console(answer)
                self.assertEqual((calls, finished), ([], False))   # sin resultado: Torvis lo toma por cancelado
                self.assertIn("Cancelado", shown)

    def test_an_elevated_order_also_waits_for_enter(self):
        code, calls, shown, _ = self.run_console("", elevated=True,
                                                 command=[r"C:\Windows\System32\sc.exe", "query"])
        self.assertEqual(calls, [[r"C:\Windows\System32\sc.exe", "query"]])
        self.assertIn("es de administrador", shown)
        self.assertIn("Pulsa Enter", shown)
        self.assertNotIn("winget", shown)

    def test_without_enter_it_shows_the_order_and_goes_on(self):
        code, calls, shown, _ = self.run_console(AssertionError("no debía esperar"), elevated=True, enter=False,
                                                 command=[r"C:\Windows\System32\sc.exe", "query"])
        self.assertEqual((code, len(calls)), (0, 1))
        self.assertIn("sc.exe", shown)
        self.assertNotIn("Pulsa Enter", shown)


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

    def test_the_connector_knows_when_the_user_chose_no_questions(self):
        def args(**kwargs):
            return json.loads(self.agent(**kwargs).mcp_config())["mcpServers"]["torvis-admin"]["args"]
        self.assertIn("--sin-preguntar", args(never_ask=True))
        self.assertNotIn("--sin-preguntar", args())
        self.assertNotIn("--sin-preguntar", args(never_ask=True, manual=True))      # --manual manda
        for argv, want in ((["--sin-preguntar"], True), ([], False)):
            with patch.object(admin_mcp, "build") as build:
                admin_mcp.main(argv)
            self.assertEqual(build.call_args.args, ("auto", want))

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
