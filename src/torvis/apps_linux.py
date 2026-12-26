"""Leer y usar cualquier aplicación de Linux por sus botones y campos, con AT-SPI.

AT-SPI es lo que usan los lectores de pantalla. Las reglas, la lista y las
comprobaciones son las de Windows (apps_windows.Apps); aquí solo cambia quién
contesta: las aplicaciones, por el bus de accesibilidad.

Las aplicaciones GTK enseñan sus botones siempre. Las Qt empiezan a hacerlo cuando se
enciende la accesibilidad del escritorio y siguen al apagarla: si una no aparece, se
enciende un momento y se deja como estaba. Las hechas como una web (Electron) solo
enseñan su contenido si se abrieron con --force-renderer-accessibility y, mientras la
accesibilidad del escritorio esté apagada, con ACCESSIBILITY_ENABLED=1: sin eso ni aparecen.
"""
import importlib.util
import itertools
import os
import re
import threading
import time
import uuid

from . import apps_windows, menu_web, pantalla
from .apps_windows import AppError, plain

ATSPI = "org.a11y.atspi."
ROOT = "/org/a11y/atspi/accessible/root"
NULL = "/org/a11y/atspi/null"
ELECTRON = f"env {menu_web.VARIABLE} <programa> {menu_web.OPTION}"
NODES = 5000            # elementos que se miran en una ventana, como mucho
SECONDS = 8.0           # y tiempo
BATCH = 64              # preguntas a la vez: con más, el bus podría llenarse
WAKE = 1.5              # segundos que se espera a que una aplicación Qt aparezca
SHELLS = {"gnome-shell", "plasmashell", "kwin_wayland", "niri"}

# Números de AT-SPI (atspi-constants.h), con el nombre que ya entiende apps_windows.
WINDOWS = {16, 23, 28, 69, 2, 19, 22, 9}
PASSWORD, TOGGLE = 40, 62
LABELLED_BY = 2
ICONS = re.compile("[\ue000-\uf8ff\ufffc]")
NOT_PRESS = ("menu", "show", "scroll", "expand", "collapse", "focus", "increase", "decrease", "ancestor", "next",
             "previous", "page")
CHILDREN = 400          # de una lista que crea sus elementos al vuelo; con más no se recorre
MASKS = set("●•*∙⚫")    # un campo normal que tapa lo escrito también es de contraseña
KINDS = {7: "CheckBox", 8: "CheckBox", 130: "CheckBox", 44: "RadioButton", 45: "RadioButton", 43: "Button",
         62: "Button", 129: "SplitButton", 88: "Hyperlink", 11: "ComboBox", 32: "ListItem", 26: "ListItem",
         13: "ListItem", 56: "ListItem", 33: "MenuItem", 35: "MenuItem", 59: "MenuItem", 37: "TabItem",
         91: "TreeItem", 90: "DataItem", 51: "Slider", 15: "Slider", 52: "Spinner", 40: "Edit", 61: "Edit",
         79: "Edit", 76: "Edit", 77: "Edit", 29: "Text", 83: "Text", 116: "Text", 73: "Text", 101: "Text",
         57: "Text", 10: "Text", 42: "Text"}
ROWS = {"ListItem", "DataItem", "TreeItem", "TabItem"}
ACTIVE, CHECKED, DEFUNCT, EDITABLE, ENABLED, EXPANDABLE, EXPANDED, FOCUSED, PRESSED, SELECTED, SENSITIVE, SHOWING, \
    MANAGES, INDETERMINATE = 1, 4, 6, 7, 8, 9, 10, 12, 20, 23, 24, 25, 31, 32


def available():
    return importlib.util.find_spec("jeepney") is not None


class Bus:
    """El bus de accesibilidad. many() hace muchas preguntas de una vez: preguntar de
    una en una tardaría varias veces más en una ventana grande."""

    def __init__(self):
        self.session = self.connection = None

    def open(self):
        from jeepney.io.blocking import open_dbus_connection
        if self.connection is None:
            try:
                self.session = open_dbus_connection()
                address = self._ask(self.session, ("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress"))[0]
                self.connection = open_dbus_connection(address)
            except (OSError, ValueError, KeyError, AppError) as exc:
                self.close()
                raise AppError("No hay accesibilidad en este escritorio (at-spi2-core). Usa la pantalla.") from exc

    def close(self):
        for connection in (self.session, self.connection):
            if connection is not None:
                try:
                    connection.close()
                except OSError:
                    pass
        self.session = self.connection = None

    @staticmethod
    def _ask(connection, call, timeout=3.0):
        found = Bus._batch(connection, [call], timeout)[0]
        if found is None:
            raise AppError("La aplicación no contestó. Vuelve a leer la ventana o usa la pantalla.")
        return found

    @staticmethod
    def _batch(connection, calls, timeout):
        """La respuesta de cada pregunta, o None si dio error o no llegó a tiempo."""
        from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call
        waiting, found = {}, [None] * len(calls)
        for n, (name, path, interface, member, *rest) in enumerate(calls):
            message = new_method_call(DBusAddress(path, name, interface), member, *rest)
            serial = next(connection.outgoing_serial)
            connection.send(message, serial=serial)
            waiting[serial] = n
        deadline = time.monotonic() + timeout
        while waiting:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            try:
                reply = connection.receive(timeout=left)
            except TimeoutError:
                break
            n = waiting.pop(reply.header.fields.get(HeaderFields.reply_serial), None)
            if n is not None and reply.header.message_type is MessageType.method_return:
                found[n] = reply.body
        return found

    def many(self, calls, timeout=3.0):
        self.open()
        found = []
        try:
            for start in range(0, len(calls), BATCH):
                found += self._batch(self.connection, calls[start:start + BATCH], timeout)
        except (OSError, EOFError) as exc:
            self.close()
            raise AppError("Se cortó la conexión con las aplicaciones. Vuelve a leer la ventana.") from exc
        return found

    def enabled(self, value=None):
        """Si la accesibilidad del escritorio está encendida; con value, la cambia."""
        self.open()
        target = ("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties")
        if value is None:
            return bool(self._ask(self.session, (*target, "Get", "ss", ("org.a11y.Status", "IsEnabled")))[0][1])
        self._ask(self.session, (*target, "Set", "ssv", ("org.a11y.Status", "IsEnabled", ("b", value))))
        return value


def accessible(node, member, *rest):
    return (*node, ATSPI + "Accessible", member, *rest)


def prop(node, name, interface="Accessible"):
    return (*node, "org.freedesktop.DBus.Properties", "Get", "ss", (ATSPI + interface, name))


def variant(body, default=""):
    return body[0][1] if body else default


def clean(text):
    """Sin huecos de más ni los iconos que algunas aplicaciones ponen como letras."""
    return " ".join(ICONS.sub(" ", str(text or "")).split())


def press_action(actions, menu=False):
    """La acción de pulsar. GTK mezcla en la lista las órdenes del programa, con punto en
    el nombre («row.eject», «buffer.delete-line»): esas nunca. Y traduce el nombre de la
    buena («Pulsar»), así que si no hay un nombre conocido vale la primera que no sea otra cosa."""
    names = [name.lower() for name in actions]
    for wanted in ("click", "press", "activate", "toggle", "jump", "open", "select", *(("showmenu",) if menu else ())):
        if wanted in names:
            return names.index(wanted)
    return next((n for n, name in enumerate(names) if name and "." not in name
                 and not any(word in name for word in NOT_PRESS)), None)


class Worker:
    """Contesta lo mismo que el PowerShell de apps_windows: «leer» y «usar»."""

    def __init__(self, bus=None, sleep=time.sleep, clock=time.monotonic):
        self.bus, self.sleep, self.clock = bus or Bus(), sleep, clock
        self.lock = threading.Lock()
        self.reading, self.nodes = "", {}

    def ask(self, request, timeout=None):
        with self.lock:
            if request["op"] == "leer":
                return self.read(request)
            if request.get("lectura") != self.reading:
                return {"error": "cambio"}
            node = self.nodes.get(request.get("i"))
            return self.use(node, request) if node else {"error": "cambio"}

    # --- encontrar la ventana

    def frames(self):
        """Las ventanas de todas las aplicaciones: (nodo, título, aplicación, proceso, si está delante)."""
        root = ("org.a11y.atspi.Registry", ROOT)
        apps = [tuple(a) for a in (self.bus.many([accessible(root, "GetChildren")])[0] or ([],))[0]]
        ask = [q for app in apps for q in
               (prop(app, "Name"), accessible(app, "GetChildren"),
                ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                 "GetConnectionUnixProcessID", "s", (app[0],)))]
        found, replies = [], self.bus.many(ask, timeout=2.0)
        for n in range(len(apps)):
            name, children, pid = replies[3 * n:3 * n + 3]
            name = variant(name)
            if name in SHELLS or plain(name) == "torvis":
                continue
            found += [(tuple(child), name, pid[0] if pid else None) for child in (children or ([],))[0]]
        about = self.bus.many([q for node, *_ in found for q in (
            prop(node, "Name"), accessible(node, "GetRole"), accessible(node, "GetState"))])
        return [(node, clean(variant(about[3 * n])), name, pid, bool(bits(about[3 * n + 2]) >> ACTIVE & 1))
                for n, (node, name, pid) in enumerate(found) if (about[3 * n + 1] or (0,))[0] in WINDOWS]

    @staticmethod
    def match(frames, request):
        """Las ventanas de las aplicaciones que pueden ser la pedida: ojalá una."""
        title, pid = clean(request.get("titulo")), request.get("pid")
        same = [f for f in frames if pid and f[3] == pid]
        if len(same) != 1:
            # Una aplicación en su caja (Flatpak) contesta desde otro proceso: vale el título.
            same = [f for f in same or frames if title and f[1] == title]
        if len(same) > 1:
            app = plain(request.get("app") or "").rsplit(".", 1)[-1]
            same = [f for f in same if app and app in plain(f[2])]
        if len(same) > 1 and request.get("delante"):
            same = [f for f in same if f[4]]
        return same

    def find(self, request):
        found = self.match(self.frames(), request)
        if found or self.bus.enabled():
            return found
        self.bus.enabled(True)
        try:
            deadline = self.clock() + WAKE
            while not found and self.clock() < deadline:
                self.sleep(0.2)
                found = self.match(self.frames(), request)
        finally:
            self.bus.enabled(False)
        return found

    # --- leer

    def read(self, request):
        found = self.find(request)
        self.reading, self.nodes = uuid.uuid4().hex[:8], {}
        if not found:
            return {"lectura": self.reading, "elementos": [], "fijo": True}
        if len(found) > 1:
            return {"error": "repetida", "detalle": "hay varias ventanas iguales; enfoca antes la que quieras"}
        node, app = found[0][0], found[0][2]
        if pantalla.sensitive_window({"app_id": app}):
            return {"error": "clave", "detalle": "es una aplicación de contraseñas o claves"}
        tree, hidden = self.tree(node, bool(request.get("todo")))
        items = self.items(tree)
        if not items and not hidden and not request.get("todo"):
            # Hay ventanas que no dicen qué se ve (minimizadas, algunas hechas como una web).
            items = self.items(self.tree(node, True)[0])
        out = {"lectura": self.reading, "elementos": items, "fijo": True}
        if hidden and not any(item["t"] != "Text" for item in items):
            out["cerrada"] = True
        return out

    def tree(self, root, everything):
        """Los elementos de la ventana en orden, cada uno con su padre. Por niveles: todas
        las preguntas de un nivel van juntas."""
        top = {"node": root, "parent": None, "kids": []}
        level, count, hidden, limit = [top], 0, False, self.clock() + SECONDS
        while level and count < NODES and self.clock() < limit:
            count += len(level)
            replies = self.bus.many([q for e in level for q in (
                accessible(e["node"], "GetRole"), accessible(e["node"], "GetState"), prop(e["node"], "Name"),
                accessible(e["node"], "GetInterfaces"))])
            deeper = []
            for n, e in enumerate(level):
                role, state, name, interfaces = replies[4 * n:4 * n + 4]
                e["role"] = role[0] if role else 0
                e["state"] = bits(state)
                e["name"] = clean(variant(name))
                e["has"] = {i.removeprefix(ATSPI) for i in (interfaces or ([],))[0]}
                if role and (everything or e is top or has(e, SHOWING)):
                    deeper.append(e)
            # Una hoja de cálculo tiene millones de celdas: esas no se recorren.
            lists = [e for e in deeper if has(e, MANAGES)]
            for e, total in zip(lists, self.bus.many([prop(e["node"], "ChildCount") for e in lists]), strict=True):
                if not 0 < variant(total, 0) <= CHILDREN:
                    deeper.remove(e)
            children = self.bus.many([accessible(e["node"], "GetChildren") for e in deeper])
            level = []
            for e, kids in zip(deeper, children, strict=True):
                for index, kid in enumerate((kids or ([],))[0]):
                    if kid[1] == NULL:
                        hidden = True
                        continue
                    e["kids"].append({"node": tuple(kid), "parent": e, "kids": [], "index": index})
                level += e["kids"]
        out, stack = [], [top]
        while stack:
            e = stack.pop()
            if "role" in e and (everything or e is top or has(e, SHOWING)):
                out.append(e)
                stack += reversed(e["kids"])
        return out[1:], hidden

    def items(self, tree):
        """Lo que se enseña de la ventana, con el formato de apps_windows."""
        shown = [e for e in tree if e["role"] in KINDS]
        for e in shown:
            e["source"] = prop(e["node"], "Name")
        self.names([e for e in shown if not e["name"]])
        acting = [e for e in shown if "Action" in e["has"] and KINDS[e["role"]] not in ("Text", "Edit")]
        for e, actions in zip(acting, self.actions(acting), strict=True):
            e["press"] = press_action(actions, KINDS[e["role"]] in ("MenuItem", "ComboBox"))
        kept = []
        for e in shown:
            e["t"] = kind = KINDS[e["role"]]
            if kind == "Edit" and not has(e, EDITABLE) and e["role"] != PASSWORD:
                e["t"] = kind = "Text"
            elif kind == "Text" and has(e, EDITABLE):
                e["t"] = kind = "Edit"
            if not e["name"] and kind in ROWS:
                e["name"], e["labels"] = labels(e), True
        for e in shown:
            if not e["name"] and e["t"] == "CheckBox":
                borrow(e)
            if e["name"] or e["t"] == "Edit":
                kept.append(e)
        for e in kept:
            merge(e)
        kept = [e for e in kept if not e.get("merged") and not repeated(e)]
        self.values(kept)
        out = []
        for number, e in enumerate(kept, 1):
            self.nodes[number] = e
            item = {"i": number, "t": e["t"], "n": e["name"]}
            if e["role"] == PASSWORD or masked(e.get("value")):
                item["pw"] = 1
            elif e.get("value"):
                item["v"] = e["value"]
            if e["t"] in ("CheckBox", "RadioButton") or e["role"] == TOGGLE:
                item["st"] = 2 if has(e, INDETERMINATE) else int(has(e, CHECKED) or has(e, PRESSED))
                if e["t"] == "RadioButton":
                    item["sel"] = bool(item.pop("st"))
            elif has(e, SELECTED):
                item["sel"] = True
            if popup(e):
                item["menu"] = 1
            if has(e, EXPANDABLE):
                item["ex"] = int(has(e, EXPANDED))
            if e["t"] != "Text" and not (has(e, SENSITIVE) or has(e, ENABLED)):
                item["des"] = 1
            out.append(item)
        return out

    def actions(self, acting):
        """Los nombres de lo que se puede hacer con cada elemento."""
        found = [[str(a[0]) for a in (actions or ([],))[0]] for actions in
                 self.bus.many([(*e["node"], ATSPI + "Action", "GetActions") for e in acting])]
        # Las hechas como una web los dejan en blanco en la lista y los dan de uno en uno.
        blank = [(n, i) for n, names in enumerate(found) for i, name in enumerate(names[:4]) if not name]
        for (n, i), name in zip(blank, self.bus.many([
                (*acting[n]["node"], ATSPI + "Action", "GetName", "i", (i,)) for n, i in blank]), strict=True):
            found[n][i] = str(name[0]) if name else ""
        return found

    def names(self, nameless):
        """Lo que no dice su nombre: su descripción o la etiqueta que tiene al lado."""
        described = self.bus.many([prop(e["node"], "Description") for e in nameless])
        for e, text in zip(nameless, described, strict=True):
            if clean(variant(text)):
                e["name"], e["source"] = clean(variant(text)), prop(e["node"], "Description")
        rest = [e for e in nameless if not e["name"] and KINDS[e["role"]] not in ("Text", *ROWS)]
        found = []
        for e, sets in zip(rest, self.bus.many([accessible(e["node"], "GetRelationSet") for e in rest]), strict=True):
            target = next((nodes[0] for kind, nodes in (sets or ([],))[0] if kind == LABELLED_BY and nodes), None)
            if target:
                found.append((e, prop(tuple(target), "Name")))
        for (e, source), text in zip(found, self.bus.many([q for _, q in found]), strict=True):
            e["name"], e["source"] = clean(variant(text)), source

    def values(self, kept):
        written = [e for e in kept if e["t"] in ("Edit", "ComboBox") and "Text" in e["has"] and e["role"] != PASSWORD]
        for e, text in zip(written, self.bus.many([text_of(e) for e in written]), strict=True):
            e["value"] = clean(text[0] if text else "")[:300]
        numbers = [e for e in kept if e["t"] in ("Slider", "Spinner") and "Value" in e["has"]]
        for e, value in zip(numbers, self.bus.many([prop(e["node"], "CurrentValue", "Value") for e in numbers]),
                            strict=True):
            e["value"] = f"{variant(value, 0):g}"

    # --- usar

    def one(self, *call, timeout=3.0):
        return self.bus.many([call], timeout)[0]

    def state(self, e):
        found = self.one(*accessible(e["node"], "GetState"))
        return bits(found) if found else None

    def use(self, e, request):
        """Antes de tocar nada se mira otra vez qué es: pudo cambiar desde la lectura."""
        state = self.state(e)
        role = self.one(*accessible(e["node"], "GetRole"))
        if state is None or not role or state >> DEFUNCT & 1:
            return {"error": "cambio"}
        name = request["nombre"]
        if not e.get("labels"):
            now = clean(variant(self.one(*e["source"])))
            if now != name:
                return {"error": "nombre", "ahora": now}
        elif any(clean(variant(self.one(*prop(k["node"], "Name")))) != k["name"] for k in e["texts"]):
            return {"error": "cambio"}
        if role[0] == PASSWORD:
            return {"error": "clave"}
        e["state"] = state
        if not (has(e, SENSITIVE) or has(e, ENABLED)):
            return {"error": "inactivo", "detalle": "está desactivado ahora mismo"}
        return self.write(e, str(request["texto"])) if request["accion"] == "escribir" else self.press(e)

    def write(self, e, text):
        if "EditableText" in e["has"]:
            before = self.one(*text_of(e))
            if before and masked(before[0]):
                return {"error": "clave"}
            done = self.one(*e["node"], ATSPI + "EditableText", "SetTextContents", "s", (text,))
            after = self.one(*text_of(e))
            if done and done[0] and after and (after != before or clean(after[0]) == clean(text)[:300]):
                return {"hecho": "escrito"}
        return {"hecho": "enfocado"} if self.focus(e) else {
            "error": "sin_cursor", "detalle": "no deja poner el cursor desde fuera (si ya está ahí, sirve escribir)"}

    def press(self, e):
        if e.get("press") is not None:
            node = e.get("inner", e)["node"]
            before = is_on(self.state(e.get("inner", e)))
            done = self.one(*node, ATSPI + "Action", "DoAction", "i", (e["press"],))
            if not done or not done[0]:
                return {"error": "no respondió al pulsarlo"}
            out = {"hecho": "pulsado"}
            if e["t"] == "CheckBox" or popup(e):
                on = self.settled(e.get("inner", e), before)
                if not popup(e):
                    out = {"hecho": "cambiado", "st": int(on)}
                elif on:
                    out = {"hecho": "desplegado"}
            return out
        parent = e["parent"]
        while parent and "Selection" not in parent.get("has", ()) and len(parent["kids"]) < 2:
            e, parent = parent, parent["parent"]
        if parent and "Selection" in parent.get("has", ()):
            done = self.one(*parent["node"], ATSPI + "Selection", "SelectChild", "i", (e["index"],))
            if done and done[0]:
                return {"hecho": "elegido"}
        return {"hecho": "elegido"} if self.focus(e) else {"error": "sin_accion", "detalle": "no se deja pulsar"}

    def settled(self, e, before):
        """Si quedó encendido. GTK tarda unas décimas en decirlo."""
        for _ in range(8):
            self.sleep(0.08)
            on = is_on(self.state(e))
            if on != before:
                break
        return on

    def focus(self, e):
        if "Component" not in e["has"]:
            return False
        done = self.one(*e["node"], ATSPI + "Component", "GrabFocus")
        return bool(done and done[0])

    def focused(self, number):
        """Si el cursor está de verdad en ese elemento, en algo de dentro o, si es el elegido
        de una lista, en la lista."""
        e = self.nodes.get(number)
        if not e:
            return False
        if any((self.state(x) or 0) >> FOCUSED & 1 for x in itertools.islice(inside(e), 20)):
            return True
        box = holder(e)
        return bool(box and (self.state(e) or 0) >> SELECTED & 1 and (self.state(box) or 0) >> FOCUSED & 1)

    def place(self, number):
        """Pone el cursor en ese elemento, si la aplicación lo permite."""
        with self.lock:
            e = self.nodes.get(number)
            if not e or self.focused(number):
                return bool(e)
            box = holder(e)
            if not self.focus(e) and not (box and self.focus(box)):
                return False
            self.sleep(0.1)
            return self.focused(number)


def holder(e):
    """La lista de donde se elige ese elemento."""
    if e["t"] not in ROWS:
        return None
    parent = e["parent"]
    while parent and "Selection" not in parent.get("has", ()):
        parent = parent["parent"]
    return parent


def bits(state):
    """GetState contesta con dos números de 32 bits: aquí, uno solo."""
    low, high = (*(state[0] if state else ()), 0, 0)[:2]
    return low | high << 32


def has(e, state):
    return bool(e["state"] >> state & 1)


def is_on(state):
    return bool((state or 0) >> CHECKED & 1 or (state or 0) >> PRESSED & 1)


def text_of(e):
    return (*e["node"], ATSPI + "Text", "GetText", "ii", (0, 300))


def inside(e):
    yield e
    for kid in e["kids"]:
        yield from inside(kid)


def labels(e):
    """El nombre de una fila que no lo dice: sus primeros textos. Se guardan en «texts»
    para comprobar al usarla que sigue siendo la misma."""
    e["texts"] = [k for k in itertools.islice(inside(e), 1, 40)
                  if k.get("name") and not k.get("labels") and KINDS.get(k.get("role")) == "Text"][:3]
    return clean(" · ".join(dict.fromkeys(k["name"] for k in e["texts"])))


def repeated(e):
    """Si ya se enseña otra vez: el texto de un botón, o la fila que envuelve a su celda."""
    if e["t"] == "Text":
        parent = e["parent"]
        while parent:
            if parent.get("t") not in (None, "Text", "Edit") and e["name"] in parent["name"]:
                return True
            parent = parent["parent"]
        return False
    return e.get("press") is None and e["t"] in ROWS and any(
        k.get("name") == e["name"] and k.get("t") in ROWS for k in itertools.islice(inside(e), 1, 40))


def borrow(e):
    """Un interruptor sin nombre dentro de una fila se llama como ella y se enseña en su lugar."""
    parent = e["parent"]
    while parent and parent.get("t") not in ROWS:
        parent = parent["parent"]
    if parent and parent["name"]:
        e["name"] = parent["name"]
        parent["merged"] = parent.get("press") is None
        if parent.get("labels"):
            e["labels"], e["texts"] = True, parent["texts"]
        else:
            e["source"] = parent["source"]


def merge(e):
    """GTK hace los menús y desplegables con dos piezas que se llaman igual: la de fuera, que
    no se pulsa, y un botón dentro. Las webs, filas con un botón. Se enseña la de fuera y se
    pulsa la de dentro."""
    if e["t"] not in ("Button", "ComboBox", *ROWS) or e.get("press") is not None:
        return
    inner = next((k for k in itertools.islice(inside(e), 1, 20)
                  if k.get("press") is not None and k["name"] == e["name"] and k["t"] != "CheckBox"), None)
    if inner:
        e["press"], e["inner"], inner["merged"] = inner["press"], inner, True


def popup(e):
    return "inner" in e and e["t"] not in ROWS


def masked(text):
    return bool(text) and set(str(text)) <= MASKS


def like_a_web(pid, proc="/proc"):
    """Si el programa lleva dentro un navegador (Electron): está en su carpeta. La de una
    aplicación en su caja (Flatpak) se mira desde su propia raíz."""
    try:
        folder = os.path.dirname(os.readlink(f"{proc}/{int(pid)}/exe"))
        return any(os.path.exists(f"{root}{folder}/{menu_web.ENGINE}") for root in (f"{proc}/{int(pid)}/root", ""))
    except (OSError, TypeError, ValueError):
        return False


class Desk:
    """El escritorio de pantalla.py con lo que apps_windows.Apps pide a las ventanas."""

    def __init__(self, desk=None, sleep=time.sleep):
        self.desk, self.sleep = desk or pantalla.desktop(), sleep

    def windows(self):
        return self.desk.windows()

    def check(self):
        pantalla.check_control(self.desk)

    def _focus(self, ident):
        self.desk.prepare()
        self.front(ident)

    def front(self, ident):
        window = next((w for w in self.windows() if w["id"] == ident), None)
        if window is None:
            raise AppError("Esa ventana ya no está abierta.")
        if not window.get("is_focused"):
            self.desk.act("enfocar", window)
            for _ in range(10):
                self.sleep(0.1)
                if self.in_front(ident):
                    break

    def in_front(self, ident):
        self.check()
        return any(w["id"] == ident and w.get("is_focused") for w in self.windows())

    def type_text(self, text, check):
        self.desk.type_text(text, check)

    def press(self, combos, check):
        self.desk.press(combos, check)


class Apps(apps_windows.Apps):
    """Las ventanas de Linux por sus elementos, con las reglas de apps_windows.Apps."""

    def __init__(self, windows=None, worker=None, sleep=time.sleep):
        super().__init__(windows or Desk(), worker or Worker(), sleep)

    def request(self, window, todo):
        return {**super().request(window, todo), "titulo": window.get("title"), "app": window.get("app_id"),
                "pid": window.get("pid"), "delante": window.get("is_focused")}

    def read(self, ventana=None, buscar=None, todo=False, desde=0):
        self.windows.check()
        return super().read(ventana, buscar, todo, desde)

    def use(self, ref, que, texto=None, intro=False, envia=False):
        self.windows.check()
        return super().use(ref, que, texto, intro, envia)

    def before(self, item):
        # Un menú que se abre en una ventana de detrás se cierra solo.
        if item.get("menu") or item["t"] in ("ComboBox", "MenuItem", "SplitButton"):
            self.windows.front(self.window["id"])

    def nothing(self, result):
        if (self.window.get("app_id") or "").lower() not in menu_web.EDITORS and \
                (result.get("cerrada") or like_a_web(self.window.get("pid"))):
            return ("Esta aplicación es como una web y, tal como se abrió, no enseña sus botones. Usa leer_pantalla "
                    f"o capturar_pantalla. Solo si el usuario lo pide, ciérrala y ábrela así: {ELECTRON}")
        return super().nothing(result)

    def by_hand(self, result, texto, intro, number=None):
        """Teclear o Enter, con la ventana delante y el cursor en ese elemento."""
        ident = self.window["id"]
        self.windows._focus(ident)
        if not self.worker.place(number):
            done, then = {"escrito": ("Quedó escrito", "Busca un botón que haga lo mismo o sigue con la pantalla."),
                          "elegido": ("Quedó elegido", "Si es un archivo o una carpeta, ábrelo por su ruta; si no, "
                                                       "sigue con la pantalla.")}.get(
                result.get("hecho"), ("No escribí nada", "Sigue con la pantalla."))
            raise AppError(f"{done}, pero esta aplicación no deja poner el cursor ahí desde fuera y no pulsé Enter. "
                           f"{then}")
        self.sleep(0.1)

        def check():
            if not self.windows.in_front(ident):
                raise AppError("Otra ventana se puso delante; no escribo ni pulso en ella.")
            if not self.worker.focused(number):
                raise AppError("El cursor ya no está en ese elemento; no escribo ni pulso ahí.")
        if texto:
            self.windows.type_text(str(texto), check)
        if intro:
            self.windows.press([([], "Return")], check)
