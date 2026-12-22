"""Ollama en este equipo: si está instalado, si responde, y cómo dejarlo listo.

Lo usa «--preparar-ia», que el usuario pide desde la ventana sin saber qué es Ollama.
"""
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import sistema
from . import proveedores

ADDRESS = proveedores.PROVIDERS["ollama"][1]
PACKAGE = "Ollama.Ollama"


def executable():
    """Dónde está ollama, o None. Se mira también su carpeta: el PATH de Torvis no se
    actualiza al instalarlo."""
    found = shutil.which("ollama")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidate = Path(local) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.exists():
            return str(candidate)
    return None


def models(address=ADDRESS, timeout=3):
    """Nombres de los modelos descargados, o None si Ollama no responde."""
    try:
        with urllib.request.urlopen(address + "/api/tags", timeout=timeout) as response:
            data = json.loads(response.read() or b"{}")
    except (OSError, ValueError):
        return None
    return [m.get("name", "") for m in data.get("models") or []]


def running(address=ADDRESS):
    return models(address) is not None


def install(run=subprocess.run):
    """Instala Ollama con winget, sin ventana. True si quedó instalado."""
    if not sistema.WINDOWS or shutil.which("winget") is None:
        return False
    command = ["winget", "install", "--id", PACKAGE, "-e", "--silent",
               "--accept-source-agreements", "--accept-package-agreements"]
    try:
        done = run(command, capture_output=True, text=True, timeout=1800,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and executable() is not None


def start(exe, wait=60, popen=subprocess.Popen, clock=time.monotonic, sleep=time.sleep):
    """Enciende el servicio de Ollama y espera a que responda. True si responde."""
    if running():
        return True
    popen([exe, "serve"], **sistema.apart(), stdin=subprocess.DEVNULL,
          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    limit = clock() + wait
    while clock() < limit:
        if running():
            return True
        sleep(1)
    return False
