"""Conector de pantalla: permisos, privacidad, coordenadas, teclas y OCR."""
import asyncio
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import pantalla, policy
from torvis.agent import Agent
from torvis.pantalla import Capture, Output, Screen, ScreenError

LOOK = "mcp__torvis-pantalla__capturar_pantalla"
READ = "mcp__torvis-pantalla__leer_pantalla"
TYPE = "mcp__torvis-pantalla__escribir"
KEYS = "mcp__torvis-pantalla__pulsar_teclas"
CLICK = "mcp__torvis-pantalla__clic"

# La disposición del equipo de desarrollo: HDMI a la izquierda de DP-3.
LAYOUT = [Output("DP-3", 0, 0, 1920, 1080), Output("HDMI-A-1", -1920, 0, 1920, 1080)]


class FakeDesk:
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

    visible_windows = pantalla.Niri.visible_windows
    snapshot = pantalla.Niri.snapshot


class PolicyTests(unittest.TestCase):
    def test_looking_is_only_free_when_the_user_asked_for_it(self):
        for text in ("¿Qué ves en la pantalla?", "mira esto", "lee lo que dice la ventana",
                     "haz clic en Enviar", "Fíjate en el error"):
            self.assertTrue(policy.vision_requested(text), text)
        for text in ("pon música", "lee mis correos", "qué tengo mañana", "abre el navegador", ""):
            self.assertFalse(policy.vision_requested(text), text)

    def test_screen_tools_never_go_to_the_classifier(self):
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

    def test_descriptions_say_what_will_happen(self):
        self.assertEqual(policy.describe(LOOK, {})[0], "Mirar tu pantalla")
        self.assertIn("monitor HDMI-A-1", policy.describe(LOOK, {"monitor": "HDMI-A-1"})[1])
        self.assertEqual(policy.describe(TYPE, {"texto": "hola", "intro": True}),
                         ("Escribir en la ventana enfocada", "«hola» y pulsar Enter"))
        title, detail = policy.describe(CLICK, {"que": "Enviar", "destructivo": True})
        self.assertEqual(title, "Hacer clic")
        self.assertIn("Puede enviar, borrar o pagar", detail)
        self.assertEqual(policy.describe(CLICK, {"que": "x", "doble": True})[0], "Doble clic")


class HookTests(unittest.TestCase):
    def hook(self, directory, tool, *extra):
        return subprocess.Popen([sys.executable, "-m", "torvis.hook", directory, "auto", "zen", "", "", *extra],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True), tool

    def ask(self, directory, tool, *extra):
        process, _ = self.hook(directory, tool, *extra)
        process.stdin.write(json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {}}))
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
        return out["hookSpecificOutput"]["permissionDecision"], len(requests)

    def test_looking_without_being_asked_needs_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.ask(directory, LOOK), ("deny", 1))

    def test_looking_when_asked_does_not_ask_again(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.ask(directory, LOOK, "ver"), ("allow", 0))
            self.assertEqual(self.ask(directory, READ, "ver"), ("allow", 0))

    def test_the_look_flag_does_not_cover_typing_or_clicking(self):
        for tool in (TYPE, CLICK, KEYS):
            with tempfile.TemporaryDirectory() as directory:
                self.assertEqual(self.ask(directory, tool, "ver"), ("deny", 1))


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

    def test_the_order_decides_the_look_flag_of_the_hook(self):
        with patch("torvis.agent.pantalla.available", return_value=True):
            agent = Agent("claude", self.root, self.root / "s")
        launched = []

        def capture(command, **kwargs):
            launched.append(command)
            raise OSError("sin motor en las pruebas")
        for order in ("¿qué ves en mi pantalla?", "pon música"):
            with patch("torvis.agent.subprocess.Popen", side_effect=capture):
                try:
                    agent.run(order, lambda *a: False, progress=lambda *a: None)
                except Exception:
                    pass
        hooks = [json.loads(c[c.index("--settings") + 1])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
                 for c in launched]
        self.assertTrue(hooks[0].endswith(" ver"))
        self.assertTrue(hooks[1].endswith(" ''"))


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
                Screen(desk, workdir=Path("/nonexistent")).type_text("hola")
            run.assert_not_called()

    def test_it_does_not_type_something_that_looks_like_a_key(self):
        for secret in ("Tr0ub4dor&3x", "hunter2!Abc", "sk-AbC123xyz"):
            self.assertTrue(pantalla.looks_secret(secret), secret)
        for text in ("hola mundo", "https://ejemplo.com/Pagina1", "usuario@correo.com", "~/Documentos/Tarea1",
                     "ab", "informe2026"):
            self.assertFalse(pantalla.looks_secret(text), text)
        with patch("torvis.pantalla.run") as run, self.assertRaises(ScreenError):
            Screen(FakeDesk(), workdir=Path("/nonexistent")).type_text("Tr0ub4dor&3x")
        run.assert_not_called()

    def test_sensitive_titles_are_hidden_from_the_model(self):
        desk = FakeDesk(windows=[{"id": 3, "app_id": "com.bitwarden.desktop", "title": "Mis claves",
                                  "workspace_id": 1}])
        state = Screen(desk, workdir=Path("/nonexistent")).describe()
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
        with self.assertRaises(ScreenError):
            Capture("c2", "ventana", (0, 0), 1, (100, 100), None).to_global(5, 5)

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
        screen = Screen(desk, workdir=Path("/nonexistent"))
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
        screen = Screen(desk, workdir=Path("/nonexistent"))
        screen.captures["c1"] = Capture("c1", "monitor", (-1920, 0), 0.5, (960, 540), desk.snapshot())
        with patch("torvis.pantalla.run") as run, patch("torvis.pantalla.time.sleep"):
            result = screen.click("c1", 100, 50, "derecho")
        self.assertEqual(result["pantalla"], [-1720, 100])
        self.assertEqual(run.call_args_list[-1].args[0], ["ydotool", "click", "0xC1"])


class KeyTests(unittest.TestCase):
    def test_combinations_become_wtype_arguments(self):
        self.assertEqual(pantalla.key_combo("ctrl+shift+t"),
                         ["-M", "ctrl", "-M", "shift", "-k", "t", "-m", "shift", "-m", "ctrl"])
        self.assertEqual(pantalla.key_combo("enter"), ["-k", "Return"])
        self.assertEqual(pantalla.key_combo("F5"), ["-k", "F5"])
        self.assertEqual(pantalla.key_sequence("tab, tab ctrl + l"),
                         [["-k", "Tab"], ["-k", "Tab"], ["-M", "ctrl", "-k", "l", "-m", "ctrl"]])

    def test_unknown_keys_and_option_lookalikes_are_refused(self):
        for text in ("hiper+a", "ctrl+--help", "-k", "tecla"):
            with self.assertRaises(ScreenError):
                pantalla.key_combo(text)
        with self.assertRaises(ScreenError):
            pantalla.key_sequence(" ".join(["tab"] * (pantalla.MAX_KEYS + 1)))

    def test_window_actions_validate_their_target(self):
        desk = FakeDesk()
        screen = Screen(desk, workdir=Path("/nonexistent"))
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
        server = pantalla_mcp.build(screen=Screen(FakeDesk(), workdir=Path("/nonexistent")), **kwargs)
        return {tool.name for tool in asyncio.run(server.list_tools())}

    def test_without_control_only_looking_tools_exist(self):
        self.assertEqual(self.tools(control=False), {"ver_escritorio", "capturar_pantalla", "leer_pantalla"})
        self.assertEqual(self.tools(), {"ver_escritorio", "capturar_pantalla", "leer_pantalla", "ventanas",
                                        "desplazar", "clic", "escribir", "pulsar_teclas"})


if __name__ == "__main__":
    unittest.main()
