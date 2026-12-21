"""Lo que cambia entre Linux y Windows: carpetas, cerrojos y procesos.

El resto de Torvis no importa fcntl, pwd ni nada que solo exista en Unix: lo
pide aquí. Solo biblioteca estándar: lo usan las reglas de permisos.

En Windows, lo que aún no se puede comprobar (de quién es un proceso) falla
cerrado: quien pregunta debe tomarlo como «no es de confianza».
"""
import contextlib
import os
import platform
import signal
import socket
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


class Unsupported(OSError):
    """Este sistema no lo permite, o Torvis aún no sabe hacerlo en él."""


# --- Carpetas ----------------------------------------------------------------------
# Las variables XDG mandan en los dos sistemas: las pruebas y quien quiera otra
# carpeta usan lo mismo.

def _folder(variable, linux, windows, environ=None):
    environ = os.environ if environ is None else environ
    if environ.get(variable):
        return Path(environ[variable])
    if WINDOWS:
        name, default = windows
        return Path(environ.get(name) or Path.home() / default)
    return Path(environ.get("HOME") or Path.home()) / linux


def config_home(environ=None):
    return _folder("XDG_CONFIG_HOME", ".config", ("APPDATA", "AppData/Roaming"), environ)


def data_home(environ=None):
    return _folder("XDG_DATA_HOME", ".local/share", ("LOCALAPPDATA", "AppData/Local"), environ)


def state_home(environ=None):
    return _folder("XDG_STATE_HOME", ".local/state", ("LOCALAPPDATA", "AppData/Local"), environ)


def runtime_home(environ=None):
    """Lo que dura una sesión. En Windows no hay carpeta en memoria."""
    return _folder("XDG_RUNTIME_DIR", ".cache", ("LOCALAPPDATA", "AppData/Local"), environ)


# --- El equipo y la cuenta -------------------------------------------------------------

def machine():
    """x86_64, aarch64… En Windows, AMD64 y ARM64 con esos mismos nombres."""
    name = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(name, name)


def account_names():
    """(nombre completo, usuario) de la cuenta; vacío lo que no se sepa."""
    if WINDOWS:
        return "", os.environ.get("USERNAME", "")
    import pwd
    try:
        entry = pwd.getpwuid(os.getuid())
    except KeyError:
        return "", ""
    return entry.pw_gecos.split(",")[0].strip(), entry.pw_name


# --- Cerrojos --------------------------------------------------------------------------
# Lo suelta el sistema al cerrarse el archivo, aunque el proceso muera de golpe.

LOCK_BYTE = 1 << 30     # En Windows, fuera del texto: el cerrojo impide leer lo que cubre.


def lock(file, wait=True):
    """Toma el cerrojo de un archivo abierto. Con wait=False, BlockingIOError si
    ya lo tiene otro."""
    if not WINDOWS:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    import msvcrt
    import time
    while True:
        try:
            with _at(file, LOCK_BYTE):
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if not wait:
                raise BlockingIOError("Otro proceso tiene el cerrojo.") from None
            time.sleep(0.05)


def unlock(file):
    if not WINDOWS:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_UN)
        return
    import msvcrt
    with _at(file, LOCK_BYTE):
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def _at(file, position):
    """msvcrt.locking actúa donde esté el archivo: se mueve y se vuelve."""
    number = file.fileno()
    before = os.lseek(number, 0, os.SEEK_CUR)
    os.lseek(number, position, os.SEEK_SET)
    try:
        yield
    finally:
        os.lseek(number, before, os.SEEK_SET)


# --- Procesos hijos -----------------------------------------------------------------------

def apart():
    """Opciones de Popen para que un hijo y los suyos se puedan parar juntos."""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def stop_group(pid, force=False):
    """Termina un proceso arrancado con apart() y sus descendientes.
    ProcessLookupError si ya no está."""
    if not WINDOWS:
        os.killpg(pid, signal.SIGKILL if force else signal.SIGTERM)
        return
    # Windows no tiene un «termina, por favor» para programas sin ventana.
    done = subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode == 128:
        raise ProcessLookupError(pid)


def session_of(pid):
    """La sesión de un proceso, que heredan sus hijos."""
    if WINDOWS:
        raise Unsupported("Windows no agrupa los procesos en sesiones.")
    return os.getsid(pid)


def local_socket():
    """Un socket que solo ve este equipo, para hablar entre procesos de Torvis."""
    if not hasattr(socket, "AF_UNIX"):
        raise Unsupported("Torvis aún no tiene un canal entre procesos en Windows.")
    return socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)


def go_background():
    """Tras un fork: el hijo sigue solo, sin terminal ni salidas."""
    os.setsid()
    null = os.open(os.devnull, os.O_RDWR)
    for number in (0, 1, 2):
        os.dup2(null, number)


def fork():
    if WINDOWS:
        raise Unsupported("Torvis aún no puede hacer esto en segundo plano en Windows.")
    return os.fork()


def on_pause_signal(handler):
    """La tecla de pausa de Linux manda SIGUSR1. En Windows no hay señal: se
    pide por el canal de Torvis (toggle_pause)."""
    if not WINDOWS:
        signal.signal(signal.SIGUSR1, handler)
