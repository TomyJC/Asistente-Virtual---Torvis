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
import platform
import re
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import credentials, policy, sistema
from .motores.proveedores import ADDRESS, MODEL

FILENAME = "config.toml"
APP_NAME = policy.APP_NAME


class ConfigError(ValueError):
    """El archivo de configuración no es válido. El mensaje dice dónde."""


def config_path():
    return sistema.config_home() / "torvis" / FILENAME


def default_name():
    """El nombre de pila de la cuenta (campo GECOS), o el usuario con mayúscula."""
    full, user = sistema.account_names()
    first = next(iter((full.strip() or user).split()), "usuario")
    return first if full.strip() else first[:1].upper() + first[1:]


def default_system():
    if sistema.WINDOWS:
        return f"Windows {platform.release()}"
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"') or "Linux"
    except OSError:
        pass
    return "Linux"


DEFAULT_APPS = list(policy.DEFAULT_APPS)

# Una combinación de teclas (atajos.py), «ninguno» o, como antes, solo la letra de Super + Alt + letra.
SHORTCUT = r"(?:Super\+)?(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:[A-Z0-9]|F[1-9]|F1[0-2]|Space)|ninguno"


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
    # La ventana propia (torvis.interfaz): auto la abre si no hay Noctalia.
    Setting("interface", "desktop.interfaz", str, "auto", choices=("auto", "siempre", "nunca")),
    # El aviso flotante con lo que hace Torvis, donde se puede colocar (Windows y X11).
    Setting("floating", "desktop.flotante", bool, True),
    # Las aplicaciones hechas como una web se abren enseñando sus botones (menu_web.py). Solo Linux.
    Setting("web_buttons", "desktop.botones_web", bool, True),
    # El tamaño de la letra de la ventana, en tanto por ciento; auto: el del sistema.
    Setting("text_size", "desktop.letra", str, "auto", choices=("auto", "100", "115", "130", "150", "175", "200")),
    # Los atajos de teclado (atajos.py). Sin repetir: si dos coinciden, atajos.active() usa los de serie.
    Setting("shortcut_ventana", "shortcuts.ventana", str, "Super+Alt+T", pattern=SHORTCUT, example="Ctrl+Alt+T"),
    Setting("shortcut_pausa", "shortcuts.pausa", str, "Super+Alt+Z", pattern=SHORTCUT, example="Ctrl+Alt+Z"),
    Setting("shortcut_callar", "shortcuts.callar", str, "Super+Alt+X", pattern=SHORTCUT, example="Ctrl+Alt+X"),
    Setting("shortcut_equipo", "shortcuts.equipo", str, "Super+Alt+A", pattern=SHORTCUT, example="Ctrl+Alt+A"),
    Setting("threshold", "audio.threshold", float, 0.008),
    Setting("silence", "audio.silence", float, 1.0),
    Setting("echo_cancel", "audio.echo_cancel", bool, True),
    Setting("interrupt_voice", "audio.interrupt", bool, True),
    Setting("vad", "audio.vad", bool, True),
    Setting("duck", "audio.duck", bool, True),
    Setting("hear_system", "audio.escuchar_equipo", bool, True),
    Setting("voiceprint", "audio.voiceprint", bool, True),
    Setting("voiceprint_strictness", "audio.voiceprint_strictness", str, "media",
            choices=("baja", "media", "alta")),
    Setting("conversation", "audio.conversation", int, 8),
    Setting("device", "audio.device", str, None),
    Setting("whisper_model", "whisper.model", str, "auto"),
    Setting("whisper_device", "whisper.device", str, "auto", choices=("auto", "cuda", "cpu")),
    Setting("tts", "voice.engine", str, "auto", choices=("auto", "piper", "azure", "elevenlabs")),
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
    # ElevenLabs (de pago, opcional): la clave va al llavero como la de Azure.
    Setting("elevenlabs_key", "elevenlabs.key", str, None, env="ELEVENLABS_API_KEY", secret=True),
    Setting("elevenlabs_voice", "elevenlabs.voice", str, None, pattern=r"[A-Za-z0-9]{1,64}",
            example="JBFqnCBsd6RMkjVDRZzb"),
    Setting("elevenlabs_model", "elevenlabs.model", str, "eleven_flash_v2_5",
            choices=("eleven_flash_v2_5", "eleven_multilingual_v2")),
    Setting("history", "history.enabled", bool, True),
    Setting("media_player", "media.player", str, None, pattern=r"[A-Za-z0-9_-]+", example="spotifast"),
    Setting("moodle_url", "moodle.url", str, None, pattern=r"https://[A-Za-z0-9.-]+(?::\d+)?(?:/[A-Za-z0-9._~/-]*)?",
            example="https://moodle.universidad.edu"),
    Setting("moodle_folder", "moodle.folder", str, "~/Documentos/Universidad"),
    Setting("moodle_auto", "moodle.auto", bool, False),
    Setting("moodle_unzip", "moodle.unzip", bool, False),
    Setting("screen", "pantalla.vision", bool, True),
    Setting("screen_control", "pantalla.control", bool, True),
    # Resumen del día al arrancar (resumen.py).
    Setting("briefing", "resumen.activado", bool, True),
    # Con Google conectado, la IA en uso elige los correos importantes (correo_importante.py).
    Setting("briefing_mail", "resumen.correo", bool, True),
    # Terminal para las tareas de administrador (admin.TERMINALS); auto: la primera instalada.
    Setting("admin_terminal", "admin.terminal", str, "auto",
            choices=("auto", "alacritty", "kitty", "foot", "ghostty", "wezterm", "konsole", "gnome-terminal",
                     "ptyxis", "kgx", "xfce4-terminal", "mate-terminal", "qterminal", "lxterminal", "terminator",
                     "cosmic-term", "xterm")),
    # MCP de otras herramientas que usa Torvis: «<fuente>.<nombre>» (fuentes.py).
    Setting("imported", "importar.usar", list, []),
    # El panel ya mostró la bienvenida: se marca sola al terminarla o cerrarla.
    Setting("welcome_done", "panel.bienvenida", bool, False),
    # Paquetes del catálogo de Torvis (catalogo.py) y su nivel de permisos.
    Setting("catalog", "catalogo.activos", list, []),
    Setting("catalog_google_level", "catalogo.google.nivel", str, "leer",
            choices=("leer", "organizar", "borradores", "enviar")),
    # Qué IA hace las tareas: Claude Code o el motor abierto (motores/abierto.py).
    Setting("engine", "motor.tipo", str, "claude", choices=("claude", "abierto")),
    Setting("engine_provider", "motor.proveedor", str, "ollama",
            choices=("ollama", "chatgpt", "codex", "antigravity", "copilot", "grok", "openrouter", "groq",
                     "openai", "anthropic", "gemini", "mistral", "deepseek", "xai", "compatible")),
    Setting("engine_model", "motor.modelo", str, None, pattern=MODEL.pattern,
            example="qwen3.5:4b"),
    # La del servicio «compatible» y, aparte, la de Ollama si no es la de siempre.
    Setting("engine_address", "motor.direccion", str, None, pattern=ADDRESS.pattern,
            example="http://127.0.0.1:1234/v1"),
    Setting("engine_ollama", "motor.ollama", str, None, pattern=ADDRESS.pattern,
            example="http://127.0.0.1:11434"),
    # Una clave por servicio. Sin variable de entorno: el entorno de Torvis
    # llega a las órdenes de Bash.
    # La de ChatGPT es la sesión del usuario (motores/chatgpt.py), no una clave.
    Setting("engine_key_chatgpt", "motor.clave_chatgpt", str, None, secret=True),
    Setting("engine_key_openrouter", "motor.clave_openrouter", str, None, secret=True),
    Setting("engine_key_groq", "motor.clave_groq", str, None, secret=True),
    Setting("engine_key_openai", "motor.clave_openai", str, None, secret=True),
    Setting("engine_key_anthropic", "motor.clave_anthropic", str, None, secret=True),
    Setting("engine_key_gemini", "motor.clave_gemini", str, None, secret=True),
    Setting("engine_key_mistral", "motor.clave_mistral", str, None, secret=True),
    Setting("engine_key_deepseek", "motor.clave_deepseek", str, None, secret=True),
    Setting("engine_key_xai", "motor.clave_xai", str, None, secret=True),
    Setting("engine_key_compatible", "motor.clave_compatible", str, None, secret=True),
    # El buscador de internet de esas IA (Claude Code trae el suyo).
    Setting("engine_key_tavily", "busqueda.clave_tavily", str, None, secret=True),
    # Tokens de contexto del modelo local (Ollama): caben el prompt, la
    # memoria y los resultados de las herramientas.
    Setting("engine_context", "motor.contexto", int, 16384),
    # Cuánto pregunta el motor abierto (Claude Code trae su propio modo automático).
    Setting("engine_permissions", "motor.permisos", str, "normal", choices=("normal", "automatico", "sin_preguntar")),
]
BY_KEY = {s.key: s for s in SETTINGS}
# Claves de versiones anteriores: se avisan y se ignoran, para que una
# actualización no impida arrancar.
OBSOLETE = {
    "agenda.folder": ("la agenda sale de Google Calendar y de Moodle (tus archivos .ics siguen donde estaban; "
                      "puedes importarlos en Google Calendar)"),
    "mail.domains": "el correo ahora va con el paquete Google del catálogo (torvis --conectar google), "
                    "que lee toda la bandeja",
    "quick.enabled": "las órdenes rápidas se retiraron; todas las órdenes van a Claude",
}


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
        if setting is None and key in OBSOLETE:
            warnings.append(f"Aviso: {path} tiene «{key}», que ya no se usa: {OBSOLETE[key]}. Puedes borrar la línea.")
            continue
        if setting is None:
            raise ConfigError(f"{path}: clave desconocida «{key}». Las válidas están en "
                              f"«torvis --init-config».")
        values[setting.dest] = check(setting, value, str(path))
        # En Windows los bits de modo no dicen quién puede leer: lo decide la
        # ACL de la carpeta del usuario, así que el aviso (y su «chmod») sobra.
        if setting.secret and value != credentials.REFERENCE and not sistema.WINDOWS \
                and path.stat().st_mode & 0o077:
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
    for dest in credentials.SECRETS:
        if dest == "engine_key_chatgpt":
            continue   # una sesión que se renueva: la lee chatgpt.Session
        if dest.startswith("engine_key_") and (values.get("engine") != "abierto"
                                               or dest != f"engine_key_{values.get('engine_provider')}"):
            continue   # la de una IA que no se usa no puede impedir el arranque
        if load_secrets and values.get(dest) == credentials.REFERENCE:
            try:
                values[dest] = credentials.read(path, dest)
            except credentials.CredentialError as exc:
                raise ConfigError(str(exc)) from None
    return values, warnings


TEMPLATE = """\
# Configuración de Torvis. Las líneas con # son comentarios: quita el # para
# activar una opción. Una opción en la línea de órdenes o una variable de
# entorno (AZURE_SPEECH_*) manda sobre lo que diga este archivo.

# Cómo te llama Torvis.
name = {name}

# Modelo de Claude, carpeta de trabajo y segundos sin avanzar para
# dar por atascada una tarea (mientras avance, sigue hasta terminar).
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
# La ventana de Torvis, para escritorios sin Noctalia (KDE, GNOME…). Necesita
# uv sync --inexact --extra interfaz. "auto" la abre en la bandeja al arrancar
# si no tienes Noctalia; "siempre" o "nunca".
# interfaz = "auto"
# Aviso flotante con lo que hace Torvis mientras su ventana no está delante
# (Windows y X11; en Noctalia ya lo dice la barra).
# flotante = true
# Tamaño de la letra de la ventana: "auto" sigue al sistema, o "100", "115", "130", "150", "175" o "200".
# letra = "auto"
# Linux: Discord, Obsidian y otras aplicaciones hechas como una web se abren desde el menú enseñando
# sus botones, y Torvis las maneja más rápido. Con false, su entrada del menú vuelve a ser la de antes.
# botones_web = true

[shortcuts]
# Atajos de teclado en KDE, GNOME y Windows. En Niri, Hyprland y Sway van en su configuración:
# «torvis --atajos» da las líneas. Es más fácil en Ajustes → Atajos: se teclean.
# Super (la tecla Windows), Ctrl, Alt y Shift, en ese orden, y una letra, un número, F1–F12
# o Space. "ninguno" lo quita. Si dos se repiten, Torvis usa el de serie.
# ventana = "Super+Alt+T"
# pausa = "Super+Alt+Z"
# callar = "Super+Alt+X"
# equipo = "Super+Alt+A"

[audio]
# Sensibilidad del micrófono: menos es más sensible.
# threshold = 0.008
# Silencio, en segundos, que da por terminada una frase (0.3 a 5).
# silence = 1.0
# Segundos que Torvis sigue escuchando tras responder sin que digas «Torvis»
# (0 lo desactiva, hasta 60). «Gracias, eso es todo» la cierra antes.
# conversation = 8
# Quita del micrófono lo que suena por los altavoces (música, vídeos, Torvis), con
# el filtro de eco de PipeWire. Solo afecta a Torvis, no a otras apps.
# echo_cancel = true
# Mientras Torvis trabaja o habla, sigue escuchando: «Torvis, para» lo corta
# y «Torvis, <otra orden>» lo deja en segundo plano y hace la nueva. Con false,
# solo se para con Ctrl+C.
# interrupt = true
# Graba solo cuando oye voz humana (Silero VAD), no cualquier sonido fuerte.
# vad = true
# Baja la música mientras hablas y la devuelve al terminar la frase.
# duck = true
# Poder oír lo que suena en el equipo (un vídeo, una reunión) cuando lo
# enciendes tú o lo necesita tu orden. No guarda el audio; el texto está solo
# en memoria.
# escuchar_equipo = true
# Reconocer tu voz e ignorar otras (requiere: uv sync --inexact --extra huella).
# Se configura diciendo «Torvis, configura mi voz» o desde el panel. Exigencia:
# baja te acepta aunque estés lejos o resfriado; alta rechaza más voces ajenas.
# voiceprint = true
# voiceprint_strictness = "media"
# device = "3"

[whisper]
# Modelo de transcripción (tiny, base, small, medium) y dónde se ejecuta.
# device: "auto" usa la GPU NVIDIA si puede y, si no, la CPU, más despacio;
# "cuda" y "cpu" la fijan. model: "auto"
# elige medium con una GPU NVIDIA de al menos 6 GB (entiende mucho mejor la
# voz lejana) y small en los demás casos.
# model = "auto"
# device = "auto"

[voice]
# "auto" usa Azure si hay clave; si no, Piper. También "elevenlabs".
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

[elevenlabs]
# De pago (opcional). Guarda la clave con «torvis --set elevenlabs.key -»; va
# al llavero. La voz es su identificador; elígela en el panel (Ajustes → Voz).
# key = "@keyring"
# voice = "JBFqnCBsd6RMkjVDRZzb"
# model = "eleven_flash_v2_5"

[history]
# Guarda tus órdenes y sus respuestas en ~/.local/state/torvis/historial.jsonl
# para verlas en el panel de Noctalia. Nunca sale del equipo.
# enabled = true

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
# Con --manual, descargar y ordenar sin pedir confirmación cada vez (en modo
# auto nunca se pregunta). Solo crea archivos dentro de folder y mueve los que
# bajó Torvis sin tocarlos; no envía nada. Aun así, viene apagado.
# auto = false
# Descomprimir cada zip en una carpeta con su nombre y borrar el zip. Si
# editas algo dentro, la versión nueva del profesor llega aparte.
# unzip = false

[pantalla]
# Ver la pantalla cuando se lo pidas («¿qué ves?», «lee esto»): capturas que
# van al modelo sin guardarse ni avisar, y texto con OCR (tesseract).
# Nunca mira gestores de contraseñas ni diálogos de clave. Requiere grim y
# uv sync --inexact --extra pantalla.
# vision = true
# Controlarla: escribir (wtype), clic y rueda (ydotool) y ordenar ventanas.
# En modo auto no pregunta (lo revisa el modo auto, como un comando); con
# --manual se confirman Enter, Supr y los clics que envían, borran o pagan.
# control = true

[resumen]
# La primera vez que Torvis arranca cada día, te dice lo que viene: lo de
# hoy y los exámenes, laboratorios y entregas de la semana, y tus tareas a
# medias. «¿Qué tengo hoy?» lo repite. Sin Claude: es instantáneo.
# activado = true
# Con Google conectado, además los correos que importan hoy: tu IA (con Claude, Haiku) elige
# entre los no leídos (solo remitente, asunto y fragmento) y Torvis los dice
# unos segundos después. Una llamada corta al día.
# correo = true

[admin]
# Para instalar programas o cambiar el sistema, Torvis abre una terminal con
# la orden exacta y tú escribes tu contraseña (Torvis nunca la ve); en
# Windows, aceptas su aviso y pulsas Enter en la consola. Al
# terminar comprueba el resultado. Lo que baja la seguridad se pregunta antes
# y lo que puede destrozar el equipo (formatear, particiones, cuentas,
# arranque) no se hace. auto usa la primera terminal instalada.
# terminal = "auto"

[importar]
# Servidores MCP que ya tienes en otras herramientas (Claude Code, Claude
# Desktop, Codex, Gemini CLI, Cursor, VS Code) y que Torvis usa tal cual, sin
# copiarlos: se leen de su archivo en cada arranque. Para añadir uno nuevo,
# instálalo allí (por ejemplo, «claude mcp add …»). Elígelos en el panel
# (Ajustes → Conectores) o escribe aquí «<herramienta>.<nombre>». En modo
# auto, cada acción la revisa el clasificador de Claude Code, como un
# comando; con --manual, Torvis te la pregunta.
# usar = ["claude-code.packet-tracer"]

[panel]
# El panel ya mostró la bienvenida (nombre, micrófono, voz, huella y
# conectores). Se marca sola al terminarla o cerrarla; en Ajustes → Personal
# se puede volver a abrir.
# bienvenida = false

[motor]
# Qué IA hace las tareas. «claude» (por defecto) usa Claude Code con tu
# cuenta. «abierto» usa otra IA: un modelo en este equipo con Ollama
# (gratis y sin internet) o un servicio en la nube. Con el abierto, lo
# cotidiano (abrir aplicaciones y páginas, crear archivos) va sin preguntar y
# lo demás (borrar, instalar, enviar) se pregunta; con --manual, todo.
# tipo = "claude"
# Cuánto pregunta el motor abierto. «automatico» hace casi todo sin preguntar:
# solo avisa antes de borrar, pisar, pagar, instalar, enviar o publicar, y de
# tocar claves. Con «claude» no cambia nada: ya tiene su modo automático.
# «sin_preguntar» vale con todas y no pregunta nunca, tampoco antes de borrar, pagar
# o enviar: una página o un correo que lea Torvis podría hacérselo hacer.
# permisos = "normal"
# ollama, chatgpt o codex (con tu plan de ChatGPT), antigravity (Gemini con tu
# cuenta de Google), copilot (GitHub), grok (con tu cuenta), anthropic
# (Claude con clave), openrouter, groq, openai o compatible
# (cualquier servicio con la API de OpenAI: pon su dirección abajo). Con uno en la nube, tus órdenes y
# lo que lean las herramientas salen del equipo.
# proveedor = "ollama"
# El modelo, tal como lo llama el proveedor («ollama list» para los locales).
# modelo = "qwen3.5:4b"
# La dirección del servicio «compatible» y, si no es la de siempre, la de Ollama.
# direccion = "http://127.0.0.1:1234/v1"
# ollama = "http://127.0.0.1:11434"
# Cada servicio en la nube tiene su clave: «torvis --conectar-ia groq» (u
# openrouter, openai, compatible) la pide sin mostrarla, la prueba y la guarda
# en el llavero. Aquí solo queda la referencia.
# Con ChatGPT, Google, GitHub y Grok no hay clave: «torvis --conectar-ia chatgpt»
# (antigravity, copilot, grok u openrouter-cuenta) abre el navegador.
# clave_chatgpt = "@keyring"
# clave_openrouter = "@keyring"
# clave_groq = "@keyring"
# clave_anthropic = "@keyring"
# clave_gemini = "@keyring"
# clave_mistral = "@keyring"
# clave_deepseek = "@keyring"
# clave_xai = "@keyring"
# clave_openai = "@keyring"
# clave_compatible = "@keyring"
# Tokens de contexto del modelo local. Más es más memoria de la GPU.
# contexto = 16384

[busqueda]
# Buscar en internet con el motor abierto (Claude ya trae su buscador).
# «torvis --conectar-busqueda» pide la clave gratuita de Tavily, la prueba y la
# guarda en el llavero. Lo que se busca sale del equipo hacia Tavily.
# clave_tavily = "@keyring"

[catalogo]
# Paquetes revisados por Torvis, con su versión fijada y sus permisos por
# herramienta: «google» (Gmail, Drive, Docs, Calendar, Sheets y Tasks) y
# «spotify». Lista con «torvis --catalogo». Lo que lee se aprueba solo; lo que
# envía o borra se pregunta siempre, también en modo auto.
# activos = ["google"]

[catalogo.google]
# leer (por defecto), organizar (etiquetas), borradores (y editar Drive y
# Docs) o enviar. Enviar un correo se pregunta siempre.
# nivel = "leer"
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
        return set_secret(path, value, setting.dest)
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
    for other, other_value in flatten(parsed):
        if other in OBSOLETE:
            continue   # un ajuste retirado no impide guardar los demás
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


def set_secret(path, value, dest="azure_key"):
    """Verifica el llavero antes de reemplazar el archivo, sin copias del secreto.

    Se conservan los valores de los ajustes. Se reescribe el TOML para retirar
    también comentarios y variantes de sintaxis que pudieran contener la clave.
    """
    path = Path(path).resolve()
    values, _ = read_file(path)
    if value == credentials.REFERENCE:
        raise ConfigError("@keyring es una referencia reservada, no una clave.")
    values.pop(dest, None)
    if value:
        values[dest] = credentials.REFERENCE
    sections = {}
    for setting in SETTINGS:
        if setting.dest in values:
            section, _, name = setting.key.rpartition(".")
            sections.setdefault(section, []).append(f"{name} = {toml_value(values[setting.dest])}")
    lines = ["# Configuración de Torvis. Las claves se guardan en el llavero."]
    for section, entries in sections.items():
        lines += (["", f"[{section}]"] if section else []) + entries
    text_out = "\n".join(lines) + "\n"
    try:
        if value:
            credentials.save(path, value, dest)
        else:
            credentials.delete(path, dest)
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
    from . import catalogo_estado, fuentes
    out["importables"] = fuentes.status(values["imported"])
    out["catalogo"] = catalogo_estado.rows(set(values["catalog"]), {"google": values["catalog_google_level"]})
    from . import navegador
    out["navegador"] = navegador.status()
    # Moodle: si hay sesión guardada (sin preguntar a Moodle) y el último inicio lanzado desde la ventana.
    out["moodle_login"] = catalogo_estado.last_login("moodle")
    if values["moodle_url"]:
        from . import moodle
        out["moodle_sesion"] = moodle.has_session(values["moodle_url"])
    else:
        out["moodle_sesion"] = False
    from .motores import acp, antigravity, chatgpt, claude, codex, ollama, openrouter
    out["engine_login"] = {"chatgpt": chatgpt.login_state(), "codex": codex.login_state(),
                           "antigravity": antigravity.login_state(), "openrouter": openrouter.login_state(),
                           "copilot": acp.COPILOT.login_state(), "grok": acp.GROK.login_state()}
    out["engine_key_codex_set"] = codex.connected()
    out["engine_key_antigravity_set"] = antigravity.connected()
    out["engine_key_copilot_set"], out["engine_key_grok_set"] = acp.COPILOT.connected(), acp.GROK.connected()
    # Para que la bienvenida ofrezca solo lo que ya puede funcionar.
    out["engine_programs"] = {"claude": bool(claude.program()), "ollama": bool(ollama.program())}
    # Instalado no es lo mismo que con la sesión abierta: sin ella, elegirlo dejaría a Torvis mudo.
    out["engine_claude_session"] = claude.signed_in()
    # Si faltan, Torvis los descarga al conectar: el panel lo avisa.
    out["engine_programs"].update(codex=bool(codex.program()), agy=bool(antigravity.program()))
    return out
