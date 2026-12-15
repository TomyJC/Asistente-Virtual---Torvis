"""GitHub Copilot y Grok con la cuenta del usuario, por sus programas oficiales.

Los dos se dejan manejar desde otra aplicación con ACP (Agent Client Protocol),
y así lo documentan: «copilot --acp» y «grok agent stdio». Es la misma idea que
antigravity.py, del que heredan: Torvis arranca el programa sin modificar, él
guarda la sesión y habla con su empresa, y Torvis solo le da sus herramientas.

- Carpeta propia (COPILOT_HOME, GROK_HOME): no se leen ni se cambian los
  ajustes, conectores ni conversaciones del usuario en esos programas.
- Solo ven las herramientas de Torvis. Copilot, con --available-tools y los
  nombres exactos; Grok, con un perfil que solo lleva «use_tool», el paso por
  el que llama a un conector. Además, reglas que niegan lo suyo (ejecutar,
  leer, escribir, abrir páginas), y si aun así anunciara otra herramienta se
  corta la orden (Server.allowed).
- Sin sus buscadores: el de Grok abre páginas por su cuenta (nunca «live»).

Comprobado con un modelo falso que pedía a propósito «bash», «create» y
«write»: los dos contestan que no existen. Repítelo al cambiar de versión en
programas.py. Mistral Vibe 3.2.4 no pasó: seguía ofreciendo bash y solo
llegaba a un conector escribiendo código.
"""
import ctypes
import json
import os
import shutil
import signal
import subprocess
import threading
import time

from ..mcp_oauth import LoginError
from . import Interrupted, antigravity, codex, programas
from .antigravity import SERVER, Order, schema, session
from .proveedores import MODEL, MODELS_LIMIT, ProviderError

LOGIN_TIMEOUT = 600
ALIVE, LOCK = {}, threading.Lock()      # órdenes en marcha por carpeta: la última limpia


class Server(antigravity.Server):
    """Un programa con ACP. Cada uno dice cómo se arranca y cómo se cierra."""
    account = package = home_variable = ""
    traces = ()         # lo que guarda de cada conversación

    def base(self, folder):
        return home(self.account, folder)

    def program(self):
        return programas.installed(self.package)

    def variables(self):
        return {self.home_variable: str(self.home)}

    def prepare(self, instructions):
        with LOCK:
            ALIVE[self.home] = ALIVE.get(self.home, 0) + 1
            self.counted = True
        (self.folder / "vacio").mkdir(mode=0o700)
        self.connector = self.bridge() if self.tools else None
        self.known = set()

    def servers(self):
        return [{"name": SERVER, **self.connector, "env": []}] if self.connector else []

    def allowed(self, update):
        number = update.get("toolCallId")
        if update.get("sessionUpdate") == "tool_call" and self.mine(update):
            self.known.add(number)
        return number in self.known

    def problem(self, error):
        error = error if isinstance(error, dict) else {}
        data = error.get("data")
        detail = " ".join(f"{error.get('message') or ''} {data if isinstance(data, str) else ''}".split())
        low = detail.lower()
        if error.get("code") == antigravity.NEEDS_LOGIN or any(
                w in low for w in ("not logged in", "authentication required", "unauthorized", "log in", "401")):
            return ProviderError(f"Tu sesión de {self.name} caducó o la cerraste. "
                                 "Vuelve a conectarla en el panel de Torvis.")
        if any(w in low for w in ("quota", "rate limit", "usage limit", "credits", "429")):
            return ProviderError(f"Llegaste al límite de tu plan de {self.name}. Prueba más tarde o elige otra IA.")
        return ProviderError(f"{self.name}: {detail[:200]}" if detail else f"{self.name} no terminó la respuesta.")

    def close(self):
        super().close()
        with LOCK:
            if not getattr(self, "counted", False):
                return
            self.counted = False
            ALIVE[self.home] -= 1
            if not ALIVE[self.home]:     # con otra orden en marcha, sus archivos siguen en uso
                for pattern in self.traces:
                    for path in self.home.glob(pattern):
                        shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)


class Copilot(Server):
    name, account, package, home_variable = "GitHub Copilot", "copilot", programas.COPILOT, "COPILOT_HOME"
    missing = "Falta el programa de GitHub Copilot. Vuelve a conectarlo en el panel de Torvis y se descarga solo."
    traces = ("session-state", "session-store.db*", "logs", "agents/torvis-*")
    DENIED = ("shell", "write", "read", "url", "memory")

    def prepare(self, instructions):
        super().prepare(instructions)
        self.agent = self.folder.name.replace("orden-", "torvis-").replace("_", "-").lower()
        agents = self.home / "agents"
        agents.mkdir(exist_ok=True, mode=0o700)
        (agents / f"{self.agent}.agent.md").write_text(
            f"---\nname: {self.agent}\ndescription: Asistente de voz Torvis.\n---\n\n{instructions}\n",
            encoding="utf-8")

    def arguments(self):
        # Nombres exactos: con un comodín Copilot no ofrece ninguna. Sin
        # herramientas, uno que no existe: la lista vacía sería «todas».
        names = [f"{SERVER}-{t['function']['name']}" for t in self.tools] or [f"{SERVER}-ninguna"]
        return ["--acp", "--no-auto-update", "--no-custom-instructions", "--disable-builtin-mcps", "--no-ask-user",
                "--disallow-temp-dir", "--sync-session=off", "--agent", self.agent,
                *(part for name in names for part in ("--available-tools", name)),
                "--allow-tool", SERVER, *(part for rule in self.DENIED for part in ("--deny-tool", rule))]

    def variables(self):
        return {**super().variables(), "COPILOT_AUTO_UPDATE": "false", "COPILOT_PLUGIN_DIR_ONLY": "true"}

    def mine(self, update):
        return update.get("title") in {f"{SERVER}-{t['function']['name']}" for t in self.tools}

    def said(self, text):
        # Sus avisos llegan como si los dijera el modelo.
        if text.startswith("Error: "):
            raise self.problem({"message": text[7:]})
        return "" if text.startswith("Info: ") else text

    @staticmethod
    def login_command(program):
        return [program, "login", "--web-flow"]


class Grok(Server):
    name, account, package, home_variable = "Grok", "grok", programas.GROK, "GROK_HOME"
    missing = "Falta el programa de Grok. Vuelve a conectarlo en el panel de Torvis y se descarga solo."
    traces = ("sessions", "logs", "crash")
    RULES = ('[permission]\nallow = ["MCPTool(torvis__*)"]\n'
             'deny = ["Bash", "Read", "Edit", "Write", "Grep", "WebFetch"]\n')
    OFF = {name: "0" for name in (
        "GROK_WEB_FETCH", "GROK_MEMORY", "GROK_SUBAGENTS", "GROK_GOAL", "GROK_WRITE_FILE", "GROK_LSP_TOOLS",
        *(f"GROK_{app}_{what}_ENABLED" for app in ("CURSOR", "CLAUDE")
          for what in ("SKILLS", "RULES", "AGENTS", "MCPS", "HOOKS")))}

    def prepare(self, instructions):
        super().prepare(instructions)
        (self.home / "config.toml").write_text(self.RULES, encoding="utf-8")
        listed = "\n".join(
            f"- {SERVER}__{t['function']['name']}: {t['function'].get('description') or ''} "
            f"Datos: {json.dumps(schema(t), ensure_ascii=False)}" for t in self.tools)
        how = ("\n\nTus herramientas se usan con use_tool: en tool_name va su nombre y en tool_input sus datos. "
               "No hace falta search_tool, y no pases los datos en un archivo. Son estas:\n" + listed) if listed else ""
        # La lista nunca vacía: para Grok sería «todas». Con promptMode full no
        # añade su propio texto de ayudante de programación.
        (self.folder / "torvis.md").write_text(
            "---\nname: torvis\ndescription: Asistente de voz Torvis.\ntools:\n  - search_tool\n  - use_tool\n"
            "promptMode: full\n---\n\n"
            + instructions + how + "\n", encoding="utf-8")

    def arguments(self):
        return ["--no-auto-update", "agent", "--no-leader", "--agent-profile", str(self.folder / "torvis.md"), "stdio"]

    def variables(self):
        return {**super().variables(), **self.OFF, "GROK_DISABLE_AUTOUPDATER": "1"}

    def mine(self, update):
        name = ((update.get("_meta") or {}).get("x.ai/tool") or {}).get("name")
        if name == "use_tool":
            return str((update.get("rawInput") or {}).get("tool_name") or "").startswith(f"{SERVER}__")
        return name == "search_tool"

    @staticmethod
    def login_command(program):
        return [program, "login", "--oauth"]


SERVERS = {server.account: server for server in (Copilot, Grok)}


def home(account, folder=None):
    return antigravity.home(folder).with_name(account)


# --- Entrar y salir ------------------------------------------------------------------

def die_with_parent():
    """Si se cancela (muere quien espera), el programa deja de esperar también."""
    ctypes.CDLL(None).prctl(1, signal.SIGTERM)


def login(server, folder=None, still_current=lambda: True, timeout=LOGIN_TIMEOUT, popen=subprocess.Popen,
          install=programas.install):
    """Baja el programa si falta y le pide entrar: él abre el navegador y
    guarda la sesión. Torvis no ve ningún token."""
    try:
        program = install(server.package)
    except (OSError, programas.InstallError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, programas.InstallError) else "Revisa tu conexión y vuelve a intentarlo."
        raise LoginError(f"No pude descargar el programa de {server.name}. {reason}") from None
    base = home(server.account, folder)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    names = codex.ENVIRONMENT + antigravity.DESKTOP
    process = popen(server.login_command(program), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, cwd=base, preexec_fn=die_with_parent,
                    env={**{name: os.environ[name] for name in names if name in os.environ},
                         server.home_variable: str(base)})
    limit = time.monotonic() + timeout
    try:
        while process.poll() is None:
            if not still_current():
                raise LoginError("Se canceló este inicio de sesión.", "cancelado")
            if time.monotonic() > limit:
                raise LoginError("Se acabó el tiempo para entrar. Vuelve a intentarlo.")
            time.sleep(0.2)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    if not still_current():
        raise LoginError("Se canceló este inicio de sesión.", "cancelado")
    if process.returncode:
        raise LoginError(f"{server.name} no completó el inicio de sesión.")
    (base / "torvis-conectado").touch(mode=0o600)


class Account:
    """Lo que modelos.PROGRAMS y el panel esperan de cada servicio."""

    def __init__(self, server):
        self.server, self.name, self.LOGIN = server, server.name, "ia:" + server.account

    def connected(self, folder=None):
        return (home(self.server.account, folder) / "torvis-conectado").exists()

    def login(self, folder=None, still_current=lambda: True, **rest):
        login(self.server, folder, still_current, **rest)

    def logout(self, folder=None):
        """Olvida la cuenta. La de Grok está en su carpeta; la de Copilot, en el
        llavero, y puede ser la misma que el usuario usa en su terminal."""
        shutil.rmtree(home(self.server.account, folder), ignore_errors=True)

    def login_state(self):
        state = antigravity.catalogo_estado.read_login().get(self.LOGIN)
        state = state if isinstance(state, dict) else {}
        return {"estado": state.get("estado"), "error": state.get("error")}

    def models(self, folder=None, server=None):
        with (server or self.server)(folder) as program:
            found = (session(program).get("models") or {}).get("availableModels") or []
        listed = [{"value": m["modelId"], "label": str(m.get("name") or m["modelId"])[:80]} for m in found
                  if isinstance(m, dict) and isinstance(m.get("modelId"), str) and MODEL.fullmatch(m["modelId"])]
        for model in listed:
            if model["value"] == "auto":
                model["recomendado"] = True      # Copilot elige el que conviene
        return listed[:MODELS_LIMIT]

    def client(self, model):
        return AcpClient(self.server, model)


class AcpClient:
    """Lo que el motor abierto espera de un proveedor (proveedores.Client)."""
    native_search, context = False, antigravity.CONTEXT

    def __init__(self, server, model, folder=None):
        if not model:
            raise ValueError("Falta el modelo del motor abierto.")
        self.server, self.model, self.folder = server, model, folder
        self.protocol = self.provider = getattr(server, "func", server).account
        self.label = self.brand = getattr(server, "func", server).name
        self.address = {"copilot": "https://github.com", "grok": "https://x.ai"}[self.provider]

    def order(self, running=None):
        return Order(self, running)


COPILOT, GROK = Account(Copilot), Account(Grok)
__all__ = ["COPILOT", "GROK", "AcpClient", "Interrupted"]
