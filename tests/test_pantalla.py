"""Conector de pantalla: permisos, privacidad, coordenadas, teclas y OCR."""
import asyncio
import json
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import apps_linux, pantalla, policy, sistema
from torvis.agent import Agent
from torvis.pantalla import Capture, Output, Screen, ScreenError

LOOK = "mcp__torvis-pantalla__capturar_pantalla"
READ = "mcp__torvis-pantalla__leer_pantalla"
TYPE = "mcp__torvis-pantalla__escribir"
KEYS = "mcp__torvis-pantalla__pulsar_teclas"
CLICK = "mcp__torvis-pantalla__clic"
CHAIN = policy.SCREEN_CHAIN
FIELD = {"accion": "clic", "x": 400, "y": 60, "que": "el buscador"}
SEARCH = {"accion": "escribir", "texto": "gatos", "intro": True}

# La disposición del equipo de desarrollo: HDMI a la izquierda de DP-3.
LAYOUT = [Output("DP-3", 0, 0, 1920, 1080), Output("HDMI-A-1", -1920, 0, 1920, 1080)]


class FakeDesk(pantalla.Niri):
    def __init__(self, windows=None, layers=None, focused=7):
        self.focused = focused
        self._windows = windows if windows is not None else [
            {"id": 7, "app_id": "zen", "title": "Documento", "workspace_id": 1, "is_focused": True},
            {"id": 9, "app_id": "Alacritty", "title": "terminal", "workspace_id": 2, "is_focused": False},
        ]
        self._layers = layers or []
        self.actions = []

    def outputs(self):
        return LAYOUT

    def workspaces(self):
        return [{"id": 1, "idx": 1, "output": "DP-3", "is_active": True, "is_focused": True},
                {"id": 2, "idx": 1, "output": "HDMI-A-1", "is_active": True, "is_focused": False},
                {"id": 3, "idx": 2, "output": "DP-3", "is_active": False, "is_focused": False}]

    def windows(self):
        return [dict(w, is_focused=w["id"] == self.focused) for w in self._windows]

    def layers(self):
        return self._layers

    def focused_output(self):
        return "DP-3"

    def action(self, *args):
        self.actions.append(tuple(map(str, args)))


class PolicyTests(unittest.TestCase):
    def test_screen_tools_are_enabled_but_not_simple_actions(self):
        for tool in (LOOK, READ, TYPE, KEYS, CLICK):
            self.assertIn(tool, policy.ALLOWED)
            self.assertNotIn(tool, policy.CONNECTOR_AUTO)
            self.assertFalse(policy.automatic(tool, {}))
        self.assertIn("mcp__torvis-pantalla__ver_escritorio", policy.CONNECTOR_READS)
        self.assertIn("mcp__torvis-pantalla__ventanas", policy.CONNECTOR_ACTIONS)

    def test_risky_control_is_detected(self):
        risky = [(TYPE, {"texto": "hola", "intro": True}), (TYPE, {"texto": "a\nb"}),
                 (KEYS, {"teclas": "enter"}), (KEYS, {"teclas": "ctrl+enter"}), (KEYS, {"teclas": "supr"}),
                 (KEYS, {"teclas": "ctrl + w"}), (KEYS, {"teclas": "alt+F4"}),
                 (CLICK, {"que": "el icono", "destructivo": True}), (CLICK, {"que": "botón Enviar"}),
                 (CLICK, {"que": "Pagar ahora"}), (CLICK, "no es un dict")]
        for tool, data in risky:
            self.assertTrue(policy.screen_risky(tool, data), (tool, data))
        calm = [(TYPE, {"texto": "hola mundo"}), (KEYS, {"teclas": "ctrl+l"}), (KEYS, {"teclas": "tab tab"}),
                (CLICK, {"que": "la pestaña Archivos"}), (CLICK, {"que": "el campo de búsqueda",
                                                                   "destructivo": False})]
        for tool, data in calm:
            self.assertFalse(policy.screen_risky(tool, data), (tool, data))

    def test_only_calm_control_goes_unattended(self):
        for tool, data in [(TYPE, {"texto": "hola mundo"}), (TYPE, {"texto": "hola", "intro": False}),
                           (KEYS, {"teclas": "tab tab"}), (CLICK, {"que": "el campo de búsqueda"})]:
            self.assertTrue(policy.screen_unattended(tool, data), (tool, data))
        for tool, data in [(TYPE, {"texto": "hola", "intro": True}), (TYPE, {"texto": "a\nb"}),
                           (TYPE, {"texto": "Xk9#mP2q!"}), (TYPE, {"texto": ""}), (TYPE, {}),
                           (KEYS, {"teclas": "enter"}), (KEYS, {"teclas": "supr"}), (KEYS, {}),
                           (CLICK, {"que": "el icono", "destructivo": True}), (CLICK, {"que": "Enviar"}),
                           (CLICK, {}), (LOOK, {}), (TYPE, "no es un dict")]:
            self.assertFalse(policy.screen_unattended(tool, data), (tool, data))

    def test_descriptions_say_what_will_happen(self):
        self.assertEqual(policy.describe(LOOK, {})[0], "Mirar tu pantalla")
        self.assertIn("monitor HDMI-A-1", policy.describe(LOOK, {"monitor": "HDMI-A-1"})[1])
        self.assertEqual(policy.describe(TYPE, {"texto": "hola", "intro": True}),
                         ("Escribir en la ventana enfocada", "«hola» y pulsar Enter"))
        title, detail = policy.describe(CLICK, {"que": "Enviar", "destructivo": True})
        self.assertEqual(title, "Hacer clic")
        self.assertIn("Puede enviar, borrar o pagar", detail)
        self.assertEqual(policy.describe(CLICK, {"que": "x", "doble": True})[0], "Doble clic")


class HookCase:
    """Llama al hook como Claude Code y contesta «no» a lo que pregunte."""
    mode = "manual"

    def ask(self, directory, tool, params=None, event="PreToolUse"):
        """(decisión, preguntas hechas); «{}» si el hook deja decidir al motor."""
        process = subprocess.Popen([sys.executable, "-m", "torvis.hook", directory, self.mode, "zen", "", ""],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps({"hook_event_name": event, "tool_name": tool,
                                        "tool_input": params or {}}))
        process.stdin.close()
        deadline = time.monotonic() + 10
        while process.poll() is None and not list(Path(directory).glob("*.request")) \
                and time.monotonic() < deadline:
            time.sleep(0.05)
        requests = list(Path(directory).glob("*.request"))
        for request in requests:
            request.with_suffix(".response").write_text(json.dumps({"approved": False}))
        out = json.loads(process.stdout.read())
        process.stdout.close()
        process.wait(5)
        if not out:
            return "{}", len(requests)
        specific = out["hookSpecificOutput"]
        decision = specific.get("permissionDecision") or specific["decision"]["behavior"]
        return decision, len(requests)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el escritorio de prueba (Niri) se maneja con niri msg")
    def test_looking_does_not_ask(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.ask(directory, LOOK), ("allow", 0))
            self.assertEqual(self.ask(directory, READ), ("allow", 0))


class ManualHookTests(HookCase, unittest.TestCase):
    """Modo manual: lo arriesgado se pregunta."""

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el escritorio de prueba (Niri) se maneja con niri msg")
    def test_typing_without_enter_does_not_ask(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.ask(directory, TYPE, params={"texto": "hola mundo"}), ("allow", 0))

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el escritorio de prueba (Niri) se maneja con niri msg")
    def test_typing_with_enter_asks(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.ask(directory, TYPE, params={"texto": "hola", "intro": True}), ("deny", 1))

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el escritorio de prueba (Niri) se maneja con niri msg")
    def test_risky_control_still_asks(self):
        for tool, params in ((TYPE, {"texto": "Xk9#mP2q!"}), (TYPE, {"texto": "a\nb"}),
                             (KEYS, {"teclas": "enter"}), (KEYS, {"teclas": "supr"}),
                             (CLICK, {"que": "el icono", "destructivo": True}), (CLICK, {"que": "Enviar"})):
            with tempfile.TemporaryDirectory() as directory:
                self.assertEqual(self.ask(directory, tool, params=params), ("deny", 1), (tool, params))

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el escritorio de prueba (Niri) se maneja con niri msg")
    def test_calm_clicks_and_keys_do_not_ask(self):
        for tool, params in ((CLICK, {"que": "la pestaña Archivos"}), (KEYS, {"teclas": "ctrl+l"})):
            with tempfile.TemporaryDirectory() as directory:
                self.assertEqual(self.ask(directory, tool, params=params), ("allow", 0), (tool, params))


class AutoHookTests(HookCase, unittest.TestCase):
    """Modo auto: Torvis no pregunta nunca; el control lo decide el motor."""
    mode = "auto"

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el escritorio de prueba (Niri) se maneja con niri msg")
    def test_control_goes_to_the_engine_without_asking(self):
        for tool, params in ((TYPE, {"texto": "ls", "intro": True}), (KEYS, {"teclas": "enter"}),
                             (KEYS, {"teclas": "supr"}), (TYPE, {"texto": "a\nb"}), (TYPE, {"texto": "hola"}),
                             (CLICK, {"que": "Enviar", "destructivo": True}), (CLICK, {"que": "la pestaña"})):
            with tempfile.TemporaryDirectory() as directory:
                self.assertEqual(self.ask(directory, tool, params=params), ("{}", 0), (tool, params))

    def test_a_permission_request_is_refused_without_asking(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.ask(directory, TYPE, params={"texto": "ls", "intro": True},
                                      event="PermissionRequest"), ("deny", 0))


class OncePerOrderTests(unittest.TestCase):
    def test_after_the_first_approval_only_risky_control_asks(self):
        asked = []

        def approve(tool, data):
            asked.append(tool)
            return True
        granted = set()
        self.assertTrue(Agent.decide({"tool": CLICK, "input": {"que": "campo"}}, approve, granted))
        self.assertTrue(Agent.decide({"tool": TYPE, "input": {"texto": "hola"}}, approve, granted))
        self.assertTrue(Agent.decide({"tool": KEYS, "input": {"teclas": "tab"}}, approve, granted))
        self.assertEqual(asked, [CLICK])
        Agent.decide({"tool": KEYS, "input": {"teclas": "enter"}}, approve, granted)
        Agent.decide({"tool": CLICK, "input": {"que": "Enviar"}}, approve, granted)
        self.assertEqual(asked, [CLICK, KEYS, CLICK])

    def test_a_refusal_grants_nothing(self):
        asked = []
        granted = set()
        Agent.decide({"tool": TYPE, "input": {"texto": "a"}}, lambda *a: asked.append(1) or False, granted)
        Agent.decide({"tool": TYPE, "input": {"texto": "a"}}, lambda *a: asked.append(1) or False, granted)
        self.assertEqual(len(asked), 2)

    def test_one_look_approval_covers_the_order(self):
        asked = []
        granted = set()
        for tool in (LOOK, READ, LOOK):
            Agent.decide({"tool": tool, "input": {"zona": "monitor"}}, lambda *a: asked.append(1) or True, granted)
        self.assertEqual(len(asked), 1)
        Agent.decide({"tool": TYPE, "input": {"texto": "a"}}, lambda *a: asked.append(1) or True, granted)
        self.assertEqual(len(asked), 2, "mirar no autoriza teclear")


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_the_connector_reaches_the_engine_and_the_prompt(self):
        with patch("torvis.agent.pantalla.available", return_value=True):
            agent = Agent("claude", self.root, self.root / "s")
            watcher = Agent("claude", self.root, self.root / "s2", screen_control=False)
            off = Agent("claude", self.root, self.root / "s3", screen=False)
        self.assertEqual(json.loads(agent.mcp_config())["mcpServers"]["torvis-pantalla"]["args"],
                         ["-m", "torvis.pantalla_mcp"])
        self.assertIn("capturar_pantalla", agent.system_prompt())
        self.assertIn("pulsar_teclas", agent.system_prompt())
        self.assertNotIn("No puedes ver", agent.system_prompt())
        self.assertEqual(json.loads(watcher.mcp_config())["mcpServers"]["torvis-pantalla"]["args"][-1],
                         "--sin-control")
        self.assertNotIn("pulsar_teclas", watcher.system_prompt())
        self.assertNotIn("torvis-pantalla", json.loads(off.mcp_config())["mcpServers"])
        self.assertIn("No puedes ver ni controlar la pantalla", off.system_prompt())

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el ajuste del portero para --settings")
    def test_the_hook_gets_no_hint_from_the_order(self):
        with patch("torvis.agent.pantalla.available", return_value=True):
            agent = Agent("claude", self.root, self.root / "s")
        launched = []

        def capture(command, **kwargs):
            launched.append(command)
            raise OSError("sin motor en las pruebas")
        for order in ("¿qué ves en mi pantalla?", "pon música"):
            with patch("torvis.motores.claude.subprocess.Popen", side_effect=capture):
                try:
                    agent.run(order, lambda *a: False, progress=lambda *a: None)
                except Exception:
                    pass
        hooks = [json.loads(c[c.index("--settings") + 1])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
                 for c in launched]
        # Lo único que cambia entre órdenes es la carpeta temporal.
        first, second = (shlex.split(h) for h in hooks)
        self.assertEqual(first[:3] + first[4:], second[:3] + second[4:])
        self.assertNotIn("ver", first[4:])


class PrivacyTests(unittest.TestCase):
    def test_password_managers_are_never_captured(self):
        desk = FakeDesk(windows=[{"id": 7, "app_id": "org.keepassxc.KeePassXC", "title": "Base",
                                  "workspace_id": 1}])
        with self.assertRaises(ScreenError):
            pantalla.check_privacy(desk, outputs={"DP-3"})
        # En otro monitor no estorba.
        pantalla.check_privacy(desk, outputs={"HDMI-A-1"})

    def test_password_dialogs_and_lock_screens_are_never_captured(self):
        desk = FakeDesk(layers=[{"output": "DP-3", "namespace": "hyprpolkitagent"}])
        with self.assertRaises(ScreenError):
            pantalla.check_privacy(desk, outputs={"DP-3"})

    def test_it_does_not_type_where_a_password_is_asked(self):
        for title in ("Iniciar sesión - Banco", "Enter password", "Contraseña"):
            desk = FakeDesk(windows=[{"id": 7, "app_id": "zen", "title": title, "workspace_id": 1}])
            with patch("torvis.pantalla.run") as run, self.assertRaises(ScreenError):
                Screen(desk).type_text("hola")
            run.assert_not_called()

    def test_it_does_not_type_something_that_looks_like_a_key(self):
        for secret in ("Tr0ub4dor&3x", "hunter2!Abc", "sk-AbC123xyz", "Xk9#mP2q!", "P4ssw0rd-2024",
                       "ghp_A1b2C3d4E5f6G7h8", "aGVsbG8gd29ybGQ=", "Contraseña1!", "x7Kq-9Lmz-Pw2a"):
            self.assertTrue(pantalla.looks_secret(secret), secret)
        for text in ("hola mundo", "https://ejemplo.com/Pagina1", "usuario@correo.com", "~/Documentos/Tarea1",
                     "ab", "informe2026"):
            self.assertFalse(pantalla.looks_secret(text), text)
        # Textos con estructura que Torvis rechazaba por error.
        for text in ("usuario-VirtualBox", "08:00:27:dd:1f:df", "08:00:27:DD:1F:DF", "INF238-LAB07",
                     "Informe_Final2.docx", "192.168.56.101", "Ubuntu-22.04", "x86_64-Linux", "MiPC-Casa",
                     "Laboratorio-07_Ñandú", "2026-11-16T08:00", "user@host:22", "Semana01-Tema3"):
            self.assertFalse(pantalla.looks_secret(text), text)
        with patch("torvis.pantalla.run") as run, self.assertRaises(ScreenError):
            Screen(FakeDesk()).type_text("Tr0ub4dor&3x")
        run.assert_not_called()

    def test_sensitive_titles_are_hidden_from_the_model(self):
        desk = FakeDesk(windows=[{"id": 3, "app_id": "com.bitwarden.desktop", "title": "Mis claves",
                                  "workspace_id": 1}])
        state = Screen(desk).describe()
        self.assertNotIn("Mis claves", json.dumps(state))

    def test_missing_programs_name_the_pacman_package(self):
        with patch("torvis.pantalla.shutil.which", side_effect=lambda p: "/usr/bin/pacman" if p == "pacman" else None):
            with self.assertRaises(ScreenError) as ctx:
                pantalla.require("tesseract")
        self.assertIn("sudo pacman -S --needed tesseract tesseract-data-spa", str(ctx.exception))


class CoordinateTests(unittest.TestCase):
    def test_capture_points_map_to_the_screen(self):
        capture = Capture("c1", "monitor", (-1920, 0), 1280 / 1920, (1280, 720), None)
        self.assertEqual(capture.to_global(640, 360), (-960, 540))
        with self.assertRaises(ScreenError):
            capture.to_global(1280, 10)
        # Una captura de ventana es un trozo real de la pantalla: sirve para clic.
        self.assertEqual(Capture("c2", "ventana", (100, 40), 1, (800, 600), None).to_global(5, 5), (105, 45))

    def test_a_window_with_a_position_is_cropped(self):
        window = {"layout": {"tile_pos_in_workspace_view": [10.0, 20.0], "window_size": [800, 600],
                             "window_offset_in_tile": [2.0, 3.0]}}
        self.assertEqual(pantalla.window_rect(window, LAYOUT[1]), (-1908, 23, 800, 600))
        # Lo que sale del monitor se recorta; sin posición, no hay rectángulo.
        window["layout"]["tile_pos_in_workspace_view"] = [1500.0, 0.0]
        self.assertEqual(pantalla.window_rect(window, LAYOUT[0]), (1502, 3, 418, 600))
        self.assertIsNone(pantalla.window_rect({"layout": {"tile_pos_in_workspace_view": None,
                                                           "window_size": [940, 1020]}}, LAYOUT[0]))
        self.assertIsNone(pantalla.window_rect({}, LAYOUT[0]))

    def test_looking_at_a_window_is_silent(self):
        """grim, nunca la captura de niri, que lanza una notificación y pisa
        el portapapeles."""
        from PIL import Image
        shots = []

        def grim(geometry=None, output=None):
            shots.append((geometry, output))
            size = geometry[2:] if geometry else (1920, 1080)
            return Image.new("RGB", tuple(size))
        desk = FakeDesk()
        screen = Screen(desk)
        with patch("torvis.pantalla.grim", side_effect=grim):
            _, info = screen.look("ventana")
            self.assertEqual(shots, [(None, "DP-3")])
            self.assertIn("monitor entero", info["ventana"])
            self.assertIn("zen «Documento»", info["ventana"])
            desk._windows[0]["layout"] = {"tile_pos_in_workspace_view": [0.0, 0.0], "window_size": [800, 600]}
            _, info = screen.look("ventana")
            self.assertEqual(shots[-1], ((0, 0, 800, 600), None))
            self.assertIn("Solo la ventana", info["ventana"])
        self.assertEqual(desk.actions, [])
        # La captura de ventana sirve para hacer clic en lo que se ve.
        self.assertEqual(screen.capture(info["captura"]).to_global(10, 10), (10, 10))

    def test_the_pointer_path_reaches_each_monitor(self):
        def simulate(start, steps):
            """Repite lo que hace ydotool en niri: --absolute cuenta desde el
            monitor donde está el puntero."""
            current, point = start, (start.x, start.y)
            for kind, dx, dy in steps:
                if kind == "abs":
                    point = (current.x + min(max(dx, 0), current.width - 1),
                             current.y + min(max(dy, 0), current.height - 1))
                else:
                    moved = (point[0] + dx, point[1] + dy)
                    landed = next((o for o in LAYOUT if o.contains(*moved)), None)
                    if landed:
                        current, point = landed, moved
            return point
        for target, point in ((LAYOUT[0], (300, 300)), (LAYOUT[1], (-1620, 300)), (LAYOUT[0], (1919, 1079))):
            steps = pantalla.plan_pointer(LAYOUT, target, *point)
            for start in LAYOUT:
                self.assertEqual(simulate(start, steps), point, (start.name, target.name))

    def test_stale_or_changed_captures_are_refused(self):
        desk = FakeDesk()
        screen = Screen(desk)
        screen.captures["c1"] = Capture("c1", "monitor", (0, 0), 1, (1920, 1080), desk.snapshot())
        desk.focused = 9
        with patch("torvis.pantalla.run") as run, self.assertRaises(ScreenError):
            screen.click("c1", 10, 10)
        run.assert_not_called()
        screen.captures["c2"] = Capture("c2", "monitor", (0, 0), 1, (1920, 1080), desk.snapshot(),
                                        taken=time.monotonic() - pantalla.FRESH_SECONDS - 1)
        with patch("torvis.pantalla.run") as run, self.assertRaises(ScreenError):
            screen.click("c2", 10, 10)
        run.assert_not_called()

    def test_a_click_moves_and_presses(self):
        desk = FakeDesk()
        screen = Screen(desk)
        screen.captures["c1"] = Capture("c1", "monitor", (-1920, 0), 0.5, (960, 540), desk.snapshot())
        with patch("torvis.pantalla.run") as run, patch("torvis.pantalla.time.sleep"):
            result = screen.click("c1", 100, 50, "derecho")
        self.assertEqual(result["pantalla"], [-1720, 100])
        self.assertEqual(run.call_args_list[-1].args[0], ["ydotool", "click", "0xC1"])


class AfterTests(unittest.TestCase):
    """Una acción devuelve la pantalla como quedó, y varias seguidas se paran si algo no cuadra."""

    def setUp(self):
        from PIL import Image
        self.desk = FakeDesk()
        self.screen = Screen(self.desk)
        self.image = Image.new("RGB", (1920, 1080), "white")
        self.ran, self.shots = [], 0
        for target, value in (("SETTLE_STEP", 0), ("SETTLE_PATIENCE", 0), ("grim", self.grim), ("run", self.run_)):
            patcher = patch("torvis.pantalla." + target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def grim(self, geometry=None, output=None):
        self.shots += 1
        if geometry:
            x, y, w, h = geometry
            return self.image.crop((x, y, x + w, y + h))
        return self.image.copy()

    def run_(self, argv, data=None, timeout=10):
        self.ran.append((argv[0], argv[1], data))
        if argv[:2] == ["ydotool", "click"]:
            self.clicked()
        return b""

    def clicked(self):
        """Lo que pasa en la pantalla al hacer clic."""

    def paint(self, box, color="black"):
        self.image.paste(color, box)

    def look(self):
        return self.screen.look()[1]["captura"]

    def did(self):
        return [name if name == "wtype" else "clic" for name, sub, _ in self.ran if name == "wtype" or sub == "click"]

    def test_a_click_returns_the_screen_as_it_ended(self):
        from torvis import pantalla_mcp
        self.clicked = lambda: self.paint((100, 100, 500, 400))
        turn = type("Free", (), {"take": lambda self: True})()
        server = pantalla_mcp.build(screen=self.screen, turn=turn)
        seen = self.look()
        image, text = asyncio.run(server.call_tool("clic", {"captura": seen, "x": 5, "y": 5, "que": "Abrir"}))
        self.assertEqual(image["type"], "image")
        result = json.loads(text.text)
        self.assertTrue(result["hecho"])
        self.assertNotIn("cambio", result["ahora"])
        # La captura nueva sirve para el siguiente clic, sin mirar otra vez.
        self.screen.click(result["ahora"]["captura"], 5, 5)
        only = asyncio.run(server.call_tool("clic", {"captura": result["ahora"]["captura"], "x": 5, "y": 5,
                                                     "que": "Abrir", "ver": False}))
        self.assertEqual(len(only), 1)

    def read_app(self, *items, ident=7, **asked):
        """leer_app con una ventana del escritorio de prueba que enseña esos elementos."""
        from torvis import apps_windows, pantalla_mcp
        worker = type("Worker", (), {"ask": lambda self, request, timeout=None: {
            "lectura": "L1", "elementos": list(items), "fijo": True}})()
        server = pantalla_mcp.build(screen=self.screen, apps=apps_windows.Apps(self.desk, worker))
        self.shots = 0
        *image, text = asyncio.run(server.call_tool("leer_app", {"ventana": str(ident), **asked}))
        return image, json.loads(text.text)

    def test_an_app_that_shows_no_buttons_returns_its_picture(self):
        self.desk._windows[0].update(app_id="discord", title="Grupo")
        image, result = self.read_app()
        self.assertEqual(image[0]["type"], "image")
        self.assertIn("no hagas otra", result["nota"])
        self.assertIn("Grupo", result["ahora"]["ventana"])
        self.screen.click(result["ahora"]["captura"], 5, 5)     # sirve para el siguiente clic

    def test_an_app_behind_on_another_monitor_shows_that_monitor(self):
        image, result = self.read_app(ident=9)
        self.assertEqual(len(image), 1)
        self.assertEqual(result["ahora"]["zona"], "monitor")
        self.assertIn("enfócala", result["ahora"]["ventana"])
        self.assertNotIn("no hagas otra", result["nota"], "puede estar fuera de la vista")
        self.assertEqual(self.screen.captures[result["ahora"]["captura"]].origin, (-1920, 0))

    def test_no_picture_when_it_is_not_needed_or_not_allowed(self):
        button = {"i": 1, "t": "Button", "n": "Abrir"}
        self.assertEqual((self.read_app(button, ident=9)[0], self.shots), ([], 0), "enseña sus botones")
        self.assertEqual((self.read_app(button, ident=9, buscar="zzz")[0], self.shots), ([], 0), "solo no coincide")
        self.assertEqual((self.read_app()[0], self.shots), ([], 0), "un navegador: su página se lee mejor")
        self.desk._windows[1]["workspace_id"] = 3
        self.assertEqual((self.read_app(ident=9)[0], self.shots), ([], 0), "no está a la vista")
        self.desk._windows[1]["workspace_id"] = 2
        self.desk._windows.append({"id": 11, "app_id": "keepassxc", "title": "Claves", "workspace_id": 2})
        image, result = self.read_app(ident=9)
        self.assertEqual((image, self.shots), ([], 0), "hay claves a la vista")
        self.assertIn("no describe", result["nota"])
        self.assertIn("contraseñas", self.read_app(ident=11)[1]["error"])

    def test_it_says_when_nothing_seems_to_change(self):
        seen = self.look()
        _, result = self.screen.after(self.screen.click(seen, 5, 5), seen, 5, 5)
        self.assertIn("No parece", result["ahora"]["cambio"])

    def test_it_waits_until_the_screen_is_still_but_not_for_ever(self):
        frames = iter(range(1, 4))

        def moving(geometry=None, output=None):
            self.paint((0, 0, 100 * next(frames, 3), 200))
            return self.grim(geometry, output)
        with patch("torvis.pantalla.grim", moving):
            self.screen.after({"hecho": True})
        self.assertEqual(self.shots, 4, "tres imágenes distintas y una igual a la última")
        always = iter(range(10 ** 6))

        def video(geometry=None, output=None):
            self.paint((0, 0, 500, 500), "red" if next(always) % 2 else "blue")
            return self.grim(geometry, output)
        with patch("torvis.pantalla.grim", video), patch("torvis.pantalla.SETTLE_MAX", 0.1):
            data, _ = self.screen.after({"hecho": True})
        self.assertTrue(data)

    def test_a_password_dialog_after_the_action_is_not_shown(self):
        seen = self.look()
        self.clicked = lambda: self.desk._layers.append({"namespace": "polkit", "output": "DP-3"})
        data, result = self.screen.after(self.screen.click(seen, 5, 5), seen, 5, 5)
        self.assertIsNone(data)
        self.assertTrue(result["hecho"])
        self.assertIn("contraseña", result["sin_ver"])

    def test_only_the_last_images_stay_in_memory(self):
        for _ in range(5):
            self.look()
        self.assertEqual(sum(c.image is not None for c in self.screen.captures.values()), pantalla.VIEWS)

    def test_several_actions_in_one_go(self):
        result, point = self.screen.sequence([FIELD, SEARCH], self.look())
        self.assertEqual((result, point), ({"hecho": ["clic", "escribir"]}, (400, 60)))
        self.assertEqual(self.did(), ["clic", "wtype", "wtype"])
        self.assertEqual(self.ran[-2][2], b"gatos")

    def test_it_stops_if_another_window_comes_to_the_front(self):
        def popup():
            self.desk._windows.append({"id": 50, "app_id": "aviso", "title": "¿Seguro?", "workspace_id": 1})
            self.desk.focused = 50
        self.clicked = popup
        result, _ = self.screen.sequence([FIELD, SEARCH], self.look())
        self.assertEqual((result["hecho"], result["parado_en"]), (["clic"], 2))
        self.assertEqual(self.did(), ["clic"], "no teclea en una ventana que nadie ha visto")

    def test_a_click_may_move_to_a_window_that_was_there(self):
        self.clicked = lambda: setattr(self.desk, "focused", 9)
        self.assertEqual(self.screen.sequence([FIELD, SEARCH], self.look())[0]["hecho"], ["clic", "escribir"])
        # Pero no a la de Torvis ni a una de claves.
        for app in ("torvis", "org.keepassxc.KeePassXC"):
            self.desk.focused, self.desk._windows[1]["app_id"] = 7, "Alacritty"
            seen = self.look()
            self.ran.clear()

            def clicked(app=app):
                self.desk._windows[1]["app_id"], self.desk.focused = app, 9
            self.clicked = clicked
            self.assertEqual(self.screen.sequence([FIELD, SEARCH], seen)[0]["hecho"], ["clic"], app)
            self.assertNotIn("wtype", self.did())

    def test_a_second_click_needs_the_same_thing_there(self):
        second = {"accion": "clic", "x": 800, "y": 500, "que": "Descargas"}
        self.assertEqual(self.screen.sequence([FIELD, second], self.look())[0]["hecho"], ["clic", "clic"])
        self.ran.clear()
        self.clicked = lambda: self.paint((1000, 600, 1500, 900))     # un menú justo encima
        result, _ = self.screen.sequence([FIELD, second], self.look())
        self.assertEqual((result["hecho"], self.did()), (["clic"], ["clic"]))
        self.assertIn("ya no se ve", result["motivo"])

    def test_the_connector_refuses_what_the_policy_refuses(self):
        seen = self.look()
        for steps in ([FIELD, {**FIELD, "que": "Enviar"}], [SEARCH, FIELD], [FIELD]):
            with self.assertRaises(ScreenError):
                self.screen.sequence(steps, seen)
        with self.assertRaises(ScreenError):
            self.screen.sequence([FIELD, SEARCH])
        self.assertEqual(self.ran, [])


class ChainPolicyTests(unittest.TestCase):
    """Cada paso de varias_acciones se juzga como si fuera solo."""

    def decide(self, *steps, mode="manual"):
        from torvis import hook
        return hook.decide(CHAIN, {"captura": "c1", "pasos": list(steps)}, mode)[0]

    def test_calm_steps_pass_and_enter_asks(self):
        calm = {"accion": "escribir", "texto": "gatos"}
        down = {"accion": "desplazar", "cantidad": 3}
        self.assertEqual(self.decide(FIELD, calm, down), "allow")
        self.assertEqual(self.decide(FIELD, SEARCH), "ask")
        self.assertEqual(self.decide(FIELD, {"accion": "pulsar_teclas", "teclas": "tab enter"}), "ask")
        self.assertEqual(self.decide(FIELD, {"accion": "escribir", "texto": "a\nb"}), "ask")
        self.assertEqual(self.decide(FIELD, SEARCH, mode="auto"), "engine")

    def test_what_sends_deletes_or_closes_goes_alone(self):
        for step in ({**FIELD, "que": "Enviar"}, {**FIELD, "que": "Eliminar cuenta"}, {**FIELD, "que": " "},
                     {"accion": "pulsar_teclas", "teclas": "supr"}, {"accion": "pulsar_teclas", "teclas": "alt+f4"},
                     {"accion": "pulsar_teclas", "teclas": "ctrl+enter"},
                     {"accion": "escribir", "texto": "aB3$xK9!mQ2z"}):
            for mode in ("manual", "auto"):
                self.assertEqual(self.decide(FIELD, step, mode=mode), "deny", step)
        self.assertEqual(self.decide(SEARCH, FIELD), "deny", "tras Enter hay que mirar")

    def test_nothing_malformed_gets_through(self):
        for step in ({**FIELD, "destructivo": True}, {**FIELD, "x": "400"}, {**SEARCH, "intro": "true"},
                     {**SEARCH, "intro": 1}, {"accion": "borrar"}, {"accion": ["clic"]}, {}, "clic", None,
                     {"accion": "clic", "x": 1, "y": True, "que": "a"}, {"accion": "desplazar", "x": 3}):
            self.assertEqual(self.decide(FIELD, step), "deny", step)
        self.assertEqual(self.decide(FIELD), "deny")
        self.assertEqual(self.decide(*[FIELD] * (policy.CHAIN_MAX + 1)), "deny")

    def test_the_question_tells_every_step(self):
        title, detail = policy.describe(CHAIN, {"pasos": [FIELD, SEARCH]})
        self.assertEqual(title, "Hacer 2 acciones seguidas y pulsar Enter")
        self.assertIn("el buscador", detail)
        self.assertIn("«gatos» y pulsar Enter", detail)

    def test_enter_as_text_counts_as_enter(self):
        """El conector entiende «true» entre comillas: el portero también tiene que verlo."""
        from torvis import hook
        for value in (True, "true", "True", 1):
            self.assertEqual(hook.decide(TYPE, {"texto": "hola", "intro": value})[0], "ask", value)
            self.assertEqual(hook.decide(CLICK, {"que": "ok", "destructivo": value})[0], "ask", value)
        for value in (False, None):
            self.assertEqual(hook.decide(TYPE, {"texto": "hola", "intro": value})[0], "allow")


class KeyTests(unittest.TestCase):
    def test_combinations_become_wtype_arguments(self):
        self.assertEqual(pantalla.wtype_combo(*pantalla.parse_combo("ctrl+shift+t")),
                         ["-M", "ctrl", "-M", "shift", "-k", "t", "-m", "shift", "-m", "ctrl"])
        self.assertEqual(pantalla.parse_combo("enter"), ([], "Return"))
        self.assertEqual(pantalla.parse_combo("F5"), ([], "F5"))
        self.assertEqual(pantalla.key_sequence("tab, tab ctrl + l"),
                         [([], "Tab"), ([], "Tab"), (["ctrl"], "l")])

    def test_unknown_keys_and_option_lookalikes_are_refused(self):
        for text in ("hiper+a", "ctrl+--help", "-k", "tecla"):
            with self.assertRaises(ScreenError):
                pantalla.parse_combo(text)
        with self.assertRaises(ScreenError):
            pantalla.key_sequence(" ".join(["tab"] * (pantalla.MAX_KEYS + 1)))

    def test_window_actions_validate_their_target(self):
        desk = FakeDesk()
        screen = Screen(desk)
        screen.windows_action("a_escritorio", 9, "3")
        screen.windows_action("a_monitor", None, "HDMI-A-1")
        self.assertEqual(desk.actions, [("move-window-to-workspace", "--window-id", "9", "3"),
                                        ("move-window-to-monitor", "HDMI-A-1")])
        for accion, ident, destino in (("a_escritorio", 9, "--focus"), ("a_monitor", None, "X"),
                                       ("enfocar", 404, None), ("cerrar", 9, None)):
            with self.assertRaises(ScreenError):
                screen.windows_action(accion, ident, destino)


class OcrTests(unittest.TestCase):
    def test_words_are_grouped_into_clickable_lines(self):
        header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
        rows = ["5\t1\t1\t1\t1\t1\t10\t20\t40\t10\t95\tGuardar",
                "5\t1\t1\t1\t1\t2\t60\t20\t50\t12\t90\tcambios",
                "5\t1\t2\t1\t1\t1\t10\t80\t30\t10\t10\truido",
                "5\t1\t2\t1\t2\t1\t10\t100\t30\t10\t96\tEnviar"]
        lines = pantalla.ocr_lines("\n".join([header, *rows]))
        self.assertEqual([line["texto"] for line in lines], ["Guardar cambios", "Enviar"])
        self.assertEqual((lines[0]["x"], lines[0]["y"]), (60, 26))


class ServerTests(unittest.TestCase):
    def tools(self, **kwargs):
        from torvis import pantalla_mcp
        server = pantalla_mcp.build(screen=Screen(FakeDesk()), **kwargs)
        return {tool.name for tool in asyncio.run(server.list_tools())}

    def test_without_control_only_looking_tools_exist(self):
        # Las aplicaciones por sus botones (test_apps_windows y test_apps_linux).
        buttons = sistema.WINDOWS or apps_linux.available()
        look, control = ({"leer_app"}, {"usar_app"}) if buttons else (set(), set())
        self.assertEqual(self.tools(control=False), {"ver_escritorio", "capturar_pantalla", "leer_pantalla"} | look)
        self.assertEqual(self.tools(), {"ver_escritorio", "capturar_pantalla", "leer_pantalla", "ventanas",
                                        "desplazar", "clic", "escribir", "pulsar_teclas",
                                        "varias_acciones"} | look | control)



class TurnTests(unittest.TestCase):
    """Con tareas en segundo plano, la pantalla se controla por turnos."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "turno")
        self.now = [1000.0]
        self.living = {1, 2}

    def turn(self, pid, meanwhile=None):
        from torvis.pantalla_mcp import Turn

        def sleep(seconds):
            self.now[0] += seconds
            if meanwhile:
                meanwhile()   # lo que hace la otra tarea mientras se espera
        return Turn(self.path, pid=pid, clock=lambda: self.now[0], sleep=sleep, alive=self.living.__contains__)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_the_other_waits_until_the_screen_is_free(self):
        first, second = self.turn(1), self.turn(2)
        self.assertTrue(first.take())
        self.assertTrue(first.take(), "quien tiene el turno sigue")
        start = self.now[0]
        self.assertTrue(second.take())
        self.assertGreaterEqual(self.now[0] - start, first.HOLD, "solo tras una pausa de la primera")
        self.assertEqual(oct(Path(self.path).stat().st_mode & 0o777), "0o600")

    def test_a_task_that_keeps_using_the_screen_keeps_it(self):
        first = self.turn(1)
        second = self.turn(2, meanwhile=first.take)
        first.take()
        self.assertFalse(second.take(), "espera un rato y desiste: la primera no la suelta")

    def test_a_finished_task_leaves_the_screen_free(self):
        first, second = self.turn(1), self.turn(2)
        first.take()
        self.living.discard(1)
        self.assertTrue(second.take())

    def test_a_busy_screen_is_an_error_for_the_model(self):
        from torvis import pantalla_mcp

        class Busy:
            def take(self):
                return False

        server = pantalla_mcp.build(screen=Screen(FakeDesk()), turn=Busy())
        result = asyncio.run(server.call_tool("pulsar_teclas", {"teclas": "ctrl+l"}))
        self.assertIn("otra tarea de Torvis", json.dumps(result, default=str, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
