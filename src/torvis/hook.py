"""Puente de permisos de Claude Code, lanzado como `python -m torvis.hook`.

Se ejecuta una vez por llamada a herramienta, así que solo importa biblioteca
estándar y los dos módulos de Torvis que tampoco traen dependencias.
"""
import json
import sys
import time
import uuid
from pathlib import Path

from . import catalogo
from .policy import (
    ADMIN_FORBIDDEN,
    ADMIN_NORMAL,
    ADMIN_TOOL,
    ALLOWED,
    CONNECTOR_AUTO,
    DEFAULT_APPS,
    SCREEN_LOOK,
    admin_level,
    automatic,
    elevates,
    external,
    external_servers,
    opted_in,
    screen_unattended,
    touches_config,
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
        packages = catalogo.activos(sys.argv[6]) if len(sys.argv) > 6 else set()
        if not directory.is_dir() or event not in {"PreToolUse", "PermissionRequest"}:
            output("deny", "El puente de permisos no está disponible.", event)
            return
        tool, params = data.get("tool_name"), data.get("tool_input")
        # Las de un paquete del catálogo siguen su perfil (catalogo.py).
        group = catalogo.grupo(tool, packages, params)
        # Las herramientas de un conector externo activo siguen el camino de
        # Bash: en modo auto decide el clasificador del motor y en modo
        # manual se pregunta. Nunca se aprueban aquí sin más.
        if (tool not in ALLOWED and not external(tool, servers) and group is None) or not isinstance(params, dict):
            output("deny", "Herramienta no habilitada por Torvis.", event)
            return
        request_id = uuid.uuid4().hex
        atomic_json(directory / (request_id + ".event"), {"tool": tool, "input": params})
        if touches_config(tool, params):
            output("deny", "La configuración de Torvis y sus MCP propios solo se cambian desde su panel. "
                   "Dile al usuario dónde hacerlo (Ajustes de Torvis), sin intentarlo por otra vía.", event)
            return
        if tool == "Bash" and elevates(params.get("command")):
            output("deny", "En Torvis no se usa sudo, su ni pkexec en Bash. Para lo que necesite administrador "
                   "usa ejecutar_como_admin (conector torvis-admin): abre una terminal donde el usuario ve la "
                   "orden y pone su contraseña.", event)
            return
        ask_always = False
        if tool == ADMIN_TOOL:
            # Lo decide Torvis, no el clasificador del modo auto.
            level, why = admin_level(params.get("comando"))
            if level == ADMIN_FORBIDDEN:
                output("deny", f"Torvis no ejecuta esta orden de administrador: {why} Díselo al usuario y, "
                       "si lo necesita, explícale cómo hacerlo a mano.", event)
                return
            if level == ADMIN_NORMAL:
                output("allow", "Orden de administrador habitual: la confirmación es la contraseña que el "
                       "usuario escribe en la terminal.", event)
                return
            ask_always = True   # aviso: se pregunta antes, también en modo auto
        if tool in unattended:
            # El usuario eligió en su configuración no confirmar esta acción.
            output("allow", "Acción de conector que el usuario dejó sin confirmación.", event)
            return
        if tool in CONNECTOR_AUTO:
            # Lectura o acción de bajo riesgo de un conector de Torvis: la
            # política es de Torvis, no del modo de permisos del motor.
            output("allow", "Herramienta de bajo riesgo de un conector de Torvis.", event)
            return
        if tool in SCREEN_LOOK:
            # Mirar no pregunta: las ventanas con claves nunca se capturan
            # (pantalla.py) y la imagen no se guarda.
            output("allow", "Mirar la pantalla no necesita confirmación.", event)
            return
        if group == "nunca":
            output("deny", "Torvis no permite esta acción de este conector. Díselo al usuario.", event)
            return
        if group == "auto":
            output("allow", "Herramienta del catálogo que su perfil aprueba sin preguntar.", event)
            return
        # «siempre» (enviar, borrar) se pregunta también en modo auto.
        if mode == "auto" and group != "siempre" and not ask_always:
            # El modo auto no pregunta nunca. Torvis no aprueba aquí: decide el
            # clasificador de Claude Code, también para la pantalla (Enter,
            # Supr, clics) y los conectores que escriben. Las reglas propias
            # de las herramientas (no teclear claves, no mirar ventanas de
            # contraseñas) siguen dentro de cada herramienta.
            if event == "PreToolUse":
                print("{}", flush=True)
            else:
                # El motor quiere una confirmación: en auto no se pregunta.
                output("deny", "Lo frenó el filtro de seguridad del modo automático. Dile al usuario "
                       "qué no pudiste hacer y por qué, sin intentarlo por otra vía.", event)
            return
        if screen_unattended(tool, params):
            # Teclear sin Enter, un clic que no envía ni borra, teclas sin
            # Enter ni Supr: no pregunta. Lo arriesgado sigue preguntando.
            output("allow", "Control de pantalla sin riesgo: no envía, no borra, no es una clave.", event)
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
