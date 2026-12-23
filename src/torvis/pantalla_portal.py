"""Lo común de los escritorios que se manejan por el portal: KDE y GNOME.

Cada uno (pantalla_kde.py y pantalla_gnome.py) dice qué ventanas, monitores y
diálogos hay y cómo se captura; el teclado y el ratón van por el portal
RemoteDesktop (portal.py).
"""
import time
from pathlib import Path

from . import portal, teclas
from .pantalla import Output, ScreenError


class Bus:
    """Llamadas por D-Bus al escritorio."""
    NAME = "El escritorio"
    BUS = None    # a quién se llama si no se dice otro

    def __init__(self):
        self.conn = None

    def _call(self, path, interface, method, signature=None, body=(), bus=None):
        from jeepney import DBusAddress, MessageType, new_method_call
        message = new_method_call(DBusAddress(path, bus_name=bus or self.BUS, interface=interface), method,
                                  signature, body)
        reply = self.conn.send_and_get_reply(message, timeout=5)
        if reply.header.message_type is MessageType.error:
            raise ScreenError(f"{self.NAME} no respondió a {method}: {str(reply.body[0] if reply.body else '')[:150]}")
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
            raise ScreenError(f"{self.NAME} no respondió a tiempo.") from exc


class Portal:
    """Un escritorio con los mismos métodos que pantalla.Niri. Las clases
    concretas añaden state(), locked(), layout(), grab() y do()."""
    NAME = ""
    PAUSE = 0.002       # segundos entre teclas
    PAUSE_DEAD = 0.002  # y antes y después de una letra con tecla muerta

    def __init__(self, control):
        self.control = control
        self._keys = {}

    @staticmethod
    def _number(identifier):
        """Las herramientas usan números para las ventanas."""
        return int(identifier)

    # --- lo que hay

    def outputs(self):
        return [Output(m["nombre"], *m["rect"], float(m["escala"] or 1))
                for m in sorted(self.state()["monitores"], key=lambda m: m["nombre"])]

    def workspaces(self):
        return self._workspaces(self.state())

    @staticmethod
    def _workspaces(state):
        """Los escritorios abarcan todos los monitores: uno por cada par."""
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
                "is_focused": w["activa"], "is_floating": False, "is_hidden": w["oculta"], "rect": w["rect"],
                "pid": w.get("pid")}

    def layers(self):
        """Lo que no son ventanas normales (diálogos del sistema, avisos) y el bloqueo."""
        state = self.state()
        names = [*state.get("dialogos", ()), *(["lockscreen"] if self.locked(state) else [])]
        found = [{"output": m["nombre"], "namespace": name} for m in state["monitores"] for name in names]
        for w in state["ventanas"]:
            if (w["especial"] or w["bloqueo"]) and not w["oculta"]:
                name = "lockscreen" if w["bloqueo"] else f"{w['clase']} {w['app']}"
                found += [{"output": m["nombre"], "namespace": name} for m in state["monitores"]
                          if touches(w["rect"], m["rect"])]
        return found

    def focused_output(self):
        return self.state()["monitor"]

    def visible_windows(self, outputs=None):
        """Las que se ven, enteras o en parte: una ventana puede ocupar
        dos monitores. Incluye las especiales."""
        state = self.state()
        screens = [m for m in state["monitores"] if outputs is None or m["nombre"] in outputs]
        return [self._window(w, state) for w in state["ventanas"] if not w["oculta"]
                and any(touches(w["rect"], m["rect"])
                        and (not w["escritorios"] or m["escritorio"] in w["escritorios"]) for m in screens)]

    def snapshot(self):
        """Lo que debe seguir igual para que una captura valga para un clic:
        también dónde está cada ventana, que aquí se mueven y se tapan."""
        state = self.state()
        return (next((w["id"] for w in state["ventanas"] if w["activa"]), None), state.get("vista", False),
                tuple((m["nombre"], m["escritorio"]) for m in state["monitores"]),
                tuple((w["id"], tuple(w["rect"])) for w in state["ventanas"]
                      if not w["oculta"] and not w["especial"]))

    def rect(self, window, output):
        x, y, w, h = window["rect"]
        left, top = max(x, output.x), max(y, output.y)
        right, bottom = min(x + w, output.x + output.width), min(y + h, output.y + output.height)
        return (left, top, right - left, bottom - top) if right > left and bottom > top else None

    def window_at(self, x, y):
        """La ventana de más arriba en ese punto (vienen de abajo arriba)."""
        return next((w for w in reversed(self.visible_windows()) if touches(w["rect"], (x, y, 1, 1))), None)

    # --- entrada

    def _input(self, method, *args, **kwargs):
        """Un método del portal, con sus fallos explicados."""
        try:
            return getattr(self.control, method)(*args, **kwargs)
        except portal.PortalError as exc:
            raise ScreenError(str(exc)) from exc

    def prepare(self, method="open_input"):
        """Pide el permiso antes de comprobar nada: su diálogo cambia el foco."""
        started = time.monotonic()
        self._input(method)
        if time.monotonic() - started > 0.5:
            time.sleep(0.4)    # hubo diálogo: que el foco vuelva a su sitio

    def move(self, x, y):
        """El portal mueve el puntero en relativo; el escritorio dice dónde quedó.
        Siempre se mueve algo: una ventana que apareció bajo un puntero quieto
        no sabe que está encima, y el clic va a otro sitio."""
        self._input("motion", 1, 1)
        time.sleep(0.03)
        last = None
        for _ in range(8):
            cx, cy = self.state()["puntero"]
            if abs(cx - x) <= 1 and abs(cy - y) <= 1:
                return
            if (cx, cy) == last:
                # GNOME frena el puntero junto a su barra entre dos monitores: un rodeo.
                self._input("motion", 0, 150 if cy < 300 else -150)
            else:
                self._input("motion", x - cx, y - cy)
            last = cx, cy
            time.sleep(0.03)
        raise ScreenError("El puntero no llegó a ese punto. Puede que alguien esté moviendo el ratón.")

    def press_button(self, name, doble=False):
        self._input("button", name, 2 if doble else 1)

    def wheel(self, direccion, amount):
        axis = 0 if direccion in {"abajo", "arriba"} else 1
        self._input("wheel", axis, amount if direccion in {"abajo", "derecha"} else -amount)

    def keys(self):
        """El mapa de teclas de la distribución activa ahora."""
        found = self.layout()
        if found not in self._keys:
            try:
                self._keys[found] = teclas.keyboard(*found)
            except OSError as exc:
                raise ScreenError("Falta la biblioteca libxkbcommon.") from exc
        if not self._keys[found]:
            raise ScreenError(f"No conozco la distribución de teclado «{found[0]}».")
        return self._keys[found]

    def type_text(self, text, check):
        keys = self.keys()
        strokes, missing = teclas.strokes(text, keys)
        if missing:
            raise ScreenError("Tu teclado no tiene estos caracteres: " + " ".join(missing[:10])
                              + ". No escribí nada; prueba sin ellos.")
        self._no_caps()
        dead = {keys[mark] for mark in teclas.DEAD.values() if mark in keys}
        composing = False
        for n, stroke in enumerate(strokes):
            if n % 40 == 0:
                check()    # si salta otra ventana a mitad, no seguir en ella
            slow = composing or n + 1 < len(strokes) and strokes[n + 1] in dead
            self._input("stroke", *stroke, self.PAUSE_DEAD if slow else self.PAUSE)
            composing = stroke in dead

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
                if led.read_text(encoding="utf-8").strip() not in {"", "0"}:
                    raise ScreenError("Bloq Mayús está activado y el texto saldría al revés. Quítalo y repítelo.")
            except OSError:
                continue

    # --- ventanas

    def act(self, accion, window=None, destino=None):
        """accion ya validada por pantalla.Screen; window es de windows()."""
        if accion == "flotar":
            raise ScreenError(f"En {self.NAME} las ventanas ya son flotantes.")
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
        if accion != "ir_escritorio":
            window = window or next((w for w in self.windows() if w["is_focused"]), None)
            if window is None:
                raise ScreenError("No hay ninguna ventana enfocada.")
        self.do(accion, window, destino)


def touches(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
