"""El escritorio en que corre Torvis: niri, KDE Plasma, GNOME u otro.

El núcleo (voz, motores, conectores) no depende del escritorio. Lo que sí
cambia de uno a otro se decide aquí: cómo se llama, cómo se abre una
aplicación y qué le cuenta el prompt al modelo. Solo biblioteca estándar: lo
usan el agente y las reglas de permisos.

Se detecta con $XDG_CURRENT_DESKTOP, que GNOME, Plasma y niri pasan a los
servicios de usuario de systemd, y con $NIRI_SOCKET por si acaso.
"""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Escritorio:
    id: str          # niri, kde, gnome u otro
    nombre: str      # para el prompt: «el compositor Niri», «KDE Plasma»…
    abrir: str       # orden con que se abre una aplicación, sin el programa
    extra: str = ""  # lo que el modelo debe saber de este escritorio

    def prompt(self):
        """Cómo abrir aplicaciones y manejar el escritorio, en una o dos frases."""
        text = (f"Para abrir aplicaciones usa {self.abrir} <programa> con el ejecutable "
                "instalado; comprueba primero con command -v que existe.")
        return f"{self.extra} {text}" if self.extra else text


NIRI = Escritorio("niri", "el compositor Niri", "niri msg action spawn --",
                  "Usa niri msg para el escritorio. No confundas un escritorio de Niri con una "
                  "pestaña del navegador.")
KDE = Escritorio("kde", "el escritorio KDE Plasma", "setsid -f")
GNOME = Escritorio("gnome", "el escritorio GNOME", "setsid -f")
OTRO = Escritorio("otro", "un escritorio de Linux", "setsid -f")

TODOS = {e.id: e for e in (NIRI, KDE, GNOME, OTRO)}


def detect(env=None):
    """El escritorio de esta sesión. $XDG_CURRENT_DESKTOP puede traer varios
    nombres separados por «:» («ubuntu:GNOME», «KDE»)."""
    env = os.environ if env is None else env
    names = {n.strip().lower() for n in env.get("XDG_CURRENT_DESKTOP", "").split(":") if n.strip()}
    if "niri" in names or env.get("NIRI_SOCKET"):
        return NIRI
    if "kde" in names or env.get("KDE_FULL_SESSION") == "true":
        return KDE
    if "gnome" in names:
        return GNOME
    return OTRO
