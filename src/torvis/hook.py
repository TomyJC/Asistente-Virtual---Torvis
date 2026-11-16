"""Puente de permisos de Claude Code, lanzado como `python -m torvis.hook`.

Se ejecuta una vez por llamada a herramienta, así que solo importa biblioteca
estándar y los dos módulos de Torvis que tampoco traen dependencias.
"""
import json
import sys
import time
import uuid
from pathlib import Path

from .policy import (
    ALLOWED,
    CONNECTOR_AUTO,
    CONNECTOR_CONFIRM,
    DEFAULT_APPS,
    SCREEN_ASK,
    SCREEN_LOOK,
    automatic,
    external,
    external_servers,
    opted_in,
)
from .storage import atomic_json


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


def main():
    event = "PreToolUse"
    try:
        data = json.load(sys.stdin)
        event = data.get("hook_event_name", "PreToolUse")
        directory = Path(sys.argv[1])
        mode = sys.argv[2] if len(sys.argv) > 2 else "manual"
        apps = tuple(a for a in sys.argv[3].split(",") if a) if len(sys.argv) > 3 else DEFAULT_APPS
        unattended = opted_in(sys.argv[4]) if len(sys.argv) > 4 else set()
        servers = external_servers(sys.argv[5]) if len(sys.argv) > 5 else set()
        # «ver»: el usuario pidió en esta orden que Torvis mire la pantalla.
        look = len(sys.argv) > 6 and sys.argv[6] == "ver"
        if not directory.is_dir() or event not in {"PreToolUse", "PermissionRequest"}:
            output("deny", "El puente de permisos no está disponible.", event)
            return
        tool, params = data.get("tool_name"), data.get("tool_input")
        # Las herramientas de un conector externo activo siguen el camino de
        # Bash: en modo auto decide el clasificador del motor y en modo
        # manual se pregunta. Nunca se aprueban aquí sin más.
        if (tool not in ALLOWED and not external(tool, servers)) or not isinstance(params, dict):
            output("deny", "Herramienta no habilitada por Torvis.", event)
            return
        request_id = uuid.uuid4().hex
        atomic_json(directory / (request_id + ".event"), {"tool": tool, "input": params})
        if tool in unattended:
            # El usuario eligió en su configuración no confirmar esta acción.
            output("allow", "Acción de conector que el usuario dejó sin confirmación.", event)
            return
        if tool in CONNECTOR_AUTO:
            # Lectura o acción de bajo riesgo de un conector de Torvis: la
            # política es de Torvis, no del modo de permisos del motor.
            output("allow", "Herramienta de bajo riesgo de un conector de Torvis.", event)
            return
        if tool in SCREEN_LOOK and look:
            output("allow", "El usuario pidió que Torvis mire la pantalla.", event)
            return
        if mode == "auto" and event == "PreToolUse" and tool not in CONNECTOR_CONFIRM | SCREEN_ASK:
            # No aprobar aquí: la decisión corresponde al modo auto de Claude Code.
            print("{}", flush=True)
            return
        if event == "PreToolUse" and automatic(tool, params, apps):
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
