"""El servidor MCP mínimo de los conectores (conector.py)."""
import asyncio
import io
import json
import subprocess
import sys
import tempfile
import threading
import typing
import unittest

from torvis.conector import Image, MCPServer, Tool, ToolAnnotations


def sample():
    server = MCPServer("prueba", instructions="Para probar.")

    @server.tool(name="sumar", description="Suma.", annotations=ToolAnnotations(readOnlyHint=True))
    def sumar(a: int, b: int = 1, lista: list[int] | None = None) -> str:
        return str(a + b + sum(lista or []))

    @server.tool(name="mirar", description="Mira.")
    def mirar(zona: typing.Literal["monitor", "ventana"] = "monitor") -> list[Image | str]:
        return [Image(data=b"abc", format="jpeg"), zona]

    @server.tool(name="romper", description="Falla.")
    def romper() -> str:
        raise RuntimeError("se rompió ñandú")
    return server


def talk(server, *messages):
    out = io.BytesIO()
    lines = "".join(m if isinstance(m, str) else json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
    server.serve(io.BytesIO(lines.encode()), out)
    return {m["id"]: m for m in map(json.loads, out.getvalue().decode().splitlines())}


class ProtocolTests(unittest.TestCase):
    def test_a_conversation(self):
        replies = talk(
            sample(),
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"method": "notifications/initialized"}, "esto no es json\n",
            {"id": 2, "method": "tools/list"}, {"id": 3, "method": "ping"}, {"id": 4, "method": "resources/list"},
            {"id": 5, "method": "tools/call", "params": {"name": "sumar", "arguments": {"a": 2, "lista": [3]}}},
            {"id": 6, "method": "tools/call", "params": {"name": "mirar"}},
            {"id": 7, "method": "tools/call", "params": {"name": "romper"}},
            {"id": 8, "method": "tools/call", "params": {"name": "otra"}})
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual([t["name"] for t in replies[2]["result"]["tools"]], ["sumar", "mirar", "romper"])
        self.assertEqual(replies[3]["result"], {})
        self.assertEqual(replies[4]["error"]["code"], -32601)
        self.assertEqual(replies[5]["result"], {"content": [{"type": "text", "text": "6"}], "isError": False})
        self.assertEqual(replies[6]["result"]["content"][0],
                         {"type": "image", "data": "YWJj", "mimeType": "image/jpeg"})
        self.assertTrue(replies[7]["result"]["isError"])
        self.assertIn("se rompió ñandú", replies[7]["result"]["content"][0]["text"])
        self.assertTrue(replies[8]["result"]["isError"])

    def test_a_cancelled_call_that_waited_never_runs(self):
        server, ran, go = MCPServer("prueba"), [], threading.Event()

        @server.tool(name="lenta", description="")
        def lenta(n: int) -> str:
            go.wait(5)
            ran.append(n)
            return "ok"

        class Source:
            def __iter__(self):
                for n in (1, 2):
                    yield json.dumps({"id": n, "method": "tools/call",
                                      "params": {"name": "lenta", "arguments": {"n": n}}}).encode()
                yield json.dumps({"method": "notifications/cancelled", "params": {"requestId": 2}}).encode()
                go.set()
        server.serve(Source(), io.BytesIO())
        self.assertEqual(ran, [1])


class ArgumentTests(unittest.TestCase):
    def setUp(self):
        def fn(a: int, si: bool = False, notas: dict[str, str] | None = None, ids: list[int] | None = None,
               modo: typing.Literal["x", "y"] = "x"):
            return a
        self.tool = Tool("f", "", fn)

    def test_what_models_confuse_is_forgiven(self):
        self.assertEqual(self.tool.arguments({"a": "3", "si": "true", "ids": "[1, 2]", "notas": None}),
                         {"a": 3, "si": True, "ids": [1, 2], "notas": None})
        self.assertEqual(self.tool.arguments({"a": 3.0}), {"a": 3})

    def test_what_is_wrong_says_why(self):
        for given, why in (({}, "Falta el argumento «a»"), ({"a": "tres"}, "un número entero"), ({"a": True}, "entero"),
                           ({"a": 1, "z": 1}, "No existe el argumento «z»"), ({"a": 1, "si": "quizá"}, "true o false"),
                           ({"a": 1, "modo": "z"}, "x, y"), ({"a": 1, "ids": ["b"]}, "entero"), ([], "objeto")):
            with self.assertRaises(ValueError, msg=str(given)) as ctx:
                self.tool.arguments(given)
            self.assertIn(why, str(ctx.exception))


class RealTests(unittest.TestCase):
    """Los conectores de verdad, en su proceso, con el cliente de la biblioteca oficial."""

    def test_the_official_client_understands_them(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def ask(module, *args):
            command = StdioServerParameters(command=sys.executable, args=["-m", module, *args])
            async with stdio_client(command) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    tools = {tool.name for tool in (await session.list_tools()).tools}
                    return tools, await session.call_tool("ver_agenda", {"dias": 3})
        with tempfile.TemporaryDirectory() as state:
            tools, result = asyncio.run(asyncio.wait_for(ask("torvis.agenda_mcp", "--estado", state), 30))
        self.assertEqual(tools, {"ver_agenda"})
        json.loads(result.content[0].text)

    def test_they_start_without_the_heavy_library(self):
        """Con Claude arrancan en cada orden: cargar «mcp» costaba 0,8 s antes de contestar."""
        modules = ["admin", "agenda", "escritorio", "historial", "multimedia", "navegador", "oido", "pantalla"]
        code = ("import sys, " + ", ".join(f"torvis.{m}_mcp" for m in modules) +
                "; print([m for m in ('mcp', 'pydantic', 'numpy', 'PIL') if m in sys.modules])")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.strip(), "[]", done.stderr)


if __name__ == "__main__":
    unittest.main()
