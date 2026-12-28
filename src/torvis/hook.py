"""El portero de Torvis: decide sobre cada llamada a herramienta.

decide() es la decisión, sin efectos, para cualquier motor. main() es el puente
de permisos de Claude Code, lanzado como `python -m torvis.hook` una vez por
llamada a herramienta: por eso solo importa biblioteca estándar y los módulos
de Torvis que tampoco traen dependencias.
"""
import json
import sys
import time
import uuid
from pathlib import Path

from . import catalogo, permisos_windows, sistema
from .policy import (
    ADMIN_CRITICAL,
    ADMIN_FORBIDDEN,
    ADMIN_NORMAL,
    ADMIN_TOOL,
    ALLOWED,
    APP_LOOK,
    APP_USE,
    BROWSER_CONTROL,
    BROWSER_LOOK,
    CONNECTOR_AUTO,
    DEFAULT_APPS,
    HEAR,
    OPEN_TOOL,
    SCREEN_CHAIN,
    SCREEN_LOOK,
    admin_level,
    app_risky,
    automatic,
    browser_risky,
    chain_steps,
    deletes,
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


# Las decisiones del portero. «engine»: en modo auto, Torvis no aprueba ni
# pregunta; lo juzga el clasificador del motor (Claude Code). Un motor sin
# clasificador debe tratarlo como «ask».
ALLOW, DENY, ASK, ENGINE = "allow", "deny", "ask", "engine"
# El motivo de un ASK que ningún modo convierte en ALLOW (motores/abierto.py).
ALWAYS = "Torvis pregunta esto siempre."
NOT_ENABLED = "Herramienta no habilitada por Torvis."


def enabled(tool, params, servers=frozenset(), packages=frozenset()):
    """Si Torvis conoce la herramienta: las suyas, las de un conector externo
    activo y las de un paquete del catálogo activo."""
    group = catalogo.grupo(tool, packages, params)
    return (tool in ALLOWED or external(tool, servers) or group is not None) and isinstance(params, dict)


def decide(tool, params, mode="manual", event="PreToolUse", apps=DEFAULT_APPS, unattended=frozenset(),
           servers=frozenset(), packages=frozenset()):
    """La decisión del portero sobre una llamada a herramienta, sin efectos:
    (ALLOW | DENY | ASK | ENGINE, motivo). La usan el hook de Claude Code y
    cualquier otro motor de Torvis."""
    # Las herramientas de un conector externo activo siguen el camino de
    # Bash: en modo auto decide el clasificador del motor y en modo manual se
    # pregunta. Nunca se aprueban aquí sin más.
    if not enabled(tool, params, servers, packages):
        return DENY, NOT_ENABLED
    # Linux y Windows deciden lo mismo (decisión del dueño, 27 de diciembre de 2026).
    if sistema.WINDOWS:
        why = permisos_windows.unavailable(tool)
        if why:
            return DENY, why
    # Las de un paquete del catálogo siguen su perfil (catalogo.py).
    group = catalogo.grupo(tool, packages, params)
    if touches_config(tool, params):
        return DENY, ("La configuración de Torvis y sus MCP propios solo se cambian desde su ventana o su panel. "
                      "Dile al usuario dónde hacerlo (Ajustes de Torvis), sin intentarlo por otra vía.")
    command = params.get("command") if tool == "Bash" else None
    if command is not None and (permisos_windows.elevates(command) if sistema.WINDOWS else elevates(command)):
        return DENY, ("En Torvis no se piden permisos de administrador desde Bash (sudo, su, pkexec, gsudo, "
                      "runas). Usa ejecutar_como_admin (conector torvis-admin): el usuario ve la orden y la "
                      "confirma con su contraseña o con el aviso de Windows.")
    ask_always = False
    if tool == ADMIN_TOOL:
        # Lo decide Torvis, no el clasificador del modo auto.
        level, why = admin_level(params.get("comando"))
        if level == ADMIN_FORBIDDEN:
            return DENY, (f"Torvis no ejecuta esta orden de administrador: {why} Díselo al usuario y, "
                          "si lo necesita, explícale cómo hacerlo a mano.")
        if level == ADMIN_NORMAL:
            return ALLOW, ("Orden de administrador habitual: la confirmación es la del sistema (la contraseña "
                           "en Linux; en Windows, su aviso y Enter en la consola, donde se ve la orden).")
        if level == ADMIN_CRITICAL:
            return ASK, ALWAYS      # solo con un clic en la ventana (app.approve, agent.authorize)
        ask_always = True   # aviso: se pregunta antes, también en modo auto
    if deletes(command):
        # Borrar para siempre no tiene vuelta atrás: se pregunta, también en modo auto. El motor
        # abierto mantiene la excepción del dueño: lo que pidió borrar en esta orden no se repregunta.
        ask_always = True
    if tool == SCREEN_CHAIN:
        try:
            chain_steps(params)
        except ValueError as exc:
            return DENY, str(exc)
    if tool in unattended:
        # El usuario eligió en su configuración no confirmar esta acción.
        return ALLOW, "Acción de conector que el usuario dejó sin confirmación."
    if tool == OPEN_TOOL:
        from . import escritorio_mcp
        try:
            kind = escritorio_mcp.target(params.get("que"))[0]
        except ValueError:
            kind = None         # la herramienta dirá por qué no
        if kind in ("app", None):
            return ALLOW, "Abrir una aplicación del menú Inicio es como pulsar su icono."
    if tool in CONNECTOR_AUTO:
        # Lectura o acción de bajo riesgo de un conector de Torvis: la
        # política es de Torvis, no del modo de permisos del motor.
        return ALLOW, "Herramienta de bajo riesgo de un conector de Torvis."
    if tool in SCREEN_LOOK:
        # Mirar no pregunta: las ventanas con claves nunca se capturan
        # (pantalla.py) y la imagen no se guarda.
        return ALLOW, "Mirar la pantalla no necesita confirmación."
    if tool in HEAR:
        return ALLOW, "Oír lo que suena en el equipo no necesita confirmación."
    if tool == APP_LOOK:
        return ALLOW, "Leer los botones de una aplicación es como mirar la pantalla."
    if tool == APP_USE:
        # Como en el navegador: lo decide Torvis, también en modo auto.
        if app_risky(params):
            return ASK, None
        return ALLOW, "Pulsar o escribir sin enviar, pagar ni borrar nada."
    if tool in BROWSER_LOOK:
        return ALLOW, "Leer la pestaña o buscar en el navegador no necesita confirmación."
    if tool in BROWSER_CONTROL:
        # Lo decide Torvis, no el clasificador: enviar, pagar, publicar o
        # borrar se pregunta también en modo auto.
        if browser_risky(tool, params):
            return ASK, None
        return ALLOW, "Rellenar o pasar de página no envía nada."
    if group == "nunca":
        return DENY, "Torvis no permite esta acción de este conector. Díselo al usuario."
    if group == "auto":
        return ALLOW, "Herramienta del catálogo que su perfil aprueba sin preguntar."
    # «siempre» (enviar, borrar) se pregunta también en modo auto.
    if mode == "auto" and group != "siempre" and not ask_always:
        # El modo auto no pregunta nunca. Torvis no aprueba aquí: decide el
        # clasificador del motor, también para la pantalla (Enter, Supr,
        # clics) y los conectores que escriben. Las reglas propias de las
        # herramientas (no teclear claves, no mirar ventanas de contraseñas)
        # siguen dentro de cada herramienta.
        return ENGINE, ("Lo frenó el filtro de seguridad del modo automático. Dile al usuario "
                        "qué no pudiste hacer y por qué, sin intentarlo por otra vía.")
    if screen_unattended(tool, params):
        # Teclear sin Enter, un clic que no envía ni borra, teclas sin Enter
        # ni Supr: no pregunta. Lo arriesgado sigue preguntando.
        return ALLOW, "Control de pantalla sin riesgo: no envía, no borra, no es una clave."
    if event == "PreToolUse" and automatic(tool, params, apps):
        return ALLOW, "Lectura o acción simple incluida en la política de Torvis."
    return ASK, None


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
        request_id = uuid.uuid4().hex
        if enabled(tool, params, servers, packages):
            # Torvis la muestra (modo detallado) aunque luego se rechace.
            atomic_json(directory / (request_id + ".event"), {"tool": tool, "input": params})
        decision, reason = decide(tool, params, mode, event, apps, unattended, servers, packages)
        if decision == ENGINE:
            if event == "PreToolUse":
                print("{}", flush=True)
            else:
                # El motor quiere una confirmación: en auto no se pregunta.
                output("deny", reason, event)
            return
        if decision != ASK:
            output(decision, reason, event)
            return
        request = directory / (request_id + ".request")
        response = directory / (request_id + ".response")
        atomic_json(request, {"tool": tool, "input": params})
        # El padre recibe y presenta las peticiones de una en una.
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if response.exists():
                result = json.loads(response.read_text(encoding="utf-8"))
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
