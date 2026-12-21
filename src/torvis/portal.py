"""Teclado y ratón por el portal RemoteDesktop de xdg-desktop-portal.

El escritorio pregunta al usuario, una vez, si Torvis puede manejar el teclado
y el ratón; con la casilla de recordarlo, las siguientes no pregunta. No hace
falta ydotool ni acceso a /dev/uinput, y el usuario ve cuándo está en uso y
puede cortarlo.

En GNOME la misma sesión da además la imagen de los monitores (ScreenCast): su
portal de capturas solo atiende a la aplicación enfocada, y por voz no lo es
Torvis.
"""
import secrets
import time
from functools import partial

APP = "torvis"            # torvis.desktop: el diálogo dice «Torvis» y enseña su icono
WAIT_USER = 90            # segundos para contestar al permiso
KEYBOARD, POINTER = 1, 2
UNTIL_REVOKED = 2         # persist_mode
SERVICE = "torvis.portal"
BUTTONS = {"izquierdo": 0x110, "derecho": 0x111, "medio": 0x112}

BUS = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"


CUT = "Se cortó el permiso de usar la pantalla. No sigo en esta orden."
BOTH = KEYBOARD | POINTER


class PortalError(Exception):
    """Un fallo que se explica al usuario tal cual."""


class Llavero:
    """El permiso recordado, en el llavero. Sin llavero, se pregunta cada vez."""

    def __init__(self, account):
        self.account = account

    def read(self):
        from . import credentials
        try:
            return credentials.backend().get_password(SERVICE, self.account)
        except Exception:
            return None

    def save(self, token):
        from . import credentials
        try:
            credentials.backend().set_password(SERVICE, self.account, token)
        except Exception:
            pass

    def forget(self):
        from . import credentials
        try:
            credentials.backend().delete_password(SERVICE, self.account)
        except Exception:
            pass


class Control:
    """Una sesión de teclado y ratón, y con «screen», también de imagen. Se abre
    con la primera acción y dura lo que el proceso."""

    def __init__(self, store, connect=None, screen=False):
        self.store = store
        self.screen = screen
        self.devices = 0
        self.streams = []       # (nodo de PipeWire, (x, y), (ancho, alto)) de cada monitor
        self.connect = connect
        self.conn = None
        self.session = None
        self.cut = False

    # --- D-Bus

    def _call(self, interface, method, signature=None, body=()):
        from jeepney import DBusAddress, MessageType, new_method_call
        address = DBusAddress(PATH, bus_name=BUS, interface=interface)
        reply = self.conn.send_and_get_reply(new_method_call(address, method, signature, body), timeout=10)
        if reply.header.message_type is MessageType.error:
            raise PortalError(str(reply.body[0] if reply.body else "error")[:200])
        return reply.body

    def _request(self, method, signature, *args, timeout=10, interface="RemoteDesktop"):
        """Un método que responde con una señal Response: (código, datos)."""
        from jeepney import MatchRule, message_bus
        token = "torvis" + secrets.token_hex(8)
        sender = self.conn.unique_name[1:].replace(".", "_")
        rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response",
                         path=f"{PATH}/request/{sender}/{token}")
        self.conn.send_and_get_reply(message_bus.AddMatch(rule), timeout=10)
        *rest, options = args
        with self.conn.filter(rule) as queue:
            self._call(f"org.freedesktop.portal.{interface}", method, signature,
                       (*rest, {**options, "handle_token": ("s", token)}))
            code, data = self.conn.recv_until_filtered(queue, timeout=timeout).body
        return code, {key: value[1] for key, value in data.items()}

    def open(self):
        if self.cut:
            raise PortalError(CUT)
        if self.session:
            return
        try:
            self._open()
        except TimeoutError:
            self.close()
            raise PortalError("Nadie contestó a la pregunta de si Torvis puede usar el teclado y el ratón. "
                              "Pídemelo otra vez y elige «Permitir».") from None
        except OSError as exc:
            self.close()
            raise PortalError("No pude hablar con el portal del escritorio (xdg-desktop-portal).") from exc
        except PortalError:
            self.close()
            raise

    def _open(self):
        if self.connect is None:
            from jeepney.io.blocking import open_dbus_connection
            self.connect = partial(open_dbus_connection, enable_fds=self.screen)
        self.conn = self.connect()
        try:    # tiene que ser lo primero que se le pide al portal
            self._call("org.freedesktop.host.portal.Registry", "Register", "sa{sv}", (APP, {}))
        except PortalError:
            pass    # sin torvis.desktop, el diálogo dirá «una aplicación»
        code, data = self._request("CreateSession", "a{sv}",
                                   {"session_handle_token": ("s", "torvis" + secrets.token_hex(8))})
        if code:
            raise PortalError("El escritorio no deja controlar el teclado y el ratón.")
        session = data["session_handle"]
        options = {"types": ("u", BOTH), "persist_mode": ("u", UNTIL_REVOKED)}
        saved = self.store.read()
        if saved:
            options["restore_token"] = ("s", saved)
        self._request("SelectDevices", "oa{sv}", session, options)
        if self.screen:     # todos los monitores (1) que elija, sin el puntero (1)
            self._request("SelectSources", "oa{sv}", session, {
                "types": ("u", 1), "multiple": ("b", True), "cursor_mode": ("u", 1)}, interface="ScreenCast")
        code, data = self._request("Start", "osa{sv}", session, "", {}, timeout=WAIT_USER)
        self.devices = data.get("devices", 0)
        self.streams = [(node, props["position"][1] if "position" in props else (0, 0), props["size"][1])
                        for node, props in data.get("streams", ())]
        if self.screen and (code or not self.streams):
            raise PortalError("No diste permiso para ver la pantalla.")
        if code or not self.screen and not self.controls():
            raise PortalError("No diste permiso para usar el teclado y el ratón.")
        token = data.get("restore_token")
        if token and token != saved:
            self.store.save(token)
        self.session = session

    def controls(self):
        return self.devices & BOTH == BOTH

    def reset(self):
        """Olvida la decisión guardada: si no, no volvería a preguntar nunca."""
        self.store.forget()
        self.close()

    def open_input(self):
        """Como open(), pero con teclado y ratón: en GNOME se puede compartir
        la pantalla sin ellos, y esa decisión también se recuerda."""
        self.open()
        if not self.controls():
            self.reset()
            raise PortalError("Compartiste la pantalla sin teclado ni ratón. Pídemelo otra vez y activa "
                              "«Permitir la interacción remota» en el diálogo.")

    def remote(self):
        """Un descriptor de PipeWire para leer la imagen. Lo cierra quien llama."""
        self.open()
        try:
            return self._call("org.freedesktop.portal.ScreenCast", "OpenPipeWireRemote", "oa{sv}",
                              (self.session, {}))[0].to_raw_fd()
        except (PortalError, OSError) as exc:
            self.cut = True
            self.close()
            raise PortalError(CUT) from exc

    def close(self):
        conn, self.conn, self.session = self.conn, None, None
        if conn is not None:
            conn.close()

    def _notify(self, method, signature, *args):
        self.open_input()
        try:
            self._call("org.freedesktop.portal.RemoteDesktop", method, "oa{sv}" + signature,
                       (self.session, {}, *args))
        except (PortalError, OSError) as exc:
            # El usuario lo cortó desde el escritorio: no volver a abrirlo solo.
            self.cut = True
            self.close()
            raise PortalError(CUT) from exc

    # --- acciones

    def stroke(self, code, mods=(), pause=0.002):
        """Una tecla (código evdev) con sus modificadores, siempre soltados."""
        held = []
        try:
            for item in (*mods, code):
                self._notify("NotifyKeyboardKeycode", "iu", item, 1)
                held.append(item)
        finally:
            for item in reversed(held):
                if not self.cut:
                    self._notify("NotifyKeyboardKeycode", "iu", item, 0)
        time.sleep(pause)

    def motion(self, dx, dy):
        self._notify("NotifyPointerMotion", "dd", float(dx), float(dy))

    def button(self, name, times=1):
        for _ in range(times):
            for state in (1, 0):
                self._notify("NotifyPointerButton", "iu", BUTTONS[name], state)
            time.sleep(0.06)

    def wheel(self, axis, steps):
        """axis: 0 vertical (positivo, hacia abajo), 1 horizontal (a la derecha)."""
        for _ in range(abs(steps)):
            self._notify("NotifyPointerAxisDiscrete", "ui", axis, 1 if steps > 0 else -1)
            time.sleep(0.01)
