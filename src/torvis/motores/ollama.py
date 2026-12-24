"""Ollama en este equipo: encontrarlo, instalarlo con su instalador oficial y dejarle un modelo.

Lo hace «torvis --conectar-ia ollama» en una terminal, a la vista: en Linux el instalador de Ollama
pide la contraseña de sudo (crea su servicio), y descargar un modelo son varios GB.
"""
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .. import sistema
from .proveedores import Client, ProviderError

INSTALLER = "https://ollama.com/install.sh"
INSTALLER_WINDOWS = "https://ollama.com/install.ps1"
# El que se recomienda para empezar: cabe en un equipo normal y sabe usar herramientas.
MODEL = "qwen3.5:4b"


def program():
    """La ruta de ollama, o None. En Windows su instalador lo deja en %LOCALAPPDATA%\\Programs\\Ollama
    y lo añade al PATH, pero el Torvis ya abierto tiene el PATH de antes."""
    if sistema.WINDOWS:
        own = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs/Ollama/ollama.exe"
        if own.is_file():
            return str(own)
    else:
        for own in (Path.home() / ".local/bin/ollama", Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")):
            if own.is_file():
                return str(own)
    return shutil.which("ollama")


def install(fetch=None, run=subprocess.run):
    """Su instalador oficial, en la terminal del usuario (puede pedir la contraseña de sudo).
    Devuelve la ruta de ollama, o None si no quedó instalado."""
    from ..instalar import download
    url = INSTALLER_WINDOWS if sistema.WINDOWS else INSTALLER
    with tempfile.TemporaryDirectory(prefix="torvis-ollama-") as temp:
        script = Path(temp) / url.rsplit("/", 1)[1]
        (fetch or download)(url, script)
        if sistema.WINDOWS:
            command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
        else:
            command = ["sh", str(script)]
        run(command, check=False, timeout=3600)
    return program()


def models(address=None):
    """Los modelos que ya tiene, o None si no contesta (apagado o sin instalar)."""
    try:
        return Client("ollama", "-", address).models(timeout=2)
    except (ProviderError, ValueError):
        return None


def wait_running(ollama, address=None, popen=subprocess.Popen, sleep=time.sleep, tries=30):
    """Espera a que conteste. Si a la primera no lo hace, lo enciende con «ollama serve»: en Linux
    lo hace su servicio y en Windows su aplicación, pero puede que aún no hayan arrancado."""
    for attempt in range(tries):
        found = models(address)
        if found is not None:
            return found
        if attempt == 3 and ollama:
            popen([ollama, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, **sistema.apart())
        sleep(1)
    return None


def pull(ollama, model=MODEL, run=subprocess.run):
    """Descarga el modelo, con su barra de progreso en la terminal. True si quedó."""
    return run([ollama, "pull", model], check=False).returncode == 0
