#!/usr/bin/env python3
"""Puente PreToolUse de Claude Code. Solo biblioteca estándar."""
from contextlib import suppress
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid
from torvis_policy import TOOLS, automatic


def output(decision, reason, event="PreToolUse"):
    if event == "PermissionRequest":
        verdict = {"behavior": decision}
        if decision == "deny":
            verdict["message"] = reason
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": event, "decision": verdict
        }}), flush=True)
        return
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}), flush=True)


def atomic_json(path, data):
    """Escribe JSON de forma atómica con permisos 0600.

    El temporal lleva un nombre único por escritura. Con un nombre fijo, un
    archivo huérfano de un cierre abrupto anterior impedía para siempre toda
    escritura a esa ruta, y session.json y ultima-operacion.json tienen nombre
    fijo: una interrupción a destiempo rompía la sesión y las autorizaciones.
    """
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temp)
        raise


def main():
    event = "PreToolUse"
    try:
        data = json.load(sys.stdin)
        event = data.get("hook_event_name", "PreToolUse")
        directory = Path(sys.argv[1])
        mode = sys.argv[2] if len(sys.argv) > 2 else "manual"
        if not directory.is_dir() or event not in {"PreToolUse", "PermissionRequest"}:
            output("deny", "El puente de permisos no está disponible.", event)
            return
        tool, params = data.get("tool_name"), data.get("tool_input")
        if tool not in TOOLS or not isinstance(params, dict):
            output("deny", "Herramienta no habilitada por Torvis.", event)
            return
        request_id = uuid.uuid4().hex
        atomic_json(directory / (request_id + ".event"), {"tool": tool, "input": params})
        if mode == "auto" and event == "PreToolUse":
            # No aprobar aquí: la decisión corresponde al modo auto de Claude Code.
            print("{}", flush=True)
            return
        if event == "PreToolUse" and automatic(tool, params):
            output("allow", "Lectura o acción simple incluida en la política de Torvis.")
            return
        request = directory / (request_id + ".request")
        response = directory / (request_id + ".response")
        atomic_json(request, {"tool": tool, "input": params})
        # El padre recibe y presenta las peticiones de una en una.
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if response.exists():
                result = json.loads(response.read_text())
                approved = result.get("approved") is True
                output("allow" if approved else "deny",
                       "El usuario confirmó esta acción concreta." if approved else
                       "El usuario no autorizó esta acción. No la reintentes por otra vía.", event)
                return
            time.sleep(0.1)
        output("deny", "No llegó una confirmación a tiempo.", event)
    except Exception as exc:
        output("deny", "Fallo del puente de permisos: " + type(exc).__name__, event)


if __name__ == "__main__":
    main()
