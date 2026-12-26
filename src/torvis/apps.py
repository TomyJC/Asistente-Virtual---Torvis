"""Aplicaciones instaladas, por tipo, leídas de sus entradas .desktop.

Las categorías son las del estándar de freedesktop: no hace falta conocer
cada aplicación para saber que Spotifast es un reproductor o que Zen es un
navegador. Solo se leen archivos; nunca se ejecuta nada.
"""
import configparser
import os
import re
import shlex
import shutil

from . import menu_web, sistema
from .discovery import DESKTOP_ID, application_dirs

# Orden de prioridad: una app de varias categorías va al primer tipo que
# coincida. «Audio;Player» es un reproductor, aunque también sea AudioVideo.
KINDS = (
    ("reproductores", {"Player", "Music", "Audio", "Video", "AudioVideo", "TV"}),
    ("navegadores", {"WebBrowser"}),
    ("comunicacion", {"Chat", "InstantMessaging", "Email", "VideoConference", "Telephony"}),
    ("terminales", {"TerminalEmulator"}),
    ("archivos", {"FileManager"}),
    ("desarrollo", {"Development", "IDE", "TextEditor"}),
    ("oficina", {"Office", "WordProcessor", "Spreadsheet", "Presentation", "Viewer"}),
    ("graficos", {"Graphics", "Photography", "2DGraphics", "3DGraphics", "RasterGraphics"}),
    ("juegos", {"Game"}),
    ("sistema", {"System", "Settings", "Monitor", "Utility"}),
)
LABELS = {
    "reproductores": "Reproductores de música y vídeo", "navegadores": "Navegadores",
    "comunicacion": "Comunicación", "terminales": "Terminales", "archivos": "Archivos",
    "desarrollo": "Desarrollo y editores", "oficina": "Oficina y documentos", "graficos": "Gráficos",
    "juegos": "Juegos", "sistema": "Sistema y utilidades", "otras": "Otras",
}
FIELD_CODE = re.compile(r"%[fFuUdDnNickvm%]|@@[uf]?")   # @@u: reenvío de archivos de Flatpak
PROMPT_LIMIT = 3000   # va en cada orden: una lista corta, no un inventario


def kind_of(categories):
    if categories & {"Mixer", "Settings"}:
        return "sistema"   # un control de volumen no es un reproductor
    for kind, names in KINDS:
        if categories & names:
            return kind
    return "otras"


def command_of(exec_line):
    """«spotifast %u» → «spotifast». Sin los códigos de campo del estándar."""
    try:
        parts = [p for p in shlex.split(FIELD_CODE.sub("", exec_line or "")) if p]
    except ValueError:
        return ""
    # «env VAR=1 programa …»: lo que cuenta es el programa.
    if parts[:1] == ["env"]:
        parts = parts[1:]
        while parts and "=" in parts[0] and not parts[0].startswith("-"):
            parts = parts[1:]
    return shlex.join(parts)


def installed():
    """Lista de apps: id, nombre, tipo, orden para abrirla y enlaces que abre."""
    if sistema.WINDOWS:
        from . import escritorio_windows
        return escritorio_windows.installed()
    items, seen = [], set()
    for root in application_dirs():
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.desktop")):
            desktop_id = str(path.relative_to(root)).replace(os.sep, "-")
            if desktop_id in seen or not DESKTOP_ID.fullmatch(desktop_id):
                continue
            seen.add(desktop_id)   # la del usuario oculta la del sistema, se muestre o no
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try:
                parser.read_string(path.read_text(encoding="utf-8"))
                entry = parser["Desktop Entry"]
            except (OSError, UnicodeError, configparser.Error, KeyError):
                continue
            if entry.get("Type") != "Application" or "true" in (entry.get("Hidden"), entry.get("NoDisplay")):
                continue
            try_exec = entry.get("TryExec")
            if try_exec and not shutil.which(try_exec):
                continue
            name = entry.get("Name", "").strip()
            command = command_of(entry.get("Exec", ""))
            if not name or not command or any(c in name for c in "\n\r\x00"):
                continue
            # command_of quita las variables, pero sin esta la aplicación no enseña sus botones (menu_web.py):
            # va en la orden que lee la IA. Los permisos siguen mirando solo el programa.
            shown = command
            if menu_web.OPTION in command and menu_web.VARIABLE not in command:
                shown = f"env {menu_web.VARIABLE} {command}"
            categories = {c for c in entry.get("Categories", "").split(";") if c}
            schemes = sorted(m.split("/", 1)[1] for m in entry.get("MimeType", "").split(";")
                             if m.startswith("x-scheme-handler/"))
            items.append({"id": desktop_id, "name": name, "kind": kind_of(categories),
                          "command": command, "shown": shown, "schemes": schemes})
    return sorted(items, key=lambda item: item["name"].casefold())


def by_kind(items, kind):
    return [item for item in items if item["kind"] == kind]


def summary(items=None, limit=PROMPT_LIMIT):
    """Bloque para el prompt: las apps por tipo, con la orden para abrirlas."""
    items = installed() if items is None else items
    if not items:
        return ""
    lines = []
    for kind in [k for k, _ in KINDS] + ["otras"]:
        group = by_kind(items, kind)
        if not group:
            continue
        shown = []
        for item in group:
            schemes = item["schemes"][:3] + (["…"] if len(item["schemes"]) > 3 else [])
            extra = f", abre enlaces {', '.join(schemes)}" if schemes and kind != "navegadores" else ""
            # En Windows se abren por su nombre (escritorio_mcp.py): la ruta solo ocuparía sitio.
            order = item.get("shown") or item["command"]
            shown.append(item["name"] if sistema.WINDOWS else f"{item['name']} ({order}{extra})")
        lines.append(f"- {LABELS[kind]}: " + "; ".join(shown))
    text = "\n".join(lines)
    if len(text) > limit:
        more = "en el menú Inicio" if sistema.WINDOWS else "; búscalas en las entradas .desktop si hace falta"
        text = text[:limit].rsplit("\n", 1)[0] + f"\n- (hay más{' ' if sistema.WINDOWS else ''}{more})"
    return text
