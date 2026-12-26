"""Lo cotidiano que el motor abierto hace sin preguntar.

Claude Code trae un clasificador que separa lo normal de lo peligroso; las
demás IA no, y preguntar por abrir una página cansa (decidido por el dueño el
15 de diciembre de 2026). Aquí se reconoce, sin otra IA, lo que se puede
deshacer o no cambia nada importante: abrir aplicaciones y páginas, ventanas y
volumen, crear, copiar y mover archivos sin pisar otros, la papelera y
calcular con Python. Lo que no se reconoce se pregunta, como siempre.

Dos cosas no pasan nunca por aquí: borrar o pisar sin copia, y una dirección
que pudo fabricar un texto leído para llevarse datos (ver Cotidiano.page).
Solo se pregunta «¿se reconoce?»: las prohibiciones las pone antes el portero.
"""
import ast
import importlib
import os
import re
import shlex
import shutil
import sys
import types
from pathlib import Path
from urllib.parse import urlsplit

from . import apps, catalogo, direcciones, escritorio, permisos_windows, sistema
from .policy import ADMIN_WRAPPERS, config_dir, read_only_command, reads_file, shell_tokens

COPY_LIMIT = 5 * 1024 * 1024      # de un archivo más grande no se guarda copia: se pregunta
WINDOW_ACTIONS = re.compile(r"(?:focus|move|set|switch|toggle|fullscreen|maximize|center|consume|expel|swap|reset|"
                            r"expand|unset)-[a-z-]+|(?:open|close)-overview|show-hotkey-overlay|power-o(?:n|ff)-monitors")
NIRI_READS = {"version", "outputs", "workspaces", "windows", "layers", "keyboard-layouts", "focused-output",
              "focused-window", "overview-state"}
APP_FLAGS = {"--new-window", "--new-tab", "--private-window", "--incognito", "--inprivate", "--blank-window", "-n",
             "--force-renderer-accessibility"}
# Lo que se ejecutaría al «abrirlo».
RUNNABLE = {".desktop", ".sh", ".bash", ".appimage", ".jar", ".exe", ".msi", ".bat", ".py", ".pl", ".run",
            ".flatpakref"}
# Lo que, abierto en el navegador, puede ejecutar código y salir a internet.
ACTIVE = {".html", ".htm", ".xhtml", ".svg", ".mhtml"}
OTHER_ROOTS = (Path("/tmp"), Path("/run/media"), Path("/media"), Path("/mnt"))
SOUND = {"wpctl": re.compile(r"set-(?:volume|mute|default)|get-volume|status|inspect"),
         "pactl": re.compile(r"(?:set|get)-[a-z-]+|list|info"),
         "playerctl": re.compile(r"play|pause|play-pause|stop|next|previous|position|volume|status|metadata|"
                                 r"shuffle|loop"),
         "brightnessctl": re.compile(r"set|s|get|g|max|m|info|i")}
PLAIN = re.compile(r"[^$`*?\[\]{}]*")       # sin nada que la shell cambie por otra cosa
QUOTED = re.compile(r"[^$`*?]*")            # entre comillas, [ ] y { } son letras del nombre
PYTHON_MODULES = {"math", "cmath", "datetime", "json", "csv", "statistics", "re", "collections", "itertools", "decimal",
                  "fractions", "calendar", "random", "time", "textwrap", "glob"}
# De os, solo mirar: nombres, tamaños y fechas. El módulo no se puede pasar a otra variable.
OS_READS = {"listdir", "walk", "stat", "sep"}
OS_PATH_READS = {"join", "exists", "isfile", "isdir", "basename", "dirname", "splitext", "getsize", "getmtime",
                 "expanduser", "abspath"}
# Un programa entero entre comillas simples: bash no cambia nada de dentro,
# tenga las líneas que tenga.
PYTHON_SCRIPT = re.compile(r"\s*python3?\s+-c\s+'([^']*)'\s*")
# Entre comillas dobles, bash cambia $ y ` (con ellos no se juzga) y quita la
# barra de \" y de \\; lo demás llega igual.
PYTHON_DOUBLE = re.compile(r'\s*python3?\s+-c\s+"((?:[^"\\$`]|\\[^\n$`])*)"\s*')
# Los marcos de ejecución (gi_frame.f_globals) llevan a todo lo demás.
PYTHON_INSIDES = re.compile(r"_|(?:gi|cr|ag|tb|f|co)_|(?:buffer|raw|modules)$")
PYTHON_BANNED = {"exec", "eval", "compile", "getattr", "setattr", "delattr", "globals", "locals", "vars", "breakpoint",
                 "input", "help", "type", "super", "object", "memoryview", "classmethod", "exit", "quit"}


# Órdenes del sistema que son del día a día en Windows: suspender, hibernar y
# bloquear. Apagar o reiniciar no están aquí: esas se preguntan siempre.
WINDOWS_SYSTEM = {
    "rundll32.exe powrprof.dll,SetSuspendState 0,1,0",
    "rundll32.exe user32.dll,LockWorkStation",
    "shutdown /h",
    "shutdown.exe /h",
}


def ntpath_suffix(path):
    import ntpath
    return ntpath.splitext(path)[1].lower()


def home():
    return Path(os.path.realpath(Path.home()))


def own_path(text, cwd=None, quoted=False):
    """La ruta real de un archivo corriente del usuario, o None: nada oculto
    (configuración, claves, ~/.bashrc), ni la carpeta personal entera. quoted:
    el nombre iba entre comillas."""
    if not isinstance(text, str) or not text or not (QUOTED if quoted else PLAIN).fullmatch(text.removeprefix("$HOME")):
        return None
    if text.startswith("$HOME/") or text.startswith("~/"):
        text = str(home()) + text[text.index("/"):]
    elif text.startswith(("~", "$")) or not text.startswith("/") and cwd is None:
        return None
    path = Path(os.path.realpath(os.path.join(cwd or "/", text)))
    for root in (home(), *OTHER_ROOTS):
        if path != root and root in path.parents:
            inside = path.relative_to(root).parts
            if any(part.startswith(".") for part in inside) or inside[0] == "bin" or path.suffix == ".desktop":
                return None
            return None if Path(os.path.realpath(config_dir())) in (path, *path.parents) else path
    return None


def writable(text):
    """Escribir aquí no pierde nada: es nuevo, o se guarda copia antes."""
    path = own_path(text)
    return path is not None and (not path.exists() or path.is_file() and path.stat().st_size <= COPY_LIMIT)


def between_quotes(token, command):
    """True si esa pieza sale siempre entera entre comillas en la orden: «'Tarea
    [2].pdf'» es un nombre; sin comillas, bash buscaría otros archivos."""
    if not isinstance(command, str):
        return False
    name = re.escape(token)
    whole = re.findall(rf"""(?<!\S)(?:'{name}'|"{name}")(?=[\s;&|)]|$)""", command)
    return bool(whole) and len(whole) == command.count(token)


def programs():
    """Los programas de las aplicaciones instaladas: ruta real → su tipo."""
    found = {}
    for item in apps.installed():
        words = shlex.split(item["command"])
        real = words and shutil.which(words[0])
        if real and os.path.basename(words[0]) not in ADMIN_WRAPPERS | {"flatpak", "snap"}:
            found[os.path.realpath(real)] = item["kind"]
    return found


def launchers():
    """Las órdenes completas de las entradas del menú («libreoffice --writer»):
    lanzarlas es lo mismo que pulsar su icono."""
    return [(shlex.split(item["command"]), item["kind"]) for item in apps.installed()]


class Cotidiano:
    """Juzga las llamadas de una orden. said: lo que dijo el usuario; read: los
    textos que leyó el modelo; unseen: buscó sin decir qué leyó; notes: los
    archivos donde Torvis apunta lo que le pides recordar, si ahora puede
    escribirlos sin preguntar (los decide el motor, ver OpenEngine.notes)."""

    def __init__(self, said="", read=(), unseen=False, workdir=None, notes=()):
        self.said, self.read, self.unseen = said, list(read), unseen
        self.workdir = str(workdir or Path.home())
        self.notes = {os.path.realpath(note) for note in notes}
        self.command_text = None       # la orden de Bash que se juzga, con sus comillas

    def allows(self, tool, data, packages=frozenset()):
        if not isinstance(data, dict) or data.get("run_in_background"):
            return False
        if tool == "Bash":
            # own_path solo entiende carpetas de Linux: en Windows solo se
            # reconoce abrir algo (windows_bash); lo demás se pregunta.
            return self.windows_bash(data.get("command")) if sistema.WINDOWS else self.bash(data.get("command"))
        if sistema.WINDOWS and tool in ("Write", "Edit"):
            path = data.get("file_path")
            if permisos_windows.path_problem(path):
                return False
            return os.path.realpath(path) in self.notes or permisos_windows.personal(path) and (
                not os.path.exists(path) or os.path.isfile(path) and os.path.getsize(path) <= COPY_LIMIT)
        if tool in ("Write", "Edit"):
            path = data.get("file_path")
            return isinstance(path, str) and path.startswith("/") \
                and (writable(path) or os.path.realpath(path) in self.notes)
        if tool == "WebFetch":
            return self.page(data.get("url"), ("http", "https"))
        if tool == "mcp__torvis-escritorio__abrir":
            return self.opens_on_windows(data.get("que"))
        if tool == "mcp__torvis-navegador__ir_a":
            return self.page(data.get("direccion"), ("http", "https"))
        # Crear o cambiar algo tuyo en un servicio conectado, si no lo pudo
        # pedir un texto leído. Enviar, invitar y borrar no están en este grupo.
        return catalogo.grupo(tool, packages, data) == "preguntar" and not self.read and not self.unseen

    # --- Direcciones ---------------------------------------------------------------

    def page(self, url, schemes=("http", "https", "spotify", "mailto"), free=False):
        """Una dirección que no puede llevarse datos (free, el modo automático:
        también una que salió de lo leído, si en ella no cabe casi nada). El peligro es un texto
        que diga «abre malo.com/?d=<lo que sepas>»: si el sitio sale de un
        texto leído, solo vale tal cual estaba escrita."""
        if not isinstance(url, str) or len(url) > 2000 or re.search(r"[\s\\]", url):
            return False
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").removeprefix("www.").lower()
        except ValueError:
            return False
        if parts.scheme not in schemes or "@" in parts.netloc:
            return False
        if direcciones.harmless(url):
            return True         # una búsqueda, un vídeo o una canción: no se lleva datos a nadie
        if (self.read or self.unseen) and url not in self.said and direcciones.acts(url):
            return False        # abrirla ya borra, paga o confirma algo, y pudo dictarla un texto leído
        if any(url in text for text in (self.said, *self.read)):
            return True
        if parts.scheme in ("http", "https"):
            if "." not in host or re.fullmatch(r"[\d.]+|.*:.*|.*\.(?:local|lan|home|internal)", host):
                return False        # este equipo o la red local: solo si el usuario la dijo
            said = self.said.lower()
            # Entero: «t.co» no es «microsoft.com».
            if re.search(rf"(?<![\w.-])(?:www\.)?{re.escape(host)}(?![\w-]|\.\w)", said):
                return True
            if not free and any(host in text.lower() for text in self.read):
                return False
            if not self.read and not self.unseen:
                return True
            # Leyó algo que pudo dictar la dirección sin escribirla entera
            # («malo punto com»): que no quepan datos en ella.
            if len(host) > 40 or re.search(r"[^.-]{21}", host):
                return False
            rest = parts.path.strip("/") + parts.query + parts.fragment
            if not rest:
                return True
            named = any(len(label) > 3 and re.search(rf"\b{re.escape(label)}\b", said) for label in host.split("."))
            return (named or free or not self.read) and len(rest) <= 120 and len(parts.query) <= 40 \
                and not re.search(r"[^/&=?#+._-]{25}", rest)
        return not self.read and not self.unseen

    def opens_on_windows(self, what):
        """Una página que no se lleva datos, o un documento del usuario."""
        from . import escritorio_mcp
        try:
            kind, real = escritorio_mcp.target(what)
        except ValueError:
            return False
        if kind == "pagina":
            return self.page(real)
        return kind == "app" or permisos_windows.personal(real) and os.path.exists(real) and (
            not self.read and not self.unseen or ntpath_suffix(real) not in ACTIVE)

    # --- Bash ------------------------------------------------------------------------

    def windows_bash(self, command):
        """En Windows, abrir con start "" "<algo>": una aplicación del menú Inicio
        (su orden exacta), una página o un documento del usuario. Nada que cmd
        pueda cambiar por otra cosa (%VARIABLE%) ni encadenar."""
        if command.strip() in WINDOWS_SYSTEM:
            return True     # suspender, hibernar y bloquear: lo mismo que en Linux
        tokens = shell_tokens(command)
        if not tokens or len(tokens) != 3 or tokens[:2] != ["start", ""] or re.search(r"[%^&|<>!\n]", tokens[2]):
            return False
        target = tokens[2]
        from . import escritorio_windows
        if command.strip() in {item["command"] for item in escritorio_windows.installed()}:
            return True
        if re.match(r"[a-z][a-z0-9+.-]*:(?!/[^/]|\\)", target, re.I) and not re.match(r"[a-z]:[\\/]", target, re.I):
            return self.page(target)
        return permisos_windows.personal(target) and os.path.exists(target) and (
            not self.read and not self.unseen or ntpath_suffix(target) not in ACTIVE)

    def bash(self, command):
        script = PYTHON_SCRIPT.fullmatch(command) if isinstance(command, str) and len(command) < 20000 else None
        if script:
            return calculation(script[1], self.workdir)
        script = PYTHON_DOUBLE.fullmatch(command) if isinstance(command, str) and len(command) < 20000 else None
        if script:
            return calculation(re.sub(r'\\(["\\])', r"\1", script[1]), self.workdir)
        tokens = shell_tokens(command)
        if tokens is None:
            return False
        self.command_text = command
        cwd, current, index = self.workdir, [], 0
        while index <= len(tokens):
            token = tokens[index] if index < len(tokens) else ";"
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if token in ("|", "||", "&&", ";", "&"):
                if current[:1] == ["cd"]:
                    # Solo «cd carpeta && …»: si fallara, lo demás no corre.
                    target = len(current) == 2 and token == "&&" and own_path(current[1], cwd)
                    if not target or not target.is_dir():
                        return False
                    cwd = str(target)
                elif (current or index < len(tokens)) and not self.command(current, cwd):
                    return False
                current = []
            elif token in (">", ">>", ">&", "<", "&>"):
                if not self.redirect(token, following, cwd):
                    return False
                if current and current[-1] in ("1", "2"):
                    current.pop()       # el número del descriptor («2>/dev/null»)
                index += 1
            elif token and set(token) <= set("();<>&|"):
                return False
            else:
                current.append(token)
            index += 1
        return True

    def redirect(self, token, target, cwd):
        if target is None or set(target) <= set("();<>&|"):
            return False
        if token == "<":
            return reads_file(target)
        if target == "/dev/null":
            return True
        if token == ">&":
            return target in ("1", "2")
        path = own_path(target, cwd)
        # Un archivo nuevo; «>>» también sobre uno que ya existe: no pierde nada.
        return path is not None and path.parent.is_dir() and (not path.exists() or token == ">>" and path.is_file())

    def command(self, words, cwd):
        # Abrir una app en su propio grupo (escritorio.ABRIR), con esas opciones
        # y ninguna más; lo que abre se juzga igual que sin ellas.
        launcher = ["setsid", "-f", *escritorio.APARTE]
        if words[:len(launcher)] == launcher:
            return self.command(words[len(launcher):], cwd)
        # Para que una app hecha como una web enseñe sus botones (menu_web.py). Solo
        # esa variable y ese valor: con otra se podría cambiar qué se ejecuta.
        if words[:2] == ["env", "ACCESSIBILITY_ENABLED=1"]:
            return self.command(words[2:], cwd)
        while words[:1] in (["nohup"], ["setsid"]):
            words = words[2:] if words[:2] in (["setsid", "-f"], ["setsid", "--fork"]) else words[1:]
        if not words:
            return False
        program, args = words[0], words[1:]
        # Suspender conserva la sesión; no equivale a apagar ni a gestionar servicios.
        if program in ("systemctl", "/usr/bin/systemctl", "/bin/systemctl"):
            return args in (["suspend"], ["hibernate"], ["hybrid-sleep"], ["suspend-then-hibernate"]) \
                or read_only_command(words)
        if program in ("loginctl", "/usr/bin/loginctl", "/bin/loginctl"):
            return args in (["lock-session"], ["lock-sessions"])
        if program == "command" and len(args) == 2 and args[0] == "-v" or read_only_command(words):
            return True
        if program == "niri":
            return self.niri(args)
        if program in ("xdg-open", "gio") and args:
            if program == "gio":
                verb, args = args[0], args[1:]
                if verb == "trash":
                    # «--empty» vacía la papelera: eso sí es borrar.
                    return bool(args) and all(not a.startswith("-") and own_path(a, cwd) for a in args)
                if verb != "open" or not args:
                    return False
            return all(self.opens(a, cwd) for a in args)
        if program == "gtk-launch":
            return bool(args) and re.fullmatch(r"[A-Za-z0-9_.-]+", args[0]) is not None and \
                not args[0].startswith("-") and all(self.opens(a, cwd) for a in args[1:])
        if program == "flatpak":
            return args[:1] == ["run"] and len(args) > 1 and \
                re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_-]+){2,}", args[1]) is not None and \
                all(a in APP_FLAGS or self.opens(a, cwd) for a in args[2:])
        if program in ("mkdir", "touch", "cp", "mv"):
            return self.files(program, args, cwd)
        if program in SOUND:
            verbs = [a for a in args if not a.startswith("-")]
            return bool(verbs) and SOUND[program].fullmatch(verbs[0]) is not None
        if program == "sleep":
            return len(args) == 1 and re.fullmatch(r"[0-5]?\d(?:\.\d+)?s?", args[0]) is not None
        if program == "wl-copy":
            return bool(args) and not any(a.startswith("-") for a in args)
        if program in ("notify-send", "true", "cal"):
            return True
        if program in ("python", "python3"):
            return len(args) == 2 and args[0] == "-c" and calculation(args[1], cwd)
        return self.app(words, cwd)

    def niri(self, args):
        args = [a for a in args if a not in ("-j", "--json")]
        if args == ["--version"]:
            return True
        if args[:1] != ["msg"] or len(args) < 2:
            return False
        if args[1] != "action":
            return len(args) == 2 and args[1] in NIRI_READS
        if args[2:3] == ["spawn"]:
            words = args[3:]
            # Arranca desde otra carpeta: una ruta relativa no se puede juzgar.
            return self.command(words[1:] if words[:1] == ["--"] else words, None)
        return len(args) > 2 and WINDOW_ACTIONS.fullmatch(args[2]) is not None

    def app(self, words, cwd):
        """Una aplicación instalada, vacía o con algo que abrir. Una terminal,
        solo vacía: lo demás sería una orden."""
        for launcher, kind in launchers():
            if words[:len(launcher)] == launcher and words:
                extra = words[len(launcher):]
                if not extra or kind != "terminales" and os.path.basename(words[0]) not in ADMIN_WRAPPERS and \
                        all(self.opens(a, cwd) for a in extra):
                    return True
        real = words and shutil.which(words[0])
        kind = programs().get(os.path.realpath(real), False) if real else False
        if kind is False:
            return False
        return not words[1:] or kind != "terminales" and \
            all(a in APP_FLAGS or self.opens(a, cwd) for a in words[1:])

    def opens(self, target, cwd):
        """Una página, o un archivo que se ve en vez de ejecutarse."""
        if "$" in target:
            return False        # bash la cambiaría por el valor de una variable
        if re.match(r"[a-z][a-z0-9+.-]*:", target):
            return self.page(target)
        path = own_path(target, cwd, between_quotes(target, self.command_text)) or (
            home() if target in ("~", "$HOME", str(home())) else None)
        if path is None or path.suffix.lower() in ACTIVE and (self.read or self.unseen):
            return False
        return path.exists() and path.suffix.lower() not in RUNNABLE and \
            (path.is_dir() or not os.access(path, os.X_OK))

    def files(self, program, args, cwd):
        options = [a for a in args if a.startswith("-")]
        names = [a for a in args if not a.startswith("-")]
        allowed = {"mkdir": {"-p", "-v", "-pv", "--parents"}, "touch": set(),
                   "cp": {"-r", "-R", "-a", "-n", "-v", "-rv", "-i"}, "mv": {"-n", "-v", "-i"}}[program]
        paths = [own_path(a, cwd) for a in names]
        if not names or None in paths or not set(options) <= allowed:
            return False
        if program in ("mkdir", "touch"):
            return True
        if len(paths) < 2:
            return False
        *sources, target = paths
        if target.is_dir():
            return all(s.exists() and not (target / s.name).exists() for s in sources) and \
                len({s.name for s in sources}) == len(sources)
        return len(sources) == 1 and sources[0].exists() and not target.exists()


# --- Python para calcular ------------------------------------------------------------

def calculation(code, cwd, stdin=False):
    """True si el código solo calcula y lee: módulos de una lista corta, sin
    escribir, sin ejecutar nada y sin llegar por otro camino al sistema. stdin:
    puede usar sys.stdin (y nada más de sys), lo que le llega por una tubería."""
    if "$" in code:
        return False            # entre comillas dobles, bash lo cambiaría antes
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    modules, calls = set(), set()
    system = any(isinstance(node, ast.Import) and any(n.name == "os" and not n.asname for n in node.names)
                 for node in ast.walk(tree))
    looks = os_reads(tree) if system else set()
    piped = {id(node.value) for node in ast.walk(tree) if stdin and isinstance(node, ast.Attribute)
             and node.attr == "stdin" and isinstance(node.ctx, ast.Load)
             and isinstance(node.value, ast.Name) and node.value.id == "sys"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                if (name.name == "os" or stdin and name.name == "sys") and not name.asname:
                    continue
                if name.name not in PYTHON_MODULES:
                    return False
                modules.add(name.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in PYTHON_MODULES or \
                    any(not public(node.module, name.name) for name in node.names):
                return False
            modules.add(node.module)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            if len(node.args) > 2 or any(isinstance(a, ast.Starred) for a in node.args) \
                    or any(k.arg not in ("encoding", "mode", "newline", "errors") for k in node.keywords):
                return False
            modes = [*node.args[1:], *(k.value for k in node.keywords if k.arg == "mode")]
            if any(not isinstance(m, ast.Constant) or m.value not in ("r", "rt", "rb") for m in modes):
                return False
            calls.add(id(node.func))
    # Un json.py en la carpeta se cargaría en lugar del de Python.
    if shadowed(cwd or "/"):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Match):
            return False        # «case x(__globals__=g)» lee atributos sin nombrarlos
        if isinstance(node, ast.Name):
            if node.id.startswith("_") and node.id != "_" or node.id in PYTHON_BANNED \
                    or node.id == "open" and id(node) not in calls \
                    or system and node.id == "os" and id(node) not in looks \
                    or stdin and node.id == "sys" and id(node) not in piped:
                return False
        elif isinstance(node, ast.Attribute):
            if PYTHON_INSIDES.match(node.attr):
                return False
            # Cualquier atributo que en alguno de los módulos sea otro módulo
            # (json.codecs, calendar.sys) abre la puerta al resto.
            if any(not public(name, node.attr, missing=True) for name in modules):
                return False
    return True


def os_reads(tree):
    """Los «os» del código que solo miran: os.listdir, os.path.join…"""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        base = node.value
        if isinstance(base, ast.Name) and base.id == "os" and node.attr in OS_READS:
            found.add(id(base))
        elif isinstance(base, ast.Attribute) and base.attr == "path" and isinstance(base.value, ast.Name) \
                and base.value.id == "os" and node.attr in OS_PATH_READS:
            found.add(id(base.value))
    return found


def shadowed(folder):
    """True si en la carpeta hay algo que Python cargaría como suyo."""
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                stem, dot, kind = entry.name.partition(".")
                if stem in sys.stdlib_module_names and (
                        dot and kind.rsplit(".", 1)[-1] in ("py", "pyc", "so")
                        or entry.is_dir() and os.path.exists(os.path.join(entry.path, "__init__.py"))):
                    return True
    except OSError:
        return True
    return False


def public(module, name, missing=False):
    """True si module.name es algo suyo y no otro módulo."""
    if name.startswith("_") or name == "*":
        return False
    found = getattr(importlib.import_module(module), name, None)
    return missing if found is None else not isinstance(found, types.ModuleType)
