"""La pantalla en KDE Plasma 6: ventanas, capturas, teclado y ratón.

- Ventanas, monitores y puntero: un script de KWin que se carga por D-Bus, se
  ejecuta una vez y se descarga. Devuelve los datos llamando a esta conexión.
- Capturas: Spectacle en segundo plano, sin aviso y con carpetas desechables:
  con las del usuario apuntaría cada captura en «archivos recientes».
- Teclado y ratón: el portal RemoteDesktop (portal.py), con permiso del usuario.
"""
import configparser
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from . import portal
from .pantalla import ScreenError, require
from .pantalla_portal import Bus, Portal

KWIN = "org.kde.KWin"
REPLY = "torvisResultado"

# Lo común de los scripts: la ventana que corresponde a un id y cómo responder.
PRELUDE = """
function ventana(id) {
  var todas = workspace.stackingOrder;
  for (var i = 0; i < todas.length; i++) if (String(todas[i].internalId) === id) return todas[i];
  return null;
}
function monitor(nombre) {
  for (var i = 0; i < workspace.screens.length; i++)
    if (workspace.screens[i].name === nombre) return workspace.screens[i];
  return null;
}
function rect(r) { return [r.x, r.y, r.width, r.height].map(Math.round); }
function responder(x) { callDBus(DESTINO, "/torvis", "org.torvis.Pantalla", RESPUESTA, CLAVE, JSON.stringify(x)); }
"""

STATE = """
function escritorioDe(s) {
  var d = workspace.currentDesktopForScreen ? workspace.currentDesktopForScreen(s) : workspace.currentDesktop;
  return (d || workspace.currentDesktop).id;
}
responder({
  ventanas: workspace.stackingOrder.map(function (w) { return {
    id: String(w.internalId), clase: String(w.resourceClass), nombre: String(w.resourceName),
    app: String(w.desktopFileName), titulo: String(w.caption), activa: w === workspace.activeWindow, pid: w.pid,
    oculta: w.minimized || w.hidden === true, especial: w.specialWindow || w.skipTaskbar,
    bloqueo: w.lockScreen === true, escritorios: w.desktops.map(function (d) { return d.id; }),
    monitor: w.output ? w.output.name : null, rect: rect(w.frameGeometry) }; }),
  escritorios: workspace.desktops.map(function (d) { return { id: d.id, nombre: d.name }; }),
  monitores: workspace.screens.map(function (s) { return {
    nombre: s.name, rect: rect(s.geometry), escala: s.devicePixelRatio, escritorio: escritorioDe(s) }; }),
  monitor: workspace.activeScreen ? workspace.activeScreen.name : null,
  puntero: [Math.round(workspace.cursorPos.x), Math.round(workspace.cursorPos.y)]
});
"""

ACTIONS = {
    "enfocar": "w.minimized = false; workspace.activeWindow = w;",
    "a_escritorio": "w.desktops = [workspace.desktops[DATO - 1]];",
    "a_monitor": "workspace.sendClientToScreen(w, monitor(DATO));",
    "pantalla_completa": "w.fullScreen = !w.fullScreen;",
    "maximizar": "w.setMaximize(true, true);",
    "ir_escritorio": "workspace.currentDesktop = workspace.desktops[DATO - 1];",
}


class Kwin(Bus):
    """Ejecuta scripts en KWin y recoge lo que devuelven."""

    NAME, BUS = "KDE", KWIN

    def run(self, source, data=None):
        owner = self.call("/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner", "s", (KWIN,),
                          bus="org.freedesktop.DBus")[0]
        key = uuid.uuid4().hex
        values = {"DESTINO": self.conn.unique_name, "CLAVE": key, "RESPUESTA": REPLY, "DATO": data}
        head = "".join(f"var {name} = {json.dumps(value)};\n" for name, value in values.items())
        folder = tempfile.mkdtemp(prefix="torvis-kwin-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        name = "torvis-" + key
        try:
            path = Path(folder) / "script.js"
            path.write_text(head + PRELUDE + source, encoding="utf-8")
            number = self.call("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", (str(path), name))[0]
            if number < 0:
                raise ScreenError("KDE no aceptó el script de ventanas de Torvis.")
            try:
                return self._answer(number, owner, key)
            finally:
                self.call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", (name,))
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def _answer(self, number, owner, key):
        from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call, new_method_return
        script = DBusAddress(f"/Scripting/Script{number}", bus_name=KWIN, interface="org.kde.kwin.Script")
        deadline = time.monotonic() + 5
        try:
            self.conn.send(new_method_call(script, "run"))
            while True:
                message = self.conn.receive(timeout=max(0.01, deadline - time.monotonic()))
                fields = message.header.fields
                if message.header.message_type is not MessageType.method_call \
                        or fields.get(HeaderFields.member) != REPLY:
                    continue
                # Solo vale lo que manda KWin para esta petición: otro programa
                # podría fingir que la ventana enfocada es otra.
                if fields.get(HeaderFields.sender) == owner and message.body[0] == key:
                    self.conn.send(new_method_return(message))
                    return json.loads(message.body[1])
        except (OSError, TimeoutError) as exc:
            self.conn = None
            raise ScreenError("KDE no contestó qué ventanas hay.") from exc


class Kde(Portal):
    """El escritorio KDE Plasma, con los mismos métodos que pantalla.Niri."""
    NAME = "KDE"

    def __init__(self, kwin=None, control=None):
        super().__init__(control or portal.Control(portal.Llavero("kde")))
        self.kwin = kwin or Kwin()

    def state(self):
        return self.kwin.run(STATE)

    def locked(self, state):
        return self.kwin.call("/ScreenSaver", "org.freedesktop.ScreenSaver", "GetActive",
                              bus="org.freedesktop.ScreenSaver")[0]

    @staticmethod
    def _number(identifier):
        """El id de KWin es un UUID; las herramientas usan números."""
        return int(identifier.strip("{}").replace("-", "")[:8], 16)

    def do(self, accion, window, destino):
        source = ACTIONS[accion]
        if window is not None:
            source = f"var w = ventana({json.dumps(window['uuid'])}); if (w) {{ {source} }}"
        self.kwin.run(source + " responder(true);", destino)

    def layout(self):
        """La distribución de teclado activa ahora."""
        layouts = self.kwin.call("/Layouts", "org.kde.KeyboardLayouts", "getLayoutsList", bus="org.kde.keyboard")[0]
        active = self.kwin.call("/Layouts", "org.kde.KeyboardLayouts", "getLayout", bus="org.kde.keyboard")[0]
        layout, variant = layouts[active][:2] if active < len(layouts) else ("us", "")
        return layout, variant, keyboard_options()

    # --- captura

    def grab(self, output=None, geometry=None):
        """Un trozo de la pantalla en coordenadas lógicas."""
        from PIL import Image
        require("spectacle")
        if output is not None:
            geometry = output.x, output.y, output.width, output.height
        screens = self.outputs()
        left, top = min(o.x for o in screens), min(o.y for o in screens)
        width = max(o.x + o.width for o in screens) - left
        folder = tempfile.mkdtemp(prefix="torvis-captura-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        try:
            path = Path(folder) / "captura.png"
            env = {**os.environ, "XDG_CONFIG_HOME": folder, "XDG_DATA_HOME": folder, "XDG_STATE_HOME": folder,
                   "XDG_CACHE_HOME": folder}
            subprocess.run(["spectacle", "--background", "--nonotify", "--fullscreen", "--output", str(path)],
                           env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
            with Image.open(path) as image:
                image.load()
        except (OSError, subprocess.SubprocessError) as exc:
            raise ScreenError("Spectacle no pudo hacer la captura.") from exc
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        ratio = image.width / width
        x, y, w, h = geometry
        box = [round(v * ratio) for v in (x - left, y - top, x - left + w, y - top + h)]
        image = image.crop(box)
        return image if image.size == (w, h) else image.resize((w, h), Image.Resampling.LANCZOS)

def keyboard_options(path=None):
    """Las opciones de teclado de KDE («ctrl:swapcaps»…): cambian qué hace cada tecla."""
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string("[_]\n" + Path(path or Path(home) / "kxkbrc").read_text(encoding="utf-8"))
        return parser.get("Layout", "Options", fallback="")
    except (OSError, ValueError, configparser.Error):
        return ""
