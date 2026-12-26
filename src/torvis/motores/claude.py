"""Motor Claude Code: lanza `claude -p` aislado con el portero de Torvis.

Claude Code llama al portero (python -m torvis.hook) antes de cada
herramienta. Lo que pide confirmación llega como un archivo .request y lo
contesta Agent.decide.
"""
import json
import os
import queue
import re
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .. import sistema
from ..policy import CONNECTOR_OPT_IN, EXTERNAL_PREFIX, TOOL_SEARCH, TOOLS, describe
from ..storage import atomic_json
from . import MAX_STEPS, Interrupted, Resultado

MIN_VERSION = (2, 1, 295)
# El instalador oficial: lo deja en ~/.local/bin, solo para el usuario, y se pone al día solo.
INSTALLER = "https://claude.ai/install.sh"
INSTALLER_WINDOWS = "https://claude.ai/install.ps1"
# Derivado de policy.TOOLS: así la lista que recibe Claude y la que acepta el
# hook no pueden desincronizarse.
TOOL_ARGUMENT = ",".join(sorted(TOOLS))


NO_BASH = """
Ahora mismo no tienes Bash, porque en este equipo falta Git para Windows. Haz lo que puedas con las demás
herramientas. Si la orden necesita Bash, dile al usuario que instale Git desde git-scm.com y reinicie Torvis.
"""


class AutoModeUnavailable(RuntimeError):
    """El modo automático de permisos no está disponible en esta sesión."""


# La CLI no devuelve un código de error distinguible, así que hay que mirar el
# texto. Se hace solo aquí: quien llama distingue por el tipo de la excepción.
_MISSING = r"unavailable|unsupported|not\s+(?:available|supported|enabled|eligible)|no\s+(?:est[aá]|disponible)"
_AUTO = r"auto|autom[aá]tic\w*"
AUTO_UNAVAILABLE = re.compile(
    rf"(?:{_AUTO}).{{0,40}}(?:{_MISSING})"
    rf"|(?:{_MISSING}).{{0,40}}(?:{_AUTO})"
    r"|invalid.{0,40}permission.?mode|permission.?mode.{0,40}invalid",
    re.I | re.S)


def failure(message, manual):
    """Traduce el texto de error de la CLI a una excepción con tipo."""
    if not manual and AUTO_UNAVAILABLE.search(message):
        return AutoModeUnavailable(message)
    return RuntimeError(message)


class StreamReader:
    """Lee sin bloquear la salida stream-json de la CLI.

    Cada línea es un evento JSON. Los trozos de texto (text_delta) se pasan a
    on_text en cuanto llegan; el evento final «result» trae la respuesta
    completa y el identificador de sesión, igual que con --output-format json.
    """

    RAW_LIMIT = 4000

    def __init__(self, pipe, on_text=None):
        self.fd = pipe.fileno()
        self.chunks = None
        if sistema.WINDOWS:
            # select no sirve con tuberías: las lee un hilo.
            self.chunks = queue.Queue()
            threading.Thread(target=self._pump, daemon=True).start()
        else:
            os.set_blocking(self.fd, False)
        self.on_text = on_text
        self.partial = b""
        self.result = None
        self.moved = time.monotonic()   # la última vez que avanzó
        self.context = 0     # tokens de contexto de la última llamada al modelo
        self.raw = ""        # líneas que no son JSON, para el mensaje de error
        self.eof = False

    def _pump(self):
        while True:
            try:
                chunk = os.read(self.fd, 65536)
            except OSError:
                chunk = b""
            self.chunks.put(chunk)
            if not chunk:
                return

    def poll(self, timeout):
        """Espera datos hasta timeout segundos y procesa lo que haya. False al
        llegar al final de la salida."""
        if self.eof:
            return False
        if self.chunks is not None:
            try:
                chunk = self.chunks.get(timeout=timeout)
            except queue.Empty:
                return True
            return self._feed(chunk)
        ready, _, _ = select.select([self.fd], [], [], timeout)
        if not ready:
            return True
        while True:
            try:
                chunk = os.read(self.fd, 65536)
            except BlockingIOError:
                return True
            if not self._feed(chunk):
                return False

    def _feed(self, chunk):
        if not chunk:
            self.eof = True
            if self.partial.strip():
                self._line(self.partial)
            return False
        *lines, self.partial = (self.partial + chunk).split(b"\n")
        for line in lines:
            self._line(line)
        return True

    def _line(self, line):
        text = line.decode("utf-8", errors="replace").strip()
        if not text:
            return
        try:
            event = json.loads(text)
        except ValueError:
            self.raw = (self.raw + text + "\n")[-self.RAW_LIMIT:]
            return
        if not isinstance(event, dict):
            return
        if event.get("type") in ("assistant", "user", "stream_event"):
            self.moved = time.monotonic()
        if event.get("type") == "result":
            self.result = event
        elif event.get("type") == "assistant":
            usage = (event.get("message") or {}).get("usage") or {}
            total = sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                                     "cache_creation_input_tokens", "output_tokens"))
            if isinstance(total, int) and total:
                self.context = total
        elif event.get("type") == "stream_event" and self.on_text:
            inner = event.get("event") or {}
            delta = inner.get("delta") or {}
            if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                self.on_text(delta.get("text", ""))


def program():
    """La ruta de Claude Code, o None. Primero ~/.local/bin, donde lo deja su instalador: no lo
    añade al PATH, y el Torvis que abre un instalador hereda el PATH de antes."""
    own = Path.home() / ".local" / "bin" / ("claude.exe" if sistema.WINDOWS else "claude")
    return str(own) if own.is_file() else shutil.which("claude")


def signed_in(run=subprocess.run):
    """False solo si Claude Code dice que nadie entró en su cuenta. Se le pregunta (medio segundo) si no
    está el archivo donde guarda la sesión; si no sabe contestar, se supone que sí, como antes."""
    cli = program()
    if cli is None:
        return False
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        if json.loads((folder / ".credentials.json").read_text(encoding="utf-8")).get("claudeAiOauth"):
            return True
    except (OSError, ValueError, AttributeError):
        pass
    try:
        done = run([cli, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                   stdin=subprocess.DEVNULL, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(done.stdout).get("loggedIn") is not False
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return True


def install(fetch=None, run=subprocess.run):
    """Instala Claude Code con el instalador oficial, en la terminal que lo ve el usuario.
    Devuelve su ruta, o None si no quedó instalado."""
    from ..instalar import download
    url = INSTALLER_WINDOWS if sistema.WINDOWS else INSTALLER
    with tempfile.TemporaryDirectory(prefix="torvis-claude-") as temp:
        script = Path(temp) / url.rsplit("/", 1)[1]
        (fetch or download)(url, script)
        if sistema.WINDOWS:
            command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-File", str(script)]
        else:
            command = ["bash", str(script)]
        run(command, check=False, timeout=900, stdin=subprocess.DEVNULL)
    return program()


def check_version(cli):
    result = subprocess.run([str(cli), "--version"], capture_output=True, text=True, timeout=10)
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", result.stdout)
    if result.returncode or not match:
        raise RuntimeError("No pude comprobar la versión de Claude Code: " + result.stderr[:300])
    version = tuple(map(int, match.groups()))
    if version < MIN_VERSION:
        raise RuntimeError("Esta versión necesita Claude Code 2.1.295 o posterior para bloquear "
                           "herramientas si el hook falla. Ejecuta ~/.local/bin/claude update.")
    return result.stdout.strip()





class ClaudeEngine:
    """Ejecuta un Turno con la CLI de Claude Code. Lee de agent lo común:
    conectores, permisos del usuario, carpeta de trabajo y entorno."""

    name = "Claude Code"
    sessions = True

    def __init__(self, agent):
        self.agent = agent

    def system_prompt(self):
        prompt = self.agent.system_prompt()
        return prompt + NO_BASH if sistema.WINDOWS and sistema.git_bash() is None else prompt

    def disallowed(self):
        """--disallowedTools con las herramientas que el usuario desactivó en
        un MCP propio: las rechaza el motor, no solo un interruptor visual."""
        names = []
        for engine, spec in self.agent.connectors.items():
            own = spec.get("propio") or {}
            names += [f"mcp__{EXTERNAL_PREFIX}{engine}__{tool}" for tool in own.get("desactivadas", [])]
        return ["--disallowedTools", ",".join(names)] if names else []

    def tools(self):
        """--tools: con conectores importados, también ToolSearch, para que
        sus herramientas (un servidor puede traer cien) se carguen solo
        cuando hagan falta en vez de ocupar contexto en cada orden."""
        return TOOL_ARGUMENT + ("," + TOOL_SEARCH if self.on_demand() else "")

    def on_demand(self):
        """Hay herramientas que se cargan bajo demanda: las de los MCP
        importados, las del catálogo y las de los conectores propios que no
        están en ALWAYS_LOADED."""
        return any(not server.get("alwaysLoad") for server in self.agent.servers().values())

    def env(self):
        if not self.on_demand():
            return self.agent.env
        # Medido con packet-tracer (111 herramientas): de 55 000 a 8 000
        # tokens por orden. Los de ALWAYS_LOADED llevan alwaysLoad y no esperan.
        return {**self.agent.env, "ENABLE_TOOL_SEARCH": "true"}

    def quick(self, system, text, timeout=60, run=subprocess.run):
        """Una consulta suelta con Haiku: sin herramientas, conectores ni ajustes
        del usuario, y sin guardar nada."""
        command = [str(self.agent.cli), "-p", "--model", "haiku", "--tools", "", "--strict-mcp-config",
                   "--mcp-config", '{"mcpServers": {}}', "--setting-sources", "", "--no-session-persistence",
                   "--max-turns", "1", "--output-format", "json", "--system-prompt", system]
        # En UTF-8 siempre: en Windows sería cp1252, que estropea las tildes y no sabe escribir un emoji.
        result = run(command, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace",
                     timeout=timeout, env=self.agent.env)
        return str(json.loads(result.stdout).get("result") or "") if result.returncode == 0 else ""

    def run(self, turn):
        agent = self.agent
        with tempfile.TemporaryDirectory(prefix="pending-", dir=agent.state_dir) as temp:
            directory = Path(temp)
            unattended = sorted(CONNECTOR_OPT_IN) if agent.moodle_auto else []
            # Con «args», Claude Code lo lanza sin consola (desde la 2.1.139). En Windows sin Git usaría
            # PowerShell, que no entiende las comillas de Bash: el portero fallaba y se bloqueaba todo.
            hook_config = [{"matcher": ".*", "hooks": [{
                "type": "command", "command": sys.executable,
                "args": ["-m", "torvis.hook", temp, "manual" if agent.manual else "auto", ",".join(agent.apps),
                         ",".join(unattended), ",".join(sorted(agent.connectors)), ",".join(sorted(agent.catalog))],
                "timeout": 260, "onFailure": "block",
            }]}]
            events = {"PreToolUse": hook_config}
            if not agent.manual:
                events["PermissionRequest"] = hook_config
            settings = {"hooks": events, "disableAllHooks": False}
            cmd = [agent.cli, "-p", "--output-format", "stream-json", "--verbose",
                   "--include-partial-messages",
                   "--tools", self.tools(),
                   *self.disallowed(),
                   "--permission-mode", "manual" if agent.manual else "auto", "--setting-sources", "",
                   "--settings", json.dumps(settings),
                   "--strict-mcp-config", "--mcp-config",
                   agent.mcp_config(),
                   "--append-system-prompt", turn.instructions,
                   "--system-prompt-snapshot", "off",
                   "--max-turns", str(MAX_STEPS)]
            if turn.previous:
                cmd.extend(["--resume", turn.previous])
                if turn.fork:
                    cmd.append("--fork-session")
            if agent.model:
                cmd.extend(["--model", agent.model])
            seen_requests, seen_events, granted = set(), set(), set()
            with tempfile.TemporaryFile(encoding="utf-8", mode="w+t") as err:
                process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                    text=True, encoding="utf-8", errors="replace", cwd=agent.workdir, env=self.env(), **sistema.apart())
                agent.running.add(process.pid)
                reader = StreamReader(process.stdout, turn.on_text)
                last_progress = time.monotonic()
                try:
                    process.stdin.write(turn.prompt)
                    process.stdin.close()
                    while process.poll() is None:
                        for path in sorted(directory.glob("*.event")):
                            if path.name not in seen_events:
                                event = json.loads(path.read_text(encoding="utf-8"))
                                if turn.on_tool:
                                    turn.on_tool(event["tool"])
                                title, detail = describe(event["tool"], event["input"])
                                if agent.verbose:
                                    turn.progress(f"Herramienta: {title}\n{detail[:1500]}")
                                seen_events.add(path.name)
                        for path in sorted(directory.glob("*.request")):
                            if path.name in seen_requests:
                                continue
                            request = json.loads(path.read_text(encoding="utf-8"))
                            allowed = agent.authorize(request, turn.approve, granted)
                            atomic_json(path.with_suffix(".response"), {"approved": allowed is True})
                            seen_requests.add(path.name)
                            reader.moved = time.monotonic()   # esperar al usuario no cuenta
                        if turn.cancel is not None and turn.cancel.is_set():
                            raise Interrupted()
                        if time.monotonic() - reader.moved > agent.timeout:
                            raise TimeoutError("La tarea dejó de avanzar; "
                                               "puede haber cambios ya realizados.")
                        if time.monotonic() - last_progress > 15:
                            if agent.verbose:
                                turn.progress("Claude sigue trabajando…")
                            last_progress = time.monotonic()
                        reader.poll(0.1)   # espera la salida en vez de dormir
                    # Lo que quede en la tubería tras salir el proceso. Con
                    # límite: un proceso nieto podría mantenerla abierta.
                    drain_until = time.monotonic() + 2
                    while reader.poll(0.1) and time.monotonic() < drain_until:
                        pass
                finally:
                    if process.poll() is None:
                        sistema.stop_group(process.pid)
                        try:
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            sistema.stop_group(process.pid, force=True)
                            process.wait()
                    if process.stdin and not process.stdin.closed:
                        process.stdin.close()
                    process.stdout.close()
                    agent.running.discard(process.pid)
                err.seek(0)
                error = err.read()
                envelope = reader.result
                if envelope and envelope.get("subtype") == "error_max_turns":
                    # La conversación queda guardada: «sigue» la continúa.
                    return Resultado(turn.halfway(), envelope.get("session_id"), reader.context)
                if process.returncode:
                    detail = error or (envelope and str(envelope.get("result") or "")) or reader.raw
                    raise failure((detail or "Claude Code terminó con error.")[:4000], agent.manual)
                if envelope is None:
                    raise RuntimeError("Claude no devolvió un resultado: " + (reader.raw or error)[:1500])
                if envelope.get("is_error"):
                    raise failure(str(envelope.get("result") or envelope.get("errors") or envelope)[:4000],
                                  agent.manual)
                answer = envelope.get("result")
                if not isinstance(answer, str) or not answer.strip():
                    raise RuntimeError("Claude terminó sin respuesta; revisa las herramientas mostradas.")
                return Resultado(answer.strip(), envelope.get("session_id"), reader.context)
