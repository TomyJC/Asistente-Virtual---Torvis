"""MCP de otras herramientas: se descubren, se eligen y se arrancan desde su
archivo original, sin copiarlos ni pasar sus tokens por Torvis."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from torvis import config, fuentes, lanzador, sistema
from torvis.agent import ALWAYS_LOADED, Agent
from torvis.motores.conectores import Connectors


class SourcesTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        # En Windows, expanduser mira USERPROFILE, no HOME.
        environ = patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                          "XDG_CONFIG_HOME": str(self.home / ".config")})
        environ.start()
        self.addCleanup(environ.stop)

    def write(self, relative, content):
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    def all_sources(self):
        self.write(".claude.json", {"numStartups": 3, "mcpServers": {
            "packet-tracer": {"type": "stdio", "command": "uvx", "args": ["packet-tracer-mcp", "--stdio"],
                              "env": {"PT_MCP_WORKDIR": "${HOME}/pt", "TOKEN": "ghp_claude"}},
            "Con Cabeceras": {"type": "http", "url": "https://x.ejemplo/mcp", "headers": {"Authorization": "x"}},
            "remoto": {"type": "http", "url": "https://remoto.ejemplo/mcp"},
        }, "projects": {"/x": {"mcpServers": {"de-proyecto": {"command": "no"}}}}})
        self.write(".config/Claude/claude_desktop_config.json", {"mcpServers": {"archivos": {
            "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]}}})
        self.write(".codex/config.toml", '[mcp_servers.docs]\ncommand = "docs-mcp"\nenv = { A = "1" }\n\n'
                                         '[mcp_servers.privado]\nurl = "https://p.ejemplo/mcp"\n'
                                         'bearer_token_env_var = "P_TOKEN"\n')
        self.write(".gemini/settings.json", {"mcpServers": {
            "sse": {"url": "https://s.ejemplo/sse"},
            "http": {"httpUrl": "https://h.ejemplo/mcp"},
            "local": {"command": "gem-mcp", "cwd": "~/trabajo"}}})
        self.write(".cursor/mcp.json", {"mcpServers": {"cursor-uno": {"command": "c-mcp"},
                                                       "packet-tracer": {"command": "otro-pt"}}})
        self.write(".config/Code/User/mcp.json", {"servers": {
            "pide": {"type": "stdio", "command": "v", "env": {"KEY": "${input:clave}"}},
            "bien": {"type": "stdio", "command": "v-mcp"}}})


class DiscoverTests(SourcesTestCase):
    def test_every_source_and_why_some_cannot_be_used(self):
        self.all_sources()
        found = {item["id"]: item["motivo"] for item in fuentes.discover()}
        usable = {key for key, reason in found.items() if reason is None}
        self.assertEqual(usable, {"claude-code.packet-tracer", "claude-code.remoto", "claude-desktop.archivos",
                                  "codex.docs", "gemini.http", "gemini.local", "cursor.cursor-uno",
                                  "cursor.packet-tracer", "vscode.bien"})
        self.assertIn("cabeceras", found["claude-code.con-cabeceras"])
        self.assertIn("cabeceras", found["codex.privado"])
        self.assertIn("SSE", found["gemini.sse"])
        self.assertIn("datos al usuario", found["vscode.pide"])
        self.assertNotIn("claude-code.de-proyecto", found, "solo el ámbito del usuario")

    def test_no_files_or_broken_files_are_just_empty(self):
        self.assertEqual(fuentes.discover(), [])
        self.write(".claude.json", "{ roto")
        self.write(".codex/config.toml", "[[ roto")
        self.write(".cursor/mcp.json", {"mcpServers": ["no", "es", "objeto"]})
        self.assertEqual(fuentes.discover(), [])

    def test_status_never_shows_environment_values(self):
        self.all_sources()
        listed = fuentes.status(["claude-code.packet-tracer"])
        text = json.dumps(listed)
        self.assertNotIn("ghp_claude", text)
        tracer = next(i for i in listed if i["id"] == "claude-code.packet-tracer")
        self.assertEqual((tracer["usar"], tracer["variables"], tracer["fuente_nombre"]), (True, 2, "Claude Code"))
        self.assertEqual(tracer["detalle"], "uvx packet-tracer-mcp --stdio")
        self.assertEqual([i["fuente"] for i in listed][:1], ["claude-code"], "en el orden de SOURCES")

    def test_selected_connectors_and_missing_ones(self):
        self.all_sources()
        found, missing = fuentes.connectors(["claude-code.packet-tracer", "gemini.http", "gemini.sse",
                                             "claude-code.ya-no-existe", "MAL"])
        self.assertEqual(missing, ["gemini.sse", "claude-code.ya-no-existe"])
        self.assertEqual(found["gemini.http"], {"type": "http", "url": "https://h.ejemplo/mcp", "activo": True,
                                                "origen": "gemini.http"})
        self.assertEqual(found["claude-code.packet-tracer"]["origen"], "claude-code.packet-tracer")
        self.assertNotIn("env", found["claude-code.packet-tracer"], "el entorno no viaja en la config")


class AgentTests(SourcesTestCase):
    def test_imported_servers_reach_the_engine_through_the_launcher(self):
        self.all_sources()
        workdir = self.home / "trabajo"
        workdir.mkdir()
        agent = Agent("claude", workdir, self.home / "estado",
                      imported=["claude-code.packet-tracer", "cursor.packet-tracer", "gemini.http", "gemini.sse"])
        servers = json.loads(agent.mcp_config())["mcpServers"]

        def launcher(identifier):
            return {"command": sys.executable, "args": ["-m", "torvis.lanzador", "--desde", identifier]}
        self.assertEqual(servers["ext-packet-tracer"], launcher("claude-code.packet-tracer"))
        self.assertEqual(servers["ext-packet-tracer-2"], launcher("cursor.packet-tracer"), "mismo nombre, sin choque")
        self.assertEqual(servers["ext-http"], {"type": "http", "url": "https://h.ejemplo/mcp"})
        self.assertNotIn("ghp_claude", agent.mcp_config())
        self.assertEqual(agent.missing_imports, ["gemini.sse"])
        self.assertIn("packet-tracer-2", agent.system_prompt())

    def test_one_on_the_internet_works_with_every_ai(self):
        """Los motores abiertos hablan con programas: torvis.lanzador hace de puente."""
        class Remote(BaseHTTPRequestHandler):
            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                results = {"initialize": {"protocolVersion": asked.get("params", {}).get("protocolVersion"),
                                          "capabilities": {"tools": {}}, "serverInfo": {"name": "x", "version": "1"}},
                           "tools/list": {"tools": [{"name": "saludar", "inputSchema": {"type": "object"}}]},
                           "tools/call": {"content": [{"type": "text", "text": "hola"}]}}
                body = json.dumps({"jsonrpc": "2.0", "id": asked.get("id"),
                                   "result": results.get(asked.get("method"), {})}).encode() if "id" in asked else b""
                self.send_response(200 if body else 202)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.send_error(405)

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Remote)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/mcp"
        self.write(".claude.json", {"mcpServers": {"docs": {"type": "http", "url": url}}})
        self.assertEqual(lanzador.remote("claude-code.docs"), (url, {}, None))
        agent = Agent("claude", self.home, self.home / "estado", imported=["claude-code.docs"])
        self.assertEqual(agent.servers()["ext-docs"], {"type": "http", "url": url}, "Claude Code habla directamente")
        only = {"ext-docs": agent.servers(bridged=True)["ext-docs"]}
        agent.servers = lambda bridged=False: only
        connectors = Connectors(agent)
        self.addCleanup(connectors.stop)
        connectors.start()
        self.assertEqual(connectors.failed, {})
        self.assertEqual(connectors.full_name("saludar"), "mcp__ext-docs__saludar")
        self.assertEqual(connectors.call("saludar", {}, time.monotonic() + 20, None)[0], "hola")


class LauncherTests(SourcesTestCase):
    def test_starts_the_server_as_its_tool_defines_it(self):
        self.all_sources()
        (self.home / "trabajo").mkdir()
        with patch("os.execvpe") as execvpe, patch("os.chdir") as chdir:
            lanzador.main(["--desde", "claude-code.packet-tracer"])
            command, argv, env = execvpe.call_args.args
            self.assertEqual((command, argv), ("uvx", ["uvx", "packet-tracer-mcp", "--stdio"]))
            self.assertEqual(env["PT_MCP_WORKDIR"], f"{self.home}/pt")
            self.assertEqual(env["TOKEN"], "ghp_claude")
            chdir.assert_not_called()
            lanzador.main(["--desde", "gemini.local"])
            chdir.assert_called_once_with(str(self.home / "trabajo"))

    def test_refuses_missing_unusable_or_malformed(self):
        self.all_sources()
        for argv in (["--desde", "claude-code.no-existe"], ["--desde", "gemini.sse"], ["--desde", "../x"],
                     ["--desde"], ["--desde", "a.b", "extra"]):
            with self.subTest(argv=argv), patch("os.execvpe") as execvpe, patch("sys.stderr"), \
                    self.assertRaises(SystemExit) as exit_:
                lanzador.main(argv)
            self.assertEqual(exit_.exception.code, 1)
            execvpe.assert_not_called()

    def test_variable_expansion(self):
        self.assertEqual(fuentes.expand("${A}/${B:-def}/${C}", {"A": "x"}), "x/def/")


class ConfigTests(SourcesTestCase):
    def test_the_selection_is_a_normal_setting(self):
        path = self.home / "config.toml"
        config.set_value("importar.usar", "claude-code.packet-tracer, codex.docs", path)
        values = config.resolve(path, environ={})[0]
        self.assertEqual(values["imported"], ["claude-code.packet-tracer", "codex.docs"])
        with self.assertRaises(config.ConfigError):
            config.set_value("importar.usar", "a.b; rm -rf ~", path)
        self.all_sources()
        public = config.public_values(path)
        self.assertEqual(public["importar.usar"], ["claude-code.packet-tracer", "codex.docs"])
        self.assertTrue(any(i["id"] == "codex.docs" and i["usar"] for i in public["importables"]))


class DeferredToolsTests(SourcesTestCase):
    """Un servidor importado puede traer cien herramientas: se cargan bajo
    demanda. Las de Torvis, siempre, para no añadir un paso a «¿qué suena?»."""

    def agent(self, imported):
        workdir = self.home / "trabajo"
        workdir.mkdir(exist_ok=True)
        return Agent("claude", workdir, self.home / "estado", imported=imported, recall=False, admin=False)

    @unittest.skipIf(sistema.WINDOWS, "Claude en Windows no tiene herramientas (ClaudeEngine.tools)")
    def test_imported_tools_load_on_demand_and_own_ones_always(self):
        self.all_sources()
        agent = self.agent(["claude-code.packet-tracer"])
        self.assertIn("ToolSearch", agent.engine.tools().split(","))
        self.assertEqual(agent.engine.env()["ENABLE_TOOL_SEARCH"], "true")
        servers = json.loads(agent.mcp_config())["mcpServers"]
        own = {name: s for name, s in servers.items() if name.startswith("torvis-")}
        self.assertTrue(all(s.get("alwaysLoad") is (True if name in ALWAYS_LOADED else None)
                            for name, s in own.items()))
        self.assertNotIn("alwaysLoad", servers["ext-packet-tracer"])

    def test_without_imports_nothing_changes(self):
        agent = self.agent([])
        self.assertNotIn("ToolSearch", agent.engine.tools().split(","))
        self.assertNotIn("ENABLE_TOOL_SEARCH", agent.engine.env())
