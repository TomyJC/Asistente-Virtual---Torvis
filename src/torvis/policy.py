"""Política conservadora: lecturas y acciones simples; cambios por confirmación."""
import os
import re
import unicodedata

# Única fuente de verdad: agent.py construye --tools a partir de este conjunto
# y el hook deniega cualquier herramienta que no esté aquí.
TOOLS = {"Bash", "Read", "Glob", "Grep", "Write", "Edit", "WebSearch", "WebFetch"}

# Herramientas de los conectores MCP de Torvis, con el nombre que les da el
# motor (mcp__<servidor>__<herramienta>). Solo lecturas: se aprueban sin
# preguntar en cualquier modo. Una herramienta de escritura de un conector
# irá en otro conjunto, con aprobación.
CONNECTOR_READS = {"mcp__torvis-correo__leer_correos", "mcp__torvis-correo__leer_correo",
                   "mcp__torvis-multimedia__que_suena"}
# Acciones de conectores de bajo riesgo, que se deshacen solas: pausar o poner
# una canción. También se aprueban sin preguntar.
CONNECTOR_ACTIONS = {"mcp__torvis-multimedia__controlar_musica", "mcp__torvis-multimedia__poner_musica"}
CONNECTOR_AUTO = CONNECTOR_READS | CONNECTOR_ACTIONS
ALLOWED = TOOLS | CONNECTOR_AUTO

# Programas que en modo --manual se abren sin confirmación. La configuración
# (desktop.apps) los cambia; el hook los recibe como argumento.
DEFAULT_APPS = ("zen-browser", "zen", "firefox", "alacritty", "kitty", "thunar", "dolphin", "nautilus")
APP_NAME = re.compile(r"[A-Za-z0-9_.+-]+")


def normalized(text):
    value = "".join(c for c in unicodedata.normalize("NFD", text.lower())
                    if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", "", value).strip()


def extract_command(text):
    # Whisper no siempre escribe «Torvis»: «Torbis», «Thorvis», «Torviz»…
    match = re.match(r"^\s*[¡¿]*(?:hola[\s,]+|oye[\s,]+)?th?or[bv]i[sz]\b[\s,:.!?¡¿—-]*(.*)$", text, re.I)
    return match.group(1).strip() if match else None


def stop_requested(text):
    return normalized(text) in {"apagate", "salir", "terminar", "hasta luego"}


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
    """Solo una frase inequívoca; nunca aprobar por contener 'sí' como subcadena."""
    value = normalized(text)
    if value in {"si", "adelante", "hazlo", "confirmo", "si confirmo", "torvis confirmo", "si hazlo"}:
        return True
    if value in {"cancelar", "cancela", "no", "no confirmo", "torvis cancelar"}:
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
    if tool in {"Read", "Glob", "Grep", "WebSearch"}:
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
    if tool == "mcp__torvis-correo__leer_correos":
        detail = [f"Últimos {data.get('dias', 7)} días"]
        if data.get("buscar"):
            detail.append(f"buscando «{data['buscar']}»")
        if data.get("remitente"):
            detail.append(f"de {data['remitente']}")
        if data.get("continuar"):
            detail.append("correos anteriores")
        return "Leer el correo", ", ".join(detail)
    if tool == "mcp__torvis-correo__leer_correo":
        return "Abrir un correo", "Texto completo de un correo"
    if tool == "mcp__torvis-multimedia__que_suena":
        return "Ver qué suena", "Reproductor y canción actuales"
    if tool == "mcp__torvis-multimedia__controlar_musica":
        return "Controlar la música", str(data.get("accion", ""))
    if tool == "mcp__torvis-multimedia__poner_musica":
        return "Poner música", f"{data.get('tipo', 'cancion')}: «{data.get('buscar', '')}»"
    return "Usar herramienta " + tool, str(data)


# --- Lo que ve el usuario al autorizar --------------------------------------

DETAIL_LIMIT = 2000   # caracteres de la orden o del cambio que llegan al panel
PREVIEW_LIMIT = 600   # de cada parte de un cambio de archivo

KINDS = {"Bash": "terminal-2", "Write": "file-plus", "Edit": "file-pencil", "WebSearch": "search",
         "WebFetch": "world", "Read": "file-text", "Glob": "folder", "Grep": "search"}

OVERWRITE = "Sobrescribe un archivo con la salida"
START = r"(?:^|[\s;&|(`\"'])"   # inicio de una orden: tras espacio, ;, |, &, ( o una comilla

# (expresión, aviso). Son pistas para que lo delicado no pase desapercibido,
# no una barrera: la decisión la toma el usuario viendo la orden completa.
BASH_RISKS = (
    (START + r"(?:sudo|doas|pkexec|su)\s", "Pide permisos de administrador"),
    (START + r"rm\s", "Borra archivos"),
    (r"(?:curl|wget)\b[^|;&]*\|\s*(?:ba|z|fi)?sh\b", "Descarga y ejecuta algo de internet"),
    (START + r"(?:dd|mkfs(?:\.\w+)?|wipefs|fdisk|parted)\s", "Puede borrar un disco entero"),
    (START + r"(?:chmod|chown)\s", "Cambia permisos de archivos"),
    (START + r"(?:pacman|apt(?:-get)?|dnf|yay|paru|flatpak|pip3?|npm|cargo)\s+"
     r"(?:-[SRU]\w*|install|remove|uninstall)\b", "Instala o quita programas"),
    (r"\bgit\s+(?:push|reset\s+--hard|clean\s+-\w*f|checkout\s+--\s)", "Cambia o descarta trabajo de git"),
    (START + r"(?:kill|pkill|killall)\s", "Cierra programas en marcha"),
    (r"(?:^|[^>])>(?!>)\s*[~/\w.]", "Sobrescribe un archivo con la salida"),  # OVERWRITE
    (START + r"(?:systemctl|loginctl)\s+(?:--user\s+)?(?:stop|disable|mask|poweroff|reboot)",
     "Para servicios o apaga el equipo"),
)


def risks(tool, data, home=None):
    """Avisos cortos sobre lo delicado de una acción."""
    home = home or os.path.expanduser("~")
    found = []
    if tool == "Bash":
        command = str(data.get("command", ""))
        # Un «>» entre comillas («print(2 > 1)») no es una redirección. El resto
        # de avisos sí mira dentro de las comillas: «bash -c "rm -rf …"» avisa.
        unquoted = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", "''", command)
        found = [warning for pattern, warning in BASH_RISKS
                 if re.search(pattern, unquoted if warning == OVERWRITE else command)]
    elif tool in {"Write", "Edit"}:
        path = os.path.abspath(os.path.expanduser(str(data.get("file_path", ""))))
        if not (path == home or path.startswith(home + os.sep)):
            found.append("Fuera de tu carpeta personal")
        elif os.sep + "." in path[len(home):]:
            found.append("Cambia la configuración de un programa")
        if tool == "Write" and os.path.exists(path):
            found.append("Reemplaza un archivo que ya existe")
    elif tool == "WebFetch":
        found.append("Envía una petición a esa dirección")
    return found


def clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def approval_view(tool, data):
    """Lo que muestra el panel al pedir permiso: título legible, icono, para
    qué lo quiere Claude, el detalle exacto y los avisos."""
    title, detail = describe(tool, data)
    view = {"title": title, "glyph": KINDS.get(tool, "mail" if "correo" in tool else
                                            "music" if "multimedia" in tool else "tool"),
            "risks": risks(tool, data)}
    if tool == "Bash":
        view["purpose"] = clip(data.get("description"), 300)
        view["code"] = clip(data.get("command"), DETAIL_LIMIT)
    elif tool == "Edit":
        view["path"] = str(data.get("file_path", ""))
        view["removes"] = clip(data.get("old_string"), PREVIEW_LIMIT)
        view["adds"] = clip(data.get("new_string"), PREVIEW_LIMIT)
    elif tool == "Write":
        view["path"] = str(data.get("file_path", ""))
        view["code"] = clip(data.get("content"), PREVIEW_LIMIT)
    elif tool == "WebFetch":
        view["code"] = clip(data.get("url"), DETAIL_LIMIT)
        view["purpose"] = clip(data.get("prompt"), 300)
    else:
        view["detail"] = clip(detail, DETAIL_LIMIT)
    return view
