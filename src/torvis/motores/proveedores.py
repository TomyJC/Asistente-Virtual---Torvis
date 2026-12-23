"""Hablar con la IA del motor abierto: Ollama (su API propia) o cualquier
servicio compatible con OpenAI (OpenRouter, Groq, OpenAI, LM Studio…).

Solo biblioteca estándar. La petición corre en un hilo aparte para poder
cortarla en cuanto el usuario dice «Torvis, para»: se cierra la conexión y
Ollama deja de generar. No se siguen redirecciones: la clave solo va a la
dirección configurada.

Ollama va por /api/chat y no por su API compatible con OpenAI porque esta
ignora el tamaño de contexto: se queda en 4096 tokens y recorta el principio
de la conversación, justo donde están las reglas de Torvis (medido el 14 de
diciembre de 2026 con Ollama 0.40.16).
"""
import http.client
import json
import queue
import re
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import Interrupted

# https a cualquier sitio; http solo a este equipo. Sin usuario, consulta ni
# fragmento: la dirección no puede llevar datos escondidos.
ADDRESS = re.compile(r"https://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[A-Za-z0-9._~/-]*)?"
                     r"|http://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?(?:/[A-Za-z0-9._~/-]*)?")

# protocolo, dirección predeterminada y nombre para los mensajes.
PROVIDERS = {
    "ollama": ("ollama", "http://127.0.0.1:11434", "Ollama"),
    "openrouter": ("openai", "https://openrouter.ai/api/v1", "OpenRouter"),
    "groq": ("openai", "https://api.groq.com/openai/v1", "Groq"),
    "openai": ("openai", "https://api.openai.com/v1", "OpenAI"),
    # Sus direcciones compatibles con OpenAI, según la documentación de cada uno.
    "gemini": ("openai", "https://generativelanguage.googleapis.com/v1beta/openai", "Google Gemini"),
    "mistral": ("openai", "https://api.mistral.ai/v1", "Mistral"),
    "deepseek": ("openai", "https://api.deepseek.com", "DeepSeek"),
    "xai": ("openai", "https://api.x.ai/v1", "xAI (Grok)"),
    # Claude con clave, de pago por uso (claude_api.py). Con el plan, por Claude Code.
    "anthropic": ("anthropic", "https://api.anthropic.com/v1", "Claude (API)"),
    # Con el plan del usuario en vez de una clave (chatgpt.py).
    "chatgpt": ("responses", "https://api.openai.com/v1", "ChatGPT"),
    "compatible": ("openai", None, "el proveedor"),
}
# Lo que puede ser el nombre de un modelo (config.SETTINGS lo comprueba igual).
MODEL = re.compile(r"[A-Za-z0-9._:/@-]{1,120}")
MODELS_LIMIT = 1000
# Los que siempre necesitan clave.
NEEDS_KEY = {"chatgpt", "openrouter", "groq", "openai", "gemini", "mistral", "deepseek", "xai", "anthropic"}
ERROR_CHARS = 200
# Modelos que no conversan: voz, imagen, vectores, filtros y los de completar.
NOT_CHAT = re.compile(r"whisper|tts|embed|dall-e|image|moderation|guard|transcri|realtime|audio|sora|"
                      r"babbage|davinci", re.IGNORECASE)


# Un asistente copia datos (horas, rutas, cifras): no se castiga repetir lo que
# ya salió. qwen3.5:4b viene con presence_penalty 1.5 y, con «14:14» delante,
# decía «las 14:14 y cuarto». Medido el 15 de diciembre de 2026: la hora bien 22
# de 24 veces en vez de 16; bajar además temperature no mejoró nada.
PRECISE = {"presence_penalty": 0}


class ProviderError(RuntimeError):
    """Un fallo del proveedor que se puede decir al usuario tal cual."""


@dataclass
class Reply:
    text: str = ""
    calls: list = field(default_factory=list)   # [{"id", "name", "arguments"}]
    tokens: int = 0                             # contexto usado en esta llamada
    read: list = field(default_factory=list)    # lo que encontró el buscador propio de la IA
    unseen: bool = False                        # buscó, pero no dice qué leyó
    blocks: list = field(default_factory=list)  # la respuesta tal cual, para devolvérsela (claude_api.py)


def free(name, pricing):
    """Gratis si lo dice el nombre («…:free») o si sus dos precios son cero."""
    if name.endswith(":free"):
        return True
    try:
        return float(pricing["prompt"]) == 0 and float(pricing["completion"]) == 0
    except (KeyError, TypeError, ValueError):
        return False


def local(url):
    """True si la dirección es de este equipo (nada sale de él)."""
    return (urlsplit(url).hostname or "") in {"127.0.0.1", "localhost", "::1"}


class Client:
    def __init__(self, provider, model, address=None, key=None, context=16384, timeout=300):
        if provider not in PROVIDERS:
            raise ValueError("Proveedor desconocido.")
        self.protocol, default, self.label = PROVIDERS[provider]
        self.provider = provider
        self.address = (address or default or "").rstrip("/")
        if not ADDRESS.fullmatch(self.address):
            raise ValueError("La dirección del motor debe ser https://… o http:// a este equipo.")
        if not model:
            raise ValueError("Falta el modelo del motor abierto.")
        self.model = model
        self.key = key
        # ChatGPT y Claude traen buscador: no hace falta Tavily.
        self.native_search = self.protocol in ("responses", "anthropic")
        self.able = None   # qué admite el modelo (claude_api.py)
        self.context = int(context)
        self.timeout = timeout

    def authorization(self):
        """La cabecera con la clave, o con el token vigente de una sesión."""
        key = self.key.token() if hasattr(self.key, "token") else self.key
        if self.protocol == "anthropic":
            from . import claude_api
            return claude_api.headers(key, "" if self.model == "-" else self.model)
        return {"Authorization": "Bearer " + key} if key else {}

    # --- Petición --------------------------------------------------------------

    def chat(self, messages, tools, on_text=None, cancel=None, deadline=None):
        """Manda la conversación y devuelve la respuesta. El texto llega a
        on_text a trozos mientras se genera."""
        if self.protocol == "ollama":
            path, body = "/api/chat", {
                "model": self.model, "stream": True, "think": False,
                "options": {"num_ctx": self.context, **PRECISE},
                "messages": [ollama_message(m) for m in messages], "tools": tools}
        elif self.protocol == "responses":
            from . import chatgpt
            path, body = "/responses", chatgpt.body(self.model, messages, tools, self.native_search)
        elif self.protocol != "anthropic":
            path, body = "/chat/completions", {
                "model": self.model, "stream": True, "stream_options": {"include_usage": True},
                "messages": [o for m in messages for o in openai_messages(m)], "tools": tools}
        try:
            if self.protocol == "anthropic":
                from . import claude_api
                return claude_api.talk(self, messages, tools, on_text, cancel, deadline)
            return self.receive(self.stream(path, body, cancel, deadline), on_text)
        except ProviderError as exc:
            if not (self.native_search and getattr(exc, "unsupported", False)):
                raise
        self.native_search = False   # esta cuenta o este modelo no admite el buscador: seguir sin él
        return self.chat(messages, tools, on_text, cancel, deadline)

    def choose_tool(self, messages, tools, cancel=None, deadline=None):
        """Una respuesta que es por fuerza una llamada a herramienta, o None. Solo con
        Ollama (salida estructurada); el JSON no se lee en voz alta. «ninguna» deja que el
        modelo conteste con palabras."""
        if self.protocol != "ollama" or not tools:
            return None
        names = [tool["function"]["name"] for tool in tools]
        schema = {"type": "object", "required": ["herramienta", "argumentos"], "properties": {
            "herramienta": {"type": "string", "enum": [*names, "ninguna"]}, "argumentos": {"type": "object"}}}
        body = {"model": self.model, "stream": True, "think": False, "format": schema,
                "options": {"num_ctx": self.context, **PRECISE},
                "messages": [ollama_message(m) for m in messages], "tools": tools}
        try:
            reply = self.receive(self.stream("/api/chat", body, cancel, deadline), None)
        except ProviderError:
            return None
        if reply.calls:
            return reply
        try:
            chosen = json.loads(reply.text or "{}")
        except ValueError:
            return None
        name = chosen.get("herramienta") if isinstance(chosen, dict) else None
        if name not in names:
            return None
        arguments = chosen.get("argumentos")
        return Reply(tokens=reply.tokens, calls=[{"id": new_id(), "name": name,
                                                  "arguments": arguments if isinstance(arguments, dict) else {}}])

    def receive(self, lines, on_text):
        reply, partial = Reply(), {}
        for line in lines:
            if self.protocol == "ollama":
                self.ollama_line(line, reply, on_text)
            elif self.protocol == "responses":
                self.responses_line(line, reply, partial, on_text)
            else:
                self.openai_line(line, reply, partial, on_text)
        if self.protocol == "responses":
            if not partial.get("done"):
                raise self.broken(ConnectionError())
            return reply
        for index in sorted(partial):
            call = partial[index]
            reply.calls.append({"id": call["id"] or new_id(), "name": call["name"],
                                "arguments": parse_arguments(call["arguments"])})
        return reply

    def stream(self, path, body, cancel, deadline):
        """Las líneas de la respuesta. Se corta con cancel o al pasar deadline."""
        lines, held = queue.Queue(), {}
        threading.Thread(target=self.fetch, args=(path, body, lines, held), daemon=True).start()
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise Interrupted()
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("La tarea superó el límite de tiempo; puede haber cambios ya realizados.")
                try:
                    kind, value = lines.get(timeout=0.1)
                except queue.Empty:
                    continue
                if kind == "line":
                    yield value
                elif kind == "end":
                    return
                else:
                    raise value
        finally:
            sock = held.get("sock")
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def fetch(self, path, body, lines, held):
        url = urlsplit(self.address)
        kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        connection = kind(url.hostname, url.port, timeout=self.timeout)
        try:
            try:
                connection.connect()
            except OSError:
                lines.put(("error", self.unreachable()))
                return
            held["sock"] = connection.sock
            headers = {"Content-Type": "application/json", **self.authorization()}
            connection.request("POST", url.path + path, body=json.dumps(body).encode(), headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                lines.put(("error", self.refusal(response.status, response.read(4000))))
                return
            for line in response:
                lines.put(("line", line))
            lines.put(("end", None))
        except Exception as exc:   # se lanza en el hilo que espera, no aquí
            lines.put(("error", exc if isinstance(exc, ProviderError) else self.broken(exc)))
        finally:
            connection.close()

    # --- Modelos disponibles ----------------------------------------------------------

    def get(self, path, timeout):
        """(estado, cuerpo) de una consulta, sin seguir redirecciones."""
        url = urlsplit(self.address)
        kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        connection = kind(url.hostname, url.port, timeout=timeout)
        headers = self.authorization()
        try:
            connection.request("GET", url.path + path, headers=headers)
            response = connection.getresponse()
            return response.status, response.read(8 * 1024 * 1024)
        except (OSError, http.client.HTTPException) as exc:
            raise self.unreachable() from exc
        finally:
            connection.close()

    def check_key(self, timeout=8):
        """Falla si el servicio rechaza la clave. OpenRouter lista sus modelos
        sin ella, así que su clave se prueba aparte."""
        if self.provider == "openrouter":
            status, raw = self.get("/key", timeout)
            if status in (401, 403):
                raise self.refusal(status, raw)

    def models(self, timeout=8):
        """Los modelos del proveedor, para elegir en el panel: [{"value",
        "label", "detalle"?, "gratis"?}]. Solo los que sirven a Torvis: los
        gratuitos primero y, de cada clase, los más nuevos."""
        path = {"ollama": "/api/tags", "anthropic": "/models?limit=1000"}.get(self.protocol, "/models")
        status, raw = self.get(path, timeout)
        if status != 200:
            raise self.refusal(status, raw)
        data = decode(raw) or {}
        if self.protocol == "anthropic":
            from . import claude_api
            return [m for m in claude_api.models(data) if MODEL.fullmatch(m["value"])][:MODELS_LIMIT]
        if self.protocol == "responses":
            # Los de esta cuenta, en el orden de ChatGPT.
            return [{"value": m["slug"], "label": str(m.get("display_name") or m["slug"])[:80]}
                    for m in data.get("models") or [] if isinstance(m, dict) and m.get("visibility") == "list"
                    and isinstance(m.get("slug"), str) and MODEL.fullmatch(m["slug"])][:MODELS_LIMIT]
        found = []
        for item in data.get("models" if self.protocol == "ollama" else "data") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name" if self.protocol == "ollama" else "id") or "")
            if not MODEL.fullmatch(name):
                continue
            entry = {"value": name, "label": name}
            if self.protocol == "ollama":
                size = item.get("size")
                if isinstance(size, int | float):
                    entry["detalle"] = f"{size / 1e9:.1f} GB".replace(".", ",")
            else:
                abilities = item.get("supported_parameters")
                if NOT_CHAT.search(name) or isinstance(abilities, list) and "tools" not in abilities:
                    continue   # sin herramientas, Torvis no puede hacer nada con él
                if isinstance(item.get("name"), str) and item["name"].strip():
                    entry["label"] = re.sub(r"\s*\(free\)$", "", item["name"].strip()[:80])
                if free(name, item.get("pricing")):
                    entry["gratis"] = True
            created = item.get("created")
            found.append((not entry.get("gratis", False), -created if isinstance(created, int | float) else 0,
                          entry["label"].lower(), entry))
        return [entry for *_, entry in sorted(found, key=lambda f: f[:3])][:MODELS_LIMIT]

    # --- Mensajes de error -------------------------------------------------------

    def unreachable(self):
        if self.protocol == "ollama":
            return ProviderError(f"No pude conectar con Ollama en {self.address}. ¿Está encendido? "
                                 "Prueba con «systemctl start ollama».")
        return ProviderError(f"No pude conectar con {self.label} ({self.address}). Revisa tu conexión.")

    def broken(self, exc):
        return ProviderError(f"Se cortó la conexión con {self.label} ({type(exc).__name__}).")

    def refusal(self, status, raw):
        if self.protocol == "responses":
            from . import chatgpt
            if status == 401:
                return ProviderError(chatgpt.AGAIN)   # su mensaje repite parte del token
            return chatgpt.problem((decode(raw) or {}).get("error"),
                                   f"ChatGPT respondió con un error ({status}). Prueba en un rato.")
        if self.protocol == "anthropic":
            from . import claude_api
            return claude_api.problem(status, raw)
        detail = service_message(raw)
        # Gemini y xAI responden 400, no 401, a una clave que no vale.
        if status in (401, 403) or status == 400 and "api key" in detail.lower():
            return ProviderError(f"{self.label} rechazó la clave. Vuelve a conectarlo con "
                                 f"«torvis --conectar-ia {self.provider}».")
        if status == 429:
            return ProviderError(f"{self.label} está limitando las peticiones (cuota o demasiadas seguidas). "
                                 "Prueba en un rato.")
        if self.protocol == "ollama" and status == 404:
            return ProviderError(f"El modelo «{self.model}» no está descargado. "
                                 f"Descárgalo con «ollama pull {self.model}».")
        if "does not support tools" in detail:
            return ProviderError(f"El modelo «{self.model}» no sabe usar herramientas. Elige otro.")
        return ProviderError(f"{self.label} respondió con un error ({status}): {detail}".rstrip(": "))

    # --- Lectura del streaming -------------------------------------------------

    def ollama_line(self, line, reply, on_text):
        event = decode(line)
        if event is None:
            return
        if event.get("error"):
            raise ProviderError(f"Ollama: {str(event['error'])[:ERROR_CHARS]}")
        message = event.get("message") or {}
        text = message.get("content") or ""
        if text:
            reply.text += text
            if on_text:
                on_text(text)
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            reply.calls.append({"id": call.get("id") or new_id(), "name": str(function.get("name") or ""),
                                "arguments": parse_arguments(function.get("arguments"))})
        if event.get("done"):
            reply.tokens = int(event.get("prompt_eval_count") or 0) + int(event.get("eval_count") or 0)

    def responses_line(self, line, reply, partial, on_text):
        from . import chatgpt
        event = chatgpt.event(line)
        kind = event.get("type") if event else None
        response = event.get("response") if event and isinstance(event.get("response"), dict) else {}
        if kind == "response.output_text.delta":
            text = str(event.get("delta") or "")
            reply.text += text
            if on_text and text:
                on_text(text)
        elif kind == "response.output_item.done" and (event.get("item") or {}).get("type") == "web_search_call":
            reply.unseen = True
        elif kind == "response.output_item.done" and (event.get("item") or {}).get("type") == "function_call":
            item = event["item"]
            reply.calls.append({"id": str(item.get("call_id") or new_id()), "name": str(item.get("name") or ""),
                                "arguments": parse_arguments(item.get("arguments"))})
        elif kind == "response.completed":
            # Solo entonces vale la respuesta: un límite puede llegar a mitad.
            partial["done"] = True
            reply.tokens = int((response.get("usage") or {}).get("total_tokens") or 0)
        elif kind in ("response.failed", "response.incomplete", "error"):
            raise chatgpt.problem(response.get("error") or event.get("error") or event,
                                  "ChatGPT no terminó la respuesta. Vuelve a intentarlo.")

    def openai_line(self, line, reply, partial, on_text):
        text = line.decode("utf-8", errors="replace").strip()
        if not text.startswith("data:"):
            return
        data = text[5:].strip()
        if data == "[DONE]":
            return
        event = decode(data.encode())
        if event is None:
            return
        if event.get("error"):
            error = event["error"]
            raise ProviderError(f"{self.label}: {str(error.get('message') if isinstance(error, dict) else error)}"
                                [:ERROR_CHARS])
        if event.get("usage"):
            reply.tokens = int(event["usage"].get("total_tokens") or 0)
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                reply.text += delta["content"]
                if on_text:
                    on_text(delta["content"])
            # Los argumentos de una llamada llegan a trozos, por índice.
            for fragment in delta.get("tool_calls") or []:
                call = partial.setdefault(fragment.get("index", 0), {"id": "", "name": "", "arguments": ""})
                function = fragment.get("function") or {}
                call["id"] = fragment.get("id") or call["id"]
                call["name"] += function.get("name") or ""
                call["arguments"] += function.get("arguments") or ""


# --- Formatos de mensaje ----------------------------------------------------------
# Torvis guarda la conversación en un formato propio:
#   {"role": "system" | "user", "content"}
#   {"role": "assistant", "content", "tool_calls": [{"id", "name", "arguments": dict}]}
#   {"role": "tool", "tool_call_id", "name", "content"}

def ollama_message(message):
    if message["role"] == "assistant":
        out = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("tool_calls"):
            out["tool_calls"] = [{"function": {"name": c["name"], "arguments": c["arguments"]
                                               if isinstance(c["arguments"], dict) else {}}}
                                 for c in message["tool_calls"]]
        return out
    if message["role"] == "tool":
        out = {"role": "tool", "content": message["content"], "tool_name": message["name"]}
        if message.get("images"):
            out["images"] = [data for _, data in message["images"]]
        return out
    return {"role": message["role"], "content": message["content"]}


def openai_messages(message):
    """Uno o dos mensajes: el resultado de una herramienta solo admite texto,
    así que sus imágenes van detrás, en un mensaje del usuario."""
    yield openai_message(message)
    if message["role"] == "tool" and message.get("images"):
        yield {"role": "user", "content": [{"type": "text", "text": f"Imagen que devolvió {message['name']}:"}]
               + [{"type": "image_url", "image_url": {"url": f"data:{kind};base64,{data}"}}
                  for kind, data in message["images"]]}


def openai_message(message):
    if message["role"] == "assistant":
        out = {"role": "assistant", "content": message.get("content") or None}
        if message.get("tool_calls"):
            out["tool_calls"] = [{"id": c["id"], "type": "function",
                                  "function": {"name": c["name"], "arguments": json.dumps(
                                      c["arguments"] if isinstance(c["arguments"], dict) else {},
                                      ensure_ascii=False)}}
                                 for c in message["tool_calls"]]
        return out
    if message["role"] == "tool":
        return {"role": "tool", "tool_call_id": message["tool_call_id"], "content": message["content"]}
    return {"role": message["role"], "content": message["content"]}


def parse_arguments(raw):
    """Los argumentos de una llamada como dict, o None si no son JSON válido
    (el motor se lo dice al modelo en vez de adivinar)."""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def decode(raw):
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def service_message(raw):
    """El motivo que da el servicio, corto y en una línea."""
    event = decode(raw) or {}
    error = event.get("error")
    if isinstance(error, dict):
        error = error.get("message")
    if not error:
        error = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    text = str(error or "")
    return " ".join(text.split())[:ERROR_CHARS]


def new_id():
    return "call_" + uuid.uuid4().hex[:12]


def pull(address, model, timeout=3600):
    """Pide a Ollama que descargue un modelo. Tarda lo que pese; no hay progreso
    aquí, solo el resultado. Lanza ProviderError si no se pudo."""
    if not MODEL.fullmatch(model or ""):
        raise ProviderError("Nombre de modelo no válido.")
    url = urlsplit(address)
    kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    connection = kind(url.hostname, url.port, timeout=timeout)
    try:
        body = json.dumps({"model": model, "stream": False}).encode()
        connection.request("POST", url.path + "/api/pull", body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        data = decode(response.read()) or {}
    except OSError as exc:
        raise ProviderError("No llego a Ollama. ¿Está abierto?") from exc
    finally:
        connection.close()
    if response.status != 200 or data.get("error"):
        raise ProviderError(str(data.get("error") or "Ollama no pudo descargar el modelo."))

