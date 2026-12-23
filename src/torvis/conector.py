"""Servidor MCP mínimo para los conectores de Torvis, solo con la biblioteca estándar.

Con Claude, cada orden arranca los conectores otra vez y espera a que contesten. La
biblioteca «mcp» tarda unos 0,4 s en cargarse en cada uno, y en Windows más; esto,
unas centésimas. Hace lo que Torvis usa de ella: publicar herramientas con su esquema
(sacado de la firma de la función) y ejecutarlas, por la entrada y la salida estándar.
La biblioteca sigue siendo la del cliente (mcp_propios.py, lanzador.py).

Las herramientas corren de una en una y siempre en el mismo hilo: ni la pantalla ni el
navegador de Moodle admiten dos a la vez ni cambiar de hilo.
"""
import base64
import json
import os
import queue
import sys
import threading
import types
import typing
from dataclasses import dataclass, field

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PLAIN = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


def ToolAnnotations(**hints):       # noqa: N802 — el nombre de la biblioteca a la que sustituye
    return hints


@dataclass(frozen=True)
class Image:
    data: bytes
    format: str = "png"


@dataclass(frozen=True)
class Text:
    text: str


@dataclass
class Tool:
    name: str
    description: str
    fn: typing.Callable
    annotations: dict = field(default_factory=dict)

    def __post_init__(self):
        hints = typing.get_type_hints(self.fn)
        code = self.fn.__code__
        names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]
        defaults = dict(zip(reversed(names[:code.co_argcount]), reversed(self.fn.__defaults__ or ()), strict=False))
        self.types = {name: hints.get(name, str) for name in names}
        self.required = [name for name in names if name not in defaults]
        properties = {}
        for name in names:
            properties[name] = schema(self.types[name])
            if name in defaults:
                properties[name]["default"] = defaults[name]
        self.inputSchema = {"type": "object", "properties": properties,
                            **({"required": self.required} if self.required else {})}

    def arguments(self, given):
        """Los argumentos comprobados, o ValueError diciendo cuál está mal."""
        if not isinstance(given, dict):
            raise ValueError("Los argumentos van en un objeto.")
        unknown = [name for name in given if name not in self.types]
        if unknown:
            raise ValueError(f"No existe el argumento «{unknown[0]}». Los de {self.name}: "
                             f"{', '.join(self.types) or 'ninguno'}.")
        missing = [name for name in self.required if name not in given]
        if missing:
            raise ValueError(f"Falta el argumento «{missing[0]}».")
        return {name: convert(value, self.types[name], name) for name, value in given.items()}

    def listed(self):
        return {"name": self.name, "description": self.description, "inputSchema": self.inputSchema,
                "annotations": self.annotations}


def options(kind):
    """Los tipos de «a | b», o None si es uno solo."""
    return typing.get_args(kind) if typing.get_origin(kind) in (typing.Union, types.UnionType) else None


def schema(kind):
    several = options(kind)
    if several:
        return {"anyOf": [schema(k) for k in several]}
    if kind is type(None):
        return {"type": "null"}
    origin, inner = typing.get_origin(kind) or kind, typing.get_args(kind)
    if origin is typing.Literal:
        return {"type": "string", "enum": list(inner)}
    out = {"type": PLAIN[origin]}
    if origin is list and inner:
        out["items"] = schema(inner[0])
    if origin is dict and len(inner) == 2:
        out["additionalProperties"] = schema(inner[1])
    return out


def convert(value, kind, name):
    """El valor con su tipo. Perdona lo que los modelos confunden sin riesgo: un número
    o un sí/no entre comillas y una lista escrita como texto."""
    several = options(kind)
    if several:
        if value is None and type(None) in several:
            return None
        for candidate in (k for k in several if k is not type(None)):
            try:
                return convert(value, candidate, name)
            except ValueError as exc:
                error = exc
        raise error
    origin, inner = typing.get_origin(kind) or kind, typing.get_args(kind)
    if origin is typing.Literal:
        if value in inner:
            return value
        raise ValueError(f"«{name}» es uno de: {', '.join(map(str, inner))}.")
    if origin is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
    elif origin in (int, float):
        if isinstance(value, str):
            try:
                value = float(value) if origin is float or "." in value else int(value)
            except ValueError:
                pass
        if isinstance(value, (int, float)) and not isinstance(value, bool) and (origin is float or value == int(value)):
            return origin(value)
    elif origin is str:
        if isinstance(value, str):
            return value
    elif origin in (list, dict):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if isinstance(value, origin):
            if origin is list and inner:
                return [convert(item, inner[0], name) for item in value]
            if origin is dict and len(inner) == 2:
                return {str(k): convert(item, inner[1], name) for k, item in value.items()}
            return value
    wanted = {str: "un texto", int: "un número entero", float: "un número", bool: "true o false",
              list: "una lista", dict: "un objeto"}[origin]
    raise ValueError(f"«{name}» tiene que ser {wanted}.")


def blocks(result):
    """Lo que devuelve una herramienta, como contenido MCP."""
    out = []
    for part in result if isinstance(result, (list, tuple)) else [result]:
        if isinstance(part, Image):
            out.append({"type": "image", "data": base64.b64encode(part.data).decode(),
                        "mimeType": f"image/{part.format}"})
        else:
            out.append({"type": "text", "text": part if isinstance(part, str)
                        else json.dumps(part, ensure_ascii=False)})
    return out


class MCPServer:
    def __init__(self, name, instructions=""):
        self.name, self.instructions, self.tools = name, instructions, {}
        self.lock = threading.Lock()
        self.cancelled = set()

    def tool(self, name, description, annotations=None):
        def register(fn):
            self.tools[name] = Tool(name, description, fn, annotations or {})
            return fn
        return register

    # Para las pruebas y para quien lo use sin proceso aparte.
    async def list_tools(self):
        return list(self.tools.values())

    async def call_tool(self, name, arguments):
        tool = self.tools[name]
        return [Text(b["text"]) if b["type"] == "text" else b
                for b in blocks(tool.fn(**tool.arguments(arguments)))]

    def call(self, params):
        tool = self.tools.get(params.get("name"))
        if tool is None:
            return {"content": blocks(f"No existe la herramienta «{params.get('name')}»."), "isError": True}
        try:
            return {"content": blocks(tool.fn(**tool.arguments(params.get("arguments") or {}))), "isError": False}
        except Exception as exc:        # el modelo lo lee y puede corregir; el conector sigue
            return {"content": blocks(f"{tool.name}: {exc or type(exc).__name__}"), "isError": True}

    def answer(self, method, params):
        """La respuesta a una petición que no es ejecutar una herramienta, o None si no se conoce."""
        if method == "initialize":
            asked = params.get("protocolVersion")
            return {"protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": self.name, "version": "1"}, "instructions": self.instructions}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [tool.listed() for tool in self.tools.values()]}
        return None

    def serve(self, source, sink):
        """Atiende hasta que se cierre la entrada. Las herramientas, en este hilo; leer, en otro."""
        def send(message):
            with self.lock:
                sink.write((json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n").encode())
                sink.flush()

        calls = queue.Queue()

        def read():
            try:
                for line in source:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
                        continue
                    method, number = message["method"], message.get("id")
                    params = message.get("params") if isinstance(message.get("params"), dict) else {}
                    if method == "notifications/cancelled":
                        self.cancelled.add(params.get("requestId"))
                    if number is None:
                        continue
                    if method == "tools/call":
                        calls.put((number, params))
                        continue
                    result = self.answer(method, params)
                    send({"id": number, "result": result} if result is not None else
                         {"id": number, "error": {"code": -32601, "message": f"No existe {method}."}})
            except (OSError, ValueError):
                pass        # se cerró la conexión
            finally:
                calls.put(None)

        threading.Thread(target=read, daemon=True).start()
        while (item := calls.get()) is not None:
            number, params = item
            if number in self.cancelled:        # se canceló mientras esperaba su turno
                continue
            result = self.call(params)
            if number in self.cancelled:
                continue
            try:
                send({"id": number, "result": result})
            except OSError:
                return

    def run(self, transport="stdio"):
        # La entrada y la salida quedan solo para MCP: lo que alguien imprima va a los errores, y
        # un programa que abra el conector no hereda la entrada (en Windows se quedaría colgado).
        source, sink = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
        null = os.open(os.devnull, os.O_RDWR)
        os.dup2(null, 0)
        os.dup2(2, 1)
        sys.stdin = open(0, encoding="utf-8", closefd=False)
        sys.stdout = sys.stderr
        self.serve(source, sink)
