"""Arranque automático: servicio de usuario de systemd, instancia única y pausa.

Torvis arranca con la sesión gráfica (graphical-session.target, que Niri
activa) y se para con ella. La tecla de pausa ejecuta `torvis --toggle-pause`,
que manda SIGUSR1 a la instancia en marcha: su PID está en el cerrojo.
"""
import fcntl
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path

MARKER = "# Generado por torvis --install-service."
UNIT_NAME = "torvis.service"


class ServiceError(RuntimeError):
    """No se pudo instalar el servicio o hablar con la instancia en marcha."""


def lock_path():
    base = os.environ.get("XDG_RUNTIME_DIR", str(Path.home() / ".cache"))
    return Path(base) / "torvis-voice.lock"


def single_instance(path=None):
    """Toma el cerrojo de instancia única y escribe el PID en él.

    Se abre sin truncar: si otra instancia ya lo tiene, su PID debe seguir ahí
    para que --toggle-pause la encuentre. El descriptor se conserva abierto a
    propósito: el cerrojo dura lo que dure el proceso.
    """
    path = Path(path or lock_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise SystemExit("Torvis ya está en marcha. Si es el servicio, detenlo con: "
                         "systemctl --user stop torvis") from None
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
    with open(path, "a+") as probe:
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            probe.seek(0)
            text = probe.read().strip()
            return int(text) if text.isdigit() else None
        # Lo hemos podido tomar: nadie lo tenía.
        fcntl.flock(probe, fcntl.LOCK_UN)
        return None


def toggle_pause(path=None):
    pid = running_pid(path)
    if pid is None:
        raise ServiceError("Torvis no está en marcha.")
    os.kill(pid, signal.SIGUSR1)
    return pid


def unit_path():
    base = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(base) / "systemd" / "user" / UNIT_NAME


def unit_text(python=None, extra_args=()):
    # sys.executable sin resolver: es el python del entorno virtual, y
    # resolver el enlace saldría de él y perdería las dependencias.
    command = shlex.join([python or sys.executable, "-m", "torvis", *extra_args])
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
ExecStart={command}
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
    if path.exists() and MARKER not in path.read_text(errors="replace"):
        raise ServiceError(f"{path} existe y no lo generó Torvis; no lo sobrescribo.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(python, extra_args))
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return path


def preflight(file_values, environ=None):
    """Variables de la terminal que el servicio no verá, con la línea que las
    sustituye en el archivo. El valor de la clave nunca se muestra."""
    from .config import SETTINGS
    environ = os.environ if environ is None else environ
    missing = []
    for setting in SETTINGS:
        if setting.env and environ.get(setting.env) and setting.dest not in file_values:
            section, key = setting.key.split(".")
            value = "tu-clave" if setting.secret else environ[setting.env]
            missing.append((setting.env, section, f"{key} = {json.dumps(value, ensure_ascii=False)}"))
    return missing
