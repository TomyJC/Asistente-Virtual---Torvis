"""Que la ventana se pueda leer y quepa, sin Qt: el tamaño de letra que pide el sistema y
el de la ventana en pantallas pequeñas o con mucho zoom.
"""
import os
import subprocess

from .. import sistema

BASE = (760, 680)       # la ventana cuando sobra sitio
FRAME = (24, 56)        # lo que ocupan el marco y el título, que Qt no cuenta
PANEL = 48              # la barra del escritorio, cuando el sistema no dice cuánto ocupa
MIN, MAX = 1.0, 2.0     # más pequeña que la de serie no se lee; más grande no cabe


def _ask(*command):
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _windows():
    """Configuración → Accesibilidad → Tamaño del texto, en tanto por ciento."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as key:
            return winreg.QueryValueEx(key, "TextScaleFactor")[0] / 100
    except (OSError, TypeError):
        return 1.0


def del_sistema(env=None, ask=_ask):
    """Cuánto agranda la letra el escritorio: 1.0, como viene de serie."""
    if sistema.WINDOWS:
        return _windows()
    desktop = (os.environ if env is None else env).get("XDG_CURRENT_DESKTOP", "").lower()
    try:
        if "kde" in desktop:
            # «Noto Sans,10,-1,…»: diez puntos es lo de serie.
            font = ask("kreadconfig6", "--group", "General", "--key", "font").split(",")
            return float(font[1]) / 10 if len(font) > 1 else 1.0
        schema = "org.cinnamon.desktop.interface" if "cinnamon" in desktop else "org.gnome.desktop.interface"
        return float(ask("gsettings", "get", schema, "text-scaling-factor") or 1)
    except ValueError:
        return 1.0


def escala(choice, system):
    """La de Ajustes («130») o, en automático, la del sistema; nunca fuera de lo legible."""
    try:
        value = float(choice) / 100
    except (TypeError, ValueError):
        value = system
    return max(MIN, min(MAX, value))


def cabe(area, scale=1.0):
    """(ancho, alto) de la ventana para una pantalla con ese sitio libre. Un portátil al 150 % deja
    unos 670 puntos de alto: con el tamaño de siempre, los botones de abajo quedaban fuera."""
    # La letra grande pide más ventana, pero solo si la hay.
    grown = min(scale, 1.4)
    return tuple(max(1, min(round(size * grown), room - frame)) for size, room, frame in zip(BASE, area, FRAME,
                                                                                         strict=True))
