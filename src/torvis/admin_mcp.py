"""Conector de administrador: una orden con sudo, en una terminal, servidor MCP.

    python -m torvis.admin_mcp [--terminal alacritty]

El modelo nunca usa sudo en Bash. Pide aquí la orden concreta, como lista de
argumentos; Torvis la clasifica (policy.admin_level), abre una terminal donde
el usuario la ve y pone su contraseña, y devuelve el resultado para que el
modelo lo compruebe. La contraseña la pide sudo en la terminal: no pasa por
aquí. El hook decide antes si se pregunta (aviso) o se rechaza (prohibido);
este servidor vuelve a rechazar lo prohibido por si acaso.

En Windows, winget corre como usuario normal (policy.winget_problem dice qué
forma se acepta) y lo demás, con el aviso de UAC. Ese aviso no dice qué se va a
hacer: lo que Torvis no preguntó antes espera un Enter en la consola, que sí lo
muestra. winget lo espera siempre, porque a veces no hay otra confirmación.
"""
import argparse
import json
import os
import subprocess
import sys
import time

from . import admin, sistema
from .conector import MCPServer, ToolAnnotations
from .policy import ADMIN_FORBIDDEN, ADMIN_NORMAL, admin_level, is_winget

SERVER_NAME = "torvis-admin"
# Lo que se espera a que el usuario ponga la contraseña y termine la orden.
# Por debajo del límite de una orden de Torvis (agent.timeout, 10 min).
WAIT = 8 * 60
# Si la terminal no ha arrancado admin_run en este tiempo, no se abrió.
START = 20

INSTRUCTIONS = (
    "Para lo que necesite permisos de administrador (instalar o quitar programas con pacman, reiniciar "
    "servicios del sistema, cambiar ajustes del sistema) usa ejecutar_como_admin. No uses sudo, su, "
    "pkexec ni doas en Bash, y no pidas la contraseña al usuario: la escribe él en la terminal que se "
    "abre. Antes de llamarla, di en una frase qué vas a hacer y que se abrirá una terminal para su "
    "contraseña. Después comprueba el resultado (por ejemplo, pacman -Q <paquete>).")


class ElevatedProcess:
    """Lo que devuelve launch_uac: poll() como un Popen, sobre el proceso elevado."""

    def __init__(self, handle):
        self.handle = handle

    def poll(self):
        import ctypes
        kernel = ctypes.windll.kernel32
        if kernel.WaitForSingleObject(self.handle, 0) != 0:      # WAIT_TIMEOUT: sigue vivo
            return None
        code = ctypes.c_ulong()
        kernel.GetExitCodeProcess(self.handle, ctypes.byref(code))
        return code.value


def launch_uac(job_id, python=None):
    """Eleva admin_run con el aviso de UAC de Windows. Torvis no ve nunca la
    contraseña: la pone el usuario en el escritorio seguro de Windows."""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    SEE_MASK_NOCLOSEPROCESS = 0x40
    SW_HIDE = 0
    ERROR_CANCELLED = 1223
    arguments = subprocess.list2cmdline(["-I", "-m", "torvis.admin_run", job_id])
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = python or sys.executable
    info.lpParameters = arguments
    info.nShow = SW_HIDE + 1          # SW_SHOWNORMAL: la consola de administrador se ve
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)     # guarda el error: cancelar no es fallar
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        raise OSError(error, "UAC" if error == ERROR_CANCELLED else "No se pudo pedir el permiso de administrador")
    return ElevatedProcess(info.hProcess)


def launch(terminal, job_id, popen=subprocess.Popen, python=None):
    """Abre la terminal con admin_run. Nueva sesión: si Torvis se interrumpe,
    la orden sigue hasta terminar (cortar pacman a medias lo dejaría bloqueado)."""
    if terminal == "uac":
        return launch_uac(job_id, python)
    inner = [python or sys.executable, "-I", "-m", "torvis.admin_run", job_id]
    return popen(admin.TERMINALS[terminal](inner), **admin.popen_options(terminal))


def alive(pid):
    return sistema.alive(pid)


def wait_for(job_id, process, directory, limit=WAIT, start=START, clock=time.monotonic, sleep=time.sleep):
    """{"resultado": "bien"|"error"|"cancelado"|"no_abrio"|"tiempo", ...} al terminar."""
    began = clock()
    result = directory / f"{job_id}.resultado"
    pid_file = directory / f"{job_id}.pid"
    while True:
        if result.exists():
            try:
                code = int(json.loads(result.read_text(encoding="utf-8")).get("codigo", 1))
            except (OSError, ValueError, TypeError):
                code = 1
            return {"resultado": "bien" if code == 0 else "error", "codigo": code}
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                pid = None
            if pid and not alive(pid):
                # Sin resultado y sin proceso: cerraron la ventana.
                return {"resultado": "cancelado"}
        elif clock() - began > start or (process.poll() not in (None, 0) and clock() - began > 2):
            return {"resultado": "no_abrio"}
        if clock() - began > limit:
            return {"resultado": "tiempo"}
        sleep(0.25)


def run(comando, motivo, terminal_choice="auto", directory=None, popen=subprocess.Popen,
        which=None, stat=os.stat, never_ask=False, **wait_options):
    """Todo el recorrido de una orden. Devuelve el resultado para el modelo.
    never_ask: el usuario eligió «No preguntar nunca»; basta el aviso de Windows."""
    level, why = admin_level(comando)
    winget = sistema.WINDOWS and is_winget(comando)
    if winget and level == ADMIN_FORBIDDEN:
        return {"resultado": "no_valido", "motivo": why, "que_decir": "Corrige la orden y vuelve a intentarlo."}
    if level == ADMIN_FORBIDDEN:
        return {"resultado": "prohibido", "motivo": why,
                "que_decir": "Explica por qué no lo haces y, si el usuario lo necesita, cómo hacerlo a mano."}
    kwargs = {"which": which} if which else {}
    try:
        # winget, como usuario normal: si el instalador necesita administrador, Windows lo pide con su nombre.
        program = admin.winget_program() if winget else admin.trusted_program(comando[0], stat=stat, **kwargs)
    except (admin.AdminError, OSError) as exc:
        return {"resultado": "no_valido", "motivo": str(exc)}
    terminal = "uac" if sistema.WINDOWS and not winget else admin.pick_terminal(terminal_choice, **kwargs)
    command = [program, *comando[1:]]
    if terminal is None:
        return {"resultado": "sin_terminal", "orden": command,
                "que_decir": "No hay ninguna terminal instalada: da al usuario la orden con sudo delante."}
    directory = directory or admin.jobs_dir()
    job_id = admin.write_job(command, (motivo or "").strip()[:300], level, why, directory, elevated=not winget,
                             enter=winget or sistema.WINDOWS and level == ADMIN_NORMAL and not never_ask)
    try:
        process = launch(terminal, job_id, popen)
    except OSError as exc:
        admin.cleanup(job_id, directory)
        if getattr(exc, "winerror", None) == 1223 or getattr(exc, "errno", None) == 1223:
            return {"resultado": "cancelado", "motivo": "Dijiste que no al aviso de Windows."}
        return {"resultado": "no_abrio", "motivo": f"No pude abrir {terminal} ({exc})."}
    outcome = wait_for(job_id, process, directory, **wait_options)
    try:
        outcome["salida"] = admin.tail(sistema.decode((directory / f"{job_id}.log").read_bytes()))
    except OSError:
        pass
    if outcome["resultado"] != "tiempo":
        admin.cleanup(job_id, directory)
    advice = {
        "bien": "Comprueba que quedó como querías antes de decir que está hecho.",
        "error": "Lee la salida y explica qué falló (contraseña incorrecta, paquete inexistente…). "
                 "Ofrece reintentar solo si tiene arreglo.",
        "cancelado": "El usuario cerró la terminal sin terminar: no lo hagas por otra vía ni insistas.",
        "no_abrio": "La terminal no se abrió: da al usuario la orden con sudo delante.",
        "tiempo": "Sigue abierta en la terminal: di al usuario que la termine y que te avise.",
    }
    outcome["que_decir"] = advice[outcome["resultado"]]
    return outcome


WINGET_HELP = (
    " En Windows, para programas usa winget así: [\"winget\", \"install\"|\"upgrade\"|\"uninstall\", \"--id\", "
    "\"<Id exacto>\", \"--exact\", \"--source\", \"winget\"], y al instalar o actualizar añade "
    "--accept-package-agreements y --accept-source-agreements. Busca antes el Id con «winget search <nombre>» en "
    "Bash. Nada de --override, --custom ni manifiestos. El usuario ve el paquete y pulsa Enter: díselo.")


def build(terminal_choice="auto", never_ask=False):
    server = MCPServer(SERVER_NAME, instructions=INSTRUCTIONS)

    @server.tool(
        name="ejecutar_como_admin",
        description=(
            "Ejecuta una orden con permisos de administrador (sudo) en una terminal que se abre para que el "
            "usuario vea la orden y escriba su contraseña. comando: la orden como lista de argumentos, sin "
            "sudo y sin shell, por ejemplo [\"pacman\", \"-S\", \"--needed\", \"--noconfirm\", \"discord\"]. "
            "Nada de bash -c, tuberías, redirecciones ni varias órdenes juntas: una orden por llamada. "
            "motivo: una frase para el usuario («Instalar Discord»). Devuelve el resultado y el final de la "
            "salida. Lo que pueda destrozar el sistema (formatear, particiones, cuentas, arranque) se rechaza."
            + (WINGET_HELP if sistema.WINDOWS else "")),
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False))
    def ejecutar_como_admin(comando: list[str], motivo: str) -> str:
        return json.dumps(run(comando, motivo, terminal_choice, never_ask=never_ask), ensure_ascii=False)

    return server


def main(argv=None):
    parser = argparse.ArgumentParser(prog="torvis.admin_mcp")
    parser.add_argument("--terminal", default="auto", help="Terminal para la orden (auto: la primera instalada)")
    parser.add_argument("--sin-preguntar", action="store_true",
                        help="El usuario eligió «No preguntar nunca»: en Windows basta su aviso, sin Enter")
    args = parser.parse_args(argv)
    build(args.terminal, args.sin_preguntar).run("stdio")


if __name__ == "__main__":
    main()
