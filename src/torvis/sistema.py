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


def alive(pid):
    """Si existe el proceso. En Windows, os.kill(pid, 0) lo mataría."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if WINDOWS:
        return started_at(pid) is not None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def started_at(pid):
    """Cuándo empezó un proceso de Windows que sigue vivo, o None. Con el PID lo
    identifica aunque el número se reutilice."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000 | 0x100000, False, pid)     # consultar y esperar
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if kernel.WaitForSingleObject(handle, 0) == 0 or not kernel.GetProcessTimes(handle, *times):
            return None
        return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
    finally:
        kernel.CloseHandle(handle)


def command_line(pid):
    """La línea de órdenes de un proceso de Windows que sigue vivo, o "" si no se
    puede leer. Sirve para saber qué programa es quien llama."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, int(pid))     # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        class UnicodeString(ctypes.Structure):
            _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                        ("Buffer", ctypes.c_void_p)]
        size = 32768
        buffer = ctypes.create_string_buffer(size)
        ntdll = ctypes.WinDLL("ntdll")
        status = ntdll.NtQueryInformationProcess(handle, 60, buffer, size, None)  # ProcessCommandLineInformation
        if status != 0:
            return ""
        text = UnicodeString.from_buffer_copy(buffer)
        return ctypes.wstring_at(text.Buffer, text.Length // 2) if text.Buffer else ""
    finally:
        kernel.CloseHandle(handle)


def parent_of(pid):
    """El PID del proceso que lanzó a este (Windows), o None."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, int(pid))     # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        class BasicInformation(ctypes.Structure):
            _fields_ = [("Reserved1", ctypes.c_void_p), ("PebBaseAddress", ctypes.c_void_p),
                        ("Reserved2", ctypes.c_void_p * 2), ("UniqueProcessId", ctypes.c_void_p),
                        ("InheritedFromUniqueProcessId", ctypes.c_void_p)]
        info = BasicInformation()
        ntdll = ctypes.WinDLL("ntdll")
        status = ntdll.NtQueryInformationProcess(handle, 0, ctypes.byref(info), ctypes.sizeof(info), None)
        return info.InheritedFromUniqueProcessId if status == 0 and info.InheritedFromUniqueProcessId else None
    finally:
        kernel.CloseHandle(handle)


def set_console_title(text):
    """El título de la consola de este proceso. Sin consola, no hace nada. En Linux, para las terminales que
    no lo aceptan al abrirlas: la pantalla reconoce por él dónde se escriben claves."""
    if not WINDOWS:
        if is_terminal(sys.stdout):
            print(f"\033]0;{text}\007", end="", flush=True)
        return
    import ctypes
    ctypes.windll.kernel32.SetConsoleTitleW(text)


def prepare_output(log=None):
    """En Windows, salidas en UTF-8 (o en TORVIS_SALIDA: el instalador lee la
    codificación de Windows). Sin consola (pythonw) no hay salidas: lo
    que Torvis diga va a log(), un archivo abierto."""
    if not WINDOWS:
        return
    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is not None:
            stream.reconfigure(encoding=os.environ.get("TORVIS_SALIDA") or "utf-8", errors="replace")
        elif name == "stdin":
            sys.stdin = open(os.devnull, encoding="utf-8")
        else:
            setattr(sys, name, log() if log else open(os.devnull, "a", encoding="utf-8"))


def trust_certificates():
    """En Windows, que las conexiones las compruebe Windows. Python solo mira los certificados que ya
    están guardados, y Windows los baja según se usan: en un equipo recién estrenado faltan los de
    Hugging Face o GitHub, y Torvis no podía ni descargar su voz."""
    if not WINDOWS:
        return
    try:
        import truststore
    except ImportError:
        return
    truststore.inject_into_ssl()


# Las de Visual C++, en el orden en que dependen unas de otras.
RUNTIME = ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll")


def _file_version(path):
    """La versión de una biblioteca de Windows, (14, 44, 35211, 0), o () si no está."""
    import ctypes
    api, name = ctypes.WinDLL("version"), str(path)
    size = api.GetFileVersionInfoSizeW(name, None)
    data, value, length = ctypes.create_string_buffer(size), ctypes.c_void_p(), ctypes.c_uint()
    if not size or not api.GetFileVersionInfoW(name, 0, size, data) \
            or not api.VerQueryValueW(data, "\\", ctypes.byref(value), ctypes.byref(length)):
        return ()
    high, low = (ctypes.c_uint32 * 4).from_address(value.value)[2:4]
    return high >> 16, high & 0xFFFF, low >> 16, low & 0xFFFF


def load_runtime(folder=None, version=_file_version, load=None):
    """En Windows, las bibliotecas de Visual C++ que necesitan Whisper y la voz. No vienen con el sistema:
    un equipo nuevo no las tiene, y uno viejo puede tenerlas anticuadas. Instalarlas pide administrador,
    así que se cargan las que trae Qt; con una ya cargada, Windows no busca otra del mismo nombre."""
    if not WINDOWS:
        return False
    if folder is None:
        import importlib.util
        found = importlib.util.find_spec("shiboken6")
        if found is None or not found.origin:
            return False
        folder = Path(found.origin).parent
    installed = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    if version(installed / "msvcp140.dll") >= version(folder / "msvcp140.dll"):
        return False
    if load is None:
        import ctypes
        load = ctypes.WinDLL
    try:
        for name in RUNTIME:
            load(str(folder / name))
    except OSError:
        return False        # lo dirá quien las necesite, con su nombre
    return True


def user_id():
    """El uid en Unix; en Windows no existe, así que se usa el nombre de usuario
    para nombrar archivos y carpetas de Torvis."""
    if hasattr(os, "getuid"):
        return os.getuid()
    return os.environ.get("USERNAME", "usuario")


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


def decode(data):
    """El texto que escribió un programa. En Windows los de siempre (sc, net…) no usan UTF-8."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("oem" if WINDOWS else "utf-8", errors="replace")


def batch(text, encoding="oem"):
    """Lo que se escribe en un .cmd: cmd.exe lo lee con la página de códigos de la consola, no en UTF-8,
    y con una tilde en el nombre de usuario («José») no encontraría la ruta."""
    try:
        return text.encode(encoding)
    except (UnicodeEncodeError, LookupError):      # un carácter que esa página no tiene, o fuera de Windows
        return text.encode("utf-8")


def hand_focus():
    """Windows solo deja ponerse delante a quien recibió la última tecla o clic; ese puede ceder el
    turno. Sin esto, la ventana de Torvis se abre sin foco: ni teclado ni lector de pantalla."""
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)        # ASFW_ANY


def take_focus():
    """Como hand_focus, para quien no recibió la tecla ni el clic: con una orden por voz, lo que abre
    Torvis quedaba detrás. Un movimiento de ratón de cero píxeles cuenta como entrada suya y no toca nada.
    Solo para lo que pidió el usuario, nunca para un permiso: un Enter a destiempo lo aprobaría."""
    if WINDOWS:
        import ctypes
        size = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28        # sizeof(INPUT); todo ceros es ratón
        ctypes.windll.user32.SendInput(1, (ctypes.c_byte * size)(), size)
        hand_focus()


def _short_path(path):
    """El nombre corto que Windows guarda de cada carpeta (C:\\Users\\JOSPRE~1), o "" si no lo tiene."""
    import ctypes
    buffer = ctypes.create_unicode_buffer(32768)
    return buffer.value if ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer)) else ""


def plain_path(folder, short=None, environ=None):
    """Una ruta sin tildes ni eñes a la misma carpeta. Las bibliotecas de C que no las entienden en
    Windows (la de la voz gratuita) no fallan: cierran Torvis entero. Sin nombre corto, usa una copia
    fuera de la carpeta del usuario, rehecha cada vez para no fiarse de lo que otro dejara ahí."""
    if not WINDOWS or str(folder).isascii():
        return Path(folder)
    found = (short or _short_path)(folder)
    if found and found.isascii():
        return Path(found)
    import hashlib
    import shutil
    mark = hashlib.sha256(str(folder).encode()).hexdigest()[:12]
    copy = Path((os.environ if environ is None else environ)["ProgramData"]) / f"Torvis-{Path(folder).name}-{mark}"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(folder, copy)
    return copy


def git_bash(environ=None):
    """El bash.exe de Git para Windows, o None."""
    environ = os.environ if environ is None else environ
    folders = [Path(environ[name]) / rest for name, rest in (
        ("ProgramFiles", "Git"), ("ProgramW6432", "Git"), ("LOCALAPPDATA", "Programs/Git")) if environ.get(name)]
    if WINDOWS:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\GitForWindows") as key:
                    folders.append(Path(winreg.QueryValueEx(key, "InstallPath")[0]))
            except OSError:
                pass
    return next((str(f / "bin" / "bash.exe") for f in folders if (f / "bin" / "bash.exe").is_file()), None)


CHILD_VARIABLE = "TORVIS_SEGUNDO_PLANO"
PASS_VARIABLE = "TORVIS_PASE"
# Solo para este proceso: se quitan del entorno para que no los hereden los
# programas que arranque (un servidor MCP de terceros, por ejemplo).
_handed = os.environ.pop(CHILD_VARIABLE, None)
window_pass = os.environ.pop(PASS_VARIABLE, None)     # el pase de la ventana (canal.py)


def fork(note=""):
    """Sigue en segundo plano: devuelve el PID en el padre y 0 en el hijo.

    Windows no puede partir un proceso: se repite la misma orden, y al llegar
    aquí la copia sabe que es el hijo. Lo que haga la orden antes de llamar a
    fork() se hace dos veces, así que debe poder repetirse. note llega al hijo
    por handed()."""
    if not WINDOWS:
        return os.fork()
    if _handed is not None:
        return 0
    extra = {CHILD_VARIABLE: note or "1", **({PASS_VARIABLE: window_pass} if window_pass else {})}
    return detached([sys.executable, *sys.orig_argv[1:]], extra).pid


def is_terminal(stream=None):
    """True si stream (la entrada, si no se dice) es una terminal de verdad. En Windows isatty() también
    es True con NUL, la entrada vacía que reciben las órdenes que lanza la ventana: se pregunta a la
    consola, que solo contesta si lo es."""
    stream = sys.stdin if stream is None else stream
    try:
        if stream is None or not stream.isatty():
            return False
        if not WINDOWS:
            return True
        import ctypes
        import msvcrt
        mode = ctypes.c_uint32()
        handle = msvcrt.get_osfhandle(stream.fileno())
        return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(handle), ctypes.byref(mode)))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def handed():
    """Lo que el padre dejó dicho en fork(note), si este proceso es su copia."""
    return _handed if WINDOWS else None


def detached(command, extra=None, popen=subprocess.Popen, output=subprocess.DEVNULL):
    """Un proceso de Windows que sigue vivo sin quien lo arrancó."""
    return popen(command, env={**os.environ, **(extra or {})}, stdin=subprocess.DEVNULL, stdout=output,
                 stderr=output, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                 | subprocess.CREATE_NO_WINDOW, close_fds=True)


def go_background():
    """Tras un fork: el hijo sigue solo, sin terminal ni salidas."""
    if WINDOWS:
        return      # detached() ya lo dejó así
    os.setsid()
    null = os.open(os.devnull, os.O_RDWR)
    for number in (0, 1, 2):
        os.dup2(null, number)


def on_pause_signal(handler):
    """La tecla de pausa de Linux manda SIGUSR1. En Windows no hay señal: se
    pide por el canal de Torvis (toggle_pause)."""
    if not WINDOWS:
        signal.signal(signal.SIGUSR1, handler)
