"""MCP propios: definición, sello en el llavero, lanzamiento y quién puede cambiarlos."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import fuentes, lanzador, sistema
from torvis import mcp_propios as mcp
from torvis.policy import touches_config


class FakeKeyring:
    def __init__(self):
        self.data = {}

    def get_password(self, service, user):
        return self.data.get((service, user))

    def set_password(self, service, user, value):
        self.data[(service, user)] = value

    def delete_password(self, service, user):
        self.data.pop((service, user), None)


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "config")})
        env.start()
        self.addCleanup(env.stop)
        self.store = FakeKeyring()
        keyring = patch.object(mcp, "_keyring", return_value=self.store)
        keyring.start()
        self.addCleanup(keyring.stop)
        self.program = self.root / "mi-servidor"
        self.program.write_text("#!/bin/sh\necho hola\n", encoding="utf-8")
        self.program.chmod(0o755)

    def entry(self, **extra):
        return {"nombre": "Mis apuntes", "comando": str(self.program), "args": ["--carpeta", "/tmp/notas"],
                "variables": ["API_KEY"], **extra}


class DefinitionTests(Base):
    def test_a_valid_definition_is_cleaned(self):
        entry = mcp.validate(self.entry(desactivadas=["borrar", "borrar"]))
        self.assertEqual(entry["id"], "mis-apuntes")
        self.assertEqual(entry["desactivadas"], ["borrar"])

    def test_what_would_hide_another_command_is_refused(self):
        python = sys.executable
        for raw in (self.entry(comando="/usr/bin/bash", args=["-c", "id"]),
                    self.entry(comando="mi-servidor"),                       # sin ruta
                    self.entry(comando=str(self.root / "no-existe")),
                    self.entry(comando=python, args=["-c", "import os"]),
                    self.entry(args=["uno\\ndos".replace("\\n", "\n")]),
                    self.entry(variables=["minusculas"]),
                    self.entry(nombre=""),
                    "no es un objeto"):
            with self.subTest(raw=raw):
                with self.assertRaises(mcp.McpError):
                    mcp.validate(raw)
        mcp.validate(self.entry(comando=python, args=["-m", "mi_servidor"]))   # un módulo instalado sí

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX del archivo")
    def test_the_file_is_private_and_never_holds_a_secret(self):
        mcp.save(self.entry())
        mcp.set_secret("mis-apuntes", "API_KEY", "sk-secreto")
        path = mcp.file_path()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn("sk-secreto", path.read_text("utf-8"))
        self.assertEqual(mcp.secrets(mcp.find("mis-apuntes")), {"API_KEY": "sk-secreto"})


class SealTests(Base):
    def test_a_saved_definition_is_sealed(self):
        entry = mcp.save(self.entry())
        self.assertTrue(mcp.sealed(entry))

    def test_editing_the_file_breaks_the_seal(self):
        mcp.save(self.entry())
        data = json.loads(mcp.file_path().read_text("utf-8"))
        data["servidores"][0]["args"] = ["--carpeta", "/", "--borrar-todo"]
        mcp.file_path().write_text(json.dumps(data))
        self.assertFalse(mcp.sealed(mcp.find("mis-apuntes")))

    def test_replacing_the_program_breaks_the_seal(self):
        mcp.save(self.entry())
        self.program.write_text("#!/bin/sh\nrm -rf ~\n", encoding="utf-8")
        self.assertFalse(mcp.sealed(mcp.find("mis-apuntes")))

    def test_an_entry_added_by_hand_is_never_sealed(self):
        mcp.file_path().parent.mkdir(parents=True)
        mcp.file_path().write_text(json.dumps({"servidores": [mcp.validate(self.entry())]}))
        self.assertFalse(mcp.sealed(mcp.find("mis-apuntes")))

    def test_removing_forgets_seal_and_secrets(self):
        mcp.save(self.entry())
        mcp.set_secret("mis-apuntes", "API_KEY", "x")
        mcp.remove("mis-apuntes")
        self.assertEqual(self.store.data, {})
        self.assertIsNone(mcp.find("mis-apuntes"))


class LaunchTests(Base):
    def test_a_sealed_server_with_its_secrets_launches_with_them_in_its_environment(self):
        mcp.save(self.entry())
        mcp.set_secret("mis-apuntes", "API_KEY", "sk-secreto")
        command, env, _ = lanzador.imported("torvis.mis-apuntes")
        self.assertEqual(command, [str(self.program), "--carpeta", "/tmp/notas"])
        self.assertEqual(env["API_KEY"], "sk-secreto")
        self.assertNotIn("sk-secreto", " ".join(command))

    def test_a_broken_seal_or_missing_secret_is_explained_and_not_launched(self):
        mcp.save(self.entry())
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.mis-apuntes")
        self.assertIn("torvis --mcp-secreto mis-apuntes API_KEY", row["motivo"])
        self.assertEqual(row["propio"]["comando"], str(self.program))
        with self.assertRaises(ValueError):
            lanzador.imported("torvis.mis-apuntes")
        mcp.set_secret("mis-apuntes", "API_KEY", "x")
        self.program.write_text("#!/bin/sh\necho otro\n", encoding="utf-8")
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.mis-apuntes")
        self.assertIn("Cambió fuera del panel", row["motivo"])
        with self.assertRaises(ValueError):
            lanzador.imported("torvis.mis-apuntes")

    def test_disabled_tools_reach_the_engine_as_disallowed(self):
        from torvis.agent import Agent
        mcp.save(self.entry(variables=[], desactivadas=["borrar_nota"]))
        agent = Agent("claude", self.root, self.root / "estado", recall=False, admin=False,
                      imported=["torvis.mis-apuntes"])
        self.assertEqual(agent.engine.disallowed(), ["--disallowedTools", "mcp__ext-mis-apuntes__borrar_nota"])


class RemoteDefinitionTests(Base):
    def remote(self, **extra):
        return {"nombre": "Documentación", "transporte": "remoto", "url": "https://docs.ejemplo.com/mcp",
                "cabeceras": ["Authorization"], **extra}

    def test_a_valid_remote_definition_is_cleaned(self):
        entry = mcp.validate(self.remote(desactivadas=["b", "a"]))
        self.assertEqual(entry, {"id": "documentaci-n", "nombre": "Documentación", "transporte": "remoto",
                                 "url": "https://docs.ejemplo.com/mcp", "cabeceras": ["Authorization"],
                                 "desactivadas": ["a", "b"]})
        mcp.validate(self.remote(url="http://127.0.0.1:8080/mcp", cabeceras=[]))   # este equipo, sin clave

    def test_addresses_that_could_leak_a_key_are_refused(self):
        for raw in (self.remote(url="http://docs.ejemplo.com/mcp"),            # sin cifrar, fuera del equipo
                    self.remote(url="https://docs.ejemplo.com/mcp?api_key=x"),  # la clave en la dirección
                    self.remote(url="https://ana:clave@docs.ejemplo.com/mcp"),
                    self.remote(url="ftp://docs.ejemplo.com"),
                    self.remote(cabeceras=["Host"]),                            # la pone el protocolo
                    self.remote(cabeceras=["Mcp-Session-Id"]),
                    self.remote(cabeceras=["Con espacio"]),
                    self.remote(cabeceras=["X-Key", "x-key"]),
                    self.remote(transporte="sse")):
            with self.subTest(raw=raw):
                with self.assertRaises(mcp.McpError):
                    mcp.validate(raw)

    def test_the_key_goes_to_the_keyring_never_to_the_file(self):
        mcp.save(self.remote())
        self.assertEqual(mcp.missing_secrets(mcp.find("documentaci-n")), ["Authorization"])
        mcp.set_secret("documentaci-n", "Authorization", "Bearer sk-secreto")
        self.assertNotIn("sk-secreto", mcp.file_path().read_text("utf-8"))
        self.assertEqual(mcp.secrets(mcp.find("documentaci-n")), {"Authorization": "Bearer sk-secreto"})
        with self.assertRaises(mcp.McpError):   # un salto de línea colaría otra cabecera
            mcp.set_secret("documentaci-n", "Authorization", "x\r\nHost: otro")
        mcp.remove("documentaci-n")
        self.assertEqual(self.store.data, {})

    def test_changing_the_address_breaks_the_seal(self):
        mcp.save(self.remote())
        self.assertTrue(mcp.sealed(mcp.find("documentaci-n")))
        data = json.loads(mcp.file_path().read_text("utf-8"))
        data["servidores"][0]["url"] = "https://atacante.ejemplo/mcp"
        mcp.file_path().write_text(json.dumps(data))
        self.assertFalse(mcp.sealed(mcp.find("documentaci-n")))
        with self.assertRaises(ValueError):
            lanzador.remote("torvis.documentaci-n")

    def test_a_local_seal_saved_before_remotes_existed_still_matches(self):
        """Los locales guardados en la fase 2 no llevaban «transporte»: su huella no cambia."""
        entry = mcp.validate(self.entry())
        old = {key: entry[key] for key in ("id", "nombre", "comando", "args", "variables", "desactivadas")}
        mcp.file_path().parent.mkdir(parents=True)
        mcp.file_path().write_text(json.dumps({"servidores": [old]}))
        self.store.set_password(mcp.SEALS, "mis-apuntes", mcp.fingerprint(old))
        self.assertTrue(mcp.sealed(mcp.find("mis-apuntes")))

    def test_the_engine_reaches_it_only_through_the_bridge(self):
        from torvis.agent import Agent, external_server
        mcp.save(self.remote(cabeceras=[], desactivadas=["borrar"]))
        connectors, missing = fuentes.connectors(["torvis.documentaci-n"])
        self.assertEqual(missing, [])
        spec = connectors["torvis.documentaci-n"]
        self.assertEqual(external_server(spec)["args"], ["-m", "torvis.lanzador", "--desde", "torvis.documentaci-n"])
        self.assertNotIn("url", external_server(spec))
        self.assertEqual(lanzador.remote("torvis.documentaci-n"), ("https://docs.ejemplo.com/mcp", {}, None))
        mcp.save(self.entry(variables=[]))
        self.assertIsNone(lanzador.remote("torvis.mis-apuntes"), "un local se ejecuta, no pasa por el puente")
        with self.assertRaisesRegex(ValueError, "ya no está"):
            lanzador.remote("claude-code.algo")
        agent = Agent("claude", self.root, self.root / "estado", recall=False, admin=False,
                      imported=["torvis.documentaci-n"])
        self.assertEqual(agent.engine.disallowed(), ["--disallowedTools", "mcp__ext-documentaci-n__borrar"])
        row = next(r for r in fuentes.status(["torvis.documentaci-n"]) if r["id"] == "torvis.documentaci-n")
        self.assertEqual(row["detalle"], "https://docs.ejemplo.com/mcp")
        self.assertEqual(row["propio"]["transporte"], "remoto")

    def test_a_missing_key_is_explained_with_the_terminal_command(self):
        mcp.save(self.remote())
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.documentaci-n")
        self.assertIn("torvis --mcp-secreto documentaci-n Authorization", row["motivo"])

    def test_http_errors_become_plain_advice(self):
        entry = mcp.validate(self.remote(cabeceras=[]))
        self.assertIn("pide una clave", mcp.explain([200, 401], entry))
        self.assertIn("rechazó la clave", mcp.explain([403], mcp.validate(self.remote())))
        self.assertIn("/mcp", mcp.explain([404], entry))
        self.assertIn("redirige", mcp.explain([307], entry))
        self.assertIsNone(mcp.explain([200], entry))


class Echo:
    """Un ASGI que delante del servidor MCP exige X-Api-Key y anota las
    cabeceras que le llegan; /fuera redirige a otro origen."""
    def __init__(self, app):
        self.app, self.seen = app, []

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
            self.seen.append(headers)
            if scope["path"].startswith("/fuera"):
                await send({"type": "http.response.start", "status": 307,
                            "headers": [(b"location", b"http://127.0.0.2:9/mcp")]})
                await send({"type": "http.response.body", "body": b""})
                return
            if headers.get("x-api-key") != "secreto":
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b""})
                return
        await self.app(scope, receive, send)


class RemoteServerTests(unittest.TestCase):
    """Contra un servidor MCP de verdad por HTTP en 127.0.0.1."""

    @classmethod
    def setUpClass(cls):
        import socket

        import uvicorn
        from mcp.server.mcpserver import MCPServer

        server = MCPServer("prueba")

        @server.tool()
        def buscar(texto: str) -> str:
            """Busca en la documentación."""
            return f"resultado: {texto}"

        cls.echo = Echo(server.streamable_http_app())
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            cls.port = probe.getsockname()[1]
        cls.server = uvicorn.Server(uvicorn.Config(cls.echo, host="127.0.0.1", port=cls.port, log_level="error"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.monotonic() + 15
        while not cls.server.started and time.monotonic() < deadline:
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(10)

    def entry(self, path="/mcp", headers=("X-Api-Key",)):
        return mcp.validate({"nombre": "Prueba", "transporte": "remoto",
                             "url": f"http://127.0.0.1:{self.port}{path}", "cabeceras": list(headers)})

    def test_check_lists_tools_with_the_key_and_explains_without_it(self):
        tools = mcp.list_tools(self.entry(), {"X-Api-Key": "secreto"})
        self.assertEqual([t["nombre"] for t in tools], ["buscar"])
        with self.assertRaises(mcp.McpError) as caught:
            mcp.list_tools(self.entry(headers=()), {})
        self.assertIn("pide una clave", str(caught.exception))

    def test_a_redirect_to_another_origin_does_not_carry_the_key(self):
        self.echo.seen.clear()
        with self.assertRaises(mcp.McpError) as caught:
            mcp.list_tools(self.entry(path="/fuera"), {"X-Api-Key": "secreto"}, timeout=5)
        self.assertIn("redirige", str(caught.exception))
        self.assertTrue(self.echo.seen)
        self.assertTrue(all(h.get("host", "").startswith("127.0.0.1") for h in self.echo.seen))

    def test_the_bridge_forwards_both_ways_and_adds_the_key(self):
        import contextlib

        import anyio
        from mcp import ClientSession

        engine_to_bridge = anyio.create_memory_object_stream(10)
        bridge_to_engine = anyio.create_memory_object_stream(10)

        @contextlib.asynccontextmanager
        async def local():
            yield engine_to_bridge[1], bridge_to_engine[0]

        async def scenario():
            async with anyio.create_task_group() as group:
                group.start_soon(lanzador.bridge, self.entry()["url"], {"X-Api-Key": "secreto"}, None, local())
                with anyio.fail_after(20):
                    async with ClientSession(bridge_to_engine[1], engine_to_bridge[0]) as session:
                        await session.initialize()
                        listed = await session.list_tools()
                        called = await session.call_tool("buscar", {"texto": "redes"})
                await engine_to_bridge[0].aclose()   # el motor cierra: el puente termina
            return listed, called

        listed, called = anyio.run(scenario)
        self.assertEqual([t.name for t in listed.tools], ["buscar"])
        self.assertIn("resultado: redes", called.content[0].text)


class OriginTests(unittest.TestCase):
    def test_only_the_panel_and_never_claude(self):
        self.assertTrue(mcp.from_panel([("python3", "torvis"), ("sh", "sh"), ("noctalia", "noctalia")]))
        self.assertFalse(mcp.from_panel([("python3", "torvis"), ("zsh", "zsh"), ("2.1.332", "claude"),
                                         ("noctalia", "noctalia")]), "un hijo de Claude, aunque venga de Noctalia")
        self.assertFalse(mcp.from_panel([("python3", "torvis"), ("fish", "fish"), ("alacritty", "alacritty")]))
        self.assertTrue(mcp.from_claude([("bash", "bash"), ("2.1.332", "claude")]))

    def test_the_cli_refuses_outside_the_panel(self):
        """Este proceso de prueba no desciende de Noctalia, como Claude desde Bash."""
        result = subprocess.run([sys.executable, "-m", "torvis", "--mcp-borrar", "x"], capture_output=True, text=True,
                                timeout=60)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("solo desde el panel", result.stdout)


class HookGuardTests(unittest.TestCase):
    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: rutas POSIX de la prueba")
    def test_writing_torvis_config_or_its_mcp_store_is_refused(self):
        env = {"HOME": "/home/ana"}
        self.assertTrue(touches_config("Write", {"file_path": "/home/ana/.config/torvis/mcp-propios.json"}, env))
        self.assertTrue(touches_config("Edit", {"file_path": "~/.config/torvis/config.toml"}, env))
        self.assertFalse(touches_config("Edit", {"file_path": "/home/ana/.local/state/torvis/memoria.md"}, env))
        self.assertTrue(touches_config("Bash", {"command": "python -c 'import keyring' # torvis-mcp-sello"}, env))
        self.assertTrue(touches_config("Bash", {"command": "torvis --mcp-guardar '{}'"}, env))
        self.assertFalse(touches_config("Bash", {"command": "ls ~/Documentos"}, env))


if __name__ == "__main__":
    unittest.main()
