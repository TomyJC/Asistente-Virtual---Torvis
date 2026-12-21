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

from . import portal, teclas
from .pantalla import Output, ScreenError, require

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
    app: String(w.desktopFileName), titulo: String(w.caption), activa: w === workspace.activeWindow,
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


class Kwin:
    """Ejecuta scripts en KWin y recoge lo que devuelven."""

    def __init__(self):
        self.conn = None

    def _call(self, path, interface, method, signature=None, body=(), bus=KWIN):
        from jeepney import DBusAddress, MessageType, new_method_call
        message = new_method_call(DBusAddress(path, bus_name=bus, interface=interface), method, signature, body)
        reply = self.conn.send_and_get_reply(message, timeout=5)
        if reply.header.message_type is MessageType.error:
            raise ScreenError(f"KDE no respondió a {method}: {str(reply.body[0] if reply.body else '')[:150]}")
        return reply.body

    def call(self, *args, **kwargs):
        """Una llamada D-Bus, con la conexión abierta."""
        try:
            if self.conn is None:
                from jeepney.io.blocking import open_dbus_connection
                self.conn = open_dbus_connection()
            return self._call(*args, **kwargs)
        except (OSError, TimeoutError) as exc:
            self.conn = None
            raise ScreenError("KDE no respondió a tiempo.") from exc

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


class Kde:
    """El escritorio KDE Plasma, con los mismos métodos que pantalla.Niri."""

    def __init__(self, kwin=None, control=None):
        self.kwin = kwin or Kwin()
        self.control = control or portal.Control(portal.Llavero("kde"))
        self._keys = {}

    # --- lo que hay

    def state(self):
        return self.kwin.run(STATE)

    @staticmethod
    def _number(identifier):
        """El id de KWin es un UUID; las herramientas usan números."""
        return int(identifier.strip("{}").replace("-", "")[:8], 16)

    def outputs(self):
        return [Output(m["nombre"], *m["rect"], float(m["escala"] or 1))
                for m in sorted(self.state()["monitores"], key=lambda m: m["nombre"])]

    def workspaces(self):
        return self._workspaces(self.state())

    @staticmethod
    def _workspaces(state):
        """Los escritorios de KDE abarcan todos los monitores: uno por cada par."""
        return [{"id": f"{d['id']}@{m['nombre']}", "idx": n, "name": d["nombre"], "output": m["nombre"],
                 "is_active": m["escritorio"] == d["id"],
                 "is_focused": m["escritorio"] == d["id"] and m["nombre"] == state["monitor"]}
                for m in state["monitores"] for n, d in enumerate(state["escritorios"], 1)]

    def windows(self):
        state = self.state()
        return [self._window(w, state) for w in state["ventanas"] if not w["especial"]]

    def _window(self, w, state):
        current = next((m["escritorio"] for m in state["monitores"] if m["nombre"] == w["monitor"]), None)
        # Sin escritorios está en todos; si está en varios, cuenta el que se ve.
        desk = current if not w["escritorios"] or current in w["escritorios"] else w["escritorios"][0]
        return {"id": self._number(w["id"]), "uuid": w["id"], "app_id": w["app"] or w["clase"], "title": w["titulo"],
                "names": [w["clase"], w["nombre"]], "workspace_id": f"{desk}@{w['monitor']}",
                "is_focused": w["activa"], "is_floating": False, "is_hidden": w["oculta"], "rect": w["rect"]}

    def layers(self):
        """Lo que no son ventanas normales (diálogos del sistema, avisos) y el bloqueo."""
        state = self.state()
        locked = self.kwin.call("/ScreenSaver", "org.freedesktop.ScreenSaver", "GetActive",
                                bus="org.freedesktop.ScreenSaver")[0]
        found = [{"output": m["nombre"], "namespace": "lockscreen"} for m in state["monitores"] if locked]
        for w in state["ventanas"]:
            if (w["especial"] or w["bloqueo"]) and not w["oculta"]:
                name = "lockscreen" if w["bloqueo"] else f"{w['clase']} {w['app']}"
                found += [{"output": m["nombre"], "namespace": name} for m in state["monitores"]
                          if _touches(w["rect"], m["rect"])]
        return found

    def focused_output(self):
        return self.state()["monitor"]

    def visible_windows(self, outputs=None):
        """Las que se ven, enteras o en parte: en KDE una ventana puede ocupar
        dos monitores. Incluye las especiales."""
        state = self.state()
        screens = [m for m in state["monitores"] if outputs is None or m["nombre"] in outputs]
        return [self._window(w, state) for w in state["ventanas"] if not w["oculta"]
                and any(_touches(w["rect"], m["rect"])
                        and (not w["escritorios"] or m["escritorio"] in w["escritorios"]) for m in screens)]

    def snapshot(self):
        """Lo que debe seguir igual para que una captura valga para un clic:
        también dónde está cada ventana, que aquí se mueven y se tapan."""
        state = self.state()
        return (next((w["id"] for w in state["ventanas"] if w["activa"]), None),
                tuple((m["nombre"], m["escritorio"]) for m in state["monitores"]),
                tuple((w["id"], tuple(w["rect"])) for w in state["ventanas"]
                      if not w["oculta"] and not w["especial"]))

    def rect(self, window, output):
        x, y, w, h = window["rect"]
        left, top = max(x, output.x), max(y, output.y)
        right, bottom = min(x + w, output.x + output.width), min(y + h, output.y + output.height)
        return (left, top, right - left, bottom - top) if right > left and bottom > top else None

    def window_at(self, x, y):
        """La ventana de más arriba en ese punto (KWin las da de abajo arriba)."""
        return next((w for w in reversed(self.visible_windows()) if _touches(w["rect"], (x, y, 1, 1))), None)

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

    # --- entrada

    def _input(self, method, *args, **kwargs):
        try:
            return getattr(self.control, method)(*args, **kwargs)
        except portal.PortalError as exc:
            raise ScreenError(str(exc)) from exc

    def prepare(self):
        """Pide el permiso antes de comprobar nada: su diálogo cambia el foco."""
        started = time.monotonic()
        self._input("open")
        if time.monotonic() - started > 0.5:
            time.sleep(0.4)    # hubo diálogo: que el foco vuelva a su sitio

    def move(self, x, y):
        """El portal mueve el puntero en relativo; KWin dice dónde quedó.
        Siempre se mueve algo: una ventana que apareció bajo un puntero quieto
        no sabe que está encima, y el clic va a otro sitio."""
        self._input("motion", 1, 1)
        time.sleep(0.03)
        for _ in range(6):
            cx, cy = self.state()["puntero"]
            if abs(cx - x) <= 1 and abs(cy - y) <= 1:
                return
            self._input("motion", x - cx, y - cy)
            time.sleep(0.03)
        raise ScreenError("El puntero no llegó a ese punto. Puede que alguien esté moviendo el ratón.")

    def press_button(self, name, doble=False):
        self._input("button", name, 2 if doble else 1)

    def wheel(self, direccion, amount):
        axis = 0 if direccion in {"abajo", "arriba"} else 1
        self._input("wheel", axis, amount if direccion in {"abajo", "derecha"} else -amount)

    def keys(self):
        """El mapa de teclas de la distribución activa ahora."""
        layouts = self.kwin.call("/Layouts", "org.kde.KeyboardLayouts", "getLayoutsList", bus="org.kde.keyboard")[0]
        active = self.kwin.call("/Layouts", "org.kde.KeyboardLayouts", "getLayout", bus="org.kde.keyboard")[0]
        layout, variant = layouts[active][:2] if active < len(layouts) else ("us", "")
        found = layout, variant, keyboard_options()
        if found not in self._keys:
            try:
                self._keys[found] = teclas.keyboard(*found)
            except OSError as exc:
                raise ScreenError("Falta la biblioteca libxkbcommon.") from exc
        if not self._keys[found]:
            raise ScreenError(f"No conozco la distribución de teclado «{layout}».")
        return self._keys[found]

    def type_text(self, text, check):
        strokes, missing = teclas.strokes(text, self.keys())
        if missing:
            raise ScreenError("Tu teclado no tiene estos caracteres: " + " ".join(missing[:10])
                              + ". No escribí nada; prueba sin ellos.")
        self._no_caps()
        for n, (code, mods) in enumerate(strokes):
            if n % 40 == 0:
                check()    # si salta otra ventana a mitad, no seguir en ella
            self._input("stroke", code, mods)

    def press(self, combos, check):
        keys = self.keys()
        plan = []
        for mods, key in combos:
            code, extra = (teclas.NAMED[key], ()) if key in teclas.NAMED else keys.get(key, (None, ()))
            if code is None:
                raise ScreenError(f"Tu teclado no tiene la tecla «{key}».")
            plan.append((code, tuple(dict.fromkeys([*(teclas.MODIFIERS[m] for m in mods), *extra]))))
        for code, mods in plan:
            check()
            self._input("stroke", code, mods)
            time.sleep(0.03)

    @staticmethod
    def _no_caps(leds=Path("/sys/class/leds")):
        for led in leds.glob("*capslock/brightness"):
            try:
                if led.read_text().strip() not in {"", "0"}:
                    raise ScreenError("Bloq Mayús está activado y el texto saldría al revés. Quítalo y repítelo.")
            except OSError:
                continue

    # --- ventanas

    def act(self, accion, window=None, destino=None):
        """accion ya validada por pantalla.Screen; window es de windows()."""
        if accion == "flotar":
            raise ScreenError("En KDE las ventanas ya son flotantes.")
        if accion in {"a_escritorio", "ir_escritorio"}:
            destino = int(destino)
            if destino > len(self.state()["escritorios"]):
                raise ScreenError(f"No hay un escritorio {destino}. Tienes {len(self.state()['escritorios'])}.")
        if accion == "ir_monitor":
            window = next((w for w in reversed(self.windows()) if w["workspace_id"].endswith("@" + destino)
                           and not w["is_hidden"]), None)
            if window is None:
                raise ScreenError("No hay ninguna ventana en ese monitor a la que pasar.")
            accion = "enfocar"
        source = ACTIONS[accion]
        if accion != "ir_escritorio":
            window = window or next((w for w in self.windows() if w["is_focused"]), None)
            if window is None:
                raise ScreenError("No hay ninguna ventana enfocada.")
            source = f"var w = ventana({json.dumps(window['uuid'])}); if (w) {{ {source} }}"
        self.kwin.run(source + " responder(true);", destino)


def _touches(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def keyboard_options(path=None):
    """Las opciones de teclado de KDE («ctrl:swapcaps»…): cambian qué hace cada tecla."""
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string("[_]\n" + Path(path or Path(home) / "kxkbrc").read_text(encoding="utf-8"))
        return parser.get("Layout", "Options", fallback="")
    except (OSError, ValueError, configparser.Error):
        return ""
