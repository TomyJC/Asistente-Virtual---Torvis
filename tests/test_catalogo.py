"""Catálogo de conectores: perfiles, hook, arranque y configuración."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from torvis import catalogo, config, lanzador, sistema
from torvis.agent import Agent
from torvis.policy import describe

FIXTURES = Path(__file__).parent / "fixtures" / "catalogo"
# Las herramientas de cada versión fijada, tal como las registra el servidor
# (workspace-mcp con --tool-tier complete; spotify-mcp-server desde su código).
TOOL_LISTS = {
    "google": FIXTURES / "google-workspace-mcp-2.5.0.json",
    "spotify": FIXTURES / "spotify-mcp-server-8c772fe.json",
}
HOOK = [sys.executable, "-m", "torvis.hook"]
# Caracteres del prompt de Torvis con todo activo (unos 3 por token).
PROMPT_BUDGET = 10_500   # 9 700 el 17 de noviembre de 2026
# En Windows el prompt suma la herramienta torvis-escritorio (abrir apps): ~150 caracteres más.
PROMPT_BUDGET_WINDOWS = PROMPT_BUDGET + 300


class ProfileTests(unittest.TestCase):
    def test_every_pinned_tool_is_classified_and_nothing_else(self):
        """Al subir la versión de un paquete hay que regenerar su lista y
        clasificar lo nuevo: sin clasificar, se preguntaría siempre."""
        self.assertEqual(set(TOOL_LISTS), set(catalogo.PAQUETES))
        for identifier, path in TOOL_LISTS.items():
            package = catalogo.PAQUETES[identifier]
            tools = set(json.loads(path.read_text("utf-8")))
            profile = package.auto | package.preguntar | package.siempre | package.nunca
            with self.subTest(identifier):
                self.assertEqual(tools - profile, set(), "sin clasificar")
                self.assertEqual(profile - tools, set(), "no existen en la versión fijada")

    def test_groups_do_not_overlap(self):
        for package in catalogo.PAQUETES.values():
            groups = [getattr(package, name) for name in catalogo.GROUPS]
            self.assertEqual(sum(map(len, groups)), len(set().union(*groups)), package.id)

    def test_sending_and_sharing_are_never_automatic(self):
        google = catalogo.GOOGLE
        self.assertEqual(google.grupo("send_gmail_message"), "siempre")
        self.assertEqual(google.grupo("manage_gmail_filter"), "siempre")
        self.assertEqual(google.grupo("manage_drive_access"), "nunca")
        self.assertEqual(google.grupo("set_drive_file_permissions"), "nunca")
        self.assertEqual(catalogo.SPOTIFY.grupo("unfollowPlaylist"), "siempre")
        self.assertEqual(catalogo.SPOTIFY.grupo("skipToNext"), "auto")

    def test_an_unknown_tool_asks_always(self):
        self.assertEqual(catalogo.GOOGLE.grupo("nueva_herramienta"), "siempre")

    def test_only_active_known_packages_count(self):
        self.assertEqual(catalogo.activos("google,inventado,,spotify"), {"google", "spotify"})
        self.assertIsNone(catalogo.grupo("mcp__cat-google__search_gmail_messages", {"spotify"}))
        self.assertIsNone(catalogo.grupo("mcp__ext-google__search_gmail_messages", {"google"}))
        self.assertEqual(catalogo.grupo("mcp__cat-google__search_gmail_messages", {"google"}), "auto")

    def test_google_levels(self):
        reading = catalogo.GOOGLE.argumentos()
        self.assertIn("gmail:readonly", reading)
        self.assertNotIn("gmail:send", reading)
        self.assertIn("--disabled-tools", reading)
        self.assertIn("manage_drive_access", reading)
        self.assertIn("gmail:send", catalogo.GOOGLE.argumentos("enviar"))
        with self.assertRaises(ValueError):
            catalogo.GOOGLE.argumentos("todo")

    def test_describe_names_the_package(self):
        title, detail = describe("mcp__cat-google__send_gmail_message", {"to": "ana@x.com"})
        self.assertEqual(title, "Google: send_gmail_message")
        self.assertIn("ana@x.com", detail)


class HookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def args(self, mode, packages="google"):
        return HOOK + [self.directory, mode, "", "", "", packages]

    def run_hook(self, tool, mode, packages="google"):
        result = subprocess.run(self.args(mode, packages), capture_output=True, text=True, input=json.dumps(
            {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"x": 1}}))
        return json.loads(result.stdout)

    @staticmethod
    def decision(verdict):
        return verdict["hookSpecificOutput"]["permissionDecision"]

    def test_reads_pass_in_both_modes(self):
        for mode in ("auto", "manual"):
            self.assertEqual(self.decision(self.run_hook("mcp__cat-google__search_gmail_messages", mode)), "allow")

    def test_never_is_denied(self):
        for mode in ("auto", "manual"):
            self.assertEqual(self.decision(self.run_hook("mcp__cat-google__manage_drive_access", mode)), "deny")

    def test_an_inactive_package_is_denied(self):
        verdict = self.run_hook("mcp__cat-google__search_gmail_messages", "auto", packages="spotify")
        self.assertEqual(self.decision(verdict), "deny")

    def test_ask_group_goes_to_the_classifier_in_auto(self):
        self.assertEqual(self.run_hook("mcp__cat-google__draft_gmail_message", "auto"), {})
        self.assertFalse(list(Path(self.directory).glob("*.request")))

    def test_always_group_asks_even_in_auto(self):
        process = subprocess.Popen(self.args("auto"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True)
        try:
            process.stdin.write(json.dumps({"hook_event_name": "PreToolUse",
                                            "tool_name": "mcp__cat-google__send_gmail_message",
                                            "tool_input": {"to": "ana@x.com"}}))
            process.stdin.close()
            deadline = time.monotonic() + 30
            while not list(Path(self.directory).glob("*.request")) and time.monotonic() < deadline:
                time.sleep(0.05)
            requests = list(Path(self.directory).glob("*.request"))
            self.assertEqual(len(requests), 1)
            requests[0].with_suffix(".response").write_text(json.dumps({"approved": False}))
            verdict = json.loads(process.stdout.read())
            self.assertEqual(self.decision(verdict), "deny")
        finally:
            process.kill()
            process.wait()
            process.stdout.close()


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.environ = {"PATH": str(self.bin), "HOME": str(self.root), "XDG_DATA_HOME": str(self.root / "data")}

    def tearDown(self):
        self.temp.cleanup()

    def install(self, name, folder=None):
        path = (folder or self.bin) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    @unittest.skipIf(sistema.WINDOWS, "Requiere uvx en el PATH (el instalador de Windows debe dejarlo)")
    def test_google_runs_the_pinned_version(self):
        uvx = self.install("uvx")
        command, _ = lanzador.catalog("google", "enviar", self.environ)
        self.assertEqual(command[:2], [str(uvx), "workspace-mcp@2.5.0"])
        self.assertIn("gmail:send", command)

    def test_a_missing_requirement_is_explained(self):
        with self.assertRaisesRegex(ValueError, "uvx"):
            lanzador.catalog("google", None, self.environ)

    def test_spotify_needs_its_server_and_a_recent_node(self):
        from torvis import instalar
        with self.assertRaisesRegex(ValueError, "--conectar spotify"):
            lanzador.catalog("spotify", None, self.environ)
        entry = self.root / "data/torvis/paquetes/spotify" / catalogo.SPOTIFY.origen.commit / "build/index.js"
        entry.parent.mkdir(parents=True)
        entry.write_text("", encoding="utf-8")
        with mock.patch.object(instalar, "find_node", return_value=None), \
                self.assertRaisesRegex(ValueError, "Node.js 26.8.1"):
            lanzador.catalog("spotify", None, self.environ)
        with mock.patch.object(instalar, "find_node", return_value="/opt/node"):
            command, _ = lanzador.catalog("spotify", None, self.environ)
        self.assertEqual(command, ["/opt/node", str(entry)])

    def test_unknown_package_and_bad_arguments(self):
        with self.assertRaises(ValueError):
            lanzador.catalog("inventado", None, self.environ)
        result = subprocess.run([sys.executable, "-m", "torvis.lanzador", "--catalogo"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Uso", result.stderr)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cli = self.root / "claude"
        self.cli.write_text("#!/bin/sh\n", encoding="utf-8")
        self.cli.chmod(0o700)

    def tearDown(self):
        self.temp.cleanup()

    @unittest.skipIf(sistema.WINDOWS, "Claude en Windows no tiene herramientas (ClaudeEngine.tools)")
    def test_active_packages_reach_the_engine(self):
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google", "inventado"],
                      catalog_levels={"google": "borradores"})
        self.assertEqual(agent.unknown_catalog, ["inventado"])
        servers = json.loads(agent.mcp_config())["mcpServers"]
        self.assertEqual(servers["cat-google"]["args"],
                         ["-m", "torvis.lanzador", "--catalogo", "google", "--nivel", "borradores"])
        self.assertNotIn("alwaysLoad", servers["cat-google"])
        self.assertIn("ToolSearch", agent.engine.tools())
        self.assertEqual(agent.engine.env().get("ENABLE_TOOL_SEARCH"), "true")
        self.assertIn(catalogo.GOOGLE.instrucciones, agent.system_prompt())

    def test_without_packages_nothing_changes(self):
        agent = Agent(self.cli, self.root, self.root / "state", recall=False, admin=False)
        self.assertFalse(any(name.startswith("cat-") for name in json.loads(agent.mcp_config())["mcpServers"]))
        self.assertNotIn("ToolSearch", agent.engine.tools())
        self.assertNotIn("catálogo", agent.system_prompt())


class BudgetTests(unittest.TestCase):
    """El presupuesto de una orden simple: lo que va siempre al modelo. Si una
    de estas pruebas falla, mide antes de subir el límite (ver ALWAYS_LOADED)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cli = self.root / "claude"
        self.cli.write_text("#!/bin/sh\n", encoding="utf-8")
        self.cli.chmod(0o700)

    def tearDown(self):
        self.temp.cleanup()

    def test_only_music_screen_and_browser_load_always(self):
        from torvis.agent import ALWAYS_LOADED
        # torvis-escritorio solo existe en Windows (escritorio_mcp.py): una herramienta.
        expected = {"torvis-multimedia", "torvis-pantalla", "torvis-navegador"}
        if sistema.WINDOWS:
            expected.add("torvis-escritorio")
        self.assertEqual(ALWAYS_LOADED, expected)
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google"])
        for name, server in agent.servers().items():
            self.assertEqual(server.get("alwaysLoad"), True if name in ALWAYS_LOADED else None, name)
        # En Windows el motor Claude no tiene herramientas (motores/claude.py): nada que cargar bajo demanda.
        self.assertEqual(agent.engine.on_demand(), not sistema.WINDOWS)

    def test_the_prompt_does_not_grow_unnoticed(self):
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google", "spotify"])
        agent.moodle_url = "https://moodle.ejemplo.edu"
        agent.media = agent.screen = agent.screen_control = agent.browser_tab = True
        agent.connectors = {"github": {"type": "stdio"}}
        budget = PROMPT_BUDGET_WINDOWS if sistema.WINDOWS else PROMPT_BUDGET
        self.assertLess(len(agent.system_prompt()), budget)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config.toml"

    def tearDown(self):
        self.temp.cleanup()

    def resolve(self, text):
        self.path.write_text(text, encoding="utf-8")
        os.chmod(self.path, 0o600)
        return config.resolve(self.path, {})[0]

    def test_packages_and_level_are_read(self):
        values = self.resolve('[catalogo]\nactivos = ["google"]\n[catalogo.google]\nnivel = "enviar"\n')
        self.assertEqual(values["catalog"], ["google"])
        self.assertEqual(values["catalog_google_level"], "enviar")

    def test_defaults(self):
        values = self.resolve("")
        self.assertEqual(values["catalog"], [])
        self.assertEqual(values["catalog_google_level"], "leer")

    def test_an_unknown_level_is_an_error(self):
        with self.assertRaises(config.ConfigError):
            self.resolve('[catalogo.google]\nnivel = "todo"\n')


if __name__ == "__main__":
    unittest.main()


class CalendarEventTests(unittest.TestCase):
    """Crear eventos propios no pregunta en cada uno; invitar y borrar, sí, una vez por orden."""

    TOOL = "mcp__cat-google__manage_event"
    EXAM = {"action": "create", "summary": "Examen de Redes", "start_time": "2026-12-11T15:00:00",
            "end_time": "2026-12-11T18:00:00", "timezone": "America/Lima", "send_updates": "none"}

    def group(self, datos):
        return catalogo.grupo(self.TOOL, {"google"}, datos)

    def test_a_private_event_follows_the_bash_path(self):
        self.assertEqual(self.group(self.EXAM), "preguntar")
        self.assertEqual(self.group({**self.EXAM, "send_updates": None}), "preguntar")
        self.assertEqual(self.group({"action": "update", "event_id": "x", "send_updates": "none"}), "preguntar")

    def test_inviting_notifying_or_deleting_is_still_asked(self):
        for datos in ({**self.EXAM, "attendees": ["ana@ejemplo.org"]},
                      {**self.EXAM, "send_updates": "all"},
                      {**self.EXAM, "add_google_meet": True},
                      {"action": "update", "event_id": "x"},          # sin «none»: avisaría a los invitados
                      {"action": "delete", "event_id": "x"},
                      {"action": "algo-nuevo"},
                      {}):
            with self.subTest(datos=datos):
                self.assertEqual(self.group(datos), "siempre")
        self.assertEqual(catalogo.grupo(self.TOOL, {"google"}), "siempre")   # sin datos

    def test_softening_never_reaches_other_tools(self):
        self.assertEqual(catalogo.grupo("mcp__cat-google__send_gmail_message", {"google"}, self.EXAM), "siempre")

    def test_one_approval_per_action_within_an_order(self):
        asked, granted = [], set()

        def approve(tool, data):
            asked.append(data.get("event_id"))
            return True
        for event in ("a", "b", "c"):
            self.assertTrue(Agent.decide({"tool": self.TOOL, "input": {"action": "delete", "event_id": event}},
                                         approve, granted))
        self.assertEqual(asked, ["a"])
        Agent.decide({"tool": self.TOOL, "input": {"action": "create", "summary": "x"}}, approve, granted)
        self.assertEqual(len(asked), 2, "crear es otra acción: se pregunta aparte")

    def test_a_refusal_is_not_remembered(self):
        asked, granted = [], set()
        for _ in range(2):
            Agent.decide({"tool": self.TOOL, "input": {"action": "delete", "event_id": "a"}},
                         lambda *a: asked.append(1) or False, granted)
        self.assertEqual(len(asked), 2)

    def test_emails_are_still_asked_one_by_one(self):
        asked, granted = [], set()
        for to in ("a@x.org", "b@x.org"):
            Agent.decide({"tool": "mcp__cat-google__send_gmail_message", "input": {"to": to}},
                         lambda *a: asked.append(1) or True, granted)
        self.assertEqual(len(asked), 2)
