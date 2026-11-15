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
import re
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import credentials, policy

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
    secret: bool = False      # no se muestra; las escrituras van al llavero
    pattern: str | None = None  # formato obligatorio de un texto
    example: str = ""


SETTINGS = [
    Setting("name", "name", str, lambda: default_name()),
    Setting("model", "model", str, "sonnet"),
    Setting("workdir", "workdir", str, "~"),
    Setting("timeout", "timeout", int, 600),
    Setting("system", "desktop.system", str, lambda: default_system()),
    Setting("browser", "desktop.browser", str, None),
    Setting("apps", "desktop.apps", list, DEFAULT_APPS),
    Setting("threshold", "audio.threshold", float, 0.008),
    Setting("silence", "audio.silence", float, 1.0),
    Setting("echo_cancel", "audio.echo_cancel", bool, True),
    Setting("vad", "audio.vad", bool, True),
    Setting("duck", "audio.duck", bool, True),
    Setting("voiceprint", "audio.voiceprint", bool, True),
    Setting("voiceprint_strictness", "audio.voiceprint_strictness", str, "media",
            choices=("baja", "media", "alta")),
    Setting("conversation", "audio.conversation", int, 8),
    Setting("device", "audio.device", str, None),
    Setting("whisper_model", "whisper.model", str, "auto"),
    Setting("whisper_device", "whisper.device", str, "cuda", choices=("cuda", "cpu")),
    Setting("tts", "voice.engine", str, "auto", choices=("auto", "piper", "azure")),
    Setting("voice", "voice.piper_model", str, None),
    Setting("azure_key", "azure.key", str, None, env="AZURE_SPEECH_KEY", secret=True),
    Setting("azure_region", "azure.region", str, None, env="AZURE_SPEECH_REGION",
            pattern=r"[a-z0-9]+", example="eastus"),
    Setting("azure_voice", "azure.voice", str, "es-ES-AlvaroNeural", env="AZURE_SPEECH_VOICE"),
    Setting("azure_lang", "azure.language", str, None, env="AZURE_SPEECH_LANG",
            pattern=r"[a-z]{2}-[A-Z]{2}", example="es-ES"),
    Setting("azure_rate", "azure.rate", str, "0%", env="AZURE_SPEECH_RATE",
            pattern=r"[+-]?\d{1,2}%", example="-8%"),
    Setting("azure_pitch", "azure.pitch", str, "0%", env="AZURE_SPEECH_PITCH",
            pattern=r"[+-]?\d{1,2}%", example="-5%"),
    Setting("history", "history.enabled", bool, True),
    Setting("mail_domains", "mail.domains", list, []),
    Setting("quick", "quick.enabled", bool, True),
    Setting("media_player", "media.player", str, None, pattern=r"[A-Za-z0-9_-]+", example="spotifast"),
    Setting("moodle_url", "moodle.url", str, None, pattern=r"https://[A-Za-z0-9.-]+(?::\d+)?(?:/[A-Za-z0-9._~/-]*)?",
            example="https://moodle.universidad.edu"),
    Setting("moodle_folder", "moodle.folder", str, "~/Documentos/Universidad"),
    Setting("moodle_auto", "moodle.auto", bool, False),
    Setting("moodle_unzip", "moodle.unzip", bool, False),
    Setting("agenda_folder", "agenda.folder", str, None),
    # MCP de otras herramientas que usa Torvis: «<fuente>.<nombre>» (fuentes.py).
    Setting("imported", "importar.usar", list, []),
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
            raise ConfigError(f"{where}: «{setting.key}» tiene valores no válidos: {bad}.")
        return value
    if kind is bool:
        if not isinstance(value, bool):
            raise ConfigError(f"{where}: «{setting.key}» debe ser true o false.")
        return value
    if not isinstance(value, kind) or isinstance(value, bool):
        raise ConfigError(f"{where}: «{setting.key}» debe ser {TYPE_NAMES[kind]}.")
    if kind is str and ("\n" in value or "\r" in value):
        # Algunos valores llegan al prompt: una línea nueva sería una instrucción más.
        raise ConfigError(f"{where}: «{setting.key}» debe ocupar una sola línea.")
    if setting.pattern and not re.fullmatch(setting.pattern, value):
        raise ConfigError(f"{where}: «{setting.key}» no tiene el formato esperado "
                          f"(por ejemplo, {setting.example}).")
    if setting.choices and value not in setting.choices:
        raise ConfigError(f"{where}: «{setting.key}» debe ser uno de {', '.join(setting.choices)}.")
    return value


TYPE_NAMES = {str: "un texto entre comillas", int: "un número entero", float: "un número"}


# --- Conectores externos -----------------------------------------------------
# [conectores.<nombre>] describe un servidor MCP de terceros con las mismas
# claves que trae su README («command», «args», «env», «url»). Lo propio de
# Torvis va en español: «secretos» (tokens del llavero) y «activo».
CONNECTORS = "conectores"
CONNECTOR_KEYS = {"command", "args", "env", "url", "type", "secretos", "activo"}
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
CONNECTOR_URL = re.compile(r"(?:https://[A-Za-z0-9.-]+|http://(?:localhost|127\.0\.0\.1|\[::1\]))"
                           r"(?::\d+)?(?:/[A-Za-z0-9._~/%-]*)?")


def one_line(value, label, where):
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value or "\0" in value:
        raise ConfigError(f"{where}: «{label}» debe ser un texto de una sola línea.")
    return value


def text_table(value, label, where, key_pattern, value_pattern=None):
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: «{label}» debe ser una tabla, por ejemplo {{ CLAVE = \"valor\" }}.")
    for key, item in value.items():
        if not key_pattern.fullmatch(key):
            raise ConfigError(f"{where}: «{label}» tiene un nombre no válido: «{key}».")
        one_line(item, f"{label}.{key}", where)
        if value_pattern and not value_pattern.fullmatch(item):
            raise ConfigError(f"{where}: «{label}.{key}» no es un nombre de secreto válido "
                              f"(minúsculas, números, puntos y guiones).")
    return dict(value)


def check_connectors(table, where):
    """Valida [conectores] y devuelve {nombre: ajustes completos}."""
    if not isinstance(table, dict):
        raise ConfigError(f"{where}: «{CONNECTORS}» debe ser una sección por conector, "
                          f"como [conectores.github].")
    out = {}
    for name, spec in table.items():
        label = f"{CONNECTORS}.{name}"
        if not policy.CONNECTOR_NAME.fullmatch(name):
            raise ConfigError(f"{where}: «{label}»: el nombre va en minúsculas, con números o "
                              f"guiones, y hasta 31 caracteres.")
        if not isinstance(spec, dict):
            raise ConfigError(f"{where}: «{label}» debe ser una sección [{label}].")
        unknown = sorted(set(spec) - CONNECTOR_KEYS)
        if unknown:
            raise ConfigError(f"{where}: clave desconocida «{label}.{unknown[0]}». Las válidas son: "
                              f"{', '.join(sorted(CONNECTOR_KEYS))}.")
        kind = spec.get("type", "http" if "url" in spec else "stdio")
        if kind not in ("stdio", "http"):
            raise ConfigError(f"{where}: «{label}.type» debe ser \"stdio\" o \"http\".")
        active = spec.get("activo", True)
        if not isinstance(active, bool):
            raise ConfigError(f"{where}: «{label}.activo» debe ser true o false.")
        item = {"type": kind, "activo": active}
        if kind == "http":
            extra = sorted({"command", "args", "env", "secretos"} & set(spec))
            if extra:
                raise ConfigError(f"{where}: «{label}» es de tipo http y no admite «{extra[0]}».")
            url = one_line(spec.get("url"), f"{label}.url", where)
            if not CONNECTOR_URL.fullmatch(url):
                raise ConfigError(f"{where}: «{label}.url» debe ser https:// (o http:// en este equipo).")
            item["url"] = url
        else:
            if "url" in spec:
                raise ConfigError(f"{where}: «{label}» tiene «url»: pon type = \"http\" o quítala.")
            item["command"] = one_line(spec.get("command"), f"{label}.command", where)
            args = spec.get("args", [])
            if not isinstance(args, list) or not all(isinstance(a, str) and "\0" not in a for a in args):
                raise ConfigError(f"{where}: «{label}.args» debe ser una lista de textos.")
            item["args"] = list(args)
            item["env"] = text_table(spec.get("env", {}), f"{label}.env", where, ENV_NAME)
            item["secretos"] = text_table(spec.get("secretos", {}), f"{label}.secretos", where,
                                          ENV_NAME, credentials.SECRET_NAME)
            both = sorted(set(item["env"]) & set(item["secretos"]))
            if both:
                raise ConfigError(f"{where}: «{label}»: «{both[0]}» está en env y en secretos.")
        out[name] = item
    return out


def toml_inline(table):
    return "{ " + ", ".join(f"{key} = {toml_value(value)}" for key, value in table.items()) + " }"


def connector_lines(connectors):
    """Las secciones [conectores.*] de vuelta a TOML, sin los valores por defecto."""
    lines = []
    for name, item in connectors.items():
        lines += ["", f"[{CONNECTORS}.{name}]"]
        if item["type"] == "http":
            lines += ['type = "http"', f"url = {toml_value(item['url'])}"]
        else:
            lines.append(f"command = {toml_value(item['command'])}")
            if item["args"]:
                lines.append(f"args = {toml_value(item['args'])}")
            if item["env"]:
                lines.append(f"env = {toml_inline(item['env'])}")
            if item["secretos"]:
                lines.append(f"secretos = {toml_inline(item['secretos'])}")
        if not item["activo"]:
            lines.append("activo = false")
    return lines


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
    if CONNECTORS in data:
        values["connectors"] = check_connectors(data.pop(CONNECTORS), str(path))
    for key, value in flatten(data):
        setting = BY_KEY.get(key)
        if setting is None:
            raise ConfigError(f"{path}: clave desconocida «{key}». Las válidas están en "
                              f"«torvis --init-config».")
        values[setting.dest] = check(setting, value, str(path))
        if setting.secret and value != credentials.REFERENCE and path.stat().st_mode & 0o077:
            warnings.append(f"Aviso: {path} guarda «{key}» y otros usuarios pueden leerlo. "
                            f"Ejecuta: chmod 600 {path}")
    return values, warnings


def resolve(path=None, environ=None, *, load_secrets=True):
    """Valores definitivos sin contar la línea de órdenes, y los avisos."""
    environ = os.environ if environ is None else environ
    path = Path(path or config_path())
    from_file, warnings = read_file(path)
    values = {}
    for setting in SETTINGS:
        if setting.env and environ.get(setting.env):
            values[setting.dest] = check(setting, environ[setting.env], setting.env)
        elif setting.dest in from_file:
            values[setting.dest] = from_file[setting.dest]
        else:
            default = setting.default
            values[setting.dest] = default() if callable(default) else default
    # Los conectores solo salen del archivo: son tablas, no un ajuste suelto.
    values["connectors"] = from_file.get("connectors", {})
    if load_secrets and values.get("azure_key") == credentials.REFERENCE:
        try:
            values["azure_key"] = credentials.read(path)
        except credentials.CredentialError as exc:
            raise ConfigError(str(exc)) from None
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
# Sin navegador indicado, Torvis consulta el predeterminado del sistema.
# El panel también permite elegir el identificador de una entrada .desktop.
# browser = "Zen"
# Programas que en modo --manual se abren sin pedir confirmación.
# apps = {apps}

[audio]
# Sensibilidad del micrófono: menos es más sensible.
# threshold = 0.008
# Silencio, en segundos, que da por terminada una frase (0.3 a 5).
# silence = 1.0
# Segundos que Torvis sigue escuchando tras responder sin que digas «Torvis»
# (0 lo desactiva, hasta 60). «Gracias, eso es todo» la cierra antes.
# conversation = 8
# Quita del micrófono lo que suena por los altavoces y el ruido de fondo, con
# el filtro de eco de PipeWire. Solo afecta a Torvis, no a otras apps.
# echo_cancel = true
# Graba solo cuando oye voz humana (Silero VAD), no cualquier sonido fuerte.
# vad = true
# Baja la música mientras hablas y la devuelve al terminar la frase.
# duck = true
# Reconocer tu voz e ignorar otras (requiere: uv sync --inexact --extra huella).
# Se configura diciendo «Torvis, configura mi voz» o desde el panel. Exigencia:
# baja te acepta aunque estés lejos o resfriado; alta rechaza más voces ajenas.
# voiceprint = true
# voiceprint_strictness = "media"
# device = "3"

[whisper]
# Modelo de transcripción (tiny, base, small, medium) y dónde se ejecuta.
# Con "cpu" no hace falta GPU NVIDIA, pero transcribe más despacio. "auto"
# elige medium con una GPU NVIDIA de al menos 6 GB (entiende mucho mejor la
# voz lejana) y small en los demás casos.
# model = "auto"
# device = "cuda"

[voice]
# "auto" usa Azure si hay clave; si no, Piper.
# engine = "auto"
# piper_model = "~/.local/share/torvis/es_ES-sharvard-medium.onnx"

[azure]
# Guarda la clave con «torvis --set azure.key -»; se guarda en el llavero.
# La referencia se añade automáticamente. No escribas aquí la clave real.
# key = "@keyring"
# region = "eastus"
# voice = "en-GB-OllieMultilingualNeural"
# language = "es-ES"
# rate = "-8%"
# pitch = "-5%"

[history]
# Guarda tus órdenes y sus respuestas en ~/.local/state/torvis/historial.jsonl
# para verlas en el panel de Noctalia. Nunca sale del equipo.
# enabled = true

[mail]
# Dominios cuyos correos puede leer Torvis (solo lectura, con la Gmail API).
# Los demás correos del buzón no se leen. Conecta la cuenta con
# «torvis --correo-login»; requiere el extra: uv sync --inexact --extra correo
# domains = ["universidad.edu"]

[media]
# Reproductor que se prefiere al poner música o si no hay ninguno abierto.
# Sin indicarlo, se usa el que esté sonando o el primero que sepa buscar.
# player = "spotifast"

[moodle]
# Aula virtual Moodle: Torvis trae el material de tus cursos como un git pull,
# en <folder>/<ciclo>/<curso>/<sección>, junto a tus propios archivos y sin
# pisarlos. Inicia sesión con «torvis md login» y actualiza con
# «torvis md pull» o pidiéndoselo. Requiere: uv sync --inexact --extra moodle
# url = "https://moodle.universidad.edu"
# folder = "~/Documentos/Universidad"
# Descargar y ordenar sin pedir confirmación cada vez. Solo crea archivos
# dentro de folder y mueve los que bajó Torvis sin tocarlos; no envía nada.
# Aun así, viene apagado.
# auto = false
# Descomprimir cada zip en una carpeta con su nombre y borrar el zip. Si
# editas algo dentro, la versión nueva del profesor llega aparte.
# unzip = false

[agenda]
# Carpeta con los .ics de tu horario (el que exporta el campus virtual, Google
# Calendar u Outlook): clases, laboratorios y exámenes. Torvis tiene siempre a
# mano lo de esta semana y responde «¿qué tengo mañana?» o «¿cuándo es mi
# examen?». Con Moodle conectado, suma sus entregas.
# folder = "~/Documentos/Universidad/Calendario"

[quick]
# Órdenes rápidas sin consultar a Claude: «pausa», «siguiente», «sube el
# volumen», «escritorio 3», «qué hora es», «pon <canción>»…
# enabled = true

[importar]
# Servidores MCP que ya tienes en otras herramientas (Claude Code, Claude
# Desktop, Codex, Gemini CLI, Cursor, VS Code) y que Torvis usa tal cual, sin
# copiarlos: se leen de su archivo en cada arranque. Elígelos en el panel
# (Ajustes → Conectores) o escribe aquí «<herramienta>.<nombre>».
# usar = ["claude-code.packet-tracer"]

# Conectores externos: servidores MCP ya hechos (GitHub, Notion, Home
# Assistant…). Copia «command», «args», «env» o «url» del README del servidor;
# cada uno va en su propia sección. Los tokens no se escriben aquí: guárdalos
# en el llavero con «torvis --guardar-secreto github» y nómbralos en
# «secretos». En modo auto, cada acción la revisa el clasificador de Claude
# Code, como un comando; con --manual, Torvis te la pregunta.
# [conectores.github]
# command = "npx"
# args = ["-y", "@modelcontextprotocol/server-github"]
# secretos = {{ GITHUB_PERSONAL_ACCESS_TOKEN = "github" }}
# activo = true
#
# [conectores.casa]
# url = "https://casa.ejemplo:8123/mcp"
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


# --- Cambiar un valor desde el frontend ------------------------------------

def parse_value(setting, text):
    """Convierte el texto de --set al tipo del ajuste."""
    kind = setting.kind
    try:
        if kind is bool:
            lowered = text.strip().lower()
            if lowered in ("true", "sí", "si", "1", "on"):
                return True
            if lowered in ("false", "no", "0", "off"):
                return False
            raise ValueError
        if kind is int:
            return int(text)
        if kind is float:
            return float(text)
        if kind is list:
            return [item.strip() for item in text.split(",") if item.strip()]
    except ValueError:
        raise ConfigError(f"«{setting.key}» no acepta «{text}».") from None
    return text


def toml_value(value):
    """Valor TOML. json.dumps da cadenas y listas TOML válidas."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return json.dumps(value, ensure_ascii=False)


def set_value(key, text, path=None, from_stdin=False):
    """Cambia un ajuste en el archivo conservando comentarios y orden.

    Sustituye la línea del ajuste (o la descomenta, si solo existía comentada),
    o la añade a su sección. Un texto vacío vuelve al valor por defecto
    comentando la línea. Antes de escribir se comprueba que el resultado sigue
    siendo válido, y la escritura es atómica.
    """
    setting = BY_KEY.get(key)
    if setting is None:
        raise ConfigError(f"Clave desconocida «{key}».")
    if setting.secret and not from_stdin:
        # Por la línea de órdenes, la clave quedaría a la vista en la lista de
        # procesos (/proc/*/cmdline). Solo se acepta por la entrada estándar.
        raise ConfigError(f"«{key}» no se pasa como argumento: usa «--set {key} -» y escríbela "
                          f"por la entrada estándar.")
    path = Path(path or config_path()).resolve()
    value = None if text == "" else check(setting, parse_value(setting, text), "--set")
    if setting.secret:
        return set_secret(path, value)
    section, _, name = key.rpartition(".")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    # Límites de la sección: [section] hasta la siguiente cabecera. La raíz va
    # desde el principio hasta la primera cabecera.
    header = re.compile(r"^\s*\[([^\]]+)\]\s*$")
    start, end = (0, len(lines)) if not section else (None, None)
    for i, line in enumerate(lines):
        match = header.match(line)
        if not match:
            continue
        if not section:
            end = i
            break
        if start is None and match.group(1).strip() == section:
            start = i + 1
        elif start is not None:
            end = i
            break
    if section and start is not None and end is None:
        end = len(lines)

    active = re.compile(rf"^\s*{re.escape(name)}\s*=")
    commented = re.compile(rf"^\s*#\s*{re.escape(name)}\s*=")
    new_line = None if value is None else f"{name} = {toml_value(value)}"
    if start is not None:
        span = range(start, end)
        hit = next((i for i in span if active.match(lines[i])), None)
        if hit is not None:
            lines[hit] = new_line if new_line else "# " + lines[hit].lstrip()
        elif new_line:
            hit = next((i for i in span if commented.match(lines[i])), None)
            if hit is not None:
                lines[hit] = new_line
            else:
                # Tras el último ajuste o comentario de la sección.
                at = end
                while at > start and not lines[at - 1].strip():
                    at -= 1
                lines.insert(at, new_line)
    elif new_line:
        lines += ["", f"[{section}]", new_line]

    write_checked(path, "\n".join(lines).rstrip("\n") + "\n")
    return value


def check_text(text, where):
    """Comprueba que un config.toml completo sería válido antes de escribirlo."""
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"El cambio dejaría el archivo inválido ({exc}).") from None
    if CONNECTORS in parsed:
        check_connectors(parsed.pop(CONNECTORS), where)
    for other, other_value in flatten(parsed):
        if other not in BY_KEY:
            raise ConfigError(f"{where}: clave desconocida «{other}».")
        check(BY_KEY[other], other_value, where)


def write_checked(path, text):
    """Valida y escribe de forma atómica, conservando los permisos."""
    path = Path(path)
    check_text(text, str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(text)
    if path.exists():
        os.chmod(temp, path.stat().st_mode & 0o777)
    os.replace(temp, path)


def set_secret(path, value):
    """Verifica el llavero antes de reemplazar el archivo, sin copias del secreto.

    Se conservan los valores de los ajustes. Se reescribe el TOML para retirar
    también comentarios y variantes de sintaxis que pudieran contener la clave.
    """
    path = Path(path).resolve()
    values, _ = read_file(path)
    if value == credentials.REFERENCE:
        raise ConfigError("@keyring es una referencia reservada, no una clave de Azure.")
    values.pop("azure_key", None)
    if value:
        values["azure_key"] = credentials.REFERENCE
    sections = {}
    for setting in SETTINGS:
        if setting.dest in values:
            section, _, name = setting.key.rpartition(".")
            sections.setdefault(section, []).append(f"{name} = {toml_value(values[setting.dest])}")
    lines = ["# Configuración de Torvis. La clave de Azure se guarda en el llavero."]
    for section, entries in sections.items():
        lines += (["", f"[{section}]"] if section else []) + entries
    lines += connector_lines(values.get("connectors", {}))
    text_out = "\n".join(lines) + "\n"
    try:
        if value:
            credentials.save(path, value)
        else:
            credentials.delete(path)
    except credentials.CredentialError as exc:
        raise ConfigError(str(exc)) from None
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".torvis-", delete=False) as file:
            temporary = Path(file.name)
            file.write(text_out)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except OSError:
        raise ConfigError("El llavero se actualizó, pero no se pudo actualizar el archivo "
                          "de configuración. Revisa sus permisos y repite la operación.") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return value


def migrate_azure_key(path=None):
    """Migra la clave antigua sin mostrarla; repetir la operación es seguro."""
    path = Path(path or config_path())
    values, _ = read_file(path)
    value = values.get("azure_key")
    if value == credentials.REFERENCE:
        try:
            credentials.read(path)
        except credentials.CredentialError as exc:
            raise ConfigError(str(exc)) from None
        return False
    if not value:
        raise ConfigError("No hay una clave de Azure en este archivo para migrar.")
    set_secret(path, value)
    return True


def public_values(path=None):
    """Lo que el frontend puede mostrar: archivo y valores por defecto, sin el
    entorno (el servicio no lo ve) y sin secretos (solo si están puestos)."""
    values, _ = resolve(path, environ={}, load_secrets=False)
    out = {}
    for setting in SETTINGS:
        if setting.secret:
            out[setting.dest + "_set"] = bool(values.get(setting.dest))
        else:
            out[setting.key] = values[setting.dest]
    from . import conectores, fuentes
    out[CONNECTORS] = conectores.status(values["connectors"])
    out["importables"] = fuentes.status(values["imported"])
    return out
