"""Voces de Torvis: el catálogo gratuito de Piper y su descarga, y las voces de
la cuenta de ElevenLabs del usuario (de pago, opcional).

Las voces vienen del repositorio público de Piper en Hugging Face, fijado en
una versión (REVISION). Cada archivo lleva su huella SHA-256 escrita aquí: lo
que llega se comprueba antes de usarlo y, si no coincide, se descarta. Solo
se escribe en la carpeta de voces de Torvis (la misma donde las busca
discovery.piper_models), nunca fuera ni con sudo.

Una descarga va en segundo plano (Noctalia corta las órdenes largas). Su
estado se deduce de los archivos, sin un registro aparte:

  <voz>.onnx.part      la descarga en curso; su tamaño da el porcentaje
  <voz>.descarga       el proceso que descarga (pid), para saber si sigue vivo
  <voz>.error          por qué falló la última vez
"""

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REVISION = "8906ee338f2b6ae9049217f711d93875525f4eb6"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/" + REVISION + "/"

# Revisadas a mano: las de calidad media o alta en español. Para subir de
# versión, cambia REVISION y vuelve a calcular cada huella.
CATALOG = [
    {"id": "es_ES-sharvard-medium", "nombre": "Sharvard", "pais": "España", "calidad": "media",
     "ruta": "es/es_ES/sharvard/medium/", "tamano": 76753841,
     "sha256": {".onnx": "234dc4cf0fdb53ccb76b9b2c4d7ef1330364762674c1b78c1b62d8608c528a54",
                ".onnx.json": "c3d92a576c2fb5ac5120c9feeb6dd09e6577a564e20c75b91981ee1ceb441a90"}},
    {"id": "es_ES-davefx-medium", "nombre": "Davefx", "pais": "España", "calidad": "media",
     "ruta": "es/es_ES/davefx/medium/", "tamano": 63221984,
     "sha256": {".onnx": "d2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07",
                ".onnx.json": "7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256"}},
    {"id": "es_MX-claude-high", "nombre": "Claude", "pais": "México", "calidad": "alta",
     "ruta": "es/es_MX/claude/high/", "tamano": 63122309,
     "sha256": {".onnx": "3ef40a71ea63852cd8ab7e6fa7d2ecdcfa67a0b47c9c48e3f10e02ee02083ea0",
                ".onnx.json": "1afc81f703c0e4cb3b4d7c0dca096b8b54a98806807f0170cf5eb5557723c12d"}},
    {"id": "es_MX-ald-medium", "nombre": "Ald", "pais": "México", "calidad": "media",
     "ruta": "es/es_MX/ald/medium/", "tamano": 63221984,
     "sha256": {".onnx": "6ca4b9bc22b3fa19792c212822186fa0f34cb73c1bdced6be83e4038aa946e10",
                ".onnx.json": "94bd0137c7736b2b13ec5c04943e4a0a121b2793ad4bf20c64d625365839edc9"}},
    {"id": "es_AR-daniela-high", "nombre": "Daniela", "pais": "Argentina", "calidad": "alta",
     "ruta": "es/es_AR/daniela/high/", "tamano": 114199011,
     "sha256": {".onnx": "7ceb1fc0dab349418c5b54a639ae9ee595212d7c9ea422220d8419163d5cc985",
                ".onnx.json": "aedbf69647e1d754c62ecf8e0366ca5f16af3e768e3c6b5329af6eb6bde3852b"}},
]
BY_ID = {voice["id"]: voice for voice in CATALOG}
CHUNK = 1 << 16


class VoiceError(Exception):
    pass


# --- ElevenLabs: las voces de la cuenta del usuario -------------------------------

ELEVENLABS = "https://api.elevenlabs.io"
ELEVEN_PAGES = 5          # hasta 500 voces; de sobra para una cuenta personal
_ELEVEN_ID = r"[A-Za-z0-9]{1,64}"


def _clean(text, limit=60):
    """Un texto del servicio para la lista: una línea corta y sin controles."""
    text = "".join(ch for ch in str(text or "") if ch.isprintable())
    return " ".join(text.split())[:limit]


def _get(path, key, opener, query=None):
    url = ELEVENLABS + path + ("?" + urllib.parse.urlencode(query) if query else "")
    request = urllib.request.Request(url, headers={"xi-api-key": key, "Accept": "application/json",
                                                   "User-Agent": "torvis"})
    with opener(request, timeout=15) as response:
        return json.loads(response.read(4 << 20))


def elevenlabs(key, opener=urllib.request.urlopen):
    """Las voces de la cuenta de ElevenLabs y los caracteres gastados del mes.

    Solo sale lo que el panel necesita (identificador, nombre, acento o tipo,
    y el uso); la clave nunca. Los textos del servicio son datos: se limpian
    y se recortan."""
    if not key:
        raise VoiceError("Guarda tu clave de ElevenLabs con «torvis --set elevenlabs.key -».")
    items, token = [], None
    try:
        for _ in range(ELEVEN_PAGES):
            query = {"page_size": 100, "sort": "name", "sort_direction": "asc"}
            if token:
                query["next_page_token"] = token
            page = _get("/v2/voices", key, opener, query)
            for voice in page.get("voices") or []:
                ident = str(voice.get("voice_id") or "")
                if not re.fullmatch(_ELEVEN_ID, ident):
                    continue
                labels = voice.get("labels") if isinstance(voice.get("labels"), dict) else {}
                items.append({"value": ident, "label": _clean(voice.get("name")) or ident,
                              "detalle": _clean(labels.get("accent") or voice.get("category"), 30)})
            token = page.get("next_page_token")
            if not page.get("has_more") or not isinstance(token, str):
                break
        use = {}
        try:
            plan = _get("/v1/user/subscription", key, opener)
            used, limit = plan.get("character_count"), plan.get("character_limit")
            if isinstance(used, int) and isinstance(limit, int):
                use = {"usados": used, "limite": limit}
        except (OSError, ValueError):
            pass   # sin el uso, la lista sigue sirviendo
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise VoiceError("ElevenLabs no aceptó la clave. Guárdala de nuevo con "
                             "«torvis --set elevenlabs.key -».") from None
        raise VoiceError(f"ElevenLabs respondió HTTP {error.code}.") from None
    except (OSError, ValueError, AttributeError):
        raise VoiceError("No se pudo hablar con ElevenLabs; revisa la conexión.") from None
    return {"voces": items[:500], "uso": use}


def folder():
    """La carpeta de voces de Torvis (la misma que lee discovery.piper_models)."""
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "torvis"


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (ProcessLookupError, ValueError, TypeError):
        return False
    except PermissionError:
        return True
    return True


def status(voice, root=None, alive=_alive):
    """El estado de una voz del catálogo para el panel: instalada, descargando
    (con su porcentaje), error o disponible. Nunca carga el modelo."""
    root = Path(root or folder())
    model = root / (voice["id"] + ".onnx")
    out = {"id": voice["id"], "nombre": voice["nombre"], "pais": voice["pais"], "calidad": voice["calidad"],
           "mb": round(voice["tamano"] / 1_000_000)}
    if model.is_file() and Path(str(model) + ".json").is_file():
        return {**out, "estado": "instalada", "ruta": str(model.resolve())}
    try:
        pid = (root / (voice["id"] + ".descarga")).read_text().strip()
    except OSError:
        pid = None
    if pid and alive(pid):
        part = root / (voice["id"] + ".onnx.part")
        done = part.stat().st_size if part.is_file() else 0
        return {**out, "estado": "descargando", "porcentaje": min(99, int(done * 100 / voice["tamano"]))}
    try:
        error = (root / (voice["id"] + ".error")).read_text().strip()[:200]
    except OSError:
        error = ""
    return {**out, "estado": "error", "error": error} if error else {**out, "estado": "disponible"}


def catalog(root=None, alive=_alive):
    return [status(voice, root, alive) for voice in CATALOG]


def _fetch(url, target, expected, size=None, opener=urllib.request.urlopen):
    """Descarga url a target.part comprobando la huella; solo si coincide pasa
    a target. Lo que no coincide se borra."""
    part = Path(str(target) + ".part")
    digest = hashlib.sha256()
    try:
        with opener(urllib.request.Request(url, headers={"User-Agent": "torvis"}), timeout=60) as response, \
                open(part, "wb") as out:
            while chunk := response.read(CHUNK):
                digest.update(chunk)
                out.write(chunk)
                if size is not None and out.tell() > size:
                    raise VoiceError("El archivo es más grande de lo esperado.")
        if digest.hexdigest() != expected:
            raise VoiceError("El archivo descargado no coincide con el esperado; no se usa.")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def download(identifier, root=None, opener=urllib.request.urlopen, pid=None):
    """Descarga una voz del catálogo a la carpeta de voces. Primero la
    configuración (pequeña) y después el modelo; cada uno se comprueba."""
    voice = BY_ID.get(identifier)
    if voice is None:
        raise VoiceError("Esa voz no está en el catálogo de Torvis.")
    root = Path(root or folder())
    model = root / (identifier + ".onnx")
    if model.is_file() and Path(str(model) + ".json").is_file():
        return str(model.resolve())   # ya está: no se toca lo que hay
    root.mkdir(parents=True, exist_ok=True)
    marker, error = root / (identifier + ".descarga"), root / (identifier + ".error")
    error.unlink(missing_ok=True)
    marker.write_text(str(pid or os.getpid()))
    try:
        for extension in (".onnx.json", ".onnx"):
            target = root / (identifier + extension)
            size = voice["tamano"] if extension == ".onnx" else 1 << 20
            _fetch(BASE + voice["ruta"] + identifier + extension, target, voice["sha256"][extension],
                   size=size, opener=opener)
        json.loads((root / (identifier + ".onnx.json")).read_text())   # que Piper pueda leerla
    except Exception as exc:
        for extension in (".onnx", ".onnx.json"):
            (root / (identifier + extension)).unlink(missing_ok=True)
        message = str(exc) if isinstance(exc, VoiceError) else "No se pudo descargar; revisa la conexión."
        error.write_text(message)
        raise VoiceError(message) from None
    finally:
        marker.unlink(missing_ok=True)
    return str((root / (identifier + ".onnx")).resolve())
