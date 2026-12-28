"""Tareas de administrador: una terminal donde el usuario ve la orden y pone
su contraseña de sudo. Torvis nunca ve la contraseña.

Lo comparten el conector (admin_mcp.py), que prepara el trabajo y abre la
terminal, y admin_run.py, que corre dentro de ella. Cada trabajo vive en
$XDG_RUNTIME_DIR/torvis/admin/<id>.*, en una carpeta 0700:

  <id>.json        la orden (ruta absoluta y argumentos), el motivo y el nivel
  <id>.pid         el proceso de admin_run, en cuanto arranca
  <id>.log         lo que sale en la terminal
  <id>.resultado   el código de salida, al terminar

Solo biblioteca estándar.
"""
import json
import os
import re
import shutil
import uuid
from pathlib import Path

from . import sistema

TITLE = "Torvis · administrador"
SUDO = "/usr/bin/sudo"
# Dónde puede estar el programa: carpetas del sistema, que solo root modifica.
# Uno de la carpeta del usuario se rechaza: con sudo se ejecutaría como root
# algo que cualquier programa del usuario pudo escribir.
SYSTEM_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
TRUSTED_DIRS = ("/usr/bin", "/usr/sbin", "/usr/local/bin", "/usr/local/sbin", "/bin", "/sbin")
JOB_ID = re.compile(r"[0-9a-f]{32}")

# Terminales conocidas y cómo ejecutar una orden en ellas, con argumentos
# separados (nunca un texto para una shell). Por orden de preferencia.
TERMINALS = {
    "alacritty": lambda cmd, title=TITLE: ["alacritty", "--title", title, "-e", *cmd],
    "kitty": lambda cmd, title=TITLE: ["kitty", "--title", title, *cmd],
    "foot": lambda cmd, title=TITLE: ["foot", "--title", title, *cmd],
    "ghostty": lambda cmd, title=TITLE: ["ghostty", f"--title={title}", "-e", *cmd],
    "wezterm": lambda cmd, title=TITLE: ["wezterm", "start", "--", *cmd],
    "konsole": lambda cmd, title=TITLE: ["konsole", "-e", *cmd],
    "gnome-terminal": lambda cmd, title=TITLE: ["gnome-terminal", f"--title={title}", "--", *cmd],
    # Las de GNOME: Ptyxis en Fedora y Ubuntu, y la Consola (kgx) en otras.
    "ptyxis": lambda cmd, title=TITLE: ["ptyxis", "-T", title, "--", *cmd],
    "kgx": lambda cmd, title=TITLE: ["kgx", "-T", title, "--", *cmd],
    # Las de XFCE, MATE, LXQt, LXDE y COSMIC. Ninguna recibe un texto que interprete una shell.
    "xfce4-terminal": lambda cmd, title=TITLE: ["xfce4-terminal", "-T", title, "-x", *cmd],
    "mate-terminal": lambda cmd, title=TITLE: ["mate-terminal", "-t", title, "--", *cmd],
    "qterminal": lambda cmd, title=TITLE: ["qterminal", "-e", *cmd],
    "lxterminal": lambda cmd, title=TITLE: ["lxterminal", f"--title={title}", "-e", *cmd],
    "terminator": lambda cmd, title=TITLE: ["terminator", "-T", title, "-x", *cmd],
    "cosmic-term": lambda cmd, title=TITLE: ["cosmic-term", "--", *cmd],
    "xterm": lambda cmd, title=TITLE: ["xterm", "-T", title, "-e", *cmd],
}


class AdminError(Exception):
    """Algo impide preparar la tarea; el texto es para el usuario."""


def jobs_dir():
    if sistema.WINDOWS:
        # En tu carpeta de usuario: nadie más la lee ni la escribe.
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / "torvis" / "admin"
        path.mkdir(parents=True, exist_ok=True)
        return path
    base = os.environ.get("XDG_RUNTIME_DIR") or str(Path.home() / ".cache")
    path = Path(base) / "torvis" / "admin"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)
    return path


WINDOWS_TRUSTED = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")


def trusted_program_windows(name, which=shutil.which):
    """En Windows, un programa del sistema: dentro de Windows o de Program
    Files, carpetas que solo un administrador escribe. Nunca el de tu carpeta."""
    found = name if re.search(r"[\\/]", name) else which(name)
    if not found:
        raise AdminError(f"No encuentro el programa «{name}» en el sistema.")
    real = os.path.normcase(os.path.realpath(found))
    roots = [os.path.normcase(os.path.realpath(os.environ[var])).rstrip(os.sep)
             for var in WINDOWS_TRUSTED if os.environ.get(var)]
    if not any(real.startswith(root + os.sep) for root in roots):
        raise AdminError(f"«{name}» no es un programa del sistema ({real}); no lo ejecuto como administrador.")
    return real


# winget no vive en Program Files: en tu carpeta hay un alias de ejecución
# (AppData\Local\Microsoft\WindowsApps\winget.exe) que apunta al de verdad,
# dentro del paquete de Microsoft en Program Files\WindowsApps, que solo
# Windows escribe. Torvis lee ese destino, comprueba que es el paquete de
# Microsoft (su firma de editor, 8wekyb3d8bbwe) y ejecuta ese archivo: un
# winget.exe falso en tu carpeta no sirve. Y lo ejecuta como usuario normal.
WINGET_PACKAGE = re.compile(r"microsoft\.desktopappinstaller_[0-9.]+_(?:x64|x86|arm64|neutral)__8wekyb3d8bbwe")
APPEXECLINK = 0x8000001B


def app_link_target(path):
    """El programa al que apunta un alias de ejecución de aplicaciones de Windows."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_reparse_point, backup_semantics, share_all, open_existing = 0x200000, 0x2000000, 7, 3
    handle = kernel.CreateFileW(str(path), 0, share_all, None, open_existing,
                                open_reparse_point | backup_semantics, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError(ctypes.get_last_error(), "No pude abrir el alias")
    try:
        buffer = ctypes.create_string_buffer(16384)
        size = wintypes.DWORD()
        fsctl_get_reparse_point = 0x900A8
        if not kernel.DeviceIoControl(handle, fsctl_get_reparse_point, None, 0, buffer, len(buffer),
                                      ctypes.byref(size), None):
            raise OSError(ctypes.get_last_error(), "No es un alias")
    finally:
        kernel.CloseHandle(handle)
    return parse_app_link(buffer.raw[:size.value])


def parse_app_link(data):
    """El destino guardado en un alias: etiqueta, tamaño, versión y textos UTF-16
    (paquete, aplicación, programa…). None si no es un alias de aplicación."""
    if len(data) < 12 or int.from_bytes(data[:4], "little") != APPEXECLINK:
        return None
    length = int.from_bytes(data[4:6], "little")
    texts = data[12:8 + length].decode("utf-16-le", errors="replace").split("\0")
    return texts[2] if len(texts) > 2 and texts[2] else None


def winget_program(environ=None, read_link=app_link_target, isfile=os.path.isfile):
    """La ruta del winget de Microsoft, o AdminError."""
    import ntpath
    environ = os.environ if environ is None else environ
    local = environ.get("LOCALAPPDATA")
    program_files = environ.get("ProgramW6432") or environ.get("ProgramFiles")
    if not local or not program_files:
        raise AdminError("No encuentro winget en este equipo.")
    alias = ntpath.join(local, "Microsoft", "WindowsApps", "winget.exe")
    try:
        target = read_link(alias)
    except OSError:
        target = None
    if not target:
        raise AdminError("No encuentro winget (el Instalador de aplicaciones de Microsoft). "
                         "Se instala desde Microsoft Store.")
    clean = ntpath.normpath(target)
    root = ntpath.normcase(ntpath.join(ntpath.normpath(program_files), "WindowsApps"))
    folder, name = ntpath.split(ntpath.normcase(clean))
    parent, package = ntpath.split(folder)
    if ".." in target or parent != root or not WINGET_PACKAGE.fullmatch(package) or name != "winget.exe" \
            or not isfile(clean):
        raise AdminError(f"El winget de este equipo no es el de Microsoft ({clean}); no lo uso.")
    return clean


def trusted_program(name, which=shutil.which, stat=os.stat):
    """La ruta absoluta y real del programa, si es del sistema: dentro de
    TRUSTED_DIRS, de root y sin permiso de escritura para nadie más."""
    if sistema.WINDOWS:
        return trusted_program_windows(name, which)
    found = which(name, path=SYSTEM_PATH) if "/" not in name else name
    if not found:
        raise AdminError(f"No encuentro el programa «{name}» en el sistema.")
    real = os.path.realpath(found)
    if os.path.dirname(real) not in TRUSTED_DIRS:
        raise AdminError(f"«{name}» no es un programa del sistema ({real}); no lo ejecuto como administrador.")
    info = stat(real)
    if info.st_uid != 0 or info.st_mode & 0o022:
        raise AdminError(f"«{real}» no pertenece a root o lo puede modificar otro usuario; no lo ejecuto.")
    return real


# En Windows no hay un programa de terminal que elegir: una consola nueva. Su título lo pone
# el propio programa (sistema.set_console_title), porque es lo que la pantalla reconoce.
WINDOWS_CONSOLE = "consola"
TERMINALS[WINDOWS_CONSOLE] = lambda cmd, title=TITLE: list(cmd)


def popen_options(terminal):
    """Cómo abrir la terminal: en Windows, una consola nueva que el usuario ve. Sin darle entrada ni
    salidas: con ellas vacías no usaría las de su consola, y lo que se abre creería que no hay ninguna
    y se cerraría sin preguntar nada."""
    import subprocess
    if terminal == WINDOWS_CONSOLE:
        return {"creationflags": subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP}
    nothing = subprocess.DEVNULL
    return {"stdin": nothing, "stdout": nothing, "stderr": nothing, **sistema.apart()}


def pick_terminal(choice="auto", which=shutil.which):
    """El nombre de la terminal elegida o de la primera instalada, o None."""
    if sistema.WINDOWS:
        return WINDOWS_CONSOLE      # no hay otra: una de Linux en config.toml no deja sin consola
    if choice and choice != "auto":
        return choice if choice in TERMINALS and which(choice) else None
    return next((name for name in TERMINALS if which(name)), None)


def write_job(command, reason, level, warning="", directory=None, elevated=True, enter=False):
    """Guarda el trabajo y devuelve su id. command ya va resuelto; warning es
    lo que implica una orden con aviso, para mostrarlo en la terminal;
    elevated, si corre como administrador (winget, no); enter, si la consola de
    Windows espera a que el usuario lea la orden y pulse Enter."""
    directory = Path(directory or jobs_dir())
    job_id = uuid.uuid4().hex
    path = directory / f"{job_id}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump({"comando": command, "motivo": reason, "nivel": level, "aviso": warning,
                   "elevado": elevated is True, "enter": enter is True}, file, ensure_ascii=False)
    return job_id


def read_job(job_id, directory=None):
    if not JOB_ID.fullmatch(job_id or ""):
        raise AdminError("Trabajo no válido.")
    directory = Path(directory or jobs_dir())
    job = json.loads((directory / f"{job_id}.json").read_text(encoding="utf-8"))
    command = job.get("comando")
    absolute = re.match(r"[A-Za-z]:[\\/]", command[0]) if isinstance(command, list) and command else None
    if not (isinstance(command, list) and command and all(isinstance(a, str) for a in command)
            and (absolute if sistema.WINDOWS else command[0].startswith("/"))):
        raise AdminError("Trabajo no válido.")
    return job


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\r")


def tail(text, lines=40, width=300):
    """Las últimas líneas de la salida, sin colores ni barras de progreso."""
    clean = ANSI.sub("\n", text)
    kept = [line[:width] for line in clean.splitlines() if line.strip()]
    return "\n".join(kept[-lines:])


def cleanup(job_id, directory=None):
    directory = Path(directory or jobs_dir())
    for suffix in (".json", ".pid", ".log", ".resultado"):
        (directory / f"{job_id}{suffix}").unlink(missing_ok=True)
