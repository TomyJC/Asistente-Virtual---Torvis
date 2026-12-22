"""Lo que el portero comprueba de más en Windows.

Las reglas de policy.py nacieron en Linux. En Windows un mismo archivo tiene
muchos nombres (C:\\x, /c/x, \\\\?\\C:\\x, X.TXT, «x.txt.», x.txt::$DATA) y leer
\\\\equipo\\carpeta entrega la credencial del usuario a ese equipo. En vez de
entender todas las formas, aquí solo se acepta una y lo demás se rechaza.

Solo biblioteca estándar: lo usa el hook. Las comprobaciones de texto usan
ntpath, así que también se prueban en Linux.

El dueño decidió el 21 de diciembre de 2026 que en Windows nada se rechace
por precaución: lo que antes se rechazaba (administrador, la configuración de
Torvis, rutas raras o de red) se pregunta siempre, también en modo
automático. Solo se rechaza lo que aún no funciona en Windows.
"""
import ntpath
import os
import re

NT = os.name == "nt"     # comprobar en el disco solo en Windows
FILE_FIELDS = {"Read": "file_path", "Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path",
               "NotebookEdit": "notebook_path", "Glob": "path", "Grep": "path"}
# Conectores que todavía hablan solo con Linux.
UNAVAILABLE = ("mcp__torvis-pantalla__", "mcp__torvis-oido__", "mcp__torvis-admin__", "mcp__torvis-navegador__",
               "mcp__torvis-multimedia__")
DRIVE = re.compile(r"[A-Za-z]:[\\/]")
REMOTE = re.compile(r"\s*(?:[\\/]{2}[^\\/\s]|[\\/]\?\?[\\/])")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)\s*(?:\..*)?", re.I)
ELEVATE = re.compile(r"(?<![\w.-])(?:sudo|gsudo|runas|psexec(?:64)?)(?:\.exe)?(?![\w-])", re.I)
# Lo que se ejecuta al abrirlo, o lo lee un programa para ejecutarlo.
RUNNABLE = {".exe", ".com", ".scr", ".pif", ".cpl", ".msi", ".msp", ".msix", ".appx", ".appinstaller", ".bat", ".cmd",
            ".ps1", ".psm1", ".psd1", ".ps1xml", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".sct", ".lnk",
            ".url", ".reg", ".inf", ".dll", ".sys", ".jar", ".py", ".pyw", ".pth", ".sh", ".bash", ".library-ms",
            ".search-ms", ".settingcontent-ms", ".scf", ".theme", ".chm", ".application", ".gadget", ".msc", ".ws",
            ".xll", ".xlam", ".docm", ".dotm", ".xlsm", ".xltm", ".pptm", ".iso", ".vhd", ".vhdx", ".img", ".rdp"}


def path_problem(path):
    """Por qué no se acepta esta ruta, o None. Solo vale C:\\carpeta\\archivo."""
    if not isinstance(path, str) or "\0" in path:
        return "La ruta no es válida."
    if REMOTE.match(path):
        return ("Torvis no abre rutas de red (\\\\equipo\\carpeta) ni de dispositivos: al hacerlo, Windows entrega la "
                "credencial del usuario. Si es una carpeta suya, que le asigne una letra de unidad.")
    if not DRIVE.match(path):
        return "Usa la ruta completa de Windows, como C:\\Users\\usuario\\Documents\\notas.txt."
    for part in re.split(r"[\\/]", path[3:]):
        if part in ("", ".", ".."):
            continue
        if ":" in part or part[-1] in ". " or DEVICE.fullmatch(part):
            return "La ruta tiene un nombre que Windows interpreta de otra forma."
    return None


def unavailable(tool):
    """Por qué no se puede usar en Windows, o None."""
    if tool.startswith(UNAVAILABLE):
        return "Esta herramienta de Torvis todavía no funciona en Windows. Díselo al usuario."
    return None


def always_ask(tool, data):
    """Por qué se pregunta siempre, en cualquier modo, o None si siguen las reglas de siempre."""
    if tool == "Bash":
        command = data.get("command")
        if isinstance(command, str) and ELEVATE.search(command):
            return "Pide permisos de administrador."
        return None
    if tool in FILE_FIELDS:
        path = data.get(FILE_FIELDS[tool])
        if path is None and tool in ("Glob", "Grep"):
            why = None      # la carpeta de trabajo
        else:
            why = path_problem(path)
        if why is None and tool in ("Glob", "Grep"):
            pattern = data.get("pattern" if tool == "Glob" else "glob")
            if pattern is not None and (not isinstance(pattern, str) or REMOTE.match(pattern)):
                why = path_problem(pattern)
        return why
    if tool.startswith("mcp__") and any(REMOTE.match(text) for text in _texts(data)):
        return path_problem("\\\\x")
    return None


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def plain_bash(command, tokens):
    """Si en Windows una orden que solo mira puede pasar sin preguntar: nada
    que acabe siendo una ruta de red, ni siquiera a trozos («/$x/equipo»)."""
    # Entre comillas simples bash no cambia nada; con otras comillas de por
    # medio no se intenta saber dónde empiezan.
    outside = command if re.search(r"[\"\\]", command) else re.sub(r"'[^']*'", "", command)
    if re.search(r"[${]", outside):
        return False
    for token in tokens:
        if re.search(r"(?<![A-Za-z]{2}:)[\\/]{2}|[\\/]\?\?[\\/]", token) or "files0-from" in token:
            return False
        # awk puede armar la ruta por dentro; file -f la lee de una lista.
        if token in ("awk", "gawk", "mawk", "file"):
            return False
    return True


def real(path):
    """realpath, sin tocar el disco con una ruta que no pasa path_problem:
    resolver \\\\equipo\\carpeta ya conecta con ese equipo, y le entrega la credencial."""
    if not NT:
        return os.path.realpath(path)
    return os.path.realpath(path) if path_problem(path) is None else path


def inside(path, root):
    """Si path está dentro de root. Con el archivo delante, realpath deshace
    enlaces, mayúsculas y nombres cortos (PROGRA~1)."""
    def clean(value):
        value = ntpath.normcase(ntpath.normpath(real(value) if NT else value))
        return value.removeprefix("\\\\?\\")
    path, root = clean(path), clean(root)
    return path == root or path.startswith(root.rstrip("\\") + "\\")


def personal(path, home=None):
    """Un archivo corriente del usuario: en su carpeta, que no se ejecute y
    fuera de AppData (configuración, claves e inicio automático)."""
    if path_problem(path):
        return False
    home = home or os.path.expanduser("~")
    if not inside(path, home):
        return False
    real = os.path.realpath(path) if NT else path
    base = os.path.realpath(home) if NT else home
    parts = ntpath.normpath(real)[len(ntpath.normpath(base)):].strip("\\").lower().split("\\")
    if len(parts) < 2:
        return False        # la propia carpeta y lo suelto en ella (NTUSER.DAT, .bashrc)
    if parts[0] in ("appdata", "application data", "local settings", "start menu", "menú inicio"):
        return False
    if any(part.startswith(".") or "~" in part or part in ("windowspowershell", "powershell") for part in parts):
        return False
    return ntpath.splitext(parts[-1])[1] not in RUNNABLE
