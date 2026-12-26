"""Los programas hechos como una web (Discord, Obsidian…), abiertos de forma que enseñen sus botones.

Solo los enseñan si arrancan con una variable y una opción (apps_linux.py). Cuando los abre Torvis las
pone él; para cuando los abre el usuario, aquí se prepara su entrada del menú: una copia en su carpeta,
que el escritorio usa en vez de la original. La original no se toca, y undo() borra las copias.

Quedan fuera los navegadores (Torvis los usa con su extensión), los editores de la familia de VS Code
(con la opción cambian de modo), lo que ya tenga una entrada propia del usuario y lo que no se reconozca
con seguridad: añadir la opción a un programa que no la entiende podría impedir que se abra.
"""
import os
import re
import shutil
from pathlib import Path

from . import sistema
from .discovery import DESKTOP_ID, application_dirs

SETTING = "desktop.botones_web"
VARIABLE, OPTION = "ACCESSIBILITY_ENABLED=1", "--force-renderer-accessibility"
MARKER = "# Copia de Torvis para ver los botones de este programa. Se quita en Ajustes, Personal."
EDITORS = {"code", "code-oss", "code-insiders", "code-url-handler", "codium", "vscodium", "cursor", "windsurf",
           "antigravity"}
ENGINE, OTHER_ENGINE = "chrome_100_percent.pak", "libcef.so"      # el de Electron; con el otro no está probado
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\S+')
ELECTRON = re.compile(rb"(?:^|[\s/])electron\d*(?=[\s\"'])", re.M)
SCRIPT_LIMIT = 8192
DEPTH = 4               # carpetas que se miran dentro de un Flatpak


def _engine(folder):
    return (folder / ENGINE).is_file() and not (folder / OTHER_ENGINE).exists()


def _inside(root, depth=DEPTH):
    """Si alguna carpeta de un Flatpak lleva el navegador dentro."""
    for folder, names, files in os.walk(root):
        if ENGINE in files:
            return OTHER_ENGINE not in files
        if len(Path(folder).relative_to(root).parts) >= depth:
            names.clear()
    return False


def _web_program(word):
    found = shutil.which(word)
    if not found:
        return False
    real = Path(os.path.realpath(found))
    if {Path(word).name.lower(), real.name.lower()} & EDITORS:
        return False
    if re.fullmatch(r"electron\d*", Path(word).name) or _engine(real.parent):
        return True
    # Discord se descarga a sí mismo en la carpeta de ajustes del usuario.
    if real.name.lower().startswith("discord"):
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / real.name.lower()
        return any(_engine(folder) for folder in base.glob("app-*"))
    try:
        with real.open("rb") as file:
            text = file.read(SCRIPT_LIMIT)
    except OSError:
        return False
    # Un guion que llama al Electron del sistema y le pasa lo que recibe.
    return text.startswith(b"#!") and b'"$@"' in text and ELECTRON.search(text) is not None


def _flatpak(ident, roots=None):
    roots = roots or (Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "flatpak",
                      Path("/var/lib/flatpak"))
    return any(_inside(root / "app" / ident / "current/active/files") for root in roots)


def command(line):
    """La orden de una entrada, con lo que hace falta; None si no es un programa de estos."""
    tokens = [(t.group().strip('"'), t.start(), t.end()) for t in TOKEN.finditer(line)]
    start = 0
    if tokens and Path(tokens[0][0]).name == "env":
        start = 1
        while start < len(tokens) and re.match(r"[A-Za-z_]\w*=", tokens[start][0]):
            start += 1
    if start >= len(tokens):
        return None
    word, begin, end = tokens[start]
    if Path(word).name == "flatpak":
        if start + 1 >= len(tokens) or tokens[start + 1][0] != "run":
            return None
        app = next((t for t in tokens[start + 2:] if not t[0].startswith("-")), None)
        if not app or not re.fullmatch(r"[\w.-]+", app[0]) or \
                app[0].rsplit(".", 1)[-1].lower() in EDITORS or not _flatpak(app[0]):
            return None
        run, end = tokens[start + 1][2], app[2]
        line = line[:end] + ("" if OPTION in line else f" {OPTION}") + line[end:]
        return line if VARIABLE in line else f"{line[:run]} --env={VARIABLE}{line[run:]}"
    if not _web_program(word):
        return None
    line = line[:end] + ("" if OPTION in line else f" {OPTION}") + line[end:]
    return line if VARIABLE in line else f"{line[:begin]}{'' if start else 'env '}{VARIABLE} {line[begin:]}"


def _copy(text):
    """El nombre del programa y la entrada con sus órdenes cambiadas, o None si no toca."""
    group, fields, lines, changed = "", {}, [], False
    for line in text.splitlines():
        key, equal, value = line.partition("=")
        if line.startswith("["):
            group = line.strip()
        elif equal and group == "[Desktop Entry]":
            fields.setdefault(key.strip(), value.strip())
        if equal and key.strip() == "Exec" and (new := command(value.strip())):
            line, changed = f"Exec={new}", True
        elif equal and key.strip() == "DBusActivatable":
            line = "DBusActivatable=false"      # así se abre con esta orden y no por su servicio
        lines.append(line)
    hidden = "true" in (fields.get("Hidden"), fields.get("NoDisplay"))
    if not changed or hidden or fields.get("Type") != "Application" or \
            "WebBrowser" in fields.get("Categories", "").split(";"):
        return None
    return fields.get("Name", ""), "\n".join([MARKER, *lines]) + "\n"


def ours(path):
    try:
        with path.open(encoding="utf-8", errors="replace") as file:
            return not path.is_symlink() and file.readline().rstrip("\n") == MARKER
    except OSError:
        return False


def wanted():
    """Las copias que tocan: {archivo: (nombre, texto)}."""
    own, *others = application_dirs()
    found, seen = {}, set()
    for root in others:
        for path in sorted(root.glob("*.desktop")) if root.is_dir() else ():
            if path.name in seen or not DESKTOP_ID.fullmatch(path.name) or path.parent == own:
                continue
            seen.add(path.name)
            target = own / path.name
            if (target.exists() or target.is_symlink()) and not ours(target):
                continue        # la puso el usuario: manda la suya
            try:
                copy = _copy(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError):
                continue
            if copy:
                found[target] = copy
    return found


def sync():
    """Pone al día las copias: las de programas nuevos, cambiados o desinstalados. Devuelve los nombres nuevos."""
    if sistema.WINDOWS:
        return []
    own, copies, added = application_dirs()[0], wanted(), []
    for path in own.glob("*.desktop"):
        if path not in copies and ours(path):
            path.unlink(missing_ok=True)
    for path, (name, text) in copies.items():
        new = not path.exists()
        if new or path.read_text(encoding="utf-8", errors="replace") != text:
            own.mkdir(parents=True, exist_ok=True)
            draft = path.with_name(f".{path.name}.torvis")
            draft.write_text(text, encoding="utf-8")
            os.replace(draft, path)
        if new and name:
            added.append(name)
    return added


def undo():
    """Quita las copias: el menú vuelve a usar las entradas originales."""
    if not sistema.WINDOWS:
        for path in application_dirs()[0].glob("*.desktop"):
            if ours(path):
                path.unlink(missing_ok=True)


def apply(on):
    """Según el ajuste. Nunca impide guardar ni arrancar."""
    try:
        return sync() if on else undo() or []
    except OSError:
        return []


def notice(names):
    """Lo que se dice una vez a quien ya usaba Torvis: qué cambió en su menú y dónde se apaga."""
    shown = names[0] if len(names) == 1 else ", ".join(names[:3][:-1]) + " y " + names[:3][-1]
    if len(names) > 3:
        shown = ", ".join(names[:3]) + " y otros"
    return (f"Desde ahora, {shown} se {'abre' if len(names) == 1 else 'abren'} de forma que pueda ver sus botones y "
            "manejarlos más rápido. Lo notarás la próxima vez que los abras, y se puede quitar en Ajustes, Personal.")
