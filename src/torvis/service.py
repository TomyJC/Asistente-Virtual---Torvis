"""Arranque automático: servicio de usuario de systemd, instancia única y pausa.

Torvis arranca con la sesión gráfica (graphical-session.target, que Niri
activa) y se para con ella. La tecla de pausa ejecuta `torvis --toggle-pause`,
que manda SIGUSR1 a la instancia en marcha: su PID está en el cerrojo.
"""
import ast
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import atajos, sistema

MARKER = "# Generado por torvis --install-service."
UNIT_NAME = "torvis.service"


class ServiceError(RuntimeError):
    """No se pudo instalar el servicio o hablar con la instancia en marcha."""


def lock_path():
    return sistema.runtime_home() / "torvis-voice.lock"


def single_instance(path=None):
    """Toma el cerrojo de instancia única y escribe el PID en él.

    Se abre sin truncar: si otra instancia ya lo tiene, su PID debe seguir ahí
    para que --toggle-pause la encuentre. El descriptor se conserva abierto a
    propósito: el cerrojo dura lo que dure el proceso.
    """
    path = Path(path or lock_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "a+", encoding="utf-8")
    # relaunch(): el Torvis anterior aún se está cerrando.
    limit = time.monotonic() + (RELAUNCH_SECONDS if os.environ.pop(RELAUNCH_VARIABLE, "") else 0)
    while True:
        try:
            sistema.lock(lock, wait=False)
            break
        except BlockingIOError:
            if time.monotonic() < limit:
                time.sleep(0.2)
                continue
        lock.close()
        raise SystemExit("Torvis ya está en marcha. Si es el servicio, detenlo con: "
                         + by_hand("stop")) from None
    lock.seek(0)
    lock.truncate()
    lock.write(str(os.getpid()))
    lock.flush()
    return lock


def running_pid(path=None):
    """PID de la instancia en marcha, o None si no hay ninguna."""
    path = Path(path or lock_path())
    if not path.exists():
        return None
    with open(path, "a+", encoding="utf-8") as probe:
        try:
            sistema.lock(probe, wait=False)
        except BlockingIOError:
            probe.seek(0)
            text = probe.read().strip()
            return int(text) if text.isdigit() else None
        # Lo hemos podido tomar: nadie lo tenía.
        sistema.unlock(probe)
        return None


def close_running(run=subprocess.run, path=None):
    """Cierra en Windows el Torvis en marcha: al instalar otra copia, el siguiente ya es
    el nuevo. Solo ese proceso: el instalador pudo abrirlo él. Devuelve si había uno."""
    pid = running_pid(path)
    if pid is None:
        return False
    run(["taskkill", "/PID", str(pid), "/F"], check=False, capture_output=True, timeout=30)
    return True


def toggle_pause(path=None):
    pid = running_pid(path)
    if pid is None:
        raise ServiceError("Torvis no está en marcha.")
    if sistema.WINDOWS:
        from . import events
        try:
            reply = events.request({"cmd": "toggle_pause"})
        except OSError:
            raise ServiceError("Torvis no está en marcha.") from None
        if not reply.get("ok"):
            raise ServiceError(str(reply.get("error") or "No pude pausar a Torvis."))
        return pid
    os.kill(pid, signal.SIGUSR1)
    return pid


def unit_path():
    return sistema.config_home() / "systemd" / "user" / UNIT_NAME


# --- Instalado con pacman o apt ----------------------------------------------------
# El paquete deja el código en /usr/share/torvis y el comando en /usr/bin; el
# entorno de Python, que lleva lo que pip descarga, es de cada usuario.

PACKAGE_COMMAND = Path("/usr/bin/torvis")


def environment_dir():
    """Donde queda el entorno cuando Torvis viene de un paquete (instalar.sh) o de
    Torvis-….exe (scripts/paquete/torvis.nsi)."""
    if sistema.WINDOWS:
        return sistema.data_home() / "Programs" / "Torvis" / "entorno"
    return sistema.data_home() / "torvis" / "entorno"


def packaged():
    return Path(sys.prefix) == environment_dir()


def extra_command(name):
    """La orden que añade una parte opcional (moodle, correo…)."""
    if sistema.WINDOWS and packaged():
        return "el instalador de Torvis, que ya la trae: ábrelo otra vez"
    return f"torvis --instalar --con {name}" if packaged() else f"uv sync --inexact --extra {name}"


def unit_text(python=None, extra_args=()):
    # sys.executable sin resolver: es el python del entorno virtual, y
    # resolver el enlace saldría de él y perdería las dependencias.
    command = shlex.join([python or sys.executable, "-m", "torvis", *extra_args])
    # Tras actualizar el paquete, el entorno se pone al día en el primer
    # arranque. Si se desinstaló, esto falla y Torvis deja de arrancar.
    update = f"ExecStartPre={PACKAGE_COMMAND} --poner-al-dia\nTimeoutStartSec=30min\n" if packaged() else ""
    return f"""{MARKER}
# Para quitarlo: systemctl --user disable --now torvis y borra este archivo.
[Unit]
Description=Torvis, asistente de voz
After=graphical-session.target pipewire.service wireplumber.service
PartOf=graphical-session.target
# Si falla tres veces en un minuto (sin sesión de Claude, sin micrófono…),
# deja de intentarlo en vez de reiniciarse sin fin.
StartLimitIntervalSec=60
StartLimitBurst=3

[Service]
Type=simple
{update}ExecStart={command}
WorkingDirectory=%h
Environment=PYTHONUNBUFFERED=1
# «Torvis, apágate» sale con 0 y no se reinicia; un fallo, sí.
Restart=on-failure
RestartSec=5
# Claude Code y lo que haya lanzado terminan con Torvis.
KillMode=control-group
TimeoutStopSec=10

[Install]
WantedBy=graphical-session.target
"""


def install(extra_args=(), path=None, python=None):
    """Escribe el servicio. Sobrescribe uno generado por Torvis, nunca otro."""
    path = Path(path or unit_path())
    if path.exists() and MARKER not in path.read_text(errors="replace", encoding="utf-8"):
        raise ServiceError(f"{path} existe y no lo generó Torvis; no lo sobrescribo.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(python, extra_args), encoding="utf-8")
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return path


# --- Entrada del menú de aplicaciones --------------------------------------------

# El nombre del archivo es el que da la ventana (setDesktopFileName): con él,
# KDE y GNOME le ponen su icono y el portal del escritorio la reconoce.
DESKTOP_NAME = "torvis.desktop"
DESKTOP_MARKER = "X-Torvis-Generado=true"


def desktop_path():
    return sistema.data_home() / "applications" / DESKTOP_NAME


def desktop_quote(arg):
    """Un argumento de Exec entre comillas, según la especificación de
    freedesktop: se escapan ", `, $ y \\; la barra, otra vez por ser un valor
    del archivo, y el % se dobla."""
    for char in '\\"`$':
        arg = arg.replace(char, "\\" + char)
    return '"' + arg.replace("\\", "\\\\").replace("%", "%%") + '"'


def desktop_text(python=None):
    command = " ".join(desktop_quote(a) for a in (python or sys.executable, "-m", "torvis", "--interfaz"))
    icon = str(robot_source() / "torvis-logo.png").replace("\\", "\\\\")
    return f"""[Desktop Entry]
Type=Application
Name=Torvis
GenericName=Asistente de voz
GenericName[en]=Voice assistant
Comment=Abrir la ventana de Torvis
Comment[en]=Open the Torvis window
Exec={command}
Icon={icon}
Terminal=false
Categories=Utility;
StartupWMClass=torvis
{DESKTOP_MARKER}
""" + atajos.desktop_actions(desktop_quote, python)


def desktop_changed():
    """Si había una entrada del menú distinta de la que se va a escribir."""
    try:
        return desktop_path().read_text(errors="replace", encoding="utf-8") != desktop_text()
    except OSError:
        return False


def install_desktop(path=None, python=None):
    """Escribe la entrada del menú. Sobrescribe la de Torvis, nunca otra."""
    path = Path(path or desktop_path())
    if path.exists() and DESKTOP_MARKER not in path.read_text(errors="replace", encoding="utf-8"):
        raise ServiceError(f"{path} existe y no lo generó Torvis; no lo sobrescribo.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(desktop_text(python), encoding="utf-8")
    return path


RELAUNCH_VARIABLE = "TORVIS_ESPERA_AL_ANTERIOR"
RELAUNCH_SECONDS = 20


def log_path():
    """Lo que dice Torvis cuando arranca sin consola en Windows."""
    return sistema.state_home() / "torvis" / "torvis.log"


def open_log():
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 1_000_000:
        try:
            path.replace(path.with_suffix(".anterior.log"))
        except OSError:
            pass        # otro Torvis lo tiene abierto
    return open(path, "a", encoding="utf-8", errors="replace", buffering=1)


def by_hand(verb):
    """Cómo reiniciar o detener Torvis, para los avisos."""
    if sistema.WINDOWS:
        return "Ajustes, en la ventana de Torvis"
    return f"systemctl --user {verb} torvis"


def windows_command(args=()):
    """Torvis con python.exe y no con pythonw: con una consola oculta (sistema.detached), los
    programas que arranca la heredan y no hacen parpadear una ventana negra cada uno."""
    return [str(Path(sys.executable).with_name("python.exe")), "-m", "torvis", *args]


def windows_front(option, args=()):
    """La orden del menú Inicio y del arranque con la sesión: pythonw, sin consola a la vista.
    Vive un momento: arranca a Torvis aparte (start) o le pide que se muestre."""
    return [str(Path(sys.executable).with_name("pythonw.exe")), "-m", "torvis", option, *args]


def relaunch():
    """Un Torvis nuevo que espera a que este suelte el cerrojo."""
    with open_log() as log:
        sistema.detached([sys.executable, *sys.orig_argv[1:]], {RELAUNCH_VARIABLE: "1"}, output=log)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def start_with_windows(on=True, args=()):
    """Que arranque al entrar en la sesión, solo para este usuario."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            command = subprocess.list2cmdline(windows_front("--arrancar", args))
            winreg.SetValueEx(key, "Torvis", 0, winreg.REG_SZ, command)
            return
        try:
            winreg.DeleteValue(key, "Torvis")
        except FileNotFoundError:
            pass


def start(run=subprocess.run, args=()):
    """Arranca el servicio si está instalado. Devuelve si se pudo."""
    if sistema.WINDOWS:
        if running_pid() is None:
            with open_log() as log:
                sistema.detached(windows_command(args), output=log)
        return True
    if not unit_path().exists() or not shutil.which("systemctl"):
        return False
    return run(["systemctl", "--user", "start", UNIT_NAME], check=False,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def preflight(file_values, environ=None):
    """Variables de la terminal que el servicio no verá, con la línea que las
    sustituye en el archivo. El valor de la clave nunca se muestra."""
    from .config import SETTINGS
    environ = os.environ if environ is None else environ
    missing = []
    for setting in SETTINGS:
        if setting.env and environ.get(setting.env) and setting.dest not in file_values:
            section, key = setting.key.split(".")
            line = ("# Guarda la clave en el llavero con: torvis --set azure.key -" if setting.secret
                    else f"{key} = {json.dumps(environ[setting.env], ensure_ascii=False)}")
            missing.append((setting.env, section, line))
    return missing


# --- Plugin de Noctalia --------------------------------------------------------

PLUGIN_ID = "tomyjc/torvis"


def plugin_source():
    return Path(__file__).resolve().parent / "noctalia_plugin"


def robot_source():
    return Path(__file__).with_name("robot")


def robot_lua():
    """La tabla ROBOT de los scripts de Noctalia, generada de robot.json: los
    scripts no pueden leer el JSON, así que la llevan escrita y una prueba
    comprueba que es esta. Para regenerarla tras cambiar el contrato:
    python -c "from torvis import service; print(service.robot_lua())" """
    spec = json.loads((robot_source() / "robot.json").read_text(encoding="utf-8"))
    lines = ["local ROBOT = {"]
    for state, rule in spec["states"].items():
        loop = ", ".join(f'{{ "{frame}", {ms} }}' for frame, ms in rule["loop"])
        ring = f'ring = "{rule["ring"]}", ' if rule.get("ring") else ""
        lines.append(f"  {state} = {{ {ring}loop = {{ {loop} }} }},")
    lines.append("}")
    return "\n".join(lines)


def noctalia_plugin_dir():
    # Noctalia busca <plugin> = la parte del id tras la barra.
    return sistema.data_home() / "noctalia" / "plugins" / PLUGIN_ID.split("/")[1]


def _is_our_plugin(path):
    manifest = path / "plugin.toml"
    try:
        return f'id = "{PLUGIN_ID}"' in manifest.read_text(errors="replace", encoding="utf-8")
    except OSError:
        return False


def install_noctalia(dest=None, python=None):
    """Copia el plugin a la carpeta de datos de Noctalia, que tiene prioridad
    sobre cualquier otra fuente, y escribe la orden exacta para llamar a Torvis.

    Sustituye una copia anterior del plugin, nunca otra carpeta. Noctalia recarga
    los scripts al cambiar, así que no hace falta reiniciarla.
    """
    dest = Path(dest or noctalia_plugin_dir())
    if dest.exists() and not _is_our_plugin(dest):
        raise ServiceError(f"{dest} existe y no es el plugin de Torvis; no lo toco.")
    staging = dest.with_name(dest.name + ".nuevo")
    if staging.exists():
        shutil.rmtree(staging)
    shutil.copytree(plugin_source(), staging,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # El robot es de Torvis, no del plugin: cualquier interfaz usa las mismas
    # imágenes y reglas (robot/robot.json). Noctalia recibe una copia.
    shutil.copytree(robot_source(), staging / "assets",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.py"))
    # sys.executable sin resolver: el python del entorno virtual de Torvis.
    command = [python or sys.executable, "-m", "torvis"]
    (staging / "torvis-command.json").write_text(json.dumps(command) + "\n", encoding="utf-8")
    if dest.exists():
        shutil.rmtree(dest)
    staging.rename(dest)
    return dest


def remove_noctalia(run=subprocess.run):
    """Quita el plugin, si es el de Torvis."""
    dest = noctalia_plugin_dir()
    if not dest.is_dir() or not _is_our_plugin(dest):
        return
    if shutil.which("noctalia"):
        try:
            run(["noctalia", "msg", "plugins", "disable", PLUGIN_ID], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
    shutil.rmtree(dest)


def reload_noctalia_plugin(run=subprocess.run):
    """Activa el plugin, o lo recarga si ya estaba activo: Noctalia no nota que
    se sustituyó la carpeta entera. Devuelve lo que pasó, o None sin Noctalia."""
    if not shutil.which("noctalia"):
        return None

    def msg(*args):
        return run(["noctalia", "msg", "plugins", *args], capture_output=True, text=True, timeout=15)

    try:
        listing = msg("list").stdout
        enabled = any(line.startswith(PLUGIN_ID + " ") and line.rstrip().endswith("enabled")
                      for line in listing.splitlines())
        if enabled:
            msg("disable", PLUGIN_ID)
        result = msg("enable", PLUGIN_ID)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return "reloaded" if enabled else "enabled"


# --- Extensión de GNOME Shell ---------------------------------------------------

GNOME_UUID = "torvis@tomyjc"


def gnome_extension_dir():
    return sistema.data_home() / "gnome-shell" / "extensions" / GNOME_UUID


def _is_our_extension(path):
    try:
        return json.loads((path / "metadata.json").read_text(encoding="utf-8"))["uuid"] == GNOME_UUID
    except (OSError, ValueError, KeyError, TypeError):
        return False


def gnome_extension_files():
    """Su contenido, para saber si una instalación la cambió."""
    folder = gnome_extension_dir()
    return {f.name: f.read_bytes() for f in folder.iterdir() if f.is_file()} if folder.is_dir() else {}


def install_gnome(dest=None):
    """Copia la extensión que le dice a Torvis qué ventanas hay (pantalla_gnome.py)."""
    dest = Path(dest or gnome_extension_dir())
    source = Path(__file__).with_name("gnome_extension")
    if dest.exists() and not _is_our_extension(dest):
        raise ServiceError(f"{dest} existe y no es la extensión de Torvis; no la toco.")
    staging = dest.with_name(dest.name + ".nueva")
    if staging.exists():
        shutil.rmtree(staging)
    shutil.copytree(source, staging)
    if dest.exists():
        shutil.rmtree(dest)
    staging.rename(dest)
    return dest


def enable_gnome(run=subprocess.run, on=True):
    """Deja la extensión activada (o la quita de la lista). Devuelve si se pudo.
    GNOME solo descubre extensiones nuevas al entrar en la sesión: hasta
    entonces, «gnome-extensions enable» no la conoce, así que se apunta en la
    lista que GNOME lee al entrar."""
    schema, key = "org.gnome.shell", "enabled-extensions"
    try:
        current = run(["gsettings", "get", schema, key], capture_output=True, text=True, timeout=10)
        if current.returncode != 0:
            return False
        enabled = ast.literal_eval(current.stdout.strip().removeprefix("@as "))
        if (GNOME_UUID in enabled) == on:
            return True
        wanted = [*enabled, GNOME_UUID] if on else [e for e in enabled if e != GNOME_UUID]
        return run(["gsettings", "set", schema, key, str(wanted)], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError, ValueError, SyntaxError, TypeError):
        return False


def remove_gnome():
    """Quita la extensión, si es la de Torvis."""
    dest = gnome_extension_dir()
    if dest.is_dir() and _is_our_extension(dest):
        enable_gnome(on=False)
        shutil.rmtree(dest)
