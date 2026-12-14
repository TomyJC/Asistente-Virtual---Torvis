"""Opciones para cualquier interfaz: datos locales, sin cambiar preferencias.

Los adaptadores de escritorio están separados de la enumeración de audio y
voces. Descubrir una aplicación nunca ejecuta su entrada .desktop.
"""
import configparser
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

# Catálogo de sugerencias, no una comprobación de disponibilidad en Azure.
# https://learn.microsoft.com/azure/ai-services/speech-service/language-support?tabs=tts
AZURE_VOICES = (
    ("es-ES-AlvaroNeural", "Álvaro", "es-ES"),
    ("es-ES-ElviraNeural", "Elvira", "es-ES"),
    ("es-MX-JorgeNeural", "Jorge", "es-MX"),
    ("es-MX-DaliaNeural", "Dalia", "es-MX"),
    ("en-GB-OllieMultilingualNeural", "Ollie", "en-GB"),
)
DESKTOP_ID = re.compile(r"[A-Za-z0-9_.-]+\.desktop")


def application_dirs():
    """Orden XDG: una entrada del usuario puede ocultar otra del sistema."""
    home = Path.home()
    roots = [Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))]
    roots += [Path(p) for p in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if p]
    roots += [home / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    return list(dict.fromkeys(root / "applications" for root in roots if root.is_absolute()))


def linux_browsers():
    """Lee registros de navegadores, incluidos los exportados por Flatpak."""
    default = ""
    if shutil.which("xdg-settings"):
        try:
            result = subprocess.run(["xdg-settings", "get", "default-web-browser"],
                                    capture_output=True, text=True, timeout=2, check=False)
            candidate = result.stdout.strip()
            if result.returncode == 0 and DESKTOP_ID.fullmatch(candidate):
                default = candidate
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            pass
    items, seen = [], set()
    for root in application_dirs():
        for path in sorted(root.rglob("*.desktop")):
            desktop_id = str(path.relative_to(root)).replace(os.sep, "-")
            if desktop_id in seen or not DESKTOP_ID.fullmatch(desktop_id):
                continue
            seen.add(desktop_id)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try:
                parser.read_string(path.read_text(encoding="utf-8"))
                entry = parser["Desktop Entry"]
                if entry.get("Type") != "Application" or entry.get("Hidden") == "true":
                    continue
                if entry.get("NoDisplay") == "true" and desktop_id != default:
                    continue
                mime = set(entry.get("MimeType", "").split(";"))
                if not (mime & {"x-scheme-handler/http", "x-scheme-handler/https"}
                        or "WebBrowser" in entry.get("Categories", "").split(";") or desktop_id == default):
                    continue
                executable = entry.get("TryExec")
                if executable and not shutil.which(executable):
                    continue
                name = entry.get("Name", "").strip()
                if not name or any(c in name for c in "\n\r\x00"):
                    continue
                items.append({"value": desktop_id, "label": name, "default": desktop_id == default})
            except (OSError, UnicodeError, configparser.Error, KeyError):
                continue
    return {"items": sorted(items, key=lambda item: item["label"].casefold()), "default": default, "status": "ok"}


def browsers():
    """Solo el adaptador Linux está implementado; otros sistemas lo indican."""
    if sys.platform != "linux":
        return {"items": [], "default": "", "status": "unsupported"}
    try:
        return linux_browsers()
    except OSError:
        return {"items": [], "default": "", "status": "unavailable"}


def microphones():
    """Enumera entradas con PortAudio. No abre streams ni graba audio."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        apis = sd.query_hostapis()
        default = sd.default.device[0]
        inputs = [(i, d) for i, d in enumerate(devices) if d["max_input_channels"] > 0]
        names = Counter(f'{d["name"]}, {apis[d["hostapi"]]["name"]}' for _, d in inputs)
        items = []
        for i, device in inputs:
            name = f'{device["name"]}, {apis[device["hostapi"]]["name"]}'
            # sounddevice acepta nombre + API. Evita depender de índices que
            # cambian al conectar USB; solo los duplicados necesitan índice.
            value = name if names[name] == 1 else str(i)
            label = name if names[name] == 1 else f"{name} (#{i})"
            items.append({"value": value, "label": label, "index": str(i), "default": i == default})
        return {"items": items, "status": "ok"}
    except Exception:
        # PortAudio puede faltar o fallar incluso al importarse. La interfaz
        # conserva la elección manual y no necesita cargar Whisper ni CUDA.
        return {"items": [], "status": "unavailable"}


def piper_models():
    """Modelos locales con su configuración; no se cargan ni se descargan."""
    roots = [Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "torvis",
             Path.cwd(), Path(__file__).resolve().parents[2]]
    items, seen = [], set()
    for root in roots:
        for model in sorted(root.glob("*.onnx")):
            try:
                path = model.resolve()
                if path in seen or not path.is_file() or not Path(str(model) + ".json").is_file():
                    continue
                seen.add(path)
                items.append({"value": str(path), "label": path.stem})
            except OSError:
                continue
    return items


def voice_catalog():
    """Las voces gratuitas de Torvis con su estado (instalada, descargando…)."""
    from . import voces
    try:
        return voces.catalog()
    except OSError:
        return []


def options():
    """Contrato JSON público. Sin secretos ni acceso a servicios en la nube."""
    return {
        "browsers": browsers(),
        "microphones": microphones(),
        "piper": piper_models(),
        "voces": voice_catalog(),
        "azure_voices": [{"value": value, "label": name, "locale": locale} for value, name, locale in AZURE_VOICES],
        "voiceprint": voiceprint_status(),
        "modelos_locales": local_models(),
    }


def local_models():
    """Los modelos de Ollama en este equipo, para el motor abierto. Solo una
    dirección de este equipo: aquí nunca se llama a un servicio en la nube."""
    from . import config
    from .motores.proveedores import PROVIDERS, Client, ProviderError, local
    address = PROVIDERS["ollama"][1]
    try:
        values = config.resolve(environ={}, load_secrets=False)[0]
        if values.get("engine_provider") == "ollama" and values.get("engine_address"):
            address = values["engine_address"]
    except config.ConfigError:
        pass
    if not local(address):
        return {"status": "unavailable", "items": []}
    try:
        return {"status": "ok", "items": Client("ollama", "-", address).models(timeout=1.5)}
    except (ProviderError, ValueError):
        return {"status": "unavailable", "items": []}


def voiceprint_status():
    """Si la huella de voz se puede usar y si ya está configurada."""
    from . import huella
    state = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "torvis"
    vector = huella.load(state / huella.FILENAME) if huella.available() else None
    return {"available": huella.available(), "configured": vector is not None}
