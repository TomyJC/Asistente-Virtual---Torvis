"""Los conectores MCP en el motor abierto: un cliente propio, pequeño y
síncrono, sobre stdio (JSON-RPC, un mensaje por línea).

No se usa el cliente del SDK de MCP porque esconde el proceso del servidor, y
Torvis necesita su pid: los conectores y lo que lancen no pueden aprobar
nada (Agent.running), igual que con Claude Code, donde son hijos de Claude.

Los servidores son los mismos que recibe Claude (Agent.servers) y se quedan
encendidos entre órdenes: arrancar siete procesos de Python en cada orden
costaría segundos. Al cerrar Torvis se les cierra la entrada y terminan.
"""
import json
import os
import queue
import re
import signal
import subprocess
import tempfile
import threading
import time
import unicodedata

from . import Interrupted

PROTOCOL = "2025-06-18"
START_SECONDS = 30
DESCRIPTION_CHARS = 400
SEARCH_RESULTS = 5
# Los nombres de herramienta que aceptan los proveedores (OpenAI y otros).
TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


class ConnectorError(Exception):
    """Un fallo de un conector, que se cuenta al modelo como resultado."""


class Server:
    """Un servidor MCP local: un proceso con el que se habla por stdin/stdout."""

    def __init__(self, name, spec, env, cwd, running):
        self.name, self.spec, self.env, self.cwd, self.running = name, spec, env, cwd, running
        self.process = None
        self.tools = []
        self.lock = threading.Lock()
        self.pending = {}
        self.next_id = 0
        self.error_log = None

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def start(self):
        self.error_log = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [self.spec["command"], *self.spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self.error_log, cwd=self.cwd, env=self.env, start_new_session=True)
        self.running.add(self.process.pid)
        threading.Thread(target=self.read, daemon=True).start()
        deadline = time.monotonic() + START_SECONDS
        self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                    "clientInfo": {"name": "torvis", "version": "1"}}, deadline)
        self.notify("notifications/initialized")
        tools, cursor = [], None
        while True:
            page = self.request("tools/list", {"cursor": cursor} if cursor else {}, deadline)
            tools += [t for t in page.get("tools") or [] if isinstance(t, dict) and isinstance(t.get("name"), str)]
            cursor = page.get("nextCursor")
            if not cursor:
                break
        self.tools = tools

    def stderr(self):
        """La primera línea de error del servidor, para explicar por qué no arrancó."""
        if self.error_log is None:
            return ""
        self.error_log.seek(0)
        lines = self.error_log.read(4000).decode("utf-8", errors="replace").strip().splitlines()
        return lines[-1][:200] if lines else ""

    def read(self):
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if "method" in message and "id" in message:
                # Una petición del servidor (ping, roots…): Torvis no ofrece nada más.
                if message["method"] == "ping":
                    self.send({"jsonrpc": "2.0", "id": message["id"], "result": {}})
                else:
                    self.send({"jsonrpc": "2.0", "id": message["id"],
                               "error": {"code": -32601, "message": "No disponible"}})
            elif "id" in message:
                waiting = self.pending.get(message["id"])
                if waiting is not None:
                    waiting.put(message)
        for waiting in list(self.pending.values()):
            waiting.put(None)   # el servidor se cerró

    def send(self, message):
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode()
        with self.lock:
            self.process.stdin.write(data)
            self.process.stdin.flush()

    def notify(self, method, params=None):
        self.send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def request(self, method, params, deadline, cancel=None):
        with self.lock:
            self.next_id += 1
            identifier = self.next_id
        answer = self.pending[identifier] = queue.Queue()
        try:
            try:
                self.send({"jsonrpc": "2.0", "id": identifier, "method": method, "params": params})
            except (BrokenPipeError, OSError) as exc:
                raise ConnectorError(self.closed()) from exc
            while True:
                if cancel is not None and cancel.is_set():
                    self.notify("notifications/cancelled", {"requestId": identifier, "reason": "El usuario paró"})
                    raise Interrupted()
                if time.monotonic() > deadline:
                    self.notify("notifications/cancelled", {"requestId": identifier, "reason": "Tiempo agotado"})
                    raise ConnectorError(f"el conector {self.name} no respondió a tiempo.")
                try:
                    message = answer.get(timeout=0.1)
                except queue.Empty:
                    continue
                if message is None:
                    raise ConnectorError(self.closed())
                if "error" in message:
                    error = message["error"] if isinstance(message["error"], dict) else {}
                    raise ConnectorError(str(error.get("message") or "error del conector")[:300])
                return message.get("result") or {}
        finally:
            self.pending.pop(identifier, None)

    def closed(self):
        detail = self.stderr()
        return f"el conector {self.name} se cerró" + (f": {detail}" if detail else ".")

    def stop(self):
        if self.process is None:
            return
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(timeout=3)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.running.discard(self.process.pid)


class Connectors:
    """Todos los conectores de un Agent, con sus herramientas.

    El modelo ve nombres cortos («poner_musica»); el portero, el nombre
    completo («mcp__torvis-multimedia__poner_musica»), como con Claude. La
    traducción es de Torvis: el modelo no puede elegir a qué nombre completo
    corresponde un nombre corto."""

    def __init__(self, agent, reserved=()):
        self.agent = agent
        self.reserved = set(reserved)
        self.servers = {}
        self.skipped = []           # conectores que este motor aún no sabe usar
        self.failed = {}            # nombre → motivo
        self.tools = {}             # nombre corto → (servidor, herramienta MCP, nombre completo)
        self.always = set()         # nombres cortos que van en todas las peticiones
        self.started = False
        self.lock = threading.Lock()

    def start(self):
        """Arranca los servidores la primera vez, todos a la vez."""
        with self.lock:
            if self.started:
                for server in self.servers.values():
                    if not server.alive() and server.name not in self.failed:
                        self.revive(server)
                return
            self.started = True
            agent = self.agent
            hidden = self.disabled()
            for name, spec in agent.servers().items():
                if spec.get("type") == "http" or "command" not in spec:
                    self.skipped.append(name)
                    continue
                self.servers[name] = Server(name, spec, agent.env, agent.workdir, agent.running)
            threads = [threading.Thread(target=self.launch, args=(s,)) for s in self.servers.values()]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.index(hidden)

    def launch(self, server):
        try:
            server.start()
        except Exception as exc:
            self.failed[server.name] = str(exc) if isinstance(exc, ConnectorError) else (
                server.stderr() or type(exc).__name__)
            server.stop()

    def revive(self, server):
        server.stop()
        self.launch(server)

    def disabled(self):
        """Las herramientas que el usuario desactivó en un MCP propio."""
        names = set()
        for engine, spec in self.agent.connectors.items():
            own = spec.get("propio") or {}
            names |= {f"mcp__ext-{engine}__{tool}" for tool in own.get("desactivadas", [])}
        return names

    def index(self, hidden):
        from .. import agent as agent_module
        counts = {}
        for server in self.servers.values():
            for tool in server.tools:
                counts[tool["name"]] = counts.get(tool["name"], 0) + 1
        for server in self.servers.values():
            for tool in server.tools:
                full = f"mcp__{server.name}__{tool['name']}"
                if full in hidden:
                    continue
                short = tool["name"]
                if counts[short] > 1 or short in self.reserved or not TOOL_NAME.fullmatch(short):
                    short = f"{server.name}__{tool['name']}"
                if not TOOL_NAME.fullmatch(short) or short in self.tools:
                    continue
                self.tools[short] = (server, tool, full)
                if server.name in agent_module.ALWAYS_LOADED:
                    self.always.add(short)

    def deferred(self):
        return [name for name in self.tools if name not in self.always]

    def schema(self, short):
        _, tool, _ = self.tools[short]
        description = " ".join(str(tool.get("description") or "").split())[:DESCRIPTION_CHARS]
        parameters = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
        return {"type": "function", "function": {
            "name": short, "description": description,
            "parameters": parameters or {"type": "object", "properties": {}}}}

    def full_name(self, short):
        entry = self.tools.get(short)
        return entry[2] if entry else None

    def search(self, query):
        """Las herramientas que mejor encajan con la búsqueda, por palabras."""
        words = [w for w in plain(query).split() if len(w) > 2]
        exact = [name for name in self.deferred() if plain(name) == plain(query)]
        if exact:
            return exact
        scored = []
        for name in self.deferred():
            server, tool, _ = self.tools[name]
            haystack = plain(" ".join([name.replace("_", " "), server.name.replace("-", " "),
                                       str(tool.get("description") or "")]))
            score = sum(2 if w in plain(name) else 1 for w in words if w in haystack)
            if score:
                scored.append((-score, name))
        return [name for _, name in sorted(scored)[:SEARCH_RESULTS]]

    def call(self, short, arguments, deadline, cancel):
        """Llama a la herramienta y devuelve (texto, imágenes [(tipo, base64)])."""
        server, tool, _ = self.tools[short]
        if not server.alive():
            self.revive(server)
            if server.name in self.failed:
                raise ConnectorError(f"el conector {server.name} no está disponible: {self.failed[server.name]}")
        result = server.request("tools/call", {"name": tool["name"], "arguments": arguments}, deadline, cancel)
        texts, images = [], []
        for part in result.get("content") or []:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                texts.append(str(part.get("text") or ""))
            elif part.get("type") == "image" and isinstance(part.get("data"), str):
                images.append((str(part.get("mimeType") or "image/png"), part["data"]))
        if not texts and result.get("structuredContent") is not None:
            texts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
        text = "\n".join(texts) or ("(imagen)" if images else "(sin resultado)")
        if result.get("isError"):
            text = "Error: " + text
        return text, images

    def stop(self):
        for server in self.servers.values():
            server.stop()


def plain(text):
    """Minúsculas y sin tildes, para buscar «música» con «musica»."""
    text = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(c for c in text if not unicodedata.combining(c))
