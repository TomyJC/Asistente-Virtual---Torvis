"""Política conservadora: lecturas y acciones simples; cambios por confirmación."""
import json
import re
import unicodedata

from . import catalogo

# Única fuente de verdad: agent.py construye --tools a partir de este conjunto
# y el hook deniega cualquier herramienta que no esté aquí.
TOOLS = {"Bash", "Read", "Glob", "Grep", "Write", "Edit", "WebSearch", "WebFetch"}
# Con conectores importados, sus herramientas se cargan bajo demanda (un
# servidor puede traer cien): ToolSearch solo trae su descripción, no ejecuta
# nada. Se añade a --tools únicamente en ese caso.
TOOL_SEARCH = "ToolSearch"

# Herramientas de los conectores MCP de Torvis, con el nombre que les da el
# motor (mcp__<servidor>__<herramienta>). Solo lecturas: se aprueban sin
# preguntar en cualquier modo. Una herramienta de escritura de un conector
# irá en otro conjunto, con aprobación.
CONNECTOR_READS = {"mcp__torvis-multimedia__que_suena",
                   "mcp__torvis-moodle__listar_cursos", "mcp__torvis-moodle__listar_material",
                   "mcp__torvis-moodle__proximas_entregas", "mcp__torvis-moodle__por_ordenar",
                   "mcp__torvis-agenda__ver_agenda", "mcp__torvis-historial__buscar_historial",
                   "mcp__torvis-pantalla__ver_escritorio"}
# Acciones de conectores de bajo riesgo, que se deshacen solas: pausar o poner
# una canción. También se aprueban sin preguntar.
# Ordenar ventanas y girar la rueda del ratón tampoco cambian datos.
CONNECTOR_ACTIONS = {"mcp__torvis-multimedia__controlar_musica", "mcp__torvis-multimedia__poner_musica",
                     "mcp__torvis-pantalla__ventanas", "mcp__torvis-pantalla__desplazar"}
CONNECTOR_AUTO = CONNECTOR_READS | CONNECTOR_ACTIONS
# Herramientas de conectores que escriben (descargar a tu disco): en modo
# manual se pregunta al usuario. En modo auto no se pregunta nada: las decide
# el clasificador del motor, como Bash.
CONNECTOR_CONFIRM = {"mcp__torvis-moodle__descargar_material", "mcp__torvis-moodle__ordenar_material"}
# Pantalla: mirar (la imagen o el texto de la pantalla van al modelo) y
# controlar (teclear y hacer clic en lo que haya). Mirar va sin pregunta en
# cualquier modo (las ventanas con claves nunca se capturan). Controlar, en
# modo auto, lo decide el clasificador del motor sin preguntar; en modo
# manual va sin pregunta salvo lo arriesgado (screen_risky) o un texto que
# parece una clave (screen_unattended). Teclear una clave o en una ventana de
# contraseñas lo rechaza la propia herramienta (pantalla.py) en ambos modos.
SCREEN_LOOK = {"mcp__torvis-pantalla__capturar_pantalla", "mcp__torvis-pantalla__leer_pantalla"}
SCREEN_CONTROL = {"mcp__torvis-pantalla__escribir", "mcp__torvis-pantalla__pulsar_teclas",
                  "mcp__torvis-pantalla__clic"}
SCREEN_ASK = SCREEN_LOOK | SCREEN_CONTROL
ALLOWED = TOOLS | {TOOL_SEARCH} | CONNECTOR_AUTO | CONNECTOR_CONFIRM | SCREEN_ASK
# De CONNECTOR_CONFIRM, las que el usuario puede dejar sin pregunta con un
# ajuste explícito (apagado por defecto). Solo acciones locales que crean
# archivos en una carpeta propia, sin pisar nada fuera ni enviar datos, o que
# reordenan dentro de ella lo que bajó Torvis: ordenar_material solo mueve
# archivos suyos que nadie tocó, dentro de la carpeta del curso, sin borrar
# nada del usuario, y se deshace con otro orden.
CONNECTOR_OPT_IN = {"mcp__torvis-moodle__descargar_material", "mcp__torvis-moodle__ordenar_material"}


# Conectores externos: los MCP de otras herramientas que el usuario elige en
# importar.usar (fuentes.py). El motor los ve como «ext-<nombre>», así que nunca
# pueden hacerse pasar por un conector de Torvis («torvis-…») ni heredar sus
# aprobaciones. Ninguna de sus herramientas entra en los conjuntos de arriba:
# en modo auto las decide el clasificador del motor, como Bash, y en modo
# manual se preguntan.
EXTERNAL_PREFIX = "ext-"
CONNECTOR_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
EXTERNAL_TOOL = re.compile(r"mcp__ext-([a-z0-9][a-z0-9-]{0,30})__([A-Za-z0-9_-]{1,64})")


def external_servers(text):
    """Los conectores externos activos, recibidos como argumento del hook.
    Un nombre mal formado se descarta: no puede ampliar lo permitido."""
    return {name for name in (text or "").split(",") if CONNECTOR_NAME.fullmatch(name)}


def external(tool, servers):
    """El conector externo al que pertenece la herramienta, o None si no es
    de ninguno de los activos."""
    match = EXTERNAL_TOOL.fullmatch(tool or "")
    return match.group(1) if match and match.group(1) in servers else None


def opted_in(text):
    """Las herramientas sin pregunta que pidió la configuración, limitadas a
    CONNECTOR_OPT_IN: un argumento manipulado no puede ampliarlas."""
    return {t for t in (text or "").split(",") if t} & CONNECTOR_OPT_IN

# Lo que puede tener efecto fuera de la pantalla: siempre se pregunta.
RISKY_KEYS = re.compile(r"(?:^|[\s,+])(?:enter|intro|return|kp_enter|supr|suprimir|delete|del)(?:$|[\s,+])"
                        r"|ctrl\s*\+\s*[wq]\b|alt\s*\+\s*f4\b|super\s*\+\s*q\b", re.I)
RISKY_TARGET = re.compile(
    r"enviar|envia|send|publicar|publica|post|borrar|borra|eliminar|elimina|delete|remove|quitar|"
    r"pagar|paga|pago|comprar|compra|checkout|buy|pay|transferir|confirmar|confirma|aceptar|acepta|"
    r"submit|suscrib|cancelar suscrip|desinstalar|formatear|vaciar", re.I)


def screen_risky(tool, data):
    """Una acción de control que puede enviar, borrar, pagar o cerrar algo."""
    if not isinstance(data, dict):
        return True
    if tool == "mcp__torvis-pantalla__escribir":
        return data.get("intro") is True or "\n" in str(data.get("texto", "")) or "\r" in str(data.get("texto", ""))
    if tool == "mcp__torvis-pantalla__pulsar_teclas":
        return bool(RISKY_KEYS.search(str(data.get("teclas", ""))))
    if tool == "mcp__torvis-pantalla__clic":
        return data.get("destructivo") is True or bool(RISKY_TARGET.search(str(data.get("que", ""))))
    return True


# Separadores de los textos con estructura: nombres de equipo, MAC, IP,
# archivos, fechas, versiones. Un texto hecho de piezas normales unidas por
# ellos no es una clave aunque mezcle mayúsculas, números y símbolos.
SEPARATOR = re.compile(r"[-_.:/@+~,]")
# CamelCase con siglas de dos o más letras: «VirtualBox», «MiPC», «XMLHttp».
_UP, _LOW = "A-ZÀ-ÖØ-Þ", "a-zß-öø-ÿ"
CAMEL = re.compile(rf"(?:[{_UP}]{{2,}}(?=[{_UP}][{_LOW}]|$)|[{_UP}]?[{_LOW}]+)+")


def natural_piece(piece):
    """Una pieza que escribe una persona: una palabra (minúsculas, MAYÚSCULAS,
    Inicial o CamelCase, como «VirtualBox»), un número, o una palabra con un
    número delante o detrás («LAB07», «1080p», «1f»). Una mezcla al azar
    («AbC123xyz», «aGVsbG8») no lo es."""
    runs = re.findall(r"\d+|[^\W\d_]+", piece)
    if "".join(runs) != piece or len(runs) > 2:
        return False
    return all(run.isdigit() or run.islower() or run.isupper() or CAMEL.fullmatch(run) for run in runs)


def looks_secret(text):
    """Una sola «palabra» larga que mezcla clases de caracteres al azar:
    parece una clave o un token. No se teclea; las direcciones, rutas y los
    textos con estructura («usuario-VirtualBox», «08:00:27:dd:1f:df») no cuentan."""
    if any(c.isspace() for c in text) or not 8 <= len(text) <= 128:
        return False
    if re.match(r"(?:[a-z]+://|www\.|[~/.])", text, re.I) or re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", text):
        return False
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?", text):
        return False   # fecha y hora ISO
    classes = sum((any(c.islower() for c in text), any(c.isupper() for c in text),
                   any(c.isdigit() for c in text), any(not c.isalnum() for c in text)))
    if classes < 3:
        return False
    return not all(natural_piece(piece) for piece in SEPARATOR.split(text))


def screen_unattended(tool, data):
    """Control de pantalla que no pregunta: escribir sin Enter ni saltos de
    línea y sin nada que parezca una clave, un clic que no envía, borra ni
    paga, y teclas sin Enter, Supr ni cierres. Lo arriesgado (screen_risky)
    sigue preguntando siempre."""
    if tool not in SCREEN_CONTROL or not isinstance(data, dict) or screen_risky(tool, data):
        return False
    if tool == "mcp__torvis-pantalla__escribir":
        text = data.get("texto")
        return isinstance(text, str) and bool(text) and not looks_secret(text)
    if tool == "mcp__torvis-pantalla__pulsar_teclas":
        return isinstance(data.get("teclas"), str) and bool(data["teclas"].strip())
    # Un clic sin decir qué pulsa no se aprueba solo.
    return isinstance(data.get("que"), str) and bool(data["que"].strip())

# Programas que en modo --manual se abren sin confirmación. La configuración
# (desktop.apps) los cambia; el hook los recibe como argumento.
DEFAULT_APPS = ("zen-browser", "zen", "firefox", "alacritty", "kitty", "thunar", "dolphin", "nautilus")
APP_NAME = re.compile(r"[A-Za-z0-9_.+-]+")


def normalized(text):
    value = "".join(c for c in unicodedata.normalize("NFD", text.lower())
                    if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", "", value).strip()


# Whisper no siempre escribe «Torvis»: «Torbis», «Thorvis», «Torviz», «Torris», «Tolvis»…
WAKE = r"\bth?o[rl][bvr]i[sz]\b"


def extract_command(text):
    match = re.match(r"^\s*[¡¿]*(?:hola[\s,]+|oye[\s,]+)?" + WAKE + r"[\s,:.!?¡¿—-]*(.*)$", text, re.I)
    return match.group(1).strip() if match else None


def mentions_wake(text):
    return re.search(WAKE, text, re.I) is not None


def extract_interruption(text):
    """Como extract_command, pero el nombre puede ir en medio de la frase.

    Mientras Torvis habla, el micrófono puede captar el final de su voz antes
    de tu «Torvis, para»: la frase empieza con su eco y tu orden va detrás.
    Se toma lo que sigue al último «Torvis»."""
    command = extract_command(text)
    if command is not None:
        return command
    matches = list(re.finditer(WAKE + r"[\s,:.!?¡¿—-]*", text, re.I))
    return text[matches[-1].end():].strip() if matches else None


def stop_requested(text):
    return normalized(text) in {"apagate", "salir", "terminar", "hasta luego"}


def hush_requested(text):
    """«Torvis, para»: corta lo que está haciendo o diciendo, sin otra orden."""
    return normalized(text) in {"para", "parate", "detente", "basta", "calla", "callate", "silencio",
                                "cancela", "cancelalo", "cancelar", "stop", "ya", "ya esta", "ya basta",
                                "suficiente", "espera", "alto", "deja", "dejalo", "olvidalo"}


def end_requested(text):
    """Cierra el modo conversación: Torvis vuelve a esperar su nombre."""
    return normalized(text) in {"gracias", "muchas gracias", "eso es todo", "gracias eso es todo",
                                "nada mas", "nada mas gracias", "eso seria todo", "listo gracias"}


# Frases que Whisper suele inventar con ruido o silencio: vienen de los
# subtítulos con que se entrenó. Nadie le da esas órdenes a Torvis.
HALLUCINATIONS = {
    "gracias por ver el video", "gracias por ver", "suscribete", "suscribete al canal",
    "subtitulos realizados por la comunidad de amaraorg", "subtitulado por la comunidad de amaraorg",
    "subtitulos por la comunidad de amaraorg", "musica", "aplausos", "risas", "",
}


def hallucinated(text):
    return normalized(text) in HALLUCINATIONS


def enroll_requested(text):
    return normalized(text) in {"configura mi voz", "configurar mi voz", "reconoce mi voz", "aprende mi voz",
                                "graba mi voz", "vuelve a grabar mi voz", "configura tu reconocimiento de voz"}


def add_position_requested(text):
    """«Aprende mi voz desde aquí»: suma una posición sin borrar las demás."""
    value = normalized(text)
    return bool(re.fullmatch(r"(?:aprende|anade|agrega|graba|reconoce) (?:mi voz|como hablo) "
                             r"(?:desde aqui|desde aca|desde este sitio|aqui|tambien desde aqui)", value))


def reset_requested(text):
    return normalized(text) in {"nueva conversacion", "reinicia la conversacion"}


def confirmation(text):
    """Solo una frase inequívoca; nunca aprobar por contener 'sí' como subcadena.
    El «Torvis» del principio no cuenta: «Torvis, sí, hazlo» es un sí."""
    command = extract_command(text)
    value = normalized(command if command is not None else text)
    if value in {"si", "adelante", "hazlo", "confirmo", "si confirmo", "si hazlo", "dale", "si dale",
                 "si por favor", "si adelante"}:
        return True
    if value in {"cancelar", "cancela", "no", "no confirmo", "no lo hagas", "no gracias", "no cancela"}:
        return False
    return None


def automatic(tool, data, apps=DEFAULT_APPS):
    if tool not in ALLOWED or not isinstance(data, dict):
        return False
    if tool in CONNECTOR_AUTO:
        return True
    # WebSearch es una consulta a un buscador: una lectura más. WebFetch pide
    # una dirección concreta, que puede venir de un archivo o de otra página,
    # así que se confirma para que no sirva de vía de salida de datos.
    if tool in {"Read", "Glob", "Grep", "WebSearch", TOOL_SEARCH}:
        return True
    if tool != "Bash" or data.get("run_in_background"):
        return False
    command = data.get("command", "")
    if not isinstance(command, str):
        return False
    # Comparar el texto completo evita operadores, redirecciones y sustituciones.
    simple = {
        "pwd", "whoami", "uname -a", "nvidia-smi", "free -h", "df -h",
        "pactl info", "niri --version", "niri msg workspaces", "niri msg windows",
        "niri msg -j workspaces", "niri msg -j windows", "niri msg outputs",
        "niri msg -j outputs", "niri msg focused-window", "niri msg -j focused-window",
    }
    if command in simple:
        return True
    if re.fullmatch(r"command -v [A-Za-z0-9_.+-]+", command):
        return True
    # Comparación exacta contra la lista, no una expresión construida con ella:
    # un nombre raro en la configuración no puede ampliar lo que se aprueba.
    spawn = re.fullmatch(r"niri msg action spawn (?:-- )?([A-Za-z0-9_.+-]+)", command)
    if spawn and spawn.group(1) in apps and APP_NAME.fullmatch(spawn.group(1)):
        return True
    return re.fullmatch(r"niri msg action focus-workspace [1-9][0-9]?", command) is not None


def describe(tool, data):
    if tool == "Bash":
        return "Ejecutar comando", str(data.get("command", ""))
    if tool == "Write":
        return "Crear o reemplazar archivo", str(data.get("file_path", ""))
    if tool == "Edit":
        return "Modificar archivo", str(data.get("file_path", ""))
    if tool == "WebSearch":
        return "Buscar en internet", str(data.get("query", ""))
    if tool == "WebFetch":
        return "Leer una página de internet", str(data.get("url", ""))
    if tool == TOOL_SEARCH:
        return "Buscar una herramienta de un conector", str(data.get("query", ""))
    if tool == "mcp__torvis-multimedia__que_suena":
        return "Ver qué suena", "Reproductor y canción actuales"
    if tool == "mcp__torvis-multimedia__controlar_musica":
        return "Controlar la música", str(data.get("accion", ""))
    if tool == "mcp__torvis-multimedia__poner_musica":
        return "Poner música", f"{data.get('tipo', 'cancion')}: «{data.get('buscar', '')}»"
    if tool == "mcp__torvis-moodle__listar_cursos":
        return "Ver tus cursos de Moodle", "Incluye los terminados" if data.get("pasados") else "Cursos en curso"
    if tool == "mcp__torvis-moodle__listar_material":
        return "Ver el material de un curso", f"Curso {data.get('curso', '')}"
    if tool == "mcp__torvis-historial__buscar_historial":
        what = f"«{data['consulta']}»" if data.get("consulta") else "lo que hablaron"
        return "Buscar en conversaciones pasadas", what + (f" el {data['fecha']}" if data.get("fecha") else "")
    if tool == "mcp__torvis-agenda__ver_agenda":
        detail = f"{data.get('dias', 7)} días desde {data.get('desde') or 'hoy'}"
        return "Ver tu agenda", detail + (f", solo {data['solo']}" if data.get("solo") else "")
    if tool == "mcp__torvis-moodle__proximas_entregas":
        return "Ver tus entregas de Moodle", f"Próximos {data.get('dias', 7)} días"
    if tool == "mcp__torvis-moodle__descargar_material":
        cursos = data.get("cursos") or []
        detail = ("Todos tus cursos en curso" if not cursos else
                  f"{len(cursos)} curso{'s' if len(cursos) != 1 else ''}: " + ", ".join(map(str, cursos[:10])))
        detail += ". Solo lo nuevo, sin tocar tus archivos"
        orden = data.get("orden")
        if isinstance(orden, dict) and orden:
            detail += f". Torvis elige la carpeta de {len(orden)} elemento{'s' if len(orden) != 1 else ''} nuevo" \
                      + ("s" if len(orden) != 1 else "")
        return "Actualizar el material de Moodle", detail
    if tool == "mcp__torvis-moodle__ordenar_material":
        orden = data.get("orden") if isinstance(data.get("orden"), dict) else {}
        folders = sorted({str(v) for v in orden.values() if v})
        shown = ", ".join(f"«{f[:40]}»" for f in folders[:4]) + ("…" if len(folders) > 4 else "")
        detail = f"{len(orden)} elemento{'s' if len(orden) != 1 else ''}"
        detail += f" en {len(folders)} carpeta{'s' if len(folders) != 1 else ''}: {shown}" if folders else ""
        return "Ordenar el material de Moodle", detail + ". Solo mueve lo que bajó Torvis y no has tocado"
    if tool.startswith("mcp__torvis-pantalla__"):
        return describe_screen(tool.rsplit("__", 1)[1], data)
    match = EXTERNAL_TOOL.fullmatch(tool or "")
    if match:
        return f"Conector {match.group(1)}: {match.group(2)}", summarize(data)
    match = catalogo.TOOL.fullmatch(tool or "")
    if match and match.group(1) in catalogo.PAQUETES:
        return f"{catalogo.PAQUETES[match.group(1)].nombre}: {match.group(2)}", summarize(data)
    return "Usar herramienta " + tool, str(data)


def describe_screen(name, data):
    """La pantalla en palabras: lo que se dice en voz alta y en la tarjeta."""
    zone = {"ventana": "la ventana enfocada", "region": "una zona"}.get(
        data.get("zona"), f"el monitor {data['monitor']}" if data.get("monitor") else "el monitor enfocado")
    if name == "ver_escritorio":
        return "Ver tus ventanas y escritorios", "Lista de ventanas, sin imagen"
    if name == "capturar_pantalla":
        return "Mirar tu pantalla", f"Capturar {zone} y verla; la imagen no se guarda"
    if name == "leer_pantalla":
        what = f", buscando «{str(data['buscar'])[:60]}»" if data.get("buscar") else ""
        return "Leer el texto de tu pantalla", f"Texto de {zone}{what}"
    if name == "escribir":
        text = " ".join(str(data.get("texto", "")).split())
        shown = text[:80] + ("…" if len(text) > 80 else "")
        return "Escribir en la ventana enfocada", f"«{shown}»" + (" y pulsar Enter" if data.get("intro") else "")
    if name == "pulsar_teclas":
        return "Pulsar teclas", str(data.get("teclas", ""))[:80]
    if name == "clic":
        target = str(data.get("que") or "un punto de la pantalla")[:100]
        kind = {"derecho": "Clic derecho", "medio": "Clic con la rueda"}.get(data.get("boton"), "Hacer clic")
        if data.get("doble"):
            kind = "Doble clic"
        return kind, target + (". Puede enviar, borrar o pagar algo" if data.get("destructivo") else "")
    if name == "ventanas":
        action = str(data.get("accion", "")).replace("_", " ")
        extra = f" {data['destino']}" if data.get("destino") else ""
        return "Organizar ventanas", action + extra
    if name == "desplazar":
        return "Desplazar", f"{data.get('direccion', 'abajo')}, {data.get('cantidad', 3)} pasos"
    return "Usar la pantalla", summarize(data)


def summarize(data, limit=4, width=80):
    """Los datos de una llamada en una línea legible: «repo: x, título: y»."""
    if not isinstance(data, dict) or not data:
        return "Sin datos"
    parts = []
    for key, value in list(data.items())[:limit]:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        text = " ".join(str(text).split())
        parts.append(f"{key}: {text[:width] + '…' if len(text) > width else text}")
    if len(data) > limit:
        parts.append(f"y {len(data) - limit} dato{'s' if len(data) - limit != 1 else ''} más")
    return ", ".join(parts)
