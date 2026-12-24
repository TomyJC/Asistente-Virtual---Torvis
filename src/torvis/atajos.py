"""Atajos de teclado globales. En KDE Plasma y GNOME los pone Torvis; en Niri,
Hyprland y Sway van en su configuración, que es del usuario: Torvis no la toca,
da la línea ya escrita (line). En cualquier otro escritorio, solo la orden.

Solo se pone una combinación que esté libre, y no se cambia ninguno que ya
exista: el usuario lo pudo haber elegido en las Preferencias del sistema.
"""
import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path

from . import config, escritorio, sistema


@dataclass(frozen=True)
class Shortcut:
    id: str
    name: str
    name_en: str
    option: str
    keys: str               # «Super+Alt+T»; Super es la tecla Windows

    @property
    def shown(self):
        return show(self.keys)


SHORTCUTS = (
    Shortcut("ventana", "Abrir la ventana", "Open the window", "--interfaz", "Super+Alt+T"),
    Shortcut("pausa", "Pausar o reanudar la escucha", "Pause or resume listening", "--toggle-pause", "Super+Alt+Z"),
    Shortcut("callar", "Callar", "Stop talking", "--interrupt", "Super+Alt+X"),
    Shortcut("equipo", "Escuchar el equipo", "Listen to the computer", "--escuchar-equipo", "Super+Alt+A"),
)


NONE = "ninguno"
ORDER = ("Super", "Ctrl", "Alt", "Shift")
SPARE = tuple(f"Super+Alt+{letter}" for letter in "VJUNYHOPQSFECBDGIKLMRWTZXA")


def normal(text):
    """La combinación como se guarda, NONE, o None si no lo es. Una letra sola es la de antes: Super + Alt + letra."""
    text = str(text or "")
    if text.lower() == NONE:
        return NONE
    if re.fullmatch("[A-Za-z]", text):
        return f"Super+Alt+{text.upper()}"
    return text if re.fullmatch(config.SHORTCUT, text) else None


def split(keys):
    """«Ctrl+Alt+K» → ({"Ctrl", "Alt"}, "K")."""
    *mods, key = keys.split("+")
    return frozenset(mods), key


def names(keys, shift="Mayús", space="Espacio"):
    """Las teclas con el nombre que llevan escrito, en lista."""
    own = {"Super": "Windows" if sistema.WINDOWS else "Super", "Shift": shift, "Space": space}
    return [own.get(part, part) for part in keys.split("+")]


def show(keys):
    return " + ".join(names(keys))


def unsuitable(keys):
    """Por qué esa combinación molestaría, como clave de traducción; "" si está bien.
    Un atajo global se lo quita a todos los programas: Ctrl + C o F5 dejarían de funcionar en ellos."""
    mods, key = split(keys)
    function = re.fullmatch(r"F\d+", key) is not None
    if not mods - {"Shift"}:
        return "shortcuts.need_modifier"
    if len(mods) == 1 and not function and "Super" not in mods or keys == "Alt+F4":
        return "shortcuts.common"
    if function and mods == {"Ctrl", "Alt"} and not sistema.WINDOWS:
        return "shortcuts.common"       # cambia de consola en Linux
    return ""


def busy(keys, desktop=None, run=subprocess.run):
    """Si esa combinación ya la usa otro programa o el sistema."""
    if sistema.WINDOWS:
        from . import escritorio_windows
        return escritorio_windows.key_busy(keys)
    desk = backend(desktop, run)
    return desk is not None and not desk.free(replace(SHORTCUTS[0], keys=keys))


def active(values=None):
    """Los atajos de config.toml ([shortcuts]), sin los quitados. Uno repetido o que
    no se entiende usa el de serie: dos atajos nunca comparten teclas."""
    if values is None:
        values, _ = config.resolve(environ={}, load_secrets=False)
    out, used = [], set()
    for item in SHORTCUTS:
        keys = normal(values.get(f"shortcut_{item.id}"))
        if keys == NONE:
            continue
        if keys is None or keys in used:
            keys = next(x for x in (item.keys, *SPARE) if x not in used)
        used.add(keys)
        out.append(replace(item, keys=keys))
    return tuple(out)


def command(shortcut, python=None):
    return [python or sys.executable, "-m", "torvis", shortcut.option]


# --- Niri, Hyprland y Sway: la línea para su configuración ------------------------

def _short(shortcut):
    """La orden con el comando «torvis» si es el de esta copia: es más corta que la de command()."""
    from . import service  # service usa este módulo
    path = Path("/usr/bin/torvis") if service.packaged() else Path.home() / ".local" / "bin" / "torvis"
    ours = service.packaged() or path.is_symlink() and path.resolve().parent == Path(sys.executable).parent.resolve()
    return [str(path), shortcut.option] if ours and path.exists() else command(shortcut)


def _niri(item, words):
    title = json.dumps(f"Torvis: {item.name}", ensure_ascii=False)
    spawn = " ".join(json.dumps(word, ensure_ascii=False) for word in words)
    return f"{item.keys} hotkey-overlay-title={title} {{ spawn {spawn}; }}"


def _hyprland(item, words):
    """Desde la 0.55, en Lua."""
    keys = " + ".join(part.upper() for part in item.keys.split("+"))
    return f"hl.bind({json.dumps(keys)}, hl.dsp.exec_cmd({json.dumps(shlex.join(words), ensure_ascii=False)}))"


def _hyprland_old(item, words):
    mods, key = split(item.keys)
    return f"bind = {' '.join(mod.upper() for mod in ORDER if mod in mods)}, {key}, exec, {shlex.join(words)}"


def _sway(item, words):
    mods, key = split(item.keys)
    own = {"Super": "Mod4", "Ctrl": "Ctrl", "Alt": "Mod1", "Shift": "Shift"}
    return f"bindsym {'+'.join([*(own[mod] for mod in ORDER if mod in mods), _keysym(key)])} exec {shlex.join(words)}"


def _keysym(key):
    return key if re.fullmatch(r"F\d+", key) else key.lower()


# Escritorio → (carpeta, archivo principal, cómo empieza un atajo en él, quién escribe la línea).
FILES = {"niri": (("niri", "config.kdl", r"^\s*binds\s*\{", _niri),),
         "hyprland": (("hypr", "hyprland.lua", r"^\s*hl\.bind\(", _hyprland),
                      ("hypr", "hyprland.conf", r"^\s*bind[a-z]*\s*=", _hyprland_old)),
         "sway": (("sway", "config", r"^\s*bindsym\s", _sway),)}


def _config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _format(desktop):
    """Cómo se escriben aquí y en qué archivo; (None, None) si no hay dónde."""
    kinds = FILES.get(desktop.id)
    if not kinds:
        return None, None
    found = next((kind for kind in kinds if (_config_home() / kind[0] / kind[1]).is_file()), kinds[0])
    folder, name, starts, write = found
    main = _config_home() / folder / name
    text = _read(main)
    if re.search(starts, text, re.MULTILINE):
        return write, main
    # Muchos reparten la configuración: vale el archivo con más atajos de los que nombra el principal.
    others = islice(main.parent.rglob(f"*{main.suffix}" if main.suffix else "*"), 200)
    count = {path: len(re.findall(starts, _read(path), re.MULTILINE))
             for path in sorted(others) if path != main and path.stem in text}
    best = max(count, key=count.get, default=None)
    return write, best if best and count[best] else main


def _read(path):
    try:
        small = path.is_file() and path.stat().st_size < 1_000_000
        return path.read_text(encoding="utf-8", errors="replace") if small else ""
    except OSError:
        return ""


def by_hand(desktop=None):
    """Si aquí los atajos los pone el usuario: el escritorio, el archivo y linea(atajo), o None.
    Sin archivo, la línea es solo la orden."""
    desktop = desktop or escritorio.detect()
    if desktop is escritorio.WINDOWS or backend(desktop) is not None:
        return None
    write, path = _format(desktop)
    return {"escritorio": desktop.id, "archivo": _tilde(path) if path else "",
            "linea": lambda item: write(item, _short(item)) if write else shlex.join(_short(item))}


def _tilde(path):
    return "~/" + str(path.relative_to(Path.home())) if path.is_relative_to(Path.home()) else str(path)


def instructions(desktop=None):
    """Lo mismo, para la terminal."""
    hand = by_hand(desktop)
    if not hand:
        return []
    if not hand["archivo"]:
        head = "Asigna estas órdenes en los ajustes de teclado de tu escritorio:"
    elif hand["escritorio"] == "niri":
        head = f"Pega estas líneas dentro de «binds {{ }}», en {hand['archivo']}:"
    else:
        head = f"Pega estas líneas en {hand['archivo']}:"
    if hand["archivo"]:
        return [head, *(hand["linea"](item) for item in active())]
    return [head, *(f"{item.name}: {hand['linea'](item)}" for item in active())]


def _run(args, run):
    """La salida, o None si no se pudo."""
    try:
        done = run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


# --- KDE Plasma ------------------------------------------------------------------
# KGlobalAccel lanza las acciones de torvis.desktop (service.desktop_text), así
# que salen en Preferencias → Atajos con el nombre y el icono de Torvis.

COMPONENT = "torvis.desktop"
QT_MODIFIERS = {"Super": 0x10000000, "Ctrl": 0x04000000, "Alt": 0x08000000, "Shift": 0x02000000}
QT_F1 = 0x01000030


def qt_code(keys):
    """La combinación como el número de Qt, que es lo que guarda KDE."""
    mods, key = split(keys)
    code = 0x20 if key == "Space" else ord(key) if len(key) == 1 else QT_F1 + int(key[1:]) - 1
    return sum(QT_MODIFIERS[mod] for mod in mods) + code


# SetPresent + NoAutoloading: sin el segundo, KDE conserva el «sin tecla» que
# recuerde de otra vez y descarta lo que se le pide.
SET_FLAGS = "6"


class Kde:
    def __init__(self, run):
        self.run = run

    def call(self, method, *args, path="/kglobalaccel", interface="org.kde.KGlobalAccel"):
        return _run(["busctl", "--user", "call", "org.kde.kglobalaccel", path, interface, method, *args], self.run)

    def prepare(self):
        """KDE debe conocer ya las acciones del menú."""
        if shutil.which("kbuildsycoca6"):
            _run(["kbuildsycoca6"], self.run)

    def refresh(self):
        """KDE lee torvis.desktop una vez por sesión: si cambió, seguiría con las
        órdenes antiguas. Se registran de nuevo con las teclas que tuvieran."""
        self.prepare()
        keys = {item: self.keys(item) for item in SHORTCUTS}
        self.remove()
        for item, value in keys.items():
            if value:
                self.register(item, value)

    def existing(self):
        return {item.id for item in SHORTCUTS if self.keys(item)}

    def keys(self, item):
        """Sus teclas como las escribe busctl («1 4 402653274 0 0 0»), en lista."""
        reply = self.call("shortcutKeys", "as", "4", COMPONENT, item.id, "", "") or ""
        words = reply.removeprefix("a(ai) ").split()
        return words if words and words[0] != "0" else []

    def free(self, item):
        return self.call("globalShortcutAvailable", "(ai)s", "4", self.key(item), "0", "0", "0",
                         COMPONENT) == "b true"

    def add(self, item):
        return self.register(item, ["1", "4", self.key(item), "0", "0", "0"])

    def register(self, item, keys):
        action = ("4", COMPONENT, item.id, "Torvis", item.name)
        self.call("doRegister", "as", *action)
        reply = self.call("setShortcutKeys", "asa(ai)u", *action, *keys, SET_FLAGS)
        return bool(reply) and reply.split()[1:] == keys

    def remove(self):
        for item in SHORTCUTS:
            self.call("unregister", "ss", COMPONENT, item.id)
        self.call("cleanUp", path="/component/torvis_desktop", interface="org.kde.kglobalaccel.Component")

    @staticmethod
    def key(item):
        return str(qt_code(item.keys))


# --- GNOME -----------------------------------------------------------------------

MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA + ".custom-keybinding"
FOLDER = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
SCHEMAS = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
           "org.gnome.mutter.wayland.keybindings", MEDIA)
MODIFIERS = {"primary": "ctrl", "control": "ctrl", "ctrl": "ctrl", "super": "super", "mod4": "super",
             "alt": "alt", "mod1": "alt", "shift": "shift"}


def accelerator(text):
    """«<Alt><Super>z» en una forma comparable, o None si no es una tecla."""
    mods = set()
    while text.startswith("<") and ">" in text:
        name, text = text[1:].split(">", 1)
        mods.add(MODIFIERS.get(name.lower(), name.lower()))
    return (frozenset(mods), text.lower()) if text else None


def gnome_keys(keys):
    mods, key = split(keys)
    written = {"Super": "<Super>", "Ctrl": "<Control>", "Alt": "<Alt>", "Shift": "<Shift>"}
    return "".join(written[mod] for mod in ORDER if mod in mods) + (key if key[1:].isdigit() else key.lower())


def _value(text):
    try:
        return ast.literal_eval((text or "").removeprefix("@as "))
    except (ValueError, SyntaxError):
        return None


class Gnome:
    def __init__(self, run):
        self.run = run
        self.used = None

    def gsettings(self, *args):
        return _run(["gsettings", *args], self.run)

    def prepare(self):
        pass

    def refresh(self):
        """La orden de cada uno, por si Torvis cambió de sitio."""
        paths = self.paths() or []
        for item in SHORTCUTS:
            if self.path(item) in paths:
                self.gsettings("set", f"{CUSTOM}:{self.path(item)}", "command", repr(shlex.join(command(item))))

    def paths(self):
        """Los atajos personalizados que hay, o None si no se pueden leer."""
        value = _value(self.gsettings("get", MEDIA, "custom-keybindings"))
        return value if isinstance(value, list) else None

    @staticmethod
    def path(item):
        return f"{FOLDER}torvis-{item.id}/"

    def existing(self):
        paths = self.paths() or []
        return {item.id for item in SHORTCUTS if self.path(item) in paths}

    def free(self, item):
        if self.used is None:
            self.used = set()
            for schema in SCHEMAS:
                for line in (self.gsettings("list-recursively", schema) or "").splitlines():
                    value = _value(line.split(" ", 2)[-1])
                    for key in value if isinstance(value, list) else [value]:
                        if isinstance(key, str):
                            self.used.add(accelerator(key))
            ours = {self.path(other) for other in SHORTCUTS}
            for path in (p for p in self.paths() or [] if p not in ours):
                self.used.add(accelerator(_value(self.gsettings("get", f"{CUSTOM}:{path}", "binding")) or ""))
        return accelerator(gnome_keys(item.keys)) not in self.used

    def add(self, item):
        paths, path = self.paths(), self.path(item)
        if paths is None:
            return False
        for key, value in (("name", f"Torvis: {item.name}"), ("command", shlex.join(command(item))),
                           ("binding", gnome_keys(item.keys))):
            if self.gsettings("set", f"{CUSTOM}:{path}", key, repr(value)) is None:
                return False
        # Al final: GNOME lee el atajo cuando su ruta entra en la lista.
        return path in paths or self.gsettings("set", MEDIA, "custom-keybindings", str([*paths, path])) is not None

    def remove(self):
        paths = self.paths()
        ours = [self.path(item) for item in SHORTCUTS]
        if paths is None or not any(path in paths for path in ours):
            return
        self.gsettings("set", MEDIA, "custom-keybindings", str([p for p in paths if p not in ours]))
        for path in ours:
            if path in paths:
                self.gsettings("reset-recursively", f"{CUSTOM}:{path}")


def backend(desktop=None, run=subprocess.run):
    """Quien pone los atajos en este escritorio, o None."""
    desktop = desktop or escritorio.detect()
    return Kde(run) if desktop is escritorio.KDE else Gnome(run) if desktop is escritorio.GNOME else None


def install(desktop=None, run=subprocess.run):
    """Pone los que falten. Devuelve (puestos, ocupados, fallidos), o None si
    en este escritorio no se puede."""
    desk = backend(desktop, run)
    if desk is None:
        return None
    desk.prepare()
    existing = desk.existing()
    done, busy, failed = [], [], []
    for item in active():
        if item.id in existing:
            continue
        (busy if not desk.free(item) else done if desk.add(item) else failed).append(item)
    return done, busy, failed


def reassign(desktop=None, run=subprocess.run):
    """Tras cambiarlos en Ajustes: quita los atajos de Torvis y pone los
    configurados. Devuelve lo mismo que install(), o None si no se puede."""
    desk = backend(desktop, run)
    if desk is None:
        return None
    desk.remove()
    return install(desktop, run)


def refresh(desktop=None, run=subprocess.run):
    """Tras cambiar las órdenes de sitio: los que haya, sin añadir ninguno."""
    desk = backend(desktop, run)
    if desk is not None:
        desk.refresh()


def uninstall(desktop=None, run=subprocess.run):
    desk = backend(desktop, run)
    if desk is not None:
        desk.remove()
    return desk is not None


def describe(result):
    """Qué pasó, en líneas para la terminal."""
    done, busy, failed = result
    lines = [f"  {item.shown}  {item.name}" for item in done]
    if lines:
        lines.insert(0, "Atajos de teclado:")
    for items, why in ((busy, "ya usas esa combinación"), (failed, "el escritorio no lo aceptó")):
        lines += [f"No puse {item.shown} ({item.name}): {why}." for item in items]
    return lines or ["Los atajos de Torvis ya estaban puestos."]


def desktop_actions(quote, python=None):
    """Las acciones de torvis.desktop: también salen con clic derecho en su icono."""
    parts = [f"Actions={''.join(item.id + ';' for item in SHORTCUTS)}\n"]
    for item in SHORTCUTS:
        parts.append(f"\n[Desktop Action {item.id}]\nName={item.name}\nName[en]={item.name_en}\n"
                     f"Exec={' '.join(quote(a) for a in command(item, python))}\n")
    return "".join(parts)
