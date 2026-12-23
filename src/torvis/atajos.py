"""Atajos de teclado globales en KDE Plasma y GNOME. En Niri van en su
configuración, que es del usuario: Torvis no la toca.

Solo se pone una combinación que esté libre, y no se cambia ninguno que ya
exista: el usuario lo pudo haber elegido en las Preferencias del sistema.
"""
import ast
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace

from . import config, escritorio


@dataclass(frozen=True)
class Shortcut:
    id: str
    name: str
    name_en: str
    option: str
    letter: str

    @property
    def keys(self):
        return f"Super+Alt+{self.letter}"


SHORTCUTS = (
    Shortcut("ventana", "Abrir la ventana", "Open the window", "--interfaz", "T"),
    Shortcut("pausa", "Pausar o reanudar la escucha", "Pause or resume listening", "--toggle-pause", "Z"),
    Shortcut("callar", "Callar", "Stop talking", "--interrupt", "X"),
    Shortcut("equipo", "Escuchar el equipo", "Listen to the computer", "--escuchar-equipo", "A"),
)


def active(values=None):
    """Los atajos con las letras de config.toml ([shortcuts]). Una letra repetida o
    que no exista usa la de serie: dos atajos nunca comparten tecla."""
    if values is None:
        values, _ = config.resolve(environ={}, load_secrets=False)
    out, used = [], set()
    for item in SHORTCUTS:
        letter = str(values.get(f"shortcut_{item.id}") or "").upper()
        if letter not in config.LETTERS or letter in used:
            letter = next(x for x in (item.letter, *config.LETTERS) if x not in used)
        used.add(letter)
        out.append(replace(item, letter=letter))
    return tuple(out)


def command(shortcut, python=None):
    return [python or sys.executable, "-m", "torvis", shortcut.option]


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
SUPER_ALT = 0x10000000 + 0x08000000     # Qt.MetaModifier + Qt.AltModifier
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
        return str(SUPER_ALT + ord(item.letter))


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
            for path in self.paths() or []:
                self.used.add(accelerator(_value(self.gsettings("get", f"{CUSTOM}:{path}", "binding")) or ""))
        return accelerator(f"<Super><Alt>{item.letter}") not in self.used

    def add(self, item):
        paths, path = self.paths(), self.path(item)
        if paths is None:
            return False
        for key, value in (("name", f"Torvis: {item.name}"), ("command", shlex.join(command(item))),
                           ("binding", f"<Super><Alt>{item.letter.lower()}")):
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
    """Tras cambiar las letras en Ajustes: quita los atajos de Torvis y pone los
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
    lines = [f"  {item.keys}  {item.name}" for item in done]
    if lines:
        lines.insert(0, "Atajos de teclado:")
    for items, why in ((busy, "ya usas esa combinación"), (failed, "el escritorio no lo aceptó")):
        lines += [f"No puse {item.keys} ({item.name}): {why}." for item in items]
    return lines or ["Los atajos de Torvis ya estaban puestos."]


def desktop_actions(quote, python=None):
    """Las acciones de torvis.desktop: también salen con clic derecho en su icono."""
    parts = [f"Actions={''.join(item.id + ';' for item in SHORTCUTS)}\n"]
    for item in SHORTCUTS:
        parts.append(f"\n[Desktop Action {item.id}]\nName={item.name}\nName[en]={item.name_en}\n"
                     f"Exec={' '.join(quote(a) for a in command(item, python))}\n")
    return "".join(parts)
