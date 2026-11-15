"""Conectores externos: servidores MCP de terceros en [conectores.*]."""
import io
import json
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from torvis import cli, config, credentials, lanzador, policy
from torvis.agent import Agent, external_server

HOOK = [sys.executable, "-m", "torvis.hook"]

GITHUB = """
[conectores.github]
command = "npx"
args = ["-y", "@modelcontextprotocol/server-github"]
env = { LOG_LEVEL = "warn" }
secretos = { GITHUB_PERSONAL_ACCESS_TOKEN = "github" }

[conectores.casa]
url = "https://casa.ejemplo:8123/mcp"
activo = false
"""


class ConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.toml"

    def resolve(self, text):
        self.path.write_text(text)
        self.path.chmod(0o600)
        return config.resolve(self.path, environ={})[0]

    def test_stdio_and_http_connectors_are_read_with_defaults(self):
        connectors = self.resolve('name = "Ana"\n' + GITHUB)["connectors"]
        self.assertEqual(connectors["github"], {
            "type": "stdio", "activo": True, "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-github"],
            "env": {"LOG_LEVEL": "warn"}, "secretos": {"GITHUB_PERSONAL_ACCESS_TOKEN": "github"}})
        self.assertEqual(connectors["casa"], {"type": "http", "activo": False,
                                              "url": "https://casa.ejemplo:8123/mcp"})

    def test_no_connectors_is_an_empty_table(self):
        self.assertEqual(self.resolve('name = "Ana"\n')["connectors"], {})

    def test_invalid_connectors_are_errors(self):
        cases = {
            "nombre con mayúsculas": '[conectores.GitHub]\ncommand = "npx"\n',
            "nombre de Torvis con guion bajo": '[conectores.torvis_correo]\ncommand = "x"\n',
            "clave desconocida": '[conectores.x]\ncommand = "x"\ncomand = "y"\n',
            "sin orden": '[conectores.x]\nargs = ["a"]\n',
            "orden de varias líneas": '[conectores.x]\ncommand = "a\\nb"\n',
            "args que no son textos": '[conectores.x]\ncommand = "x"\nargs = [1]\n',
            "http remoto sin cifrar": '[conectores.x]\nurl = "http://servidor.ejemplo/mcp"\n',
            "http con orden": '[conectores.x]\nurl = "https://a.ejemplo/mcp"\ncommand = "x"\n',
            "tipo desconocido": '[conectores.x]\ntype = "sse"\nurl = "https://a.ejemplo/mcp"\n',
            "secreto mal nombrado": '[conectores.x]\ncommand = "x"\nsecretos = { T = "Mal Nombre" }\n',
            "variable mal nombrada": '[conectores.x]\ncommand = "x"\nenv = { "A-B" = "1" }\n',
            "variable en env y en secretos": '[conectores.x]\ncommand = "x"\nenv = { T = "1" }\n'
                                             'secretos = { T = "t" }\n',
            "activo que no es booleano": '[conectores.x]\ncommand = "x"\nactivo = "sí"\n',
            "conectores sin sección": 'conectores = "github"\n',
        }
        for label, text in cases.items():
            with self.subTest(label), self.assertRaises(config.ConfigError):
                self.resolve(text)

    def test_local_http_is_allowed(self):
        connectors = self.resolve('[conectores.local]\nurl = "http://localhost:3000/mcp"\n')["connectors"]
        self.assertEqual(connectors["local"]["url"], "http://localhost:3000/mcp")

    def test_set_value_keeps_and_validates_connectors(self):
        self.path.write_text('name = "Ana"\n' + GITHUB)
        config.set_value("model", "opus", self.path)
        values = config.resolve(self.path, environ={})[0]
        self.assertEqual(values["model"], "opus")
        self.assertEqual(set(values["connectors"]), {"github", "casa"})
        self.path.write_text('[conectores.MAL]\ncommand = "x"\n')
        with self.assertRaises(config.ConfigError):
            config.set_value("model", "opus", self.path)

    def test_saving_the_azure_key_keeps_the_connectors(self):
        """set_secret reescribe el archivo entero: no puede perder los conectores."""
        entries = {}
        store = Mock()
        store.get_password.side_effect = lambda service, user: entries.get((service, user))
        store.set_password.side_effect = lambda service, user, value: entries.__setitem__((service, user), value)
        self.path.write_text('name = "Ana"\n' + GITHUB)
        with patch("torvis.credentials.backend", return_value=store):
            config.set_value("azure.key", "clave", self.path, from_stdin=True)
            values = config.resolve(self.path, environ={})[0]
        self.assertEqual(values["azure_key"], "clave")
        self.assertEqual(values["connectors"], self.resolve(GITHUB)["connectors"])


class PolicyTests(unittest.TestCase):
    def test_only_active_servers_and_well_formed_tools(self):
        servers = policy.external_servers("github,casa")
        self.assertEqual(policy.external("mcp__ext-github__create_issue", servers), "github")
        self.assertIsNone(policy.external("mcp__ext-notion__search", servers))
        self.assertIsNone(policy.external("mcp__github__create_issue", servers))
        self.assertIsNone(policy.external("mcp__ext-github__a b", servers))
        self.assertIsNone(policy.external(None, servers))

    def test_a_connector_cannot_pose_as_a_torvis_one(self):
        """Un conector externo siempre lleva «ext-»: nunca hereda las
        aprobaciones de los de Torvis."""
        servers = policy.external_servers("torvis-correo")
        self.assertIsNone(policy.external("mcp__torvis-correo__leer_correos", servers))
        self.assertFalse(any(t.startswith("mcp__ext-") for t in policy.ALLOWED | policy.CONNECTOR_OPT_IN))

    def test_malformed_server_names_are_dropped(self):
        self.assertEqual(policy.external_servers("github,,MAL,a b,-x,ok-2"), {"github", "ok-2"})

    def test_external_tools_are_never_automatic(self):
        self.assertFalse(policy.automatic("mcp__ext-github__get_issue", {"numero": 1}))

    def test_describe_names_the_connector_and_summarizes(self):
        title, detail = policy.describe("mcp__ext-github__create_issue",
                                        {"repo": "torvis", "title": "Fallo\nal  abrir", "labels": ["bug"],
                                         "body": "x" * 200, "a": 1, "b": 2})
        self.assertEqual(title, "Conector github: create_issue")
        self.assertIn("repo: torvis", detail)
        self.assertIn("title: Fallo al abrir", detail)
        self.assertIn('labels: ["bug"]', detail)
        self.assertIn("…", detail)
        self.assertIn("y 2 datos más", detail)
        self.assertEqual(policy.describe("mcp__ext-github__x", {})[1], "Sin datos")


class HookTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def call(self, tool, mode="auto", servers="github", event="PreToolUse"):
        return subprocess.Popen(HOOK + [str(self.directory), mode, "", "", servers], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True), json.dumps(
            {"hook_event_name": event, "tool_name": tool, "tool_input": {"repo": "torvis"}})

    def run_hook(self, *args, **kwargs):
        process, payload = self.call(*args, **kwargs)
        return json.loads(process.communicate(payload, timeout=30)[0])

    def test_auto_mode_leaves_external_tools_to_the_classifier(self):
        self.assertEqual(self.run_hook("mcp__ext-github__create_issue"), {})
        self.assertFalse(list(self.directory.glob("*.request")))
        self.assertTrue(list(self.directory.glob("*.event")), "el panel ve la herramienta en curso")

    def test_unknown_or_inactive_servers_are_denied(self):
        for tool, servers in (("mcp__ext-notion__search", "github"), ("mcp__ext-github__x", "")):
            with self.subTest(tool=tool, servers=servers):
                verdict = self.run_hook(tool, servers=servers)
                self.assertEqual(verdict["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_manual_mode_and_permission_requests_ask_the_user(self):
        for mode, event in (("manual", "PreToolUse"), ("auto", "PermissionRequest")):
            with self.subTest(mode=mode, event=event):
                for old in self.directory.iterdir():
                    old.unlink()
                process, payload = self.call("mcp__ext-github__create_issue", mode=mode, event=event)
                process.stdin.write(payload)
                process.stdin.close()
                deadline = time.monotonic() + 20
                while not list(self.directory.glob("*.request")) and time.monotonic() < deadline:
                    time.sleep(0.05)
                request = next(self.directory.glob("*.request"))
                self.assertEqual(json.loads(request.read_text())["tool"], "mcp__ext-github__create_issue")
                request.with_suffix(".response").write_text(json.dumps({"approved": False}))
                verdict = json.loads(process.stdout.read())
                process.wait(timeout=10)
                process.stdout.close()
                decision = verdict["hookSpecificOutput"]
                self.assertEqual(decision.get("permissionDecision") or decision["decision"]["behavior"], "deny")


class AgentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cli = self.root / "fake-claude"
        self.cli.write_text("#!" + sys.executable + "\n" + r'''
import json, pathlib, sys
sys.stdin.read()
pathlib.Path("last-args.json").write_text(json.dumps(sys.argv[1:]))
print(json.dumps({"type": "result", "session_id": "ec273721-2037-4ac7-a35a-a0ced0cfd5fd",
                  "result": "ok", "is_error": False}), flush=True)
''')
        self.cli.chmod(0o700)
        path = self.root / "config.toml"
        path.write_text(GITHUB + '\n[conectores.notas]\ncommand = "notas-mcp"\n')
        self.connectors = config.resolve(path, environ={})[0]["connectors"]

    def agent(self, **kwargs):
        return Agent(self.cli, self.root, self.root / "state", timeout=20, connectors=self.connectors, **kwargs)

    def test_active_connectors_reach_the_engine_without_their_tokens(self):
        servers = json.loads(self.agent().mcp_config())["mcpServers"]
        self.assertNotIn("ext-casa", servers, "un conector apagado no arranca")
        self.assertEqual(servers["ext-notas"], {"command": "notas-mcp", "args": []})
        github = servers["ext-github"]
        self.assertEqual(github["command"], sys.executable)
        self.assertEqual(github["args"], ["-m", "torvis.lanzador", "--secreto", "GITHUB_PERSONAL_ACCESS_TOKEN=github",
                                          "--", "npx", "-y", "@modelcontextprotocol/server-github"])
        self.assertEqual(github["env"], {"LOG_LEVEL": "warn"})

    def test_http_connectors(self):
        self.assertEqual(external_server({"type": "http", "url": "https://a.ejemplo/mcp", "activo": True}),
                         {"type": "http", "url": "https://a.ejemplo/mcp"})

    def test_the_prompt_names_the_connectors(self):
        prompt = self.agent().system_prompt()
        self.assertIn("Conectores externos que instaló el usuario: github, notas.", prompt)
        self.assertNotIn("casa", prompt)
        self.assertNotIn("Conectores externos", Agent(self.cli, self.root, self.root / "state").system_prompt())

    def test_the_hook_receives_the_active_connectors(self):
        self.agent().run("hola", approve=lambda *a: False, progress=lambda *a: None)
        args = json.loads((self.root / "last-args.json").read_text())
        settings = json.loads(args[args.index("--settings") + 1])
        command = shlex.split(settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertEqual(command[-1], "github,notas")


class LauncherTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(lanzador.parse(["--secreto", "TOKEN=github", "--", "npx", "-y", "srv"]),
                         ({"TOKEN": "github"}, ["npx", "-y", "srv"]))
        for argv in ([], ["--", ], ["npx"], ["--secreto", "--", "x"], ["--secreto", "A-B=x", "--", "x"],
                     ["--secreto", "T=Mal", "--", "x"], ["--otra", "x", "--", "x"]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                lanzador.parse(argv)

    def test_tokens_go_only_to_the_server_environment(self):
        with patch("torvis.credentials.read_secret", return_value="ghp_secreto") as read, \
                patch("os.execvpe") as execvpe:
            lanzador.main(["--secreto", "TOKEN=github", "--", "npx", "srv"])
        read.assert_called_once_with("github")
        command, argv, env = execvpe.call_args.args
        self.assertEqual((command, argv), ("npx", ["npx", "srv"]))
        self.assertEqual(env["TOKEN"], "ghp_secreto")

    def test_a_missing_token_fails_without_starting_the_server(self):
        with patch("torvis.credentials.read_secret", side_effect=credentials.CredentialError("falta")), \
                patch("os.execvpe") as execvpe, patch("sys.stderr"), self.assertRaises(SystemExit) as exit_:
            lanzador.main(["--secreto", "TOKEN=github", "--", "npx"])
        self.assertEqual(exit_.exception.code, 1)
        execvpe.assert_not_called()


class SecretTests(unittest.TestCase):
    def setUp(self):
        self.entries = {}
        store = Mock()
        store.get_password.side_effect = lambda service, user: self.entries.get((service, user))
        store.set_password.side_effect = lambda service, user, value: self.entries.__setitem__((service, user), value)
        store.delete_password.side_effect = lambda service, user: self.entries.pop((service, user), None)
        backend = patch("torvis.credentials.backend", return_value=store)
        backend.start()
        self.addCleanup(backend.stop)

    def test_save_read_and_delete(self):
        credentials.save_secret("github", "ghp_x")
        self.assertEqual(self.entries, {(credentials.CONNECTOR_SERVICE, "github"): "ghp_x"})
        self.assertEqual(credentials.read_secret("github"), "ghp_x")
        credentials.delete_secret("github")
        with self.assertRaises(credentials.CredentialError):
            credentials.read_secret("github")

    def test_bad_names_and_empty_values(self):
        for name in ("GitHub", "", "a b", "../x"):
            with self.subTest(name=name), self.assertRaises(credentials.CredentialError):
                credentials.save_secret(name, "x")
        with self.assertRaises(credentials.CredentialError):
            credentials.save_secret("github", "")

    def test_the_cli_reads_the_token_from_stdin_not_from_arguments(self):
        with patch("sys.stdin") as stdin, patch("torvis.cli.echo") as echo, self.assertRaises(SystemExit) as exit_:
            stdin.isatty.return_value = False
            stdin.readline.return_value = "ghp_desde_stdin\n"
            cli.parse_args(["--guardar-secreto", "github"], environ={})
        self.assertEqual(exit_.exception.code, 0)
        self.assertEqual(self.entries[(credentials.CONNECTOR_SERVICE, "github")], "ghp_desde_stdin")
        self.assertNotIn("ghp_desde_stdin", str(echo.call_args))


class WarningTests(unittest.TestCase):
    def test_a_missing_command_is_reported(self):
        warnings = list(cli.connector_warnings({
            "a": {"type": "stdio", "command": "orden-que-no-existe-torvis"},
            "b": {"type": "http", "url": "https://x.ejemplo"}}))
        self.assertIn("Aviso: el conector «a» usa «orden-que-no-existe-torvis», que no está instalado.", warnings)
        self.assertEqual(warnings[-1], "Conectores externos: a, b.")
        self.assertEqual(list(cli.connector_warnings({})), [])


class ManageTests(unittest.TestCase):
    """Importar, activar, quitar y el estado que ve el panel (conectores.py)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.toml"
        self.path.write_text('# Mi configuración\nname = "Ana"\n\n[moodle]\n# un comentario mío\nauto = false\n')
        self.path.chmod(0o600)
        self.entries = {}
        store = Mock()
        store.get_password.side_effect = lambda service, user: self.entries.get((service, user))
        store.delete_password.side_effect = lambda service, user: self.entries.pop((service, user), None)
        backend = patch("torvis.credentials.backend", return_value=store)
        backend.start()
        self.addCleanup(backend.stop)

    def connectors(self):
        return config.resolve(self.path, environ={})[0]["connectors"]

    def test_the_usual_readme_formats(self):
        from torvis import conectores
        server = {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]}
        cases = [
            {"mcpServers": {"archivos": server}},
            {"servers": {"archivos": server}},
            {"archivos": server},
        ]
        for data in cases:
            with self.subTest(data=data):
                self.assertEqual(conectores.servers_in(data), [("archivos", server)])
        self.assertEqual(conectores.servers_in(server), [("filesystem", server)])
        for data in ({}, [], {"a": 1}):
            with self.subTest(data=data), self.assertRaises(config.ConfigError):
                conectores.servers_in(data)

    def test_names_come_from_the_package(self):
        from torvis.conectores import connector_name
        self.assertEqual(connector_name("@modelcontextprotocol/server-github"), "github")
        self.assertEqual(connector_name("mcp-server-fetch@latest"), "fetch")
        self.assertEqual(connector_name("notion-mcp-server"), "notion")
        self.assertEqual(connector_name("Home Assistant"), "home-assistant")
        self.assertEqual(connector_name("!!!"), "conector")
        self.assertLessEqual(len(connector_name("x" * 80)), 31)

    def test_import_keeps_the_file_and_drops_tokens(self):
        from torvis import conectores
        text = json.dumps({"mcpServers": {"GitHub": {
            "command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"],
            "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": "ghp_real", "LOG_LEVEL": "warn"}}}})
        reply = conectores.import_text(text, self.path)
        self.assertEqual(reply, {"added": ["github"], "secrets": [
            {"conector": "github", "variable": "GITHUB_PERSONAL_ACCESS_TOKEN", "nombre": "github"}]})
        written = self.path.read_text()
        self.assertNotIn("ghp_real", written)
        self.assertIn("# un comentario mío", written)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        github = self.connectors()["github"]
        self.assertEqual(github["env"], {"LOG_LEVEL": "warn"})
        self.assertEqual(github["secretos"], {"GITHUB_PERSONAL_ACCESS_TOKEN": "github"})
        # Otra vez el mismo: no pisa el que hay, se añade con otro nombre.
        again = conectores.import_text(text, self.path)
        self.assertEqual(again["added"], ["github-2"])
        self.assertEqual(again["secrets"][0]["conector"], "github-2")
        self.assertEqual(set(self.connectors()), {"github", "github-2"})

    def test_several_tokens_get_their_own_names(self):
        from torvis import conectores
        text = json.dumps({"x": {"command": "x", "env": {"API_KEY": "1", "CLIENT_SECRET": "2"}}})
        reply = conectores.import_text(text, self.path)
        self.assertEqual([s["nombre"] for s in reply["secrets"]], ["x-api-key", "x-client-secret"])

    def test_readme_fragment_without_outer_braces(self):
        from torvis import conectores
        reply = conectores.import_text('"tiempo": { "command": "uvx", "args": ["mcp-tiempo"] },', self.path)
        self.assertEqual(reply["added"], ["tiempo"])

    def test_http_and_unsupported_servers(self):
        from torvis import conectores
        reply = conectores.import_text('{"casa": {"type": "streamable-http", "url": "https://casa.ejemplo/mcp"}}',
                                       self.path)
        self.assertEqual(self.connectors()["casa"]["url"], "https://casa.ejemplo/mcp")
        self.assertEqual(reply["secrets"], [])
        before = self.path.read_text()
        for text in ('{"a": {"type": "sse", "url": "https://a.ejemplo/sse"}}',
                     '{"a": {"url": "https://a.ejemplo/mcp", "headers": {"Authorization": "Bearer x"}}}',
                     '{"a": {"url": "http://remoto.ejemplo/mcp"}}',
                     '{"a": {"command": "x\\ny"}}',
                     "no es json", "", "x" * 70000):
            with self.subTest(text=text[:40]), self.assertRaises(config.ConfigError):
                conectores.import_text(text, self.path)
        self.assertEqual(self.path.read_text(), before, "un error no toca el archivo")

    def test_toggle_and_remove_touch_only_their_section(self):
        from torvis import conectores
        conectores.import_text('{"a": {"command": "a-mcp"}, "b": {"command": "b-mcp", "env": {"B_TOKEN": "x"}}}',
                               self.path)
        conectores.set_active("a", False, self.path)
        self.assertFalse(self.connectors()["a"]["activo"])
        conectores.set_active("a", False, self.path)   # repetir no duplica la línea
        self.assertEqual(self.path.read_text().count("activo = false"), 1)
        conectores.set_active("a", True, self.path)
        self.assertTrue(self.connectors()["a"]["activo"])
        self.entries[(credentials.CONNECTOR_SERVICE, "b")] = "tok"
        conectores.remove("b", self.path)
        self.assertEqual(set(self.connectors()), {"a"})
        self.assertNotIn((credentials.CONNECTOR_SERVICE, "b"), self.entries, "su token se borra")
        self.assertIn("# un comentario mío", self.path.read_text())
        for call in (lambda: conectores.set_active("zzz", True, self.path),
                     lambda: conectores.remove("zzz", self.path)):
            with self.assertRaises(config.ConfigError):
                call()

    def test_a_shared_token_survives_removing_one_connector(self):
        from torvis import conectores
        self.path.write_text('[conectores.a]\ncommand = "a"\nsecretos = { T = "comun" }\n\n'
                             '[conectores.b]\ncommand = "b"\nsecretos = { T = "comun" }\n')
        self.entries[(credentials.CONNECTOR_SERVICE, "comun")] = "tok"
        conectores.remove("a", self.path)
        self.assertIn((credentials.CONNECTOR_SERVICE, "comun"), self.entries)

    def test_status_shows_whether_tokens_are_saved_never_their_value(self):
        self.path.write_text(GITHUB)
        self.entries[(credentials.CONNECTOR_SERVICE, "github")] = "ghp_valor"
        listed = config.public_values(self.path)["conectores"]
        self.assertNotIn("ghp_valor", json.dumps(listed))
        self.assertEqual(listed[0], {"nombre": "github", "tipo": "stdio", "activo": True,
                                     "detalle": "npx -y @modelcontextprotocol/server-github",
                                     "secretos": [{"variable": "GITHUB_PERSONAL_ACCESS_TOKEN",
                                                   "nombre": "github", "guardado": True}]})
        self.assertEqual(listed[1]["detalle"], "https://casa.ejemplo:8123/mcp")
        with patch("torvis.credentials.backend", side_effect=RuntimeError):
            self.assertIsNone(config.public_values(self.path)["conectores"][0]["secretos"][0]["guardado"])

    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as exit_:
            cli.parse_args(["--config", str(self.path), *argv], environ={})
        return exit_.exception.code, json.loads(out.getvalue())

    def test_cli_for_the_panel(self):
        source = self.path.parent / "pegado.json"
        source.write_text('{"mcpServers": {"notas": {"command": "notas-mcp", "env": {"NOTAS_TOKEN": "secreto"}}}}')
        code, reply = self.run_cli("--conector-importar", str(source))
        self.assertEqual((code, reply["ok"], reply["added"]), (0, True, ["notas"]))
        self.assertEqual(self.run_cli("--conector-activar", "notas", "no"), (0, {"ok": True}))
        self.assertFalse(self.connectors()["notas"]["activo"])
        code, reply = self.run_cli("--conector-activar", "notas", "quizá")
        self.assertEqual((code, reply["ok"]), (1, False))
        code, reply = self.run_cli("--conector-quitar", "../x")
        self.assertEqual((code, reply["ok"]), (1, False))
        self.assertEqual(self.run_cli("--conector-quitar", "notas"), (0, {"ok": True}))
        self.assertEqual(self.connectors(), {})
        code, reply = self.run_cli("--conector-importar", str(self.path.parent / "no-existe.json"))
        self.assertEqual((code, reply["ok"]), (1, False))
