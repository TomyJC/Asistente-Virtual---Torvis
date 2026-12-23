"""La interfaz propia de Torvis (Qt/QML), para escritorios sin Noctalia.

Este archivo es solo el lanzador, sin Qt: lo usa el Torvis en marcha. La
interfaz va en otro proceso que habla con Torvis por el socket de eventos,
como el plugin de Noctalia. Al no poder reconocerla por el nombre de su
programa (es Python, como cualquier script), la arranca siempre este Torvis,
que apunta su PID y su hora de inicio en el bus (EventBus.trust_frontend):
solo esa copia puede aprobar o escribir órdenes.
"""
import os
import subprocess
import sys
import threading
from pathlib import Path

from .. import sistema
from ..events import socket_path

# Variables que cambiarían el código que ejecuta la interfaz. «-I» ya ignora
# las de Python; se quitan igualmente, y también las del cargador.
UNSAFE_ENV = ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
              "PYTHONINSPECT", "PYTHONUSERBASE")


def _reopen_mark():
    return Path(socket_path()).with_name("mostrar-ventana")


def ask_reopen():
    """La ventana reinicia Torvis: que el nuevo la muestre, y no solo en la bandeja."""
    _reopen_mark().touch()


def reopen():
    """Si la ventana pidió volver a abrirse. Vale una vez."""
    try:
        _reopen_mark().unlink()
    except OSError:
        return False
    return True


def command(hidden=False, config=None):
    """La orden fija de la interfaz: el Python de Torvis, aislado (-I)."""
    return [sys.executable, "-I", "-m", "torvis.interfaz"] + (["--oculta"] if hidden else []) + (
        ["--config", os.path.abspath(config)] if config else [])


def clean_env(env=None):
    env = os.environ if env is None else env
    return {k: v for k, v in env.items() if k not in UNSAFE_ENV}


def errors():
    """Dónde escribe la ventana sus errores: donde Torvis, si tiene dónde."""
    try:
        sys.stderr.fileno()
    except (AttributeError, OSError, ValueError):
        return subprocess.DEVNULL
    return sys.stderr


class Launcher:
    """Abre la interfaz o, si ya está abierta, le pide que se muestre."""

    def __init__(self, bus, popen=subprocess.Popen, argv=command, config=None, piped=None):
        self.bus = bus
        self.popen = popen
        self.argv = argv
        self.config = config
        self.piped = sistema.WINDOWS if piped is None else piped     # ver canal.py
        self.process = None
        self.lock = threading.Lock()

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def show(self, hidden=False):
        with self.lock:
            if self.alive():
                if not hidden:
                    self.bus.publish({"event": "show_interface"})
                return {"ok": True, "running": True}
            if self.process is not None:
                self.bus.forget_frontend(self.process.pid)
                self.process = None
            argv = self.argv(hidden, self.config) + (["--canal"] if self.piped else [])
            # Sin salidas propias (pythonw), Windows no sabe qué heredar y no abre la ventana.
            pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": errors()} if self.piped \
                else {"stdin": subprocess.DEVNULL}
            try:
                self.process = self.popen(argv, env=clean_env(), **pipes, **sistema.apart())
            except OSError as exc:
                return {"ok": False, "error": f"No pude abrir la interfaz: {exc}"}
            if self.piped:
                self.bus.serve_window(self.process.stdout, self.process.stdin)
            else:
                self.bus.trust_frontend(self.process.pid)
            return {"ok": True, "running": False}

    def stop(self):
        """Al cerrarse Torvis: la interfaz sin Torvis no sirve de nada."""
        with self.lock:
            process, self.process = self.process, None
        if process is None:
            return
        self.bus.forget_frontend(process.pid)
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(3)
            except subprocess.TimeoutExpired:
                process.kill()
