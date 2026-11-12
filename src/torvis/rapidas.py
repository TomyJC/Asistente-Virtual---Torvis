"""Órdenes rápidas: frases fijas que Torvis resuelve sin consultar a Claude.

«Pausa», «siguiente», «sube el volumen», «escritorio 3» o «qué hora es» se
contestan en menos de medio segundo. La frase tiene que coincidir entera:
«pausa y abre el correo» no es una orden rápida y va a Claude, igual que
todo lo que no se reconoce aquí.

Solo hay acciones inofensivas y reversibles. Cerrar una ventana no está: en
modo conversación una frase de la tele no debe hacer perder trabajo.
"""
import re
import shutil
import subprocess
import time

from . import multimedia
from .policy import normalized

DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")
NUMBERS = {"uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
           "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}
SINK = "@DEFAULT_AUDIO_SINK@"
STEP = 10   # % por «sube» o «baja el volumen»

# Frases ya normalizadas (minúsculas, sin tildes ni signos) → acción.
MEDIA = {
    "pausar": r"(?:pausa|pausar|pausa la musica|pon pausa|para la musica|deten la musica|pausa la cancion)",
    "reproducir": r"(?:sigue|continua|reanuda|reanuda la musica|sigue la musica|continua la musica|play|dale play)",
    "siguiente": r"(?:siguiente|la siguiente|siguiente cancion|pasa la cancion|pasa de cancion|salta la cancion|"
                 r"salta esta|otra cancion|cambia de cancion|cambia la cancion)",
    "anterior": r"(?:anterior|la anterior|cancion anterior|la de antes|vuelve a la anterior|regresa la cancion)",
}
NOW_PLAYING = (r"(?:que suena|que esta sonando|que cancion es esta|que cancion es|como se llama esta cancion|"
               r"que cancion esta sonando)")
VOLUME_UP = r"(?:sube el volumen|sube volumen|mas volumen|subele|sube la musica|sube el sonido)"
VOLUME_DOWN = r"(?:baja el volumen|baja volumen|menos volumen|bajale|baja la musica|baja el sonido)"
VOLUME_SET = r"(?:pon el |sube el |baja el )?volumen (?:al |a )?(\d{1,3})(?: por ciento)?"
MUTE = r"(?:silencia|silencio|mute|silencia el sonido|quita el sonido)"
UNMUTE = r"(?:quita el silencio|activa el sonido|devuelve el sonido|pon el sonido)"
WORKSPACE = r"(?:ve al |ir al |cambia al |pasa al )?escritorio (\d{1,2}|" + "|".join(NUMBERS) + ")"
FULLSCREEN = r"(?:pantalla completa|ponlo en pantalla completa|pon la ventana en pantalla completa)"
MAXIMIZE = r"(?:maximiza|maximiza la ventana|maximizar)"
TIME = r"(?:que hora es|me dices la hora|dime la hora|que horas son|la hora)"
DATE = r"(?:que dia es hoy|que dia es|que fecha es hoy|que fecha es|a cuanto estamos|dime la fecha)"
# «pon / reproduce X». Lo genérico («pon algo tranquilo», «pon música») va a
# Claude, que sabe interpretarlo; aquí solo una petición concreta.
PLAY = r"(?:pon|ponme|reproduce|reproduceme|quiero escuchar)\s+(?:(la cancion|el album|el disco|la lista|musica de|"\
       r"canciones de|algo de|a)\s+)?(.+)"
NOT_A_SONG = re.compile(r"^(?:algo|una|un|musica|el volumen|volumen|la alarma|una alarma|un temporizador|"
                        r"un recordatorio|el escritorio|la pantalla|pausa|el sonido)\b")
KINDS = {"la cancion": "cancion", "el album": "album", "el disco": "album", "la lista": "lista",
         "musica de": "artista", "canciones de": "artista", "algo de": "artista", "a": "artista"}


def run(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=5, env=multimedia.session_env())
    return result.returncode == 0, result.stdout


class Quick:
    def __init__(self, media=None, now=time.localtime, runner=run, which=shutil.which):
        self.media = media or multimedia.Media()
        self.now = now
        self.run = runner
        self.which = which

    @staticmethod
    def clean(command):
        text = normalized(command)
        return re.sub(r"^(?:por favor )|(?: por favor)$", "", text).strip()

    def recognizes(self, command):
        """¿Es una orden rápida? Solo mira la frase; no ejecuta nada."""
        text = self.clean(command)
        return bool(text) and self._plan(text) is not None

    def handle(self, command):
        """La respuesta hablada, o None si no es una orden rápida (o si su
        orden falló: entonces la resuelve Claude)."""
        text = self.clean(command)
        plan = self._plan(text) if text else None
        if plan is None:
            return None
        try:
            return plan()
        except multimedia.MediaError as exc:
            return str(exc)

    def _plan(self, text):
        """Una función sin argumentos que ejecuta la orden, o None."""
        full = lambda pattern: re.fullmatch(pattern, text)   # noqa: E731
        for action, pattern in MEDIA.items():
            if full(pattern):
                return lambda: self.media_reply(action, self.media.control(action))
        if full(NOW_PLAYING):
            return lambda: self.now_playing(self.media.now_playing())
        if full(TIME):
            return self.time
        if full(DATE):
            return self.date
        if self.which("wpctl"):
            if full(VOLUME_UP):
                return lambda: self.volume(f"{STEP}%+")
            if full(VOLUME_DOWN):
                return lambda: self.volume(f"{STEP}%-")
            match = full(VOLUME_SET)
            if match:
                return lambda: self.volume(f"{min(int(match.group(1)), 100)}%")
            if full(MUTE):
                return lambda: self.mute(True)
            if full(UNMUTE):
                return lambda: self.mute(False)
        if self.which("niri"):
            match = full(WORKSPACE)
            if match:
                number = NUMBERS.get(match.group(1)) or int(match.group(1))
                return lambda: self.niri(["focus-workspace", str(number)], f"Escritorio {number}.")
            if full(FULLSCREEN):
                return lambda: self.niri(["fullscreen-window"], "Listo.")
            if full(MAXIMIZE):
                return lambda: self.niri(["maximize-column"], "Listo.")
        match = full(PLAY)
        if match and not NOT_A_SONG.match(match.group(2)):
            kind = KINDS.get(match.group(1) or "", "cancion")
            return lambda: self.now_playing(self.media.play(match.group(2), kind), started=True)
        return None

    def niri(self, action, reply):
        ok, _ = self.run(["niri", "msg", "action", *action])
        return reply if ok else None

    # Respuestas ------------------------------------------------------------

    @staticmethod
    def song(state):
        title, artist = state.get("titulo"), state.get("artista")
        if title and artist:
            return f"{title}, de {artist}"
        return title or ""

    def media_reply(self, action, state):
        if "reproductor" not in state:
            return state.get("estado", "No hay ningún reproductor abierto.")
        if state.get("sin_confirmar"):
            return f"Se lo pedí a {state['reproductor']}, pero no pude confirmar el cambio."
        if action == "pausar":
            return "En pausa."
        song = self.song(state)
        return f"Suena {song}." if song else "Listo."

    def now_playing(self, state, started=False):
        if "reproductor" not in state:
            return state.get("estado", "No hay ningún reproductor abierto.")
        if started and state.get("sin_confirmar"):
            return f"Se lo pedí a {state['reproductor']}, pero no pude confirmar la reproducción."
        song = self.song(state)
        if not song:
            return "No sé qué está sonando."
        if started:
            return f"Puse {song}."
        return f"Suena {song}." if state.get("estado") == "reproduciendo" else f"Está en pausa {song}."

    def time(self):
        now = self.now()
        hour = now.tm_hour % 12 or 12
        return f"{'Es la' if hour == 1 else 'Son las'} {hour}:{now.tm_min:02d}."

    def date(self):
        now = self.now()
        return f"Hoy es {DAYS[now.tm_wday]} {now.tm_mday} de {MONTHS[now.tm_mon - 1]}."

    def volume(self, value):
        ok, _ = self.run(["wpctl", "set-volume", "-l", "1.0", SINK, value])
        if not ok:
            return None
        self.run(["wpctl", "set-mute", SINK, "0"])
        ok, out = self.run(["wpctl", "get-volume", SINK])
        match = re.search(r"Volume: ([\d.]+)", out or "")
        return f"Volumen al {round(float(match.group(1)) * 100)} por ciento." if ok and match else "Listo."

    def mute(self, on):
        ok, _ = self.run(["wpctl", "set-mute", SINK, "1" if on else "0"])
        return ("Silenciado." if on else "Sonido activado.") if ok else None
