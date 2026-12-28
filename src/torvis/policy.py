"""Política conservadora: lecturas y acciones simples; cambios por confirmación."""
import json
import ntpath
import re
import shlex
import unicodedata

from . import catalogo, permisos_windows, sistema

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
                     "mcp__torvis-pantalla__ventanas", "mcp__torvis-pantalla__desplazar",
                     "mcp__torvis-multimedia__volumen"}     # solo en Windows (escritorio_windows.py)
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
# Varias seguidas en una llamada (chain_steps): cada paso se juzga como si fuera solo.
SCREEN_CHAIN = "mcp__torvis-pantalla__varias_acciones"
SCREEN_CONTROL = {"mcp__torvis-pantalla__escribir", "mcp__torvis-pantalla__pulsar_teclas",
                  "mcp__torvis-pantalla__clic", SCREEN_CHAIN}
SCREEN_ASK = SCREEN_LOOK | SCREEN_CONTROL
# La pestaña del usuario, con la extensión de Torvis (navegador_mcp.py). Leer y
# rellenar no preguntan: solo la pestaña que tiene delante, y las claves y
# tarjetas nunca. Pulsar algo que envía, paga, publica o borra se pregunta
# siempre (browser_risky), también en modo automático; el conector comprueba
# con la página que la llamada lo reconoció.
# Buscar en el navegador es una consulta a un buscador, como WebSearch: no pregunta.
# Ir a una dirección, como abrir una página (cotidiano.py): según de dónde salió.
BROWSER_SEARCH = "mcp__torvis-navegador__buscar"
BROWSER_GO = "mcp__torvis-navegador__ir_a"
BROWSER_LOOK = {"mcp__torvis-navegador__leer_pagina", BROWSER_SEARCH}
BROWSER_CONTROL = {"mcp__torvis-navegador__rellenar", "mcp__torvis-navegador__pulsar"}
# Las aplicaciones de Windows por sus botones y campos (apps_windows.py, UI
# Automation). Leer no pregunta, como mirar la pantalla; usar lo decide Torvis como
# en el navegador: lo que envía, paga, publica o borra, y escribir y pulsar Enter
# fuera de un buscador, se pregunta siempre (app_risky).
APP_LOOK = "mcp__torvis-pantalla__leer_app"
APP_USE = "mcp__torvis-pantalla__usar_app"
# Oír lo que suena en el equipo (oido.py): como mirar la pantalla, sin pregunta.
# No se guarda el audio, y la barra y el panel muestran que está escuchando.
HEAR = {"mcp__torvis-oido__escuchar_equipo", "mcp__torvis-oido__leer_escuchado"}
# Tareas de administrador (admin_mcp.py): las decide Torvis con admin_level,
# nunca el clasificador del motor. La confirmación de una orden habitual es la
# del sistema (la contraseña en Linux; en Windows, su aviso y Enter en la
# consola); lo de nivel «aviso» y «crítico» se pregunta antes, y lo prohibido
# se rechaza.
ADMIN_TOOL = "mcp__torvis-admin__ejecutar_como_admin"
# Abrir en Windows (escritorio_mcp.py): una aplicación del menú Inicio no
# pregunta; una página o un documento, según de dónde salió (cotidiano.py).
OPEN_TOOL = "mcp__torvis-escritorio__abrir"
ALLOWED = TOOLS | {TOOL_SEARCH} | CONNECTOR_AUTO | CONNECTOR_CONFIRM | SCREEN_ASK \
    | BROWSER_LOOK | BROWSER_CONTROL | HEAR | {ADMIN_TOOL, OPEN_TOOL, BROWSER_GO, APP_LOOK, APP_USE}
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


CHAIN_MAX = 6
CHAIN_FIELDS = {"clic": {"que": str, "x": int, "y": int, "doble": bool},
                "escribir": {"texto": str, "intro": bool},
                "pulsar_teclas": {"teclas": str},
                "desplazar": {"direccion": str, "cantidad": int, "x": int, "y": int}}
CHAIN_NEEDS = {"clic": ("que", "x", "y"), "escribir": ("texto",), "pulsar_teclas": ("teclas",), "desplazar": ()}
ONLY_ENTER = re.compile(r"(?<![^\s,])(?:enter|intro|return)(?![^\s,])", re.I)


def chain_steps(data):
    """Los pasos de varias_acciones como (herramienta, datos), o ValueError con el motivo. Los tipos son
    exactos: lo que se juzga aquí es justo lo que luego se hace. Lo que envía, borra, paga o cierra va
    aparte, viendo antes la pantalla; Enter, solo al final, porque lo siguiente iría a ciegas."""
    steps = data.get("pasos") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not 2 <= len(steps) <= CHAIN_MAX:
        raise ValueError(f"pasos debe ser una lista de 2 a {CHAIN_MAX} acciones.")
    found = []
    for number, step in enumerate(steps, 1):
        name = step.get("accion") if isinstance(step, dict) else None
        fields = CHAIN_FIELDS.get(name) if isinstance(name, str) else None
        if fields is None:
            raise ValueError(f"Paso {number}: accion debe ser " + ", ".join(CHAIN_FIELDS) + ".")
        values = {k: v for k, v in step.items() if k != "accion" and v is not None}
        if any(k not in fields or type(v) is not fields[k] for k, v in values.items()) \
                or any(k not in values or name != "escribir" and not str(values[k]).strip() or values[k] == ""
                       for k in CHAIN_NEEDS[name]) or ("x" in values) != ("y" in values):
            raise ValueError(f"Paso {number}: {name} lleva {', '.join(fields)}, con su tipo exacto y nada más.")
        tool = "mcp__torvis-pantalla__" + name
        if name == "escribir" and looks_secret(values["texto"]):
            raise ValueError(f"Paso {number}: eso parece una contraseña o una clave. La escribe el usuario.")
        if name != "desplazar" and screen_risky(tool, values):
            keys = ONLY_ENTER.sub(" ", values.get("teclas", ""))
            if name == "clic" or RISKY_KEYS.search(keys):
                raise ValueError(f"Paso {number}: puede enviar, borrar, pagar o cerrar algo. Hazlo aparte, después de "
                                 "ver la pantalla.")
            if number != len(steps):
                raise ValueError(f"Paso {number}: Enter solo puede ir en el último paso.")
        found.append((tool, values))
    return found


def typed_texts(tool, data):
    """Lo que teclea una llamada: un texto partido entre pasos se juzga entero."""
    if tool == SCREEN_CHAIN:
        try:
            return [values["texto"] for _, values in chain_steps(data) if "texto" in values]
        except ValueError:
            return []
    return [data.get("texto") or ""] if tool == "mcp__torvis-pantalla__escribir" else []


def screen_risky(tool, data):
    """Una acción de control que puede enviar, borrar, pagar o cerrar algo."""
    if not isinstance(data, dict):
        return True
    if tool == SCREEN_CHAIN:
        try:
            return any(screen_risky(*step) for step in chain_steps(data) if not step[0].endswith("__desplazar"))
        except ValueError:
            return True
    # El conector entiende también "true" o 1: todo lo que no sea un no cuenta como sí.
    if tool == "mcp__torvis-pantalla__escribir":
        return data.get("intro") not in (None, False) or newline(data.get("texto", ""))
    if tool == "mcp__torvis-pantalla__pulsar_teclas":
        return bool(RISKY_KEYS.search(str(data.get("teclas", ""))))
    if tool == "mcp__torvis-pantalla__clic":
        return data.get("destructivo") not in (None, False) or bool(RISKY_TARGET.search(str(data.get("que", ""))))
    return True


BROWSER_TARGET = re.compile(
    r"envi(?:ar|a|o|é)\b|\bsend|submit|entreg(?:ar|a)\b|deliver|finaliz|terminar|finish|completar|\bcomplete\b|confirm|"
    r"public(?:ar|a)\b|publish|\bpost\b|tweet|comentar\b|\bcomment\b|\bpaga(?:r|me)?\b|\bpago\b|\bpay|comprar?\b|\bbuy|"
    r"purchase|pedido\b|\border\b|checkout|reservar?\b|\bbook\b|transferir|transfer\b|\bdona(?:r|te)?\b|suscrib|subscrib|"
    r"borra|elimina|delete|remove|quitar|vaciar|cancelar\s+\w|anular|desactivar|cerrar cuenta|deactivate|autoriz|"
    r"authori[sz]e|permitir|\ballow|\bgrant|compartir|\bshare\b|invitar|\binvite|iniciar sesi|acceder|\blog.?in|"
    r"sign.?(?:in|up)|registrar|reg[ií]strate|register|crear cuenta|create account|firmar|\bsign\b|"
    r"acepta\w*\s+(?!(?:todas?\s+)?(?:las\s+)?cookies)\w|guardar|\bsave\b|\bapply|aplicar|solicitar|votar|\bvote", re.I)
BROWSER_STEP = re.compile(
    r"siguiente|continuar|anterior|atr[aá]s|volver|next|continue|previous|back|buscar|search|filtrar|filter|"
    r"aceptar(?: todas?)?(?: las)?(?: cookies)?|accept(?: all)?(?: cookies)?", re.I)

# Corregir un ejercicio: entero, para que «Check out» no cuente.
BROWSER_ANSWER = re.compile(
    r"check(?: (?:my |your |the )?answers?| it)?|show (?:the )?answers?|try again|retry|start(?: again)?|"
    r"comprobar(?: (?:las |mis )?respuestas?)?|comprueba|corregir|ver (?:las )?(?:respuestas?|soluci[oó]n(?:es)?)|"
    r"mostrar (?:las )?respuestas?|reintentar|intentar de nuevo|empezar|comenzar", re.I)


def browser_sends(label, kind="botón", submits=False):
    """Si pulsar eso puede enviar, pagar, publicar o borrar algo. Un botón que
    manda un formulario cuenta salvo que solo pase de página; uno sin nombre,
    también. Un enlace, solo si es corto y empieza por una acción («Eliminar»,
    no «Cómo borrar fotos»)."""
    label = " ".join(str(label or "").split())
    if kind == "enlace":
        return len(label.split()) <= 3 and BROWSER_TARGET.match(label) is not None
    if not label or BROWSER_TARGET.search(label):
        # Elegir una respuesta o abrir una lista no envía nada.
        return kind not in ("opción", "casilla", "elección", "lista", "campo")
    return submits and not (BROWSER_STEP.search(label) or BROWSER_ANSWER.fullmatch(label))


def browser_risky(tool, data):
    """Lo que se pregunta siempre en el navegador: un botón que envía (el
    conector comprueba con la página que la llamada lo reconoció) y un texto
    que parece una clave."""
    if not isinstance(data, dict):
        return True
    if tool == "mcp__torvis-navegador__rellenar":
        fields = data.get("campos")
        return not isinstance(fields, list) or any(
            not isinstance(f, dict) or looks_secret(str(f.get("valor", ""))) for f in fields)
    if data.get("inicia_sesion") not in (None, False):
        return True
    # Algunas IA dicen que «Check» o «Next» envían: manda el nombre, que el
    # conector exige que sea el de verdad.
    return data.get("envia") not in (None, False) and (
        not isinstance(data.get("que"), str) or browser_sends(data["que"], submits=True))


# «¿Qué quieres reproducir?» (Spotify), «What do you want to play?» también son buscadores; «¿Qué quieres
# compartir?» o «What do you want to say?», no: ahí Enter publica.
APP_SEARCH = re.compile(r"\bbusca|\bsearch|\bfiltr|\bfind\b|\bencontr|\bquery\b|"
                        r"qu[eé] quieres (?:reproducir|escuchar|o[ií]r|ver|buscar|encontrar|abrir)\b|"
                        r"what do you want to (?:play|listen|hear|watch|find|open)\b", re.I)


def app_search(name):
    """Si un campo es un buscador: ahí Enter busca, no envía."""
    return bool(APP_SEARCH.search(str(name or "")))


def app_sends(name, kind="botón"):
    """Si pulsar ese elemento de una aplicación puede enviar, pagar, publicar o borrar."""
    return browser_sends(name, kind)


def newline(text):
    return "\n" in str(text) or "\r" in str(text)


def app_risky(data):
    """Lo que se pregunta siempre en una aplicación: lo que el conector dejó pasar
    solo con envia (comprobado con el nombre de verdad) y un texto que parece una clave."""
    if not isinstance(data, dict):
        return True
    if data.get("texto") is not None and looks_secret(str(data.get("texto"))):
        return True
    if data.get("envia") in (None, False):
        return False
    que = data.get("que")
    if not isinstance(que, str):
        return True
    if data.get("texto") is not None:
        # Un salto de línea, tecleado, es otro Enter.
        return (bool(data.get("intro")) or newline(data["texto"])) and not app_search(que)
    return browser_sends(que, submits=True)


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
    if tool == SCREEN_CHAIN:
        return True         # sin nada arriesgado, y chain_steps ya miró cada paso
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


def briefing_requested(text):
    """«¿Qué tengo hoy?»: el resumen del día, al instante y sin Claude."""
    return normalized(text) in {"que tengo hoy", "que tengo para hoy", "que tengo esta semana", "que hay para hoy",
                                "que me toca hoy", "dame el resumen", "dame el resumen del dia",
                                "resumen del dia", "el resumen del dia", "mi resumen del dia"}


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
    # El «no» sí se entiende con más palabras («no, déjalo»): equivocarse ahí solo deja de hacer algo.
    # «No importa, hazlo» o «no hay problema» no son un no: se vuelve a preguntar.
    if value in {"cancelar", "cancela", "cancelalo", "mejor no", "dejalo", "olvidalo", "para nada"} or (
            re.match(r"no\b", value)
            and not re.search(r"\b(?:si|hazlo|se|entiendo|importa|problema|pasa nada)\b", value)):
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
    if to_trash(command):
        return True     # a la papelera: se recupera (decisión del dueño, 27 de diciembre de 2026)
    # Comparación exacta contra la lista, no una expresión construida con ella:
    # un nombre raro en la configuración no puede ampliar lo que se aprueba.
    # «setsid -f», con o sin systemd-run, es como se abre una app fuera de niri
    # (escritorio.ABRIR). Solo esas opciones: systemd-run admite otras peligrosas.
    spawn = re.fullmatch(r"(?:niri msg action spawn (?:-- )?|setsid -f (?:systemd-run --user --scope -q -- )?)"
                         r"([A-Za-z0-9_.+-]+)", command)
    if spawn and spawn.group(1) in apps and APP_NAME.fullmatch(spawn.group(1)):
        return True
    return re.fullmatch(r"niri msg action focus-workspace [1-9][0-9]?", command) is not None


# Órdenes de Bash que solo miran: el motor abierto (sin clasificador) las
# ejecuta sin preguntar (decidido por el dueño el 14 de diciembre de 2026).
# Leen lo mismo que Read y Grep, que ya pasan solas. Cada programa lleva las
# opciones que lo harían escribir, ejecutar otra cosa o no terminar.
READ_ONLY_PROGRAMS = {
    "basename", "cat", "column", "cut", "df", "dirname", "du", "echo", "free", "grep", "egrep", "fgrep", "head",
    "id", "locale", "ls", "lsblk", "lscpu", "lspci", "lsusb", "nl", "nproc", "pgrep", "printf", "ps", "pwd",
    "readlink", "realpath", "sensors", "stat", "tr", "type", "uname", "uptime", "wc", "whereis", "which",
    "whoami", "date", "file", "find", "hostname", "sort", "tail", "uniq", "command", "systemctl", "awk",
    "gawk", "mawk",
}
# Opciones prohibidas por programa: largas por prefijo, cortas también
# dentro de un grupo («-fn» lleva «-f»).
READ_ONLY_FORBIDDEN = {
    "date": ({"--set"}, "s"),
    "file": ({"--compile"}, "C"),
    "free": ({"--seconds", "--count"}, "sc"),
    "sensors": ({"--set"}, "s"),
    "find": ({"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}, ""),
    "sort": ({"--output", "--compress-program"}, "o"),
    "tail": ({"--follow", "--retry"}, "fF"),
}
SYSTEMCTL_READS = {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "show"}
# awk solo para calcular: sin escribir (print > …), sin tuberías ni system(),
# sin getline (lee de una orden) ni @load (extensiones de gawk).
AWK_UNSAFE = re.compile(r"system|getline|(?<!\|)\|(?!\|)|\|\|\||@|\bprintf?\b[^;{}]*>")


def shell_tokens(command):
    """Las piezas de una orden de Bash, o None si no se puede juzgar:
    sustituciones, documentos incrustados o varias líneas. Con
    punctuation_chars, un > o un | fuera de comillas es su propia pieza; entre
    comillas es parte del argumento (awk '$2>9')."""
    if not isinstance(command, str) or not command.strip() or len(command) > 2000:
        return None
    if any(mark in command for mark in ("$(", "`", "<(", ">(", "<<", "\n", "\r")):
        return None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        # Para shlex, «ls a#;rm b» acaba en la #; para bash, no: ahí la # es
        # una letra más. Sin comentarios, se juzga siempre la orden entera.
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return None


def reads_file(target):
    """Si «< target» lee un archivo. Para bash, /dev/tcp/equipo/80 no lo es:
    abre una conexión, y en el nombre del equipo pueden irse datos."""
    return target is not None and not set(target) <= set("();<>&|") and "$" not in target \
        and (target == "/dev/null" or re.match(r"/+dev/", target) is None)


def read_only_bash(command):
    """True si la orden solo mira: programas de la lista unidos por |, &&,
    || o ;, sin escribir a archivos (salvo /dev/null), sin sustituciones ni
    subshells. «< archivo» vale: es leerlo."""
    tokens = shell_tokens(command)
    if tokens is None:
        return False
    if sistema.WINDOWS and not permisos_windows.plain_bash(command, tokens):
        return False
    commands, current, index = [], [], 0
    while index < len(tokens):
        token = tokens[index]
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if token in ("|", "||", "&&", ";"):
            commands.append(current)
            current = []
        elif token in (">", ">>", ">&", "<"):
            if token in (">", ">>") and following != "/dev/null" or token == ">&" and following not in ("1", "2") \
                    or token == "<" and not reads_file(following):
                return False
            if token != "<" and current and current[-1] in ("1", "2"):
                current.pop()   # el número del descriptor («2>/dev/null»)
            index += 1
        elif token and set(token) <= set("();<>&|"):
            return False
        else:
            current.append(token)
        index += 1
    commands.append(current)
    return all(read_only_command(words) for words in commands)


def _read_only_awk(args):
    index, program = 0, None
    while index < len(args):
        arg = args[index]
        if arg in ("-F", "-v"):
            index += 1      # su valor: un separador o «variable=valor»
        elif arg.startswith("-F") or arg.startswith("-v") and "=" in arg:
            pass
        elif arg.startswith("-"):
            return False    # -f (programa de un archivo), -e, -i, -l, -E…
        elif program is None:
            program = arg
        index += 1
    return program is not None and not AWK_UNSAFE.search(program)


# Los instaladores, solo para consultar qué hay o qué se puede instalar.
PACKAGE_VERBS = {
    "flatpak": {"list", "info", "search", "remotes", "history"}, "snap": {"list", "info", "find"},
    "pip": {"list", "show", "freeze", "check"}, "pip3": {"list", "show", "freeze", "check"},
    "npm": {"ls", "list", "outdated"}, "apt": {"list", "show", "search"}, "apt-cache": {"show", "search", "policy"},
    "dnf": {"list", "info", "search"},
}
PACKAGE_OPTIONS = {"--installed", "--upgradable", "--outdated", "--user", "--app", "--system", "-g", "--global",
                   "--depth=0"}


def package_query(words):
    """True si la orden de un instalador solo consulta: «pacman -Qi x»,
    «flatpak list». Cualquier opción que no esté en la lista cuenta como que no."""
    program, args = words[0], words[1:]
    if not args:
        return False
    first, rest = args[0], args[1:]
    if program in ("pacman", "paru", "yay"):
        # -Q mira lo instalado; -S solo busca (s), informa (i) o lista (l, g):
        # con y, u, c o w ya cambia algo. Fuera de pacman no hace falta ser root
        # para instalar: ahí un $x no se puede juzgar.
        return re.fullmatch(r"-(?:Q[a-z]*|S[silgq]*[silg][silgq]*|F[lxq]*)", first) is not None \
            and not any(a.startswith("-") or "$" in a and program != "pacman" for a in rest)
    if program in ("dpkg", "rpm"):
        pattern = r"-[lsLS]" if program == "dpkg" else r"-q[ailf]*"
        return re.fullmatch(pattern, first) is not None and not any(a.startswith("-") or "$" in a for a in rest)
    return first in PACKAGE_VERBS.get(program, ()) \
        and not any(a.startswith("-") and a not in PACKAGE_OPTIONS or "$" in a for a in rest)


def read_only_command(words):
    if words[:1] == ["!"]:
        words = words[1:]       # «! orden» solo le da la vuelta al resultado
    if not words:
        return False
    if package_query(words):
        return True
    program, args = words[0], words[1:]
    if program not in READ_ONLY_PROGRAMS or "=" in program:
        return False
    if program == "command":
        return len(args) == 2 and args[0] == "-v"
    if program in ("awk", "gawk", "mawk"):
        return _read_only_awk(args)
    if program == "systemctl":
        verbs = [a for a in args if not a.startswith("-")]
        return bool(verbs) and verbs[0] in SYSTEMCTL_READS and all(a in ("--user", "--no-pager") or not
                                                                    a.startswith("-") for a in args)
    if program == "hostname":
        return not args
    if program == "date" and any(not a.startswith(("-", "+")) for a in args):
        return False
    if program == "uniq" and len([a for a in args if not a.startswith("-")]) > 1:
        return False
    long_forbidden, short_forbidden = READ_ONLY_FORBIDDEN.get(program, ((), ""))
    for arg in args:
        if any(arg == option or arg.startswith(option + "=") for option in long_forbidden):
            return False
        if program == "find" and arg.startswith("-fprint"):
            return False
        if short_forbidden and arg.startswith("-") and not arg.startswith("--") and program != "find" \
                and any(letter in arg[1:] for letter in short_forbidden):
            return False
    return True


# sudo y compañía en Bash: el modelo debe usar ejecutar_como_admin.
# sudo, pkexec, doas y run0 cuentan en cualquier parte («xargs sudo …»); «su»,
# solo como orden, porque en un texto en español es una palabra corriente.
ELEVATE = re.compile(r"(?:^|[;&|`(\s]|\$\()(?:\S*/)?(?:sudo|pkexec|doas|run0)(?=\s|$|[;&|)])"
                     r"|(?:^|[;&|`(]|\$\()\s*(?:\S*/)?su(?=\s|$|[;&|)])")


# La configuración de Torvis y sus MCP propios: el modelo no los cambia. El
# sello de mcp_propios ya impide arrancar un servidor editado; esto lo frena antes.
PROTECTED_BASH = re.compile(r"mcp-propios|torvis-mcp|--mcp-(?:guardar|borrar|comprobar|secreto)", re.I)


def config_dir(environ=None):
    import os
    return os.path.normpath(sistema.config_home(environ) / "torvis")


def touches_config(tool, data, environ=None):
    """True si la llamada escribe en la configuración de Torvis o toca sus MCP propios."""
    if not isinstance(data, dict):
        return False
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        import os
        environ = os.environ if environ is None else environ
        target = str(data.get("file_path") or data.get("notebook_path") or "")
        if sistema.WINDOWS:
            return bool(target) and permisos_windows.inside(target, sistema.config_home(environ) / "torvis")
        if target == "~" or target.startswith("~/"):
            target = (environ.get("HOME") or os.path.expanduser("~")) + target[1:]
        path = os.path.normpath(os.path.realpath(target)) if target else ""
        root = config_dir(environ)
        real_root = os.path.realpath(root)
        return bool(path) and any(path == r or path.startswith(r + os.sep) for r in {root, real_root})
    if tool == "Bash":
        return PROTECTED_BASH.search(str(data.get("command") or "")) is not None
    return False


# Borrar para siempre desde la terminal de la IA: se pregunta siempre, también
# en modo auto. Mandar a la papelera, no (se recupera). Solo cuenta en la
# posición de una orden («echo del día» no es borrar).
COMMAND_START = (r"(?:^|[;&|(`{]|\$\(|\b(?:xargs|exec|nohup|env|time|command|then|do|else|sudo|doas|gsudo)\s)"
                 r"\s*(?:\S*[\\/])?")
DELETES = re.compile(
    COMMAND_START + r"(?:rm|rmdir|unlink|shred|srm|wipe|trash-empty|trash-rm|del|erase|rd)(?:\.exe)?(?=\s|$|[;&|)])"
    r"|\bremove-item\b|\bgio\s+trash\s+(?:\S+\s+)*--empty\b|\bfind\b[^;&|]*\s-delete\b"
    r"|/c\s+(?:del|erase|rd|rmdir)\b|\bgit\s+clean\b", re.I)
TRASH = re.compile(r"(?:gio trash|trash-put|trash)(?: [^-\s;&|<>$`\\'\"(){}*?!][^\s;&|<>$`\\'\"(){}*?!]*)+")


def deletes(command):
    """True si una orden de Bash puede borrar algo para siempre."""
    return isinstance(command, str) and DELETES.search(command) is not None


def to_trash(command):
    """True si la orden solo manda archivos a la papelera: se pueden recuperar."""
    return isinstance(command, str) and TRASH.fullmatch(command) is not None


def elevates(command):
    """True si una orden de Bash intenta ganar privilegios de administrador."""
    return isinstance(command, str) and ELEVATE.search(command) is not None


def describe(tool, data):
    if tool == ADMIN_TOOL:
        command = data.get("comando")
        shown = " ".join(command) if isinstance(command, list) else str(command)
        package = winget_package(command) if is_winget(command) else None
        if package and admin_level(command)[0] == ADMIN_NORMAL:
            return f"{package[0]} el paquete {package[1]}", "Con winget, de su fuente oficial: " + shown
        _, why = admin_level(command)
        return "Ejecutar como administrador", shown + (f". {why}" if why else "")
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
    if tool == "mcp__torvis-oido__escuchar_equipo":
        return ("Dejar de oír el equipo" if data.get("accion") == "parar" else "Oír lo que suena en el equipo",
                "Solo el texto, en memoria; el audio no se guarda")
    if tool == "mcp__torvis-oido__leer_escuchado":
        return "Leer lo que ha sonado en el equipo", ""
    if tool == "mcp__torvis-multimedia__que_suena":
        return "Ver qué suena", "Reproductor y canción actuales"
    if tool == "mcp__torvis-multimedia__controlar_musica":
        return "Controlar la música", str(data.get("accion", ""))
    if tool == OPEN_TOOL:
        return "Abrir", str(data.get("que", ""))
    if tool == "mcp__torvis-multimedia__volumen":
        return "Cambiar el volumen", f"{data.get('accion', '')} {data.get('puntos', '')}".strip()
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
    if tool.startswith("mcp__torvis-navegador__"):
        return describe_browser(tool.rsplit("__", 1)[1], data)
    if tool.startswith("mcp__torvis-pantalla__"):
        return describe_screen(tool.rsplit("__", 1)[1], data)
    match = EXTERNAL_TOOL.fullmatch(tool or "")
    if match:
        return f"Conector {match.group(1)}: {match.group(2)}", summarize(data)
    match = catalogo.TOOL.fullmatch(tool or "")
    if match and match.group(1) in catalogo.PAQUETES:
        return f"{catalogo.PAQUETES[match.group(1)].nombre}: {match.group(2)}", summarize(data)
    return "Usar herramienta " + tool, str(data)


EXACT_LIMIT = 6000    # caracteres; más no cabe leerlo, y se dice cuánto falta
PREVIEW_LIMIT = 240


def exact(tool, data, limit=EXACT_LIMIT):
    """Lo que se va a ejecutar, tal cual, para verlo antes de autorizar. El
    resumen de Bash lo escribe la IA; esto no."""
    data = data if isinstance(data, dict) else {}
    if tool == "Bash":
        text = str(data.get("command", ""))
    elif tool == ADMIN_TOOL and isinstance(data.get("comando"), list):
        text = ("" if sistema.WINDOWS else "sudo ") + shlex.join(map(str, data["comando"]))
    elif tool == "Write":
        text = f"{data.get('file_path', '')}\n\n{data.get('content', '')}"
    elif tool == "Edit":
        text = (f"{data.get('file_path', '')}\n\nQuitar:\n{data.get('old_string', '')}"
                f"\n\nPoner:\n{data.get('new_string', '')}")
        if data.get("replace_all"):
            text += "\n\nEn todo el archivo"
    else:
        text = "\n".join(f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"
                         for key, value in data.items())
    text = visible(text).strip()
    if len(text) <= limit:
        return text
    # Se ven el principio y el final: lo peligroso no se puede esconder al fondo.
    tail = limit // 4
    head = limit - tail
    return f"{text[:head]}\n[… faltan {len(text) - limit} caracteres …]\n{text[-tail:]}"


def visible(text):
    """Los caracteres invisibles o que cambian el orden del texto, a la vista:
    con ellos una orden podría parecer otra."""
    return "".join(f"\\u{ord(c):04x}" if c not in "\n\t" and unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                   else c for c in text)


def preview(text, limit=PREVIEW_LIMIT):
    """La operación en un párrafo, para las tarjetas pequeñas, y si se quedó
    corta. Los saltos de línea se marcan: en una orden separan comandos."""
    text = " ⏎ ".join(" ".join(line.split()) for line in text.splitlines() if line.strip())
    return (text, False) if len(text) <= limit else (text[:limit].rstrip() + "…", True)


def describe_browser(name, data):
    if name == "leer_pagina":
        return "Leer la página que tienes abierta", "El texto de esa pestaña, sin claves"
    if name == "buscar":
        return "Buscar en tu navegador", " ".join(str(data.get("texto", "")).split())[:200]
    if name == "ir_a":
        return "Abrir en tu navegador: " + " ".join(str(data.get("direccion", "")).split())[:200], \
            "Una pestaña nueva; lo que tenías abierto sigue ahí"
    if name == "rellenar":
        fields = data.get("campos") if isinstance(data.get("campos"), list) else []
        fields = [f for f in fields if isinstance(f, dict)]
        shown = " · ".join(" ".join(str(f.get("valor", "")).split())[:60] for f in fields[:6])
        return "Rellenar la página que tienes abierta", shown + (" …" if len(fields) > 6 else "")
    what = " ".join(str(data.get("que") or "un botón sin nombre").split())[:100]
    return f"Pulsar «{what}» en tu navegador", ("Puede enviar, pagar, publicar o borrar algo"
                                                 if browser_risky("mcp__torvis-navegador__pulsar", data) else "")


def describe_screen(name, data):
    """La pantalla en palabras: lo que se dice en voz alta y en la tarjeta."""
    zone = {"ventana": "la ventana enfocada", "region": "una zona"}.get(
        data.get("zona"), f"el monitor {data['monitor']}" if data.get("monitor") else "el monitor enfocado")
    if name == "ver_escritorio":
        return "Ver tus ventanas y escritorios", "Lista de ventanas, sin imagen"
    if name == "capturar_pantalla":
        return "Mirar tu pantalla", f"Capturar {zone} y verla"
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
    if name == "varias_acciones":
        try:
            steps = chain_steps(data)
        except ValueError:
            return "Hacer varias acciones en la pantalla", summarize(data)
        parts = [": ".join(describe_screen(tool.rsplit("__", 1)[1], values)) for tool, values in steps]
        enter = " y pulsar Enter" if screen_risky(SCREEN_CHAIN, data) else ""
        return f"Hacer {len(steps)} acciones seguidas{enter}", " · ".join(parts)
    if name == "ventanas":
        action = str(data.get("accion", "")).replace("_", " ")
        extra = f" {data['destino']}" if data.get("destino") else ""
        return "Organizar ventanas", action + extra
    if name == "desplazar":
        return "Desplazar", f"{data.get('direccion', 'abajo')}, {data.get('cantidad', 3)} pasos"
    if name == "leer_app":
        where = f"«{str(data['ventana'])[:60]}»" if data.get("ventana") else "la ventana de delante"
        return "Leer los botones y campos de una aplicación", f"De {where}; si no los enseña, con una captura"
    if name == "usar_app":
        target = " ".join(str(data.get("que") or "un elemento").split())[:100]
        if data.get("texto") is not None:
            text = " ".join(str(data["texto"]).split())
            return f"Escribir en «{target}»", f"«{text[:80]}{'…' if len(text) > 80 else ''}»" + (
                " y pulsar Enter, que puede enviarlo" if data.get("intro") else "")
        return f"Pulsar «{target}»", "Puede enviar, pagar, publicar o borrar algo" if app_risky(data) else ""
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


# --- Tareas de administrador (ejecutar_como_admin) -----------------------------
#
# Cada orden se abre en una terminal donde el usuario ve el comando y pone su
# contraseña (en Windows, acepta el aviso y pulsa Enter): esa es la
# confirmación de verdad. Esta clasificación es una red de seguridad, igual en
# Linux y en Windows (decisión del dueño, 27 de diciembre de 2026: casi sin
# preguntas, y nada peligroso sin su sí):
#   normal     terminal y contraseña, sin más preguntas;
#   aviso      Torvis explica qué implica y pregunta antes, también en modo auto;
#   critico    discos, particiones, arranque y cuentas: lo pide el usuario y lo
#              confirma con un clic en la ventana, nunca por voz ni en el modo
#              sin preguntas (critical);
#   prohibido  no se abre nada: nadie lo pide de verdad (borrar el sistema
#              entero) o no se puede revisar (bash -c, sudo dentro).
# Un programa desconocido no se prohíbe: va con aviso.

ADMIN_NORMAL, ADMIN_WARN, ADMIN_CRITICAL, ADMIN_FORBIDDEN = "normal", "aviso", "critico", "prohibido"

# Carpetas del sistema: dentro, cambiar permisos o escribir lleva aviso; sobre
# la carpeta entera, borrar o cambiar permisos en recursivo está prohibido.
SYSTEM_DIRS = ("/etc", "/usr", "/boot", "/var", "/bin", "/sbin", "/lib", "/lib64", "/opt", "/root", "/srv",
               "/efi")
# Lo que nunca se borra ni se cambia entero, ni siquiera con contraseña.
PROTECTED_ROOTS = frozenset(("/", "/home") + SYSTEM_DIRS)
# Archivos de cuentas y de sudo: tocarlos (también leerlos como root) está prohibido.
ACCOUNT_FILES = ("/etc/sudoers", "/etc/sudoers.d", "/etc/shadow", "/etc/gshadow", "/etc/passwd",
                 "/etc/group", "/etc/pam.d", "/etc/polkit-1")
# Programas que ejecutan otro comando o código que esta lista no ve.
ADMIN_WRAPPERS = frozenset({
    "sh", "bash", "zsh", "fish", "dash", "ksh", "csh", "tcsh", "busybox", "env", "xargs", "exec",
    "sudo", "su", "doas", "pkexec", "run0", "nohup", "setsid", "chroot", "nsenter", "unshare",
    "python", "python3", "perl", "ruby", "node", "lua", "php", "awk", "gawk", "find", "systemd-run",
})
# Lo crítico: solo con un clic del usuario en la ventana (ADMIN_CRITICAL).
DISK_LOSS = "Esto borra todo lo que hay en el disco o la partición"
PARTITIONS = DISK_LOSS.replace("Esto borra", "Cambia las particiones; puede borrar")
ADMIN_CRITICAL_TOOLS = {
    "mkfs": "Formatea: " + DISK_LOSS.lower(),
    "mkswap": "Formatea: " + DISK_LOSS.lower(),
    "wipefs": "Borra las firmas del disco: deja de verse lo que tiene",
    "fdisk": PARTITIONS, "sfdisk": PARTITIONS, "cfdisk": PARTITIONS, "gdisk": PARTITIONS,
    "sgdisk": PARTITIONS, "parted": PARTITIONS,
    "blkdiscard": DISK_LOSS, "shred": "Destruye datos sin posibilidad de recuperarlos",
    "cryptsetup": "Cifra o borra discos",
    "passwd": "Cambia contraseñas", "chpasswd": "Cambia contraseñas", "chage": "Cambia las cuentas",
    "useradd": "Crea usuarios", "userdel": "Borra usuarios", "usermod": "Cambia usuarios",
    "groupadd": "Cambia los grupos", "groupdel": "Cambia los grupos", "groupmod": "Cambia los grupos",
    "gpasswd": "Cambia los grupos", "visudo": "Cambia quién puede usar sudo",
    "vipw": "Cambia las cuentas", "vigr": "Cambia los grupos",
    "grub-install": "Cambia el arranque: si sale mal, el equipo no arranca",
    "bootctl": "Cambia el arranque: si sale mal, el equipo no arranca",
    "efibootmgr": "Cambia el arranque: si sale mal, el equipo no arranca",
    "kexec": "Cambia el arranque: si sale mal, el equipo no arranca",
}
CRITICAL_NOTE = " Solo lo hago si tú lo confirmas con un clic en la ventana de Torvis."
# Borrar como administrador: no tiene vuelta atrás, se pregunta (aviso).
ADMIN_DELETE = "Borra para siempre, sin pasar por la papelera."
# Ajustes del núcleo que bajan una protección, con lo que implican.
SECURITY_SYSCTL = {
    "kernel.yama.ptrace_scope": "permite que un programa lea la memoria de otros",
    "kernel.kptr_restrict": "muestra direcciones internas del núcleo",
    "kernel.dmesg_restrict": "deja leer los mensajes del núcleo a cualquier programa",
    "kernel.unprivileged_bpf_disabled": "deja cargar programas en el núcleo sin privilegios",
    "kernel.perf_event_paranoid": "deja espiar el rendimiento de otros programas",
    "kernel.randomize_va_space": "desactiva una defensa contra ataques a la memoria",
    "fs.protected_symlinks": "desactiva una defensa del sistema de archivos",
    "fs.protected_hardlinks": "desactiva una defensa del sistema de archivos",
}
SECURITY_UNITS = ("firewalld", "ufw", "nftables", "iptables", "ip6tables", "apparmor", "auditd", "fail2ban")
# Programas habituales que no necesitan aviso cuando no tocan carpetas del sistema.
ADMIN_COMMON = frozenset({
    "pacman", "systemctl", "flatpak", "snap", "apt", "apt-get", "dnf", "zypper", "modprobe", "mount", "umount",
    "journalctl", "dmesg", "fwupdmgr", "timedatectl", "hostnamectl", "localectl", "chmod", "chown", "chgrp",
    "mkdir", "cp", "mv", "ln", "install", "touch", "tee", "rm", "rmdir", "ufw", "sysctl", "lsblk", "blkid",
    "ip", "nmcli", "resolvectl", "powerprofilesctl", "cpupower", "mkinitcpio", "grub-mkconfig",
    "reflector", "paccache", "updatedb", "ldconfig", "fc-cache", "setenforce",
})


def _clean_path(arg):
    """La ruta absoluta normalizada de un argumento, o None si no es una."""
    if not arg.startswith("/"):
        return None
    parts = []
    for part in arg.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/" + "/".join(parts)


def _inside(path, roots):
    return any(path == root or path.startswith(root.rstrip("/") + "/") for root in roots)


# Windows: lo mismo que en Linux, con sus nombres. Lo que se ejecuta dentro de otro
# programa (cmd, PowerShell…) no se puede revisar: se pide la orden concreta.
WIN_WRAPPERS = frozenset({"cmd", "powershell", "pwsh", "wscript", "cscript", "mshta", "rundll32", "regsvr32",
                          "wsl", "runas", "start", "bash", "sh", "python", "node", "perl", "ruby"})
WIN_CRITICAL_TOOLS = {
    "format": "Formatea: " + DISK_LOSS.lower(),
    "diskpart": PARTITIONS,
    "bcdedit": "Cambia el arranque: si sale mal, el equipo no arranca",
    "bootrec": "Cambia el arranque: si sale mal, el equipo no arranca",
    "bcdboot": "Cambia el arranque: si sale mal, el equipo no arranca",
}
# Lo que protege Windows: no se borra ni se cambia entero, ni con permiso de administrador.
WIN_PROTECTED = ("c:\\", "c:\\windows", "c:\\program files", "c:\\program files (x86)", "c:\\programdata",
                 "c:\\users", "c:\\boot", "c:\\recovery")
WIN_SYSTEM = ("c:\\windows", "c:\\program files", "c:\\program files (x86)", "c:\\programdata")
WIN_SECURITY = ("windefend", "mpssvc", "wscsvc", "securityhealthservice", "sense", "eventlog")
WIN_ACCOUNT_VERBS = {"user", "localgroup", "accounts", "useraccount"}
# Donde Windows guarda las cuentas y las contraseñas.
WIN_ACCOUNT_FILES = ("c:\\windows\\system32\\config", "c:\\users\\default")


def _win_path(arg):
    """Ruta de Windows normalizada en minúsculas, o None si no es una."""
    if not re.match(r"[a-z]:[\\/]", arg, re.I):
        return None
    return ntpath.normpath(arg).lower().rstrip("\\") or "c:"


def _win_inside(path, roots):
    return any(path == root.rstrip("\\") or path.startswith(root.rstrip("\\") + "\\") for root in roots)


# winget, solo de una forma: instalar, actualizar o quitar un paquete por su Id
# exacto y de la fuente oficial. Nada de --override o --custom (cambian lo que
# hace el instalador), manifiestos locales (-m), otras fuentes, ni opciones que
# no estén aquí. Corre como usuario normal (admin_mcp.py): si el instalador
# necesita administrador, Windows lo pide con su nombre.
WINGET_VERBS = ("install", "upgrade", "uninstall")
WINGET_FLAGS = {"--exact": "--exact", "-e": "--exact", "--silent": "--silent", "-h": "--silent",
                "--accept-package-agreements": "--accept-package-agreements",
                "--accept-source-agreements": "--accept-source-agreements",
                "--disable-interactivity": "--disable-interactivity"}
WINGET_VALUES = {"--id": "--id", "--source": "--source", "-s": "--source", "--scope": "--scope",
                 "--version": "--version", "-v": "--version"}
WINGET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}")
WINGET_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
WINGET_FORM = "winget install|upgrade|uninstall --id <Id> --exact --source winget"


def winget_problem(command):
    """Por qué no se acepta esta orden de winget, o None. Una frase para el usuario."""
    if re.search(r"[\\/]", command[0]):
        return "Pide winget por su nombre, sin ruta: Torvis usa el de Microsoft."
    if len(command) < 2 or command[1] not in WINGET_VERBS:
        return f"Con winget solo instalo, actualizo o quito paquetes: {WINGET_FORM}."
    verb, seen, index = command[1], {}, 2
    while index < len(command):
        arg = command[index]
        if arg in WINGET_FLAGS:
            seen[WINGET_FLAGS[arg]] = True
            index += 1
            continue
        if arg in WINGET_VALUES and index + 1 < len(command):
            name = WINGET_VALUES[arg]
            if name in seen:
                return f"La opción {arg} va una sola vez."
            seen[name] = command[index + 1]
            index += 2
            continue
        if arg.lower() in ("--override", "--custom", "--manifest", "-m"):
            return f"No uso {arg} con winget: cambia lo que hace el instalador o instala desde un archivo."
        return f"No acepto «{arg}» en winget. La forma es: {WINGET_FORM}."
    if not WINGET_ID.fullmatch(str(seen.get("--id", ""))):
        return f"Falta el Id exacto del paquete (--id Editor.Programa). La forma es: {WINGET_FORM}."
    if "--exact" not in seen:
        return "Con winget pide el paquete exacto: añade --exact."
    if seen.get("--source") != "winget":
        return "Solo instalo desde la fuente oficial de winget: añade --source winget."
    if "--scope" in seen and seen["--scope"] not in ("user", "machine"):
        return "--scope solo puede ser user o machine."
    if "--version" in seen and (verb != "install" or not WINGET_VERSION.fullmatch(seen["--version"])):
        return "--version solo vale al instalar, con un número de versión."
    return None


def winget_package(command):
    """(acción, Id) de una orden de winget, para mostrarla, o None si no se entiende."""
    try:
        action = {"install": "Instalar", "upgrade": "Actualizar", "uninstall": "Desinstalar"}[command[1]]
        return action, command[command.index("--id") + 1]
    except (KeyError, ValueError, IndexError):
        return None


def is_winget(command):
    return isinstance(command, list) and bool(command) and isinstance(command[0], str) \
        and re.sub(r"\.exe$", "", re.split(r"[\\/]", command[0])[-1].lower()) == "winget"


def admin_level_windows(command):
    """admin_level para Windows: (nivel, motivo)."""
    program = re.split(r"[\\/]", command[0])[-1].lower()
    base = re.sub(r"\.exe$", "", program)
    args = [arg.lower() for arg in command[1:]]
    words = [arg for arg in args if not arg.startswith(("-", "/"))]
    verb = words[0] if words else ""
    paths = [p for p in (_win_path(arg.split("=", 1)[-1]) for arg in command[1:]) if p]
    if base in WIN_WRAPPERS:
        return ADMIN_FORBIDDEN, ("Ejecutaría otra orden o código que no se puede revisar. "
                                 "Pide el comando concreto.")
    if base == "winget":
        problem = winget_problem(command)
        if problem:
            return ADMIN_FORBIDDEN, problem
        return ADMIN_NORMAL, ""
    if base in WIN_CRITICAL_TOOLS:
        return ADMIN_CRITICAL, f"{WIN_CRITICAL_TOOLS[base]}.{CRITICAL_NOTE}"
    if base == "net" and verb in WIN_ACCOUNT_VERBS:
        return ADMIN_CRITICAL, f"Toca las cuentas o quién puede ser administrador.{CRITICAL_NOTE}"
    if base in ("vssadmin", "wbadmin") and "delete" in words:
        return ADMIN_CRITICAL, f"Borra copias de seguridad del sistema.{CRITICAL_NOTE}"
    if any(_win_inside(path, WIN_ACCOUNT_FILES) for path in paths):
        return ADMIN_CRITICAL, f"Toca las cuentas de usuario.{CRITICAL_NOTE}"
    recursive = any(arg in ("/s", "-r", "-rf", "-recurse") for arg in args)
    if base in ("del", "erase", "rd", "rmdir", "rm") and paths:
        if recursive and any(_win_inside(path, WIN_PROTECTED) and path in WIN_PROTECTED for path in paths):
            return ADMIN_FORBIDDEN, "No lo hago: borraría una carpeta entera del sistema."
    if base in ("del", "erase", "rd", "rmdir", "rm"):
        return ADMIN_WARN, ADMIN_DELETE
    if base == "sc" and verb in ("stop", "config", "disable", "delete") \
            and any(arg in WIN_SECURITY for arg in words[1:]):
        return ADMIN_WARN, "Apaga una protección de seguridad del equipo."
    if base == "netsh" and ("off" in args or "disable" in args):
        return ADMIN_WARN, "Deja el equipo sin cortafuegos."
    if any(_win_inside(path, WIN_SYSTEM) for path in paths) and base not in ("winget", "choco", "scoop", "msiexec"):
        return ADMIN_WARN, "Cambia archivos del sistema de Windows."
    return ADMIN_NORMAL, ""


def admin_level(command):
    """(nivel, motivo) de una orden con sudo, dada como lista de argumentos.

    El motivo es una frase para el usuario: qué implica (aviso) o por qué no
    se hace (prohibido)."""
    if (not isinstance(command, list) or not command
            or not all(isinstance(arg, str) and arg and "\0" not in arg for arg in command)):
        return ADMIN_FORBIDDEN, "La orden no es una lista de argumentos válida."
    if sistema.WINDOWS:
        return admin_level_windows(command)
    program = command[0].rsplit("/", 1)[-1]
    args = command[1:]
    if "=" in command[0] or not re.fullmatch(r"[A-Za-z0-9_.+-]+", program):
        return ADMIN_FORBIDDEN, "El programa no tiene un nombre válido."
    lower = [arg.lower() for arg in args]
    words = [arg for arg in lower if not arg.startswith("-")]   # «--now disable ufw» -> disable, ufw
    verb = words[0] if words else ""
    paths = [p for p in (_clean_path(arg.split("=", 1)[-1]) for arg in args) if p]
    base = re.sub(r"[0-9.]+$", "", program)   # python3.13 -> python
    if program in ADMIN_WRAPPERS or base in ADMIN_WRAPPERS:
        return ADMIN_FORBIDDEN, ("Ejecutaría otra orden o código que no se puede revisar. "
                                 "Pide el comando concreto.")
    key = program.split(".", 1)[0] if program.startswith("mkfs") else program
    if any(_inside(path, ACCOUNT_FILES) for path in paths):
        return ADMIN_CRITICAL, f"Toca las cuentas, las contraseñas o quién puede usar sudo.{CRITICAL_NOTE}"
    recursive = any(arg in ("-r", "-R", "-rf", "-fr", "-Rf", "-fR", "--recursive") for arg in args) \
        or any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*", arg) for arg in args)
    if program in ("rm", "rmdir", "shred") \
            and ("--no-preserve-root" in args or any(p in PROTECTED_ROOTS for p in paths)):
        return ADMIN_FORBIDDEN, "No lo hago: borraría una carpeta entera del sistema."
    if program in ("chmod", "chown", "chgrp", "setfacl", "chattr") and recursive \
            and any(p in PROTECTED_ROOTS for p in paths):
        return ADMIN_FORBIDDEN, "No lo hago: cambiaría los permisos de una carpeta entera del sistema."
    homes = [p for p in paths if re.fullmatch(r"/home/[^/]+", p)]
    if program in ("rm", "rmdir") and homes:
        return ADMIN_FORBIDDEN, "No lo hago: borraría una carpeta personal entera."
    if program in ("mv", "cp") and any(p in PROTECTED_ROOTS for p in paths):
        return ADMIN_FORBIDDEN, "No lo hago: movería o pisaría una carpeta entera del sistema."
    # Lo crítico, después de lo prohibido: «shred /» sigue sin hacerse.
    if key in ADMIN_CRITICAL_TOOLS:
        return ADMIN_CRITICAL, f"{ADMIN_CRITICAL_TOOLS[key]}.{CRITICAL_NOTE}"
    if program == "dd" and any(arg.startswith("of=/dev/") for arg in args):
        return ADMIN_CRITICAL, f"Escribe directamente en el disco: {DISK_LOSS.lower()}.{CRITICAL_NOTE}"
    # Aviso: se puede deshacer, pero baja la seguridad o toca el sistema.
    if program == "sysctl":
        changes = [arg for arg in args if "=" in arg]
        for change in changes:
            name = change.split("=", 1)[0].strip()
            if name in SECURITY_SYSCTL:
                return ADMIN_WARN, (f"Esto {SECURITY_SYSCTL[name]} hasta que reinicies. "
                                    "Baja la seguridad del equipo mientras tanto.")
        if changes or "-w" in args or "-p" in args or "--load" in args or "--system" in args:
            return ADMIN_WARN, "Cambia un ajuste del núcleo hasta que reinicies."
        return ADMIN_NORMAL, ""
    if program == "ufw" and verb in ("disable", "reset"):
        return ADMIN_WARN, "Deja el equipo sin cortafuegos."
    if program in ("iptables", "ip6tables", "nft"):
        return ADMIN_WARN, "Cambia las reglas del cortafuegos; puede dejar el equipo sin protección."
    if program == "setenforce":
        return ADMIN_WARN, "Desactiva una protección de seguridad del sistema (SELinux)."
    if program == "systemctl" and verb in ("stop", "disable", "mask", "kill") \
            and any(arg.removesuffix(".service") in SECURITY_UNITS for arg in words[1:]):
        return ADMIN_WARN, "Apaga una protección de seguridad del equipo."
    if program == "systemctl" and verb in ("reboot", "poweroff", "halt", "kexec", "soft-reboot"):
        return ADMIN_WARN, "Apaga o reinicia el equipo: se cierra todo lo que tengas abierto."
    if program in ("reboot", "poweroff", "shutdown", "halt"):
        return ADMIN_WARN, "Apaga o reinicia el equipo: se cierra todo lo que tengas abierto."
    if program == "pacman" and any(re.fullmatch(r"-R\w*", arg) and arg.count("d") >= 2 for arg in args):
        return ADMIN_WARN, "Quita paquetes sin mirar qué depende de ellos; algún programa puede dejar de funcionar."
    if program == "pacman" and any(re.fullmatch(r"-U\w*", arg) for arg in args) \
            and any(re.match(r"https?://", arg) for arg in args):
        return ADMIN_WARN, "Instala un paquete descargado de internet, no de los repositorios."
    if program in ("mkinitcpio", "grub-mkconfig"):
        return ADMIN_WARN, "Regenera archivos del arranque; si sale mal, el equipo puede no arrancar."
    if program in ("insmod", "rmmod"):
        return ADMIN_WARN, "Carga o quita un módulo del núcleo."
    writes = program in ("chmod", "chown", "chgrp", "setfacl", "chattr", "mkdir", "cp", "mv", "ln", "install",
                         "touch", "tee", "rm", "rmdir")
    if program in ("chmod", "chown", "chgrp", "setfacl", "chattr") and recursive and homes:
        return ADMIN_WARN, "Cambia los permisos de toda una carpeta personal."
    if writes and any(_inside(p, SYSTEM_DIRS) for p in paths):
        return ADMIN_WARN, ("Cambia archivos o permisos del sistema; si sale mal, algún programa "
                            "o el arranque pueden fallar.")
    if program in ("rm", "rmdir", "unlink"):
        return ADMIN_WARN, ADMIN_DELETE
    if program not in ADMIN_COMMON:
        return ADMIN_WARN, "Torvis no conoce este programa: revisa bien el comando antes de poner la contraseña."
    return ADMIN_NORMAL, ""


def critical(tool, data):
    """Si la llamada es de las que solo valen con un clic del usuario en la
    ventana: ni por voz, ni en el modo sin preguntas."""
    return tool == ADMIN_TOOL and isinstance(data, dict) and admin_level(data.get("comando"))[0] == ADMIN_CRITICAL
