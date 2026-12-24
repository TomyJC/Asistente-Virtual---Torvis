"""El escritorio en que corre Torvis: niri, KDE Plasma, GNOME, Hyprland, Sway u otro.

El núcleo (voz, motores, conectores) no depende del escritorio. Lo que sí
cambia de uno a otro se decide aquí: cómo se llama, cómo se abre una
aplicación y qué le cuenta el prompt al modelo. Solo biblioteca estándar: lo
usan el agente y las reglas de permisos.

Se detecta con $XDG_CURRENT_DESKTOP, que GNOME, Plasma y niri pasan a los
servicios de usuario de systemd, y con la variable propia de cada compositor por
si acaso.
"""
import os
import shutil
from dataclasses import dataclass

from . import sistema

# Como servicio, Torvis se para con todo su grupo de procesos
# (KillMode=control-group), y «setsid» no saca de él: una app abierta así se
# cerraría al reiniciar Torvis, con lo que tuviera sin guardar. En su propio
# «scope» de systemd sigue abierta. policy.py y cotidiano.py aprueban esta
# orden exacta, sin más opciones.
APARTE = ("systemd-run", "--user", "--scope", "-q", "--")


def systemd():
    return os.path.isdir("/run/systemd/system") and shutil.which(APARTE[0]) is not None


def aparte(argv):
    """La orden para que un programa que abre Torvis siga vivo sin él. Uno que
    no existe se deja igual, para que falle al arrancarlo y no después."""
    return [*APARTE, *argv] if systemd() and shutil.which(argv[0]) else list(argv)


ABRIR = "setsid -f " + " ".join(APARTE) if systemd() else "setsid -f"


@dataclass(frozen=True)
class Escritorio:
    id: str          # niri, kde, gnome, hyprland, sway u otro
    nombre: str      # para el prompt: «el compositor Niri», «KDE Plasma»…
    abrir: str       # orden con que se abre una aplicación, sin el programa
    extra: str = ""  # lo que el modelo debe saber de este escritorio

    def prompt(self):
        """Cómo abrir aplicaciones y manejar el escritorio, en una o dos frases."""
        if not self.abrir:
            return self.extra
        text = (f"Para abrir aplicaciones usa {self.abrir} <programa> con el ejecutable "
                "instalado; comprueba primero con command -v que existe.")
        return f"{self.extra} {text}" if self.extra else text


NIRI = Escritorio("niri", "el compositor Niri", "niri msg action spawn --",
                  "Usa niri msg para el escritorio. No confundas un escritorio de Niri con una "
                  "pestaña del navegador.")
KDE = Escritorio("kde", "el escritorio KDE Plasma", ABRIR)
GNOME = Escritorio("gnome", "el escritorio GNOME", ABRIR)
HYPRLAND = Escritorio("hyprland", "el compositor Hyprland", ABRIR)
SWAY = Escritorio("sway", "el compositor Sway", ABRIR)
OTRO = Escritorio("otro", "un escritorio de Linux", ABRIR)

WINDOWS = Escritorio("windows", "Windows", "",
                     "Bash es Git Bash: ahí escribe las rutas entre comillas y con barras normales "
                     "(\"C:/Users/…\"). En Read, Write, Edit, Glob y Grep usa C:\\Users\\…. No uses rutas de red. "
                     "Para abrir una aplicación (por su nombre en la lista), una página o un documento, "
                     "usa la herramienta abrir; no uses Bash para eso. La música y el volumen, con las herramientas "
                     "de multimedia. No hay gio: para borrar, usa rm "
                     "solo si el usuario pidió borrarlo.")

TODOS = {e.id: e for e in (NIRI, KDE, GNOME, HYPRLAND, SWAY, OTRO)}      # los de Linux


def detect(env=None):
    """El escritorio de esta sesión. $XDG_CURRENT_DESKTOP puede traer varios
    nombres separados por «:» («ubuntu:GNOME», «KDE»)."""
    if env is None and sistema.WINDOWS:
        return WINDOWS
    env = os.environ if env is None else env
    names = {n.strip().lower() for n in env.get("XDG_CURRENT_DESKTOP", "").split(":") if n.strip()}
    if "niri" in names or env.get("NIRI_SOCKET"):
        return NIRI
    if "kde" in names or env.get("KDE_FULL_SESSION") == "true":
        return KDE
    if "gnome" in names:
        return GNOME
    if "hyprland" in names or env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return HYPRLAND
    if "sway" in names or env.get("SWAYSOCK"):
        return SWAY
    return OTRO
