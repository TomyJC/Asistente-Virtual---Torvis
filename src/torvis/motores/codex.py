"""ChatGPT a través de Codex: el motor abierto con los modelos del plan del
usuario, usando el programa Codex de OpenAI instalado en su equipo.

Torvis arranca «codex app-server», la vía que OpenAI documenta para usar Codex
dentro de otra aplicación (learn.chatgpt.com/docs/app-server), y se identifica
como Torvis. Es otra puerta a la misma cuenta que chatgpt.py: sirve cuando la
organización permite Codex pero no «Sign in with ChatGPT».

- Codex inicia, guarda (en el llavero) y renueva la sesión. Torvis nunca ve un
  token ni habla por su cuenta con los servidores de Codex.
- Usa una carpeta propia (CODEX_HOME): ni lee ni cambia la configuración, los
  conectores o la sesión del Codex que el usuario usa en su terminal.
- Codex solo pone el modelo. Sus herramientas (ejecutar, editar, buscar…) se
  apagan y recibe las de Torvis: cada llamada vuelve al motor abierto, que la
  pasa por el portero. Si aun así Codex intentara usar una suya, se corta la
  orden (OWN_ITEMS).
"""
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .. import catalogo_estado, sistema
from ..mcp_oauth import LoginError
from . import Interrupted, programas
from .proveedores import MODEL, MODELS_LIMIT, ProviderError, Reply

PROVIDER, LABEL = "codex", "ChatGPT (Codex)"
LOGIN = "ia:codex"                # su estado en catalogo_estado.LOGIN_FILE
LOGIN_TIMEOUT = 600
PAGES = "https://auth.openai.com/"   # lo único que se abre en el navegador
TIMEOUT = 30
CONTEXT = 128000                  # solo para renovar la conversación a tiempo
MISSING = "Falta Codex, el programa de OpenAI. Vuelve a conectarlo en el panel de Torvis y se descarga solo."
AGAIN = "Tu sesión de Codex caducó o la cerraste. Vuelve a conectarla en el panel de Torvis."
# Sin esa primera línea, el programita se da por vencido a los 30 s aunque el
# usuario aún esté decidiendo si permite una acción.
HOW = """
Usas las herramientas desde exec, por ejemplo: text(await tools.Bash({command: "df -h"})).
Empieza siempre el código de exec con la línea // @exec: {"yield_time_ms": 600000}"""
RESULTS_CHARS = 20000
CONTINUE = "Sigue con la orden del usuario."
# Lo que Codex trae y Torvis no usa. El buscador sí («indexed»: solo páginas del
# índice de OpenAI, no una dirección cualquiera que podría llevarse datos). Quitar el entorno («environments») ya le
# quita la terminal y los archivos; esto quita el resto. code_mode_host se
# queda: los modelos actuales llaman a las herramientas desde un programita que
# Codex ejecuta aislado (sin archivos, red ni procesos). apply_patch aparece
# ahí, pero sin entorno Codex la rechaza (comprobado con codex-cli 0.169.0).
FEATURES = ("apps", "plugins", "remote_plugin", "shell_tool", "unified_exec", "multi_agent", "goals", "hooks",
            "image_generation", "view_image", "sleep_tool", "skill_search", "tool_suggest", "browser_use",
            "browser_use_external", "computer_use", "in_app_browser", "workspace_dependencies",
            "shell_snapshot", "memories")
SETTINGS = ('cli_auth_credentials_store="keyring"', 'web_search="indexed"', "project_doc_max_bytes=0",
            "skills.bundled.enabled=false", "skills.include_instructions=false",
            "include_permissions_instructions=false", "include_collaboration_mode_instructions=false",
            "agents.enabled=false", "include_environment_context=false",
            "analytics.enabled=false", 'history.persistence="none"', "check_for_update_on_startup=false",
            *(f"features.{name}=false" for name in FEATURES))
# Lo único que puede aparecer en una orden. Cualquier otra cosa (ejecutar una
# orden, editar un archivo…) sería Codex actuando sin pasar por el portero.
OWN_ITEMS = {"webSearch", "userMessage", "agentMessage", "reasoning", "plan", "dynamicToolCall", "functionCallOutput",
             "contextCompaction"}
PROBLEMS = {
    "usageLimitExceeded": "Llegaste al límite de tu plan de ChatGPT. Prueba más tarde o elige otra IA.",
    "rateLimitExceeded": "ChatGPT pide esperar un poco. Prueba en un rato.",
    "serverOverloaded": "ChatGPT está saturado. Prueba en un rato.",
    "unauthorized": AGAIN,
    "modelNotFound": "Tu cuenta ya no ofrece ese modelo. Elige otro en el panel de Torvis.",
    "contextWindowExceeded": "La conversación no cabe en ese modelo. Empieza una nueva.",
}
# Lo que Codex necesita del entorno: ninguna clave de Torvis ni de OpenAI.
ENVIRONMENT = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "TZ", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
               "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")
# Windows: sin SYSTEMROOT su red no resuelve ni «localhost» (Antigravity no arranca), y sin USERPROFILE,
# APPDATA o TEMP no sabe dónde está la sesión. Ninguna es una clave. Las usan Codex, Antigravity, Copilot y Grok.
WINDOWS_ENVIRONMENT = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE",
                       "USERNAME", "USERDOMAIN", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
                       "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES",
                       "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS")
if sistema.WINDOWS:
    ENVIRONMENT += WINDOWS_ENVIRONMENT


def home(folder=None):
    """La carpeta de Codex para Torvis."""
    return Path(folder or catalogo_estado.state_dir()) / "codex"


def program(_=None):
    """La ruta de Codex, o None: la copia que bajó Torvis o la del usuario."""
    return programas.installed(programas.CODEX) or shutil.which("codex")


def connected(folder=None):
    """True si se entró con Codex desde Torvis. Es solo una marca: la sesión
    está en el llavero y la comprueba Codex al usarla."""
    return (home(folder) / "torvis-conectado").exists()


class Server:
    """Un «codex app-server» hablando por su entrada y su salida."""
    name = "Codex"      # antigravity.Server habla igual, con otro programa

    def __init__(self, folder=None, command=None, extra=(), popen=subprocess.Popen):
        base = command or [program()]
        if not base[0]:
            raise ProviderError(MISSING)
        path = home(folder)
        work = path / "vacio"      # sin nada del usuario: Codex no trabaja con archivos
        work.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.work = str(work)
        env = {name: os.environ[name] for name in ENVIRONMENT if name in os.environ}
        options = [part for setting in (*SETTINGS, *extra) for part in ("-c", setting)]
        try:
            self.process = popen([*base, "app-server", *options], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                 cwd=self.work, env={**env, "CODEX_HOME": str(path)}, **sistema.apart())
        except OSError as exc:
            raise ProviderError(MISSING) from exc
        self.messages, self.count = queue.Queue(), 0
        threading.Thread(target=self.listen, daemon=True).start()
        try:
            from .. import __version__
            self.call("initialize", {
                "clientInfo": {"name": "torvis", "title": "Torvis", "version": __version__},
                "capabilities": {"experimentalApi": True}})
            self.send({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def listen(self):
        try:
            for line in self.process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    self.messages.put(message)
        except (OSError, ValueError):
            pass
        self.messages.put(None)

    def send(self, message):
        try:
            self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as exc:
            raise ProviderError(f"{self.name} se cerró. Vuelve a intentarlo.") from exc

    def read(self, deadline, stop=lambda: False):
        """El siguiente mensaje. ProviderError si Codex se cierra o tarda."""
        while True:
            if stop():
                raise Interrupted()
            try:
                message = self.messages.get(timeout=0.1)
            except queue.Empty:
                if time.monotonic() > deadline:
                    raise ProviderError(f"{self.name} tardó demasiado en responder.") from None
                continue
            if message is None:
                self.messages.put(None)
                raise ProviderError(f"{self.name} se cerró. Vuelve a intentarlo.")
            return message

    def request(self, method, params):
        self.count += 1
        self.send({"method": method, "id": self.count, "params": params})
        return self.count

    def call(self, method, params, stop=lambda: False, timeout=TIMEOUT):
        """Una petición y su resultado; lo demás que llegue se deja en la cola."""
        number, deadline, later = self.request(method, params), time.monotonic() + timeout, []
        try:
            while True:
                message = self.read(deadline, stop)
                if message.get("id") != number or "method" in message:
                    later.append(message)
                elif "error" in message:
                    raise self.problem(message["error"])
                else:
                    return message.get("result") or {}
        finally:
            for message in later:
                self.messages.put(message)

    def problem(self, error):
        return problem(error)

    def close(self):
        """Termina el programa y lo que haya arrancado."""
        for force in (False, True):
            try:
                sistema.stop_group(self.process.pid, force)
            except (OSError, AttributeError):
                pass
            try:
                self.process.wait(timeout=2)
                break
            except subprocess.TimeoutExpired:
                continue
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except (OSError, ValueError, AttributeError):
                pass


def problem(error):
    """Un error de Codex como texto para el usuario."""
    error = error if isinstance(error, dict) else {}
    info = error.get("codexErrorInfo") or (error.get("data") or {}).get("codexErrorInfo") \
        if isinstance(error.get("data") or {}, dict) else None
    if isinstance(info, dict):
        status = next((v.get("httpStatusCode") for v in info.values() if isinstance(v, dict)), None)
        info = "unauthorized" if status == 401 else None
    if isinstance(info, str) and info in PROBLEMS:
        return ProviderError(PROBLEMS[info])
    detail = " ".join(str(error.get("message") or "").split())[:200]
    return ProviderError(f"ChatGPT (Codex): {detail}" if detail else "Codex no terminó la respuesta.")


# --- Entrar y salir ------------------------------------------------------------------

def login(method="chatgpt", folder=None, show=None, open_browser=None, still_current=lambda: True,
          timeout=LOGIN_TIMEOUT, server=Server, install=programas.install):
    """Entra con Codex: en el navegador («chatgpt») o con un código
    («chatgptDeviceCode»), que recibe show(dirección, código). La sesión la
    guarda Codex en el llavero."""
    if open_browser is None:
        import webbrowser
        open_browser = webbrowser.open
    mark = home(folder) / "torvis-conectado"
    if server is Server:
        programas.ensure(programas.CODEX, "Codex", program, install)
    try:
        with server(folder) as codex:
            started = codex.call("account/login/start", {"type": method})
            page, code = started.get("authUrl") or started.get("verificationUrl"), started.get("userCode")
            if not isinstance(page, str) or not page.startswith(PAGES):
                raise LoginError("Codex no pudo empezar el inicio de sesión.")
            if code and show:
                show(page, str(code))
            open_browser(page)
            deadline = time.monotonic() + timeout
            while True:
                try:
                    message = codex.read(deadline, lambda: not still_current())
                except Interrupted:
                    raise LoginError("Se canceló este inicio de sesión.", "cancelado") from None
                if message.get("method") == "account/login/completed":
                    break
            if (message.get("params") or {}).get("success") is not True:
                raise LoginError("ChatGPT no completó el inicio de sesión. Puede que tu organización no permita "
                                 "Codex, o que se cerrara la página.")
            if not still_current():
                codex.call("account/logout", None)
                raise LoginError("Se canceló este inicio de sesión.", "cancelado")
            mark.touch(mode=0o600)
    except ProviderError as exc:
        raise LoginError(str(exc)) from None


def logout(folder=None, server=Server):
    """Cierra la sesión de Torvis en Codex (la de la terminal no se toca)."""
    if connected(folder):
        with server(folder) as codex:
            codex.call("account/logout", None)
        (home(folder) / "torvis-conectado").unlink(missing_ok=True)


def login_state():
    """Cómo va el inicio de sesión, para el panel. El código de un solo uso
    está mientras se espera: el usuario tiene que escribirlo en la página."""
    state = catalogo_estado.read_login().get(LOGIN)
    state = state if isinstance(state, dict) else {}
    return {name: state.get(name) for name in ("estado", "error", "codigo", "direccion")}


def models(folder=None, server=Server):
    """Los modelos que Codex ofrece a esta cuenta, en su orden."""
    with server(folder) as codex:
        if not (codex.call("account/read", {}) or {}).get("account"):
            raise ProviderError(AGAIN)
        found, cursor = [], None
        for _ in range(10):
            page = codex.call("model/list", {"cursor": cursor} if cursor else {})
            found += page.get("data") or []
            cursor = page.get("nextCursor")
            if not cursor:
                break
    return [{"value": m["id"], "label": str(m.get("displayName") or m["id"])[:80],
             **({"recomendado": True} if m.get("isDefault") else {})} for m in found
            if isinstance(m, dict) and not m.get("hidden") and isinstance(m.get("id"), str)
            and MODEL.fullmatch(m["id"])][:MODELS_LIMIT]


# --- Conversar ----------------------------------------------------------------------------

class CodexClient:
    """Lo que el motor abierto espera de un proveedor (proveedores.Client).
    Cada orden abre la suya: dos a la vez no se mezclan."""
    protocol, label, provider, context = PROVIDER, LABEL, PROVIDER, CONTEXT
    native_search = True               # trae buscador: no hace falta Tavily
    address = "https://chatgpt.com"    # solo para avisar de que sale del equipo: quien llama es Codex

    def __init__(self, model, folder=None, server=Server):
        if not model:
            raise ValueError("Falta el modelo del motor abierto.")
        self.model, self.folder, self.server = model, folder, server

    def order(self, running=None):
        return Order(self, running)


class Order:
    """Una orden. Codex lleva su propio bucle y se para en cada herramienta
    hasta recibir el resultado: chat() devuelve esa llamada al motor abierto, y
    el siguiente chat() le entrega lo que salió."""

    def __init__(self, client, running=None):
        self.client, self.running = client, running
        self.codex = self.tools = self.waiting = None

    def close(self):
        if self.codex is not None:
            self.codex.close()
            if self.running is not None:
                self.running.discard(self.codex.process.pid)
        self.codex = self.waiting = None

    def chat(self, messages, tools, on_text=None, cancel=None, deadline=None):
        deadline = deadline or time.monotonic() + 300

        def stop():
            return cancel is not None and cancel.is_set()
        last = messages[-1]
        if self.waiting and tools == self.tools and last.get("tool_call_id") == self.waiting[1]:
            self.codex.send({"id": self.waiting[0], "result": {"success": True, "contentItems": output(last)}})
            self.waiting = None
        else:
            # Orden nueva, o se cargaron herramientas (ToolSearch): Codex las
            # fija al empezar, así que se sigue en una conversación nueva.
            self.begin(messages, tools, stop)
        return self.listen(on_text, stop, deadline)

    def begin(self, messages, tools, stop):
        self.close()
        without = {} if self.client.native_search else {"extra": ('web_search="disabled"',)}
        self.codex, self.tools = self.client.server(self.client.folder, **without), list(tools)
        if self.running is not None:
            self.running.add(self.codex.process.pid)   # tampoco Codex puede aprobar nada
        if not (self.codex.call("account/read", {}, stop) or {}).get("account"):
            raise ProviderError(AGAIN)
        thread = self.codex.call("thread/start", {
            "model": self.client.model, "cwd": self.codex.work, "ephemeral": True, "environments": [],
            "approvalPolicy": "never", "sandbox": "read-only",
            "baseInstructions": "\n\n".join(m["content"] for m in messages if m["role"] == "system") + HOW,
            "dynamicTools": [{"type": "function", "name": t["function"]["name"],
                              "description": t["function"].get("description") or "",
                              "inputSchema": t["function"].get("parameters") or {"type": "object", "properties": {}}}
                             for t in tools]}, stop)
        self.thread = (thread.get("thread") or {}).get("id")
        talk = [m for m in messages if m["role"] != "system"]
        text = talk.pop()["content"] if talk and talk[-1]["role"] == "user" else CONTINUE
        items = [item for m in talk for item in history(m)]
        if items:
            self.codex.call("thread/inject_items", {"threadId": self.thread, "items": items}, stop)
        # «low»: por voz importa más contestar pronto que pensar mucho.
        self.codex.call("turn/start", {"threadId": self.thread, "effort": "low",
                                       "input": [{"type": "text", "text": text}]}, stop)

    def listen(self, on_text, stop, deadline):
        reply, heard = Reply(), None
        while True:
            message = self.codex.read(deadline, stop)
            method, data = message.get("method"), message.get("params") or {}
            if method == "item/agentMessage/delta":
                text = str(data.get("delta") or "")
                if heard not in (None, data.get("itemId")) and reply.text:
                    text = "\n" + text     # otro mensaje: que no se peguen dos frases
                heard = data.get("itemId")
                reply.text += text
                if on_text and text:
                    on_text(text)
            elif method == "item/completed" and (data.get("item") or {}).get("type") == "webSearch":
                found = data["item"].get("results")
                if found:
                    reply.read.append(json.dumps(found, ensure_ascii=False)[:RESULTS_CHARS])
                else:
                    reply.unseen = True
            elif method == "item/completed" and (data.get("item") or {}).get("type") == "agentMessage" \
                    and heard != data["item"].get("id"):
                text, heard = str(data["item"].get("text") or ""), data["item"].get("id")   # llegó entero
                reply.text += text
                if on_text and text:
                    on_text(text)
            elif method == "item/tool/call" and "id" in message:
                self.waiting = (message["id"], str(data.get("callId")))
                reply.calls = [{"id": self.waiting[1], "name": str(data.get("tool") or ""),
                                "arguments": data.get("arguments")}]
                return reply
            elif method == "item/started" and (data.get("item") or {}).get("type") not in (
                    OWN_ITEMS if self.client.native_search else OWN_ITEMS - {"webSearch"}):
                self.close()
                raise ProviderError("Codex intentó usar una herramienta suya, sin los permisos de Torvis. "
                                    "Paré la orden.")
            elif method == "thread/tokenUsage/updated":
                reply.tokens = int(((data.get("tokenUsage") or {}).get("last") or {}).get("totalTokens") or 0)
            elif method == "turn/completed":
                turn = data.get("turn") or {}
                if turn.get("status") != "completed":
                    raise problem(turn.get("error"))
                return reply
            elif method and "id" in message:
                # Permisos o preguntas de Codex: Torvis pregunta por su cuenta.
                self.codex.send({"id": message["id"], "error": {"code": -32601, "message": "No disponible."}})


def output(message):
    return [{"type": "inputText", "text": message.get("content") or ""},
            *({"type": "inputImage", "imageUrl": f"data:{kind};base64,{data}"}
              for kind, data in message.get("images") or [])]


def history(message):
    """Un mensaje anterior (ver proveedores.py) como elementos para Codex."""
    role, text = message["role"], message.get("content") or ""
    if role == "tool":
        yield {"type": "function_call_output", "call_id": message["tool_call_id"], "output": text}
        images = [{"type": "input_image", "image_url": f"data:{kind};base64,{data}"}
                  for kind, data in message.get("images") or []]
        if images:
            yield {"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": f"Imagen que devolvió {message['name']}:"}, *images]}
        return
    if text:
        yield {"type": "message", "role": role,
               "content": [{"type": "output_text" if role == "assistant" else "input_text", "text": text}]}
    for call in message.get("tool_calls") or []:
        arguments = call["arguments"] if isinstance(call["arguments"], dict) else {}
        yield {"type": "function_call", "call_id": call["id"], "name": call["name"],
               "arguments": json.dumps(arguments, ensure_ascii=False)}
