"""Lo que tiene este equipo (memoria y tarjeta gráfica) y el modelo gratuito que le cabe.

Torvis lo usa para recomendar una IA local sin que el usuario tenga que saber qué
modelo es. Los tamaños son los de Ollama: cada modelo ocupa más o menos su número de
GB de memoria (el de 9b, unos 6,6 GB) y necesita un poco más para la conversación.
"""
import ctypes
import functools
import os
import re
import subprocess

from . import sistema

DEFAULT_MODEL = "qwen3.5:4b"      # el que el README probó en una RTX 4060


def ram_gb():
    """Memoria RAM del equipo, en GB (0 si no se sabe)."""
    try:
        if sistema.WINDOWS:
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("free", ctypes.c_ulonglong), ("pagefile", ctypes.c_ulonglong),
                            ("pagefree", ctypes.c_ulonglong), ("virtual", ctypes.c_ulonglong),
                            ("virtualfree", ctypes.c_ulonglong), ("extended", ctypes.c_ulonglong)]
            status = Status(length=ctypes.sizeof(Status))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return round(status.total / 1024 ** 3, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 1)
    except (AttributeError, ValueError, OSError):
        return 0.0


def vram_gb(run=subprocess.run):
    """Memoria de la tarjeta NVIDIA, en GB (0 si no hay o no se puede leer).
    Se pregunta a nvidia-smi: Windows da la memoria de vídeo mal para tarjetas grandes."""
    try:
        done = run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                   capture_output=True, text=True, timeout=10,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return 0.0
    if done.returncode != 0:
        return 0.0
    sizes = [int(n) for n in re.findall(r"\d+", done.stdout)]
    return round(max(sizes, default=0) / 1024, 1)


def recommend(ram, vram):
    """El modelo gratuito que cabe: el mayor que el equipo mueve con soltura."""
    if vram >= 16:
        return "qwen3.5:27b"
    if vram >= 8:
        return "qwen3.5:9b"
    if vram >= 4 or ram >= 16:
        return "qwen3.5:4b"
    if ram >= 8:
        return "qwen3.5:2b"
    return "qwen3.5:0.8b"


def profile(ram=None, vram=None):
    """Lo que tiene el equipo y lo que se recomienda, listo para mostrar."""
    ram = ram_gb() if ram is None else ram
    vram = vram_gb() if vram is None else vram
    return {"ram_gb": ram, "vram_gb": vram, "modelo": recommend(ram, vram)}


@functools.lru_cache(maxsize=1)
def hardware():
    """El análisis del equipo, hecho una vez: la pantalla lo pide en cada cambio."""
    return profile()
