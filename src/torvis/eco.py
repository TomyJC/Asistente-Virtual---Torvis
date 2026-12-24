"""Micrófono sin eco para Torvis, con el filtro de PipeWire.

Torvis lanza un proceso de PipeWire aparte (eco.conf) que crea el micrófono
virtual «torvis_mic»: resta de lo que capta el micrófono lo que suena por los
altavoces (música, vídeos, la propia voz de Torvis). No suprime el ruido de
fondo: Whisper entiende peor la voz «limpiada». No toca la configuración
global de PipeWire ni el micrófono de otras apps, y muere con Torvis.

El flujo de Torvis se abre como siempre (PortAudio no deja elegir un nodo de
PipeWire) y después se le pide a PipeWire que lo mueva a «torvis_mic»: lo
mismo que hace pavucontrol al cambiar la entrada de una app.
"""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import sistema

NODE = "torvis_mic"
CAPTURE = "torvis_eco_captura"   # entrada del filtro: ahí se conecta el micrófono real (eco.conf)
CONFIG = Path(__file__).with_name("eco.conf")
MODULE = "libpipewire-module-echo-cancel.so"


def env():
    from .multimedia import session_env
    return session_env()


def pw_dump():
    result = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5, env=env())
    if result.returncode:
        return []
    try:
        return json.loads(result.stdout)
    except ValueError:
        return []


def props(item):
    return (item.get("info") or {}).get("props") or {}


def node_exists(dump=None):
    return any(item.get("type") == "PipeWire:Interface:Node" and props(item).get("node.name") == NODE
               for item in (pw_dump() if dump is None else dump))


def available():
    """¿Hay PipeWire con el módulo de cancelación de eco?"""
    if not (shutil.which("pipewire") and shutil.which("pw-dump") and shutil.which("pw-metadata")):
        return False
    roots = [Path("/usr/lib/pipewire-0.3"), Path("/usr/lib64/pipewire-0.3"),
             Path("/usr/lib/x86_64-linux-gnu/pipewire-0.3"), Path("/usr/lib/aarch64-linux-gnu/pipewire-0.3")]
    return any((root / MODULE).exists() for root in roots)


def clean_name(name):
    """Algunos micrófonos USB envían el nombre con bytes basura (0xFF), que
    llegan como «ÿ» o «�»: se quitan, igual que los caracteres de control."""
    if not name:
        return None
    text = "".join(c for c in name if c not in "\u00ff\ufffd" and c.isprintable()).strip()
    return text or None


class EchoCancel:
    def __init__(self, out=print, wait=4.0):
        self.out = out
        self.wait = wait
        self.process = None

    def start(self):
        """Crea el micrófono sin eco. False si no se pudo: se sigue sin él."""
        if not available():
            if not sistema.WINDOWS:     # PipeWire es de Linux: en Windows no hay nada que avisar
                self.out("Aviso: sin el filtro de eco de PipeWire; uso el micrófono tal cual.")
            return False
        if node_exists():
            return True   # ya lo creó otra instancia o un arranque anterior
        self.process = subprocess.Popen(["pipewire", "-c", str(CONFIG)], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env())
        deadline = time.monotonic() + self.wait
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                break
            if node_exists():
                return True
            time.sleep(0.2)
        self.stop()
        self.out("Aviso: no pude crear el micrófono sin eco; uso el micrófono tal cual.")
        return False

    def source(self, dump=None):
        """Descripción del micrófono real conectado al filtro, o None si ninguno
        lo alimenta (por ejemplo, se desconectó el micrófono USB)."""
        dump = pw_dump() if dump is None else dump
        nodes = {item.get("id"): props(item) for item in dump
                 if item.get("type") == "PipeWire:Interface:Node"}
        capture = {id_ for id_, p in nodes.items() if p.get("node.name") == CAPTURE}
        for item in dump:
            if item.get("type") != "PipeWire:Interface:Link":
                continue
            info = item.get("info") or {}
            if info.get("input-node-id") in capture:
                found = nodes.get(info.get("output-node-id")) or {}
                name = clean_name(found.get("node.description") or found.get("node.nick")
                                  or found.get("node.name"))
                if name:
                    return name
        return None

    def attach(self, pid=None):
        """Mueve los flujos de entrada de este proceso al micrófono sin eco."""
        pid = os.getpid() if pid is None else pid
        for _ in range(10):   # el flujo tarda un instante en aparecer
            dump = pw_dump()
            mine = [item["id"] for item in dump if item.get("type") == "PipeWire:Interface:Node"
                    and props(item).get("application.process.id") == pid
                    and props(item).get("media.class") == "Stream/Input/Audio"]
            if mine and node_exists(dump):
                ok = all(subprocess.run(["pw-metadata", str(node), "target.object", NODE],
                                        capture_output=True, timeout=5, env=env()).returncode == 0
                         for node in mine)
                return ok
            time.sleep(0.1)
        return False

    def stop(self):
        process, self.process = self.process, None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
