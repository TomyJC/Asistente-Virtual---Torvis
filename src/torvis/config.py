"""Configuración en ~/.config/torvis/config.toml.

Prioridad, de mayor a menor: opción de la línea de órdenes, variable de
entorno, archivo y valor por defecto. Así una variable que ya funcionaba
(AZURE_SPEECH_KEY…) sigue mandando aunque el archivo diga otra cosa, y una
opción sirve para probar algo una vez sin tocar nada.

Una clave desconocida es un error, no se ignora: «azure.vocie» en silencio
sería una voz que no cambia sin que nadie sepa por qué.
"""
import json
import os
import pwd
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import policy

FILENAME = "config.toml"
APP_NAME = policy.APP_NAME


class ConfigError(ValueError):
    """El archivo de configuración no es válido. El mensaje dice dónde."""


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(base) / "torvis" / FILENAME


def default_name():
    """El nombre de pila de la cuenta (campo GECOS), o el usuario con mayúscula."""
    try:
        entry = pwd.getpwuid(os.getuid())
        full = entry.pw_gecos.split(",")[0].strip()
        return full.split()[0] if full else entry.pw_name.capitalize()
    except (KeyError, IndexError):
        return "usuario"


def default_system():
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"') or "Linux"
    except OSError:
        pass
    return "Linux"


DEFAULT_APPS = list(policy.DEFAULT_APPS)


@dataclass(frozen=True)
class Setting:
    dest: str                 # nombre en args
    key: str                  # clave en el TOML: "azure.voice"
    kind: type                # str, int, float o list
    default: object = None
    env: str | None = None
    choices: tuple = ()
    secret: bool = False      # no se muestra y exige un archivo privado


SETTINGS = [
    Setting("name", "name", str, lambda: default_name()),
    Setting("model", "model", str, "sonnet"),
    Setting("workdir", "workdir", str, "~"),
    Setting("timeout", "timeout", int, 600),
    Setting("system", "desktop.system", str, lambda: default_system()),
    Setting("browser", "desktop.browser", str, None),
    Setting("apps", "desktop.apps", list, DEFAULT_APPS),
    Setting("threshold", "audio.threshold", float, 0.008),
    Setting("device", "audio.device", str, None),
    Setting("whisper_model", "whisper.model", str, "small"),
    Setting("whisper_device", "whisper.device", str, "cuda", choices=("cuda", "cpu")),
    Setting("tts", "voice.engine", str, "auto", choices=("auto", "piper", "azure")),
    Setting("voice", "voice.piper_model", str, None),
    Setting("azure_key", "azure.key", str, None, env="AZURE_SPEECH_KEY", secret=True),
    Setting("azure_region", "azure.region", str, None, env="AZURE_SPEECH_REGION"),
    Setting("azure_voice", "azure.voice", str, "es-ES-AlvaroNeural", env="AZURE_SPEECH_VOICE"),
    Setting("azure_lang", "azure.language", str, None, env="AZURE_SPEECH_LANG"),
    Setting("azure_rate", "azure.rate", str, "0%", env="AZURE_SPEECH_RATE"),
    Setting("azure_pitch", "azure.pitch", str, "0%", env="AZURE_SPEECH_PITCH"),
]
BY_KEY = {s.key: s for s in SETTINGS}


def flatten(table, prefix=""):
    for key, value in table.items():
        full = prefix + key
        if isinstance(value, dict):
            yield from flatten(value, full + ".")
        else:
            yield full, value


def check(setting, value, where):
    """Valida el tipo de un valor del archivo o del entorno y lo devuelve."""
    kind = setting.kind
    if kind is float and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    if kind is list:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{where}: «{setting.key}» debe ser una lista de textos.")
        bad = [v for v in value if not APP_NAME.fullmatch(v)]
        if bad:
            raise ConfigError(f"{where}: «{setting.key}» tiene nombres de programa no válidos: {bad}.")
        return value
    if not isinstance(value, kind) or isinstance(value, bool):
        raise ConfigError(f"{where}: «{setting.key}» debe ser {TYPE_NAMES[kind]}.")
    if kind is str and ("\n" in value or "\r" in value):
        # Algunos valores llegan al prompt: una línea nueva sería una instrucción más.
        raise ConfigError(f"{where}: «{setting.key}» debe ocupar una sola línea.")
    if setting.choices and value not in setting.choices:
        raise ConfigError(f"{where}: «{setting.key}» debe ser uno de {', '.join(setting.choices)}.")
    return value


TYPE_NAMES = {str: "un texto entre comillas", int: "un número entero", float: "un número"}


def read_file(path):
    """Devuelve ({dest: valor}, avisos). Un archivo que no existe es {}."""
    path = Path(path)
    if not path.exists():
        return {}, []
    try:
        with open(path, "rb") as file:
            data = tomllib.load(file)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: TOML no válido ({exc}).") from None
    values, warnings = {}, []
    for key, value in flatten(data):
        setting = BY_KEY.get(key)
        if setting is None:
            raise ConfigError(f"{path}: clave desconocida «{key}». Las válidas están en "
                              f"«torvis --init-config».")
        values[setting.dest] = check(setting, value, str(path))
        if setting.secret and path.stat().st_mode & 0o077:
            warnings.append(f"Aviso: {path} guarda «{key}» y otros usuarios pueden leerlo. "
                            f"Ejecuta: chmod 600 {path}")
    return values, warnings


def resolve(path=None, environ=None):
    """Valores definitivos sin contar la línea de órdenes, y los avisos."""
    environ = os.environ if environ is None else environ
    from_file, warnings = read_file(path or config_path())
    values = {}
    for setting in SETTINGS:
        if setting.env and environ.get(setting.env):
            values[setting.dest] = check(setting, environ[setting.env], setting.env)
        elif setting.dest in from_file:
            values[setting.dest] = from_file[setting.dest]
        else:
            default = setting.default
            values[setting.dest] = default() if callable(default) else default
    return values, warnings


TEMPLATE = """\
# Configuración de Torvis. Las líneas con # son comentarios: quita el # para
# activar una opción. Una opción en la línea de órdenes o una variable de
# entorno (AZURE_SPEECH_*) manda sobre lo que diga este archivo.

# Cómo te llama Torvis.
name = {name}

# Modelo de Claude, carpeta de trabajo y tiempo máximo por tarea (segundos).
# model = "sonnet"
# workdir = "~"
# timeout = 600

[desktop]
# Se mencionan en el prompt para que Torvis sepa dónde está.
system = {system}
# browser = "Zen"
# Programas que en modo --manual se abren sin pedir confirmación.
# apps = {apps}

[audio]
# Sensibilidad del micrófono: menos es más sensible.
# threshold = 0.008
# device = "3"

[whisper]
# Modelo de transcripción (tiny, base, small, medium) y dónde se ejecuta.
# Con "cpu" no hace falta GPU NVIDIA, pero transcribe más despacio.
# model = "small"
# device = "cuda"

[voice]
# "auto" usa Azure si hay clave; si no, Piper.
# engine = "auto"
# piper_model = "~/.local/share/torvis/es_ES-sharvard-medium.onnx"

[azure]
# La clave es mejor dejarla en la variable AZURE_SPEECH_KEY. Si la pones aquí,
# protege el archivo con: chmod 600 {path}
# key = ""
# region = "eastus"
# voice = "en-GB-OllieMultilingualNeural"
# language = "es-ES"
# rate = "-8%"
# pitch = "-5%"
"""


def write_template(path=None):
    """Crea el archivo comentado. No sobrescribe uno existente."""
    path = Path(path or config_path())
    if path.exists():
        raise ConfigError(f"Ya existe {path}; no lo sobrescribo.")
    path.parent.mkdir(parents=True, exist_ok=True)
    # json.dumps da cadenas TOML válidas: escapa comillas y barras.
    text = TEMPLATE.format(name=json.dumps(default_name(), ensure_ascii=False),
                           system=json.dumps(default_system(), ensure_ascii=False),
                           apps=json.dumps(DEFAULT_APPS), path=path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(text)
    return path
