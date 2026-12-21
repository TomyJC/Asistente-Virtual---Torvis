"""La pantalla en GNOME: ventanas, capturas, teclado y ratón.

- Ventanas, monitores, diálogos y puntero: la extensión de Torvis
  (gnome_extension/), porque GNOME no se lo dice a nadie de fuera. Devuelve lo
  mismo que el script de KWin de pantalla_kde.py.
- Imagen, teclado y ratón: el portal, con un solo permiso (portal.py). Cada
  captura es un fotograma que GStreamer lee de PipeWire y deja en memoria.
"""
import io
import json
import os
import subprocess

from . import portal
from .pantalla import ScreenError, missing, require
from .pantalla_portal import Bus, Portal, touches

SHELL = "org.gnome.Shell"
PATH = INTERFACE = "org.torvis.Escritorio"


class Extension(Bus):
    # El nombre org.gnome.Shell solo lo tiene GNOME Shell: nadie puede fingir la respuesta.
    NAME, BUS = "GNOME", SHELL

    def ask(self, method, signature=None, body=()):
        try:
            return self.call("/" + PATH.replace(".", "/"), INTERFACE, method, signature, body)[0]
        except ScreenError:
            if self.locked():
                raise ScreenError("La pantalla está bloqueada; no la miro ni toco el teclado o el ratón.") from None
            raise ScreenError("La extensión de Torvis no está activa en GNOME. Instálala con «torvis --install-gnome», "
                              "cierra la sesión y vuelve a entrar.") from None

    def locked(self):
        try:
            return self.call("/org/gnome/ScreenSaver", "org.gnome.ScreenSaver", "GetActive",
                             bus="org.gnome.ScreenSaver")[0]
        except ScreenError:
            return False


class Gnome(Portal):
    """El escritorio GNOME, con los mismos métodos que pantalla.Niri."""
    NAME = "GNOME"
    # GNOME compone los acentos aparte y le llegan a la aplicación por otro
    # canal que las demás teclas: muy seguidas, salía «esát» por «está».
    PAUSE, PAUSE_DEAD = 0.003, 0.03

    def __init__(self, extension=None, control=None):
        super().__init__(control or portal.Control(portal.Llavero("gnome"), screen=True))
        self.extension = extension or Extension()

    def state(self):
        return json.loads(self.extension.ask("Estado"))

    def locked(self, state):
        return state["bloqueada"]

    def prepare(self, method="open_input"):
        self.state()    # sin extensión o con la pantalla bloqueada, ni pedir el permiso
        super().prepare(method)

    def visible_windows(self, outputs=None):
        """En la vista de actividades salen en miniatura las de todos los escritorios."""
        state = self.state()
        if state["vista"]:
            return [self._window(w, state) for w in state["ventanas"] if not w["oculta"]]
        return super().visible_windows(outputs)

    def do(self, accion, window, destino):
        ident = window["uuid"] if window else ""
        if not self.extension.ask("Ventana", "sss", (accion, ident, str(destino or ""))):
            raise ScreenError("Esa ventana o ese escritorio ya no existe.")

    def layout(self):
        """La distribución de teclado activa ahora («es+dvorak»)."""
        keyboard = self.state()["teclado"]
        layout, _, variant = keyboard["distribucion"].partition("+")
        return layout or "us", variant, keyboard["opciones"]

    def _no_caps(self):
        if self.state()["mayusculas"]:
            raise ScreenError("Bloq Mayús está activado y el texto saldría al revés. Quítalo y repítelo.")

    def _not_shared(self):
        self.control.reset()
        return ScreenError("Ese monitor no está compartido con Torvis. Pídemelo otra vez y elige todos los "
                           "monitores en el diálogo.")

    # --- captura

    def _shared(self, geometry):
        """Si se comparten todos los monitores de esa zona: si no, saldría un hueco negro."""
        shared = [(*position, *size) for _, position, size in self.control.streams]
        screens = [(o.x, o.y, o.width, o.height) for o in self.outputs()]
        return all(any(touches(screen, s) for s in shared) for screen in screens if touches(screen, geometry))

    def grab(self, output=None, geometry=None):
        """Un trozo de la pantalla en coordenadas lógicas."""
        from PIL import Image
        require("gst-launch-1.0")
        if output is not None:
            geometry = output.x, output.y, output.width, output.height
        self.prepare("open")
        x, y, w, h = geometry
        if not self._shared(geometry):
            # Un monitor nuevo, o dos iguales y sin número de serie, que GNOME
            # confunde al recordar el permiso: se pregunta otra vez.
            self.control.reset()
            self.prepare("open")
            if not self._shared(geometry):
                raise self._not_shared()
        result = Image.new("RGB", (w, h))
        for node, (left, top), size in self.control.streams:
            if touches((left, top, *size), geometry):
                image = self._frame(node)
                if image.size != tuple(size):
                    image = image.resize(tuple(size), Image.Resampling.LANCZOS)
                result.paste(image, (left - x, top - y))
        return result

    def _frame(self, node):
        from PIL import Image
        fd = self._input("remote")
        try:
            result = subprocess.run(
                ["gst-launch-1.0", "-q", "pipewiresrc", f"fd={fd}", f"path={node}", "num-buffers=1", "!",
                 "videoconvert", "!", "pngenc", "compression-level=1", "!", "fdsink", "fd=1"],
                env={**os.environ, "LC_ALL": "C"}, stdin=subprocess.DEVNULL, capture_output=True,
                pass_fds=[fd], timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ScreenError("GStreamer no pudo hacer la captura.") from exc
        finally:
            os.close(fd)
        if b"no element" in result.stderr:
            raise missing("gst-launch-1.0")
        try:
            image = Image.open(io.BytesIO(result.stdout))
            image.load()
        except OSError as exc:
            raise ScreenError("GStreamer no pudo hacer la captura.") from exc
        return image.convert("RGB")

