"""El día a día en Windows: atajos de teclado, teclas multimedia y el menú Inicio.

En Linux esto lo dan el escritorio (KGlobalAccel, gsettings), MPRIS y las
entradas .desktop. En Windows:

- Los atajos los registra el propio Torvis con RegisterHotKey, mientras está
  en marcha. Son los mismos de atajos.SHORTCUTS.
- La música y el volumen van con las teclas multimedia, como las de un
  teclado: las entiende cualquier reproductor (Spotify, el navegador…) sin
  saber cuál es. Pulsar una tecla multimedia no teclea nada en ninguna ventana.
- Las aplicaciones son los accesos directos del menú Inicio; abrir uno es lo
  mismo que pulsarlo.

Solo biblioteca estándar. Lo que llama a Windows se importa dentro de cada
función, para poder probar el resto en Linux.
"""
import json
import os
import re
import subprocess
import threading
from dataclasses import replace
from pathlib import Path

from . import atajos, config, sistema
from .storage import atomic_json

MOD_ALT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x312, 0x12
KEYEVENTF_KEYUP = 0x2
MEDIA_KEYS = {"siguiente": 0xB0, "anterior": 0xB1, "detener": 0xB2, "alternar": 0xB3,
              "silenciar": 0xAD, "bajar": 0xAE, "subir": 0xAF}
VOLUME_STEP = 2         # puntos por pulsación: lo que sube o baja Windows con cada tecla


MODIFIERS = {"Alt": MOD_ALT, "Ctrl": 0x2, "Shift": 0x4, "Super": MOD_WIN}
RELEASED = 30           # segundos que se sueltan los atajos, como mucho, mientras se teclea uno nuevo


def key_code(keys):
    """«Ctrl+Alt+K» → (modificadores, tecla) para RegisterHotKey."""
    mods, key = atajos.split(keys)
    code = 0x20 if key == "Space" else ord(key) if len(key) == 1 else 0x70 + int(key[1:]) - 1
    return sum(MODIFIERS[mod] for mod in mods), code


def key_busy(keys):
    """Si Windows u otro programa ya usan esa combinación: se pide un momento y se suelta."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    modifiers, code = key_code(keys)
    if not user32.RegisterHotKey(None, 0xB000, modifiers | MOD_NOREPEAT, code):
        return True
    user32.UnregisterHotKey(None, 0xB000)
    return False


def key_writes(keys):
    """El carácter que escribe esa combinación, o "". Ctrl + Alt es la tecla Alt Gr: en un
    teclado latinoamericano, Ctrl + Alt + Q es la arroba y como atajo no se podría escribir."""
    import ctypes
    mods, _ = atajos.split(keys)
    if not {"Ctrl", "Alt"} <= mods or "Super" in mods:
        return ""
    user32 = ctypes.WinDLL("user32")
    state, out = (ctypes.c_ubyte * 256)(), ctypes.create_unicode_buffer(8)
    for key in (0x11, 0x12, *((0x10,) if "Shift" in mods else ())):
        state[key] = 0x80
    code = key_code(keys)[1]
    # 4: sin tocar el estado del teclado (una tilde a medias).
    found = user32.ToUnicode(code, user32.MapVirtualKeyW(code, 0), state, out, 8, 4)
    text = out.value[:1] if found else ""
    return text if text.isprintable() else ""


class Hotkeys:
    """Los atajos de Torvis mientras está en marcha. actions: id de atajos.SHORTCUTS → función;
    wanted: los atajos con sus teclas; moved(atajo): se puso en otras."""

    def __init__(self, actions, wanted=atajos.active, moved=lambda shortcut: None, out=print):
        self.actions, self.wanted, self.moved, self.out = actions, wanted, moved, out
        self.thread = self.timer = None
        self.lock = threading.Lock()
        self.before = {}        # id → las últimas teclas que funcionaron

    def start(self):
        self.taken, self.warnings, self.thread_id = [], [], None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(5)
        return self

    def reload(self):
        """Los recién guardados, sin reiniciar. Devuelve los avisos."""
        with self.lock:
            self._drop()
            return self.start().warnings

    def release(self):
        """Los suelta mientras el usuario teclea uno nuevo: si no, Windows se quedaría con las teclas.
        Vuelven con reload() o solos, si la ventana se cerró a medias."""
        with self.lock:
            self._drop()
            self.timer = threading.Timer(RELEASED, self.reload)
            self.timer.daemon = True
            self.timer.start()

    def _drop(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        self.stop()
        self.thread.join(5)

    def place(self, register):
        """Pone los atajos con register(número, teclas) → si se pudo. Devuelve número → id.
        Si otro programa usa unas, siguen las que ya funcionaban o van otras libres."""
        wanted = [s for s in self.wanted() if s.id in self.actions]
        by_number, used = {}, {s.keys for s in wanted}
        for number, shortcut in enumerate(wanted, 1):
            others = (x for x in (self.before.get(shortcut.id), *atajos.SPARE) if x and x not in used)
            keys = shortcut.keys if register(number, shortcut.keys) else next(
                (x for x in others if register(number, x)), None)
            if keys is None:
                self.warnings.append(f"{shortcut.shown} ya lo usa otro programa; «{shortcut.name}» queda sin atajo.")
                continue
            by_number[number] = shortcut.id
            placed = replace(shortcut, keys=keys)
            self.taken.append(placed)
            self.before[shortcut.id] = keys
            if keys != shortcut.keys:
                used.add(keys)
                self.warnings.append(f"{shortcut.shown} ya lo usa otro programa. "
                                     f"«{shortcut.name}» queda en {placed.shown}.")
                self.moved(placed)
        return by_number

    def _run(self):
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
        user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        self.thread_id = kernel32.GetCurrentThreadId()
        by_number = {}
        try:
            def register(number, keys):
                modifiers, code = key_code(keys)
                return bool(user32.RegisterHotKey(None, number, modifiers | MOD_NOREPEAT, code))
            by_number = self.place(register)
        except (config.ConfigError, OSError) as exc:
            self.warnings.append(f"No pude poner los atajos: {exc}")
        for text in self.warnings:
            self.out("Aviso: " + text)
        self.ready.set()
        message = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY and message.wParam in by_number:
                    sistema.hand_focus()
                    threading.Thread(target=self._do, args=(by_number[message.wParam],), daemon=True).start()
        finally:
            for number in by_number:
                user32.UnregisterHotKey(None, number)

    def _do(self, name):
        try:
            self.actions[name]()
        except Exception as exc:            # un atajo que falla no tumba a Torvis
            self.out(f"El atajo «{name}» falló: {exc}")

    def stop(self):
        if self.thread_id:
            import ctypes
            ctypes.WinDLL("user32").PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)


def press(name, times=1):
    """Pulsa una tecla multimedia (MEDIA_KEYS)."""
    import ctypes
    user32 = ctypes.WinDLL("user32")
    key = MEDIA_KEYS[name]
    for _ in range(max(1, min(int(times), 50))):
        user32.keybd_event(key, 0, 0, 0)
        user32.keybd_event(key, 0, KEYEVENTF_KEYUP, 0)


# --- El menú Inicio -------------------------------------------------------------------

# Por el nombre: los accesos directos no dicen de qué tipo son.
KINDS = (
    ("navegadores", r"chrome|firefox|edge|brave|opera|vivaldi|\bzen\b|librewolf|tor browser|navegador"),
    ("reproductores", r"spotify|vlc|music|música|musica|media player|reproductor|itunes|foobar|winamp|mpc|aimp|"
                      r"deezer|tidal|netflix|prime video|disney"),
    ("comunicacion", r"discord|whatsapp|telegram|teams|zoom|slack|skype|outlook|thunderbird|signal|correo|mail"),
    ("terminales", r"terminal|powershell|command prompt|símbolo del sistema|simbolo del sistema|git bash|cmd"),
    ("archivos", r"explorer|explorador"),
    ("desarrollo", r"visual studio|vs ?code|code|notepad|bloc de notas|sublime|pycharm|intellij|android studio"),
    ("oficina", r"word|excel|powerpoint|onenote|libreoffice|writer|calc|impress|acrobat|pdf|office"),
    ("graficos", r"photoshop|gimp|krita|paint|inkscape|blender|illustrator|lightroom|fotos|photos"),
    ("juegos", r"steam|epic games|gog|battle\.net|xbox|minecraft|riot|ea app|ubisoft"),
    ("sistema", r"configuración|settings|panel de control|control panel|administrador|task manager"),
)
SKIP = re.compile(r"uninstall|desinstalar|readme|léame|license|licencia|help|ayuda|manual|documentation|"
                  r"release notes|website|sitio web|\bweb\b", re.I)


def start_menus(environ=None):
    environ = os.environ if environ is None else environ
    roots = [Path(environ[name]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
             for name in ("APPDATA", "ProgramData") if environ.get(name)]
    return [root for root in roots if root.is_dir()]


def shortcut_kind(name):
    lowered = name.casefold()
    return next((kind for kind, pattern in KINDS if re.search(pattern, lowered)), "otras")


def launch_command(path):
    """La orden de Bash (Git Bash) que lo abre. Los separadores en «/»: dentro de
    comillas dobles bash no los cambia, y cotidiano.py la reconoce así."""
    return f'start "" "{str(path).replace(os.sep, "/")}"'


STORE_APP = re.compile(r"shell:AppsFolder\\[^\"$`\r\n]+")
_store = None
_store_lock = threading.Lock()


def store_file():
    return sistema.state_home() / "torvis" / "apps-tienda.json"


def store_apps():
    """Las apps de la tienda (Calculadora, Fotos, Configuración…): no tienen
    acceso directo en el menú Inicio, así que se piden a Windows. PowerShell tarda
    segundos y las usan procesos que viven una orden (el portero, los conectores):
    se guardan en un archivo que Torvis renueva al arrancar."""
    global _store
    with _store_lock:
        if _store is None:
            _store = _saved_store_apps()
        if _store is None:
            _store = _renew()
        return _store


def refresh_store_apps():
    """Al arrancar Torvis, en segundo plano: lo que se instaló o quitó desde la última vez."""
    global _store
    found = _renew()
    with _store_lock:
        _store = found or _store


def _renew():
    found = _read_store_apps()
    if found:
        try:
            store_file().parent.mkdir(parents=True, exist_ok=True)
            atomic_json(store_file(), found)
        except OSError:
            pass
    return found


def _saved_store_apps():
    try:
        data = json.loads(store_file().read_text("utf-8"))
        apps = [{"name": str(app["name"]), "path": str(app["path"])} for app in data]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    # Solo apps de la tienda: lo que esté en esta lista se abre sin preguntar.
    return [app for app in apps if STORE_APP.fullmatch(app["path"])] or None


def _read_store_apps():
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(done.stdout.decode("utf-8-sig", errors="replace") or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if isinstance(data, dict):
        data = [data]
    apps = []
    for app in data if isinstance(data, list) else []:
        name = str(app.get("Name") or "").strip()
        app_id = str(app.get("AppID") or "").strip()
        path = "shell:AppsFolder\\" + app_id
        if name and STORE_APP.fullmatch(path):
            apps.append({"name": name, "path": path})
    return apps


def installed(environ=None):
    """Como apps.installed: un acceso directo por nombre; el del usuario gana."""
    items, seen = [], set()
    for root in start_menus(environ):
        for path in sorted(root.rglob("*.lnk")):
            name = path.stem.strip()
            if not name or name.casefold() in seen or SKIP.search(name) or any(c in name for c in '"$`\\\n\r'):
                continue
            seen.add(name.casefold())
            items.append({"id": name, "name": name, "kind": shortcut_kind(name), "command": launch_command(path),
                          "schemes": [], "path": str(path)})
    if environ is None:
        for app in store_apps():
            if app["name"].casefold() not in seen:
                seen.add(app["name"].casefold())
                items.append({"id": app["name"], "name": app["name"], "kind": shortcut_kind(app["name"]),
                              "command": f'start "" "{app["path"]}"', "schemes": [], "path": app["path"]})
    return sorted(items, key=lambda item: item["name"].casefold())
