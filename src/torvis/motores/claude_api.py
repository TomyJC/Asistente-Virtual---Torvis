"""Claude con una clave de API (api.anthropic.com), de pago por uso.

Es otra vía que Claude Code: aquí Claude solo pone el modelo y las
herramientas son las de Torvis, que pasan todas por el portero. El plan de
claude.ai no sirve para esto: Anthropic no permite que otros programas lo usen
fuera de Claude Code.

Se habla con la API de mensajes (versión 2026-10-21). Durante una orden se le
devuelve cada respuesta suya tal como llegó («blocks»): lleva su razonamiento
firmado y lo que encontró su buscador. Al guardar la conversación solo queda
el texto, como con las demás IA.
"""
import json
import re

from .proveedores import ProviderError, Reply, decode, new_id, parse_arguments, service_message

PROVIDER = "anthropic"
VERSION = "2026-10-21"
OUTPUT = 64000          # tope de una respuesta; cada modelo puede tener uno menor
EFFORT = "medium"       # cuánto piensa: más tarda más, y la respuesta se espera hablando
SEARCHES = 5            # búsquedas por respuesta: Anthropic las cobra aparte
PAUSES = 5              # veces que se sigue una respuesta que Claude dejó a medias
# Si un filtro de seguridad rechaza la orden por error, la responde otro Claude.
FALLBACK = re.compile(r"claude-(?:(?:fable|mythos|opus)-5|sonnet-5-5)(?:-|$)")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Torvis cambia sus herramientas a mitad de una orden (busca las de un
# conector): el razonamiento anterior se descarta en vez de dar un error.
THINKING_BETA = "thinking-binding-controls-2026-08-01"
DROP = {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}


def limits(item):
    """Lo que admite un modelo, según la lista de la propia API."""
    item = item if isinstance(item, dict) else {}
    able = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else None

    def has(*path):
        value = able
        for step in path:
            value = value.get(step) if isinstance(value, dict) else None
        return able is None or isinstance(value, dict) and value.get("supported") is True
    top = item.get("max_tokens")
    return {"output": min(OUTPUT, top) if isinstance(top, int) and top > 0 else OUTPUT,
            "thinking": has("thinking", "types", "adaptive"), "effort": has("effort", EFFORT)}


def headers(key, model=""):
    betas = [THINKING_BETA] + ([FALLBACK_BETA] if FALLBACK.match(model) else [])
    return {**({"x-api-key": key} if key else {}), "anthropic-version": VERSION,
            **({"anthropic-beta": ",".join(betas)} if model else {})}


def body(model, conversation, tools, able, search=False):
    request = {"model": model, "stream": True, "max_tokens": able["output"],
               "system": "\n\n".join(m["content"] for m in conversation if m["role"] == "system"),
               "messages": messages(conversation),
               # Las reglas y la conversación se repiten en cada paso: así cuestan mucho menos.
               "cache_control": {"type": "ephemeral"},
               "tools": [{"name": t["function"]["name"], "description": t["function"].get("description") or "",
                          "input_schema": t["function"].get("parameters") or {"type": "object"}} for t in tools]}
    if able["thinking"]:
        request["thinking"] = DROP
    if able["effort"]:
        request["output_config"] = {"effort": EFFORT}
    if FALLBACK.match(model):
        request["fallbacks"] = "default"
    if search:
        # «direct»: Claude busca él mismo, sin ejecutar código en sus servidores.
        request["tools"].append({"type": "web_search_20260318", "name": "web_search", "max_uses": SEARCHES,
                                 "allowed_callers": ["direct"]})
    return request


def messages(conversation):
    """La conversación de Torvis (ver proveedores.py) en el formato de Claude.
    Los resultados de varias herramientas van juntos en un solo mensaje."""
    out = []
    for message in conversation:
        role, text = message["role"], message.get("content") or ""
        if role == "system":
            continue
        if role == "assistant":
            content = message.get("blocks") or [
                *([{"type": "text", "text": text}] if text.strip() else []),
                *({"type": "tool_use", "id": c["id"], "name": c["name"],
                   "input": c["arguments"] if isinstance(c["arguments"], dict) else {}}
                  for c in message.get("tool_calls") or [])]
        elif role == "tool":
            images = [{"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}}
                      for kind, data in message.get("images") or []]
            content = [{"type": "tool_result", "tool_use_id": message["tool_call_id"],
                        "content": [{"type": "text", "text": text or "(sin texto)"}, *images]}]
        else:
            content = [{"type": "text", "text": text or "(vacío)"}]
        role = "assistant" if role == "assistant" else "user"
        if not content:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] = [*out[-1]["content"], *content]
        else:
            out.append({"role": role, "content": content})
    return out


class Reader:
    """Junta los eventos de una respuesta en un Reply."""

    def __init__(self, on_text=None):
        self.on_text = on_text
        self.reply = Reply()
        self.open = {}        # bloques a medias, por índice
        self.blocks = []
        self.reason = None
        self.done = False
        self.switched = False
        self.counts = {}

    def line(self, raw):
        text = raw.decode("utf-8", errors="replace").strip()
        event = decode(text[5:]) if text.startswith("data:") else None
        kind = event.get("type") if event else None
        if kind == "message_start":
            self.usage((event.get("message") or {}).get("usage"))
        elif kind == "content_block_start":
            block = dict(event.get("content_block") or {})
            self.open[event.get("index")] = (block, [])
            self.say(block.get("text") if block.get("type") == "text" else "")
        elif kind == "content_block_delta":
            self.delta(event.get("index"), event.get("delta") or {})
        elif kind == "content_block_stop":
            self.close(*self.open.pop(event.get("index"), ({}, [])))
        elif kind == "message_delta":
            delta = event.get("delta") or {}
            self.reason = delta.get("stop_reason") or self.reason
            self.usage(event.get("usage"))
        elif kind == "message_stop":
            self.done = True
        elif kind == "error":
            raise problem(200, json.dumps(event).encode())

    def say(self, text):
        if text:
            self.reply.text += text
            if self.on_text:
                self.on_text(text)

    def delta(self, index, delta):
        block, pieces = self.open.get(index, ({}, []))
        kind = delta.get("type")
        if kind == "text_delta":
            block["text"] = (block.get("text") or "") + str(delta.get("text") or "")
            self.say(str(delta.get("text") or ""))
        elif kind == "input_json_delta":
            pieces.append(str(delta.get("partial_json") or ""))
        elif kind == "thinking_delta":
            block["thinking"] = (block.get("thinking") or "") + str(delta.get("thinking") or "")
        elif kind == "signature_delta":
            block["signature"] = (block.get("signature") or "") + str(delta.get("signature") or "")
        elif kind == "citations_delta":
            block["citations"] = [*(block.get("citations") or []), delta.get("citation")]

    def close(self, block, pieces):
        kind = block.get("type")
        if kind in ("tool_use", "server_tool_use"):
            # Sin trozos vale lo que trajera el bloque al abrirse.
            arguments = parse_arguments("".join(pieces)) if pieces else block.get("input") or {}
            block["input"] = arguments if isinstance(arguments, dict) else {}
            if kind == "tool_use":
                self.reply.calls.append({"id": str(block.get("id") or new_id()), "name": str(block.get("name") or ""),
                                         "arguments": arguments})
        elif kind == "web_search_tool_result":
            # Claude sí leyó las páginas; a Torvis solo le llegan sus títulos.
            self.reply.unseen = True
        elif kind == "fallback":
            # Sigue otro Claude: lo que pidió el anterior no se ejecuta.
            self.switched = True
            self.reply.calls.clear()
        if kind and not (kind == "text" and not (block.get("text") or "").strip()):
            self.blocks.append(block)

    def usage(self, usage):
        for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
            if isinstance(usage, dict) and isinstance(usage.get(name), int):
                self.counts[name] = usage[name]
        self.reply.tokens = sum(self.counts.values())

    def result(self):
        """La respuesta entera, o None si se cortó antes del final."""
        if not self.done:
            return None
        if self.reason == "refusal":
            raise ProviderError("Claude no quiso responder a esto por sus normas de seguridad. "
                                "Prueba a pedirlo de otra forma.")
        if self.reason == "model_context_window_exceeded":
            raise ProviderError("La conversación ya no cabe en este modelo. Empieza una nueva.")
        if self.reason == "max_tokens":
            # La última llamada pudo quedar cortada: no se ejecuta ninguna.
            for call in self.reply.calls:
                call["arguments"] = None
        # Tras un cambio de modelo no vale el razonamiento del primero: se
        # devuelve solo el texto y las llamadas.
        self.reply.blocks = [] if self.switched else self.blocks
        return self.reply


def talk(client, conversation, tools, on_text, cancel, deadline):
    """Una respuesta completa. Si Claude hace una pausa (busca en internet),
    se le pide seguir con lo que llevaba."""
    able = client.able
    if able is None:
        able = client.able = capabilities(client)
    conversation, whole = list(conversation), Reply()
    intact = True   # cada tramo conserva su respuesta tal cual
    for _ in range(PAUSES):
        reader = Reader(on_text)
        for line in client.stream("/messages", body(client.model, conversation, tools, able, client.native_search),
                                  cancel, deadline):
            reader.line(line)
        reply = reader.result()
        if reply is None:
            raise client.broken(ConnectionError())
        intact = intact and not reader.switched
        whole = Reply(whole.text + reply.text, reply.calls, reply.tokens, unseen=whole.unseen or reply.unseen,
                      blocks=[*whole.blocks, *reply.blocks] if intact else [])
        if reader.reason != "pause_turn":
            return whole
        conversation.append({"role": "assistant", "content": reply.text, "blocks": reply.blocks})
    raise ProviderError("Claude dejó la respuesta a medias. Vuelve a intentarlo.")


def capabilities(client):
    """Pregunta una vez qué admite el modelo; si no contesta, lo habitual."""
    try:
        status, raw = client.get("/models/" + client.model, 8)
    except ProviderError:
        return limits(None)
    return limits(decode(raw) if status == 200 else None)


def models(data):
    """Los modelos de la cuenta, del más nuevo al más antiguo, como los da la
    API. El recomendado es el Sonnet más nuevo, el mismo que con Claude Code."""
    found = [{"value": item["id"], "label": str(item.get("display_name") or item["id"])[:80]}
             for item in data.get("data") or [] if isinstance(item, dict) and isinstance(item.get("id"), str)]
    for item in found:
        if item["value"].startswith("claude-sonnet"):
            item["recomendado"] = True
            break
    return found


def problem(status, raw):
    """Un error de la API como texto para el usuario."""
    error = (decode(raw) or {}).get("error")
    kind = str(error.get("type") or "") if isinstance(error, dict) else ""
    detail = service_message(raw)
    low = detail.lower()
    if status == 401 or kind == "authentication_error":
        return ProviderError("Claude rechazó la clave. Vuelve a conectarlo con «torvis --conectar-ia anthropic».")
    if "credit balance" in low or kind == "billing_error":
        return ProviderError("La cuenta de la API de Claude no tiene saldo. Añádelo en platform.claude.com, en "
                             "Billing: es aparte del plan de claude.ai.")
    if status == 429 or kind == "rate_limit_error":
        return ProviderError("Claude está limitando las peticiones. Prueba en un rato.")
    if status == 529 or kind == "overloaded_error":
        return ProviderError("Los servidores de Claude están saturados. Prueba en un rato.")
    failure = ProviderError(f"Claude respondió con un error ({kind or status}): {detail}".rstrip(": "))
    failure.unsupported = status == 400 and "web search" in low   # su organización lo tiene apagado
    return failure
