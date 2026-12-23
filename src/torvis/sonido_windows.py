"""El sonido de los demás programas en Windows: qué suena, controlarlo y bajarlo mientras hablas.

Es lo que en Linux da MPRIS. Qué suena y los controles salen de los controles multimedia
de Windows (los mismos que enseña al subir el volumen): Spotify, el navegador y casi
cualquier reproductor. El volumen de cada programa, del mezclador (WASAPI).

Todo ocurre en un hilo propio: COM se prepara una vez, el orden se respeta (bajar y
después devolver) y si Windows tarda o falla, nadie que escuche o hable se queda
esperando. Sin las bibliotecas o ante cualquier fallo, es como si no sonara nada.
"""
import atexit
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WAIT = 2.0          # segundos que se espera a Windows
PLAYING = 4         # GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING
STATES = {4: "reproduciendo", 5: "en pausa", 3: "detenido"}
ACTIVE = 1          # AudioSessionStateActive
# Bajar una llamada no ayuda: ahí hablan personas.
CALLS = {"discord", "teams", "ms-teams", "zoom", "skype", "whatsapp", "telegram", "slack", "webex"}
ACTIONS = {"alternar": "try_toggle_play_pause_async", "reproducir": "try_play_async", "pausar": "try_pause_async",
           "siguiente": "try_skip_next_async", "anterior": "try_skip_previous_async", "detener": "try_stop_async"}
NAMES = {"msedge": "Edge", "chrome": "Chrome", "308046b0af4a39cb": "Firefox", "zunemusic": "Reproductor multimedia"}

_thread = None
_lock = threading.Lock()


def _prepare():
    """El hilo entra en COM sin ventana (MTA), que es lo que piden los controles multimedia."""
    sys.coinit_flags = 0
    import comtypes
    try:
        comtypes.CoInitializeEx(0)
    except OSError:
        pass        # este hilo ya tenía COM, de otra forma: vale igual


def _run(function, *args):
    global _thread
    with _lock:
        if _thread is None:
            _thread = ThreadPoolExecutor(1, "torvis-sonido", initializer=_prepare)
    return _thread.submit(function, *args)


def ask(function, *args, default=None, wait=WAIT):
    """El resultado de function en el hilo del sonido, o default si falla o tarda."""
    try:
        return _run(function, *args).result(wait)
    except Exception:       # COM, WinRT, biblioteca que falta, hilo roto: es un extra
        return default


# --- Qué suena ---------------------------------------------------------------

def _players():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = Manager.request_async().get()
    return list(manager.get_sessions()), manager.get_current_session()


def player_name(identifier):
    """«SpotifyAB.SpotifyMusic_zpdn!Spotify», «Spotify.exe», «Chrome» → un nombre que se entienda."""
    name = str(identifier or "").rsplit("!", 1)[-1].rsplit("\\", 1)[-1]
    name = name[:-4] if name.casefold().endswith(".exe") else name
    key = name.casefold()
    for part, friendly in NAMES.items():
        if part in key or part in str(identifier).casefold():
            return friendly
    return name.split(".")[-1] or "otro reproductor"


def _state(session):
    return int(session.get_playback_info().playback_status)


def _choose(sessions, current, player=None):
    """El que está sonando; si no, el que Windows considera actual."""
    if player:
        sessions = [s for s in sessions if player_name(s.source_app_user_model_id).casefold() == player.casefold()]
        current = None
    playing = [s for s in sessions if _state(s) == PLAYING]
    return (playing or ([current] if current else []) or sessions or [None])[0]


def _describe(session):
    data = {"estado": STATES.get(_state(session), "parado"),
            "reproductor": player_name(session.source_app_user_model_id)}
    song = session.try_get_media_properties_async().get()
    for key, value in (("titulo", song.title), ("artista", song.artist), ("album", song.album_title)):
        if value:
            data[key] = value
    return data


def _now_playing(players):
    session = _choose(*players())
    return _describe(session) if session else {}


def now_playing(players=_players):
    """Lo que suena o está en pausa; {} si no hay ningún reproductor; None si no se sabe."""
    return ask(_now_playing, players)


def _any_playing(players):
    return any(_state(s) == PLAYING for s in players()[0])


def music_playing(players=_players):
    return bool(ask(_any_playing, players, default=False, wait=0.5))


def _control(action, player, players):
    session = _choose(*players(), player)
    if session is None:
        return False
    if player and action == "pausar" and _state(session) != PLAYING:
        return False
    return bool(getattr(session, ACTIONS[action])().get())


def control(action, player=None, players=_players):
    """True si un reproductor aceptó la orden; False si no hay o la rechazó."""
    return ask(_control, action, player, players, default=False)


# --- Bajar la música mientras hablas -------------------------------------------

def _sessions():
    from pycaw.utils import AudioUtilities
    return AudioUtilities.GetAllSessions()


def _program(session):
    try:
        return session.Process.name().casefold().removesuffix(".exe") if session.Process else ""
    except Exception:       # psutil: el programa se cerró o es de otro usuario
        return ""


class Ducker:
    """Como multimedia.Ducker, con el volumen propio de cada programa en el mezclador.

    Windows recuerda ese volumen aunque el programa se cierre: lo bajado se apunta en
    un archivo y, si Torvis murió antes de devolverlo, se devuelve al arrancar."""

    FACTOR = 0.3

    def __init__(self, path=None, factor=FACTOR, sessions=_sessions, players=_players, run=_run):
        self.path = Path(path) if path else None
        self.factor, self.sessions, self.players, self.run = factor, sessions, players, run
        self.saved = {}         # programa (identificador de Windows) → [volumen original, volumen bajado]
        try:
            data = json.loads(self.path.read_text("utf-8")) if self.path else {}
            self.saved = {str(k): [float(v[0]), float(v[1])] for k, v in data.items()}
        except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError):
            pass
        if self.saved:
            self.restore()
        atexit.register(self._finish)

    def duck(self):
        self._later(self._duck)

    def restore(self):
        self._later(self._restore)

    def _later(self, function):
        try:
            self.run(function)
        except RuntimeError:
            pass        # Torvis se está cerrando

    def _finish(self):
        """Al cerrar, lo último: los hilos ya terminaron, así que se hace aquí mismo."""
        if self.saved:
            try:
                _prepare()
                self._restore()
            except Exception:
                pass

    def _duck(self):
        if self.saved or not _any_playing(self.players):
            return
        lowered = []
        for session in self.sessions():
            if session.ProcessId in (0, os.getpid()) or session.State != ACTIVE or _program(session) in CALLS:
                continue
            volume = float(session.SimpleAudioVolume.GetMasterVolume())
            if volume > 0:
                self.saved[session.Identifier] = [volume, volume * self.factor]
                lowered.append(session)
        self._remember()        # antes de tocar nada: si Torvis muere a medias, se sabe qué devolver
        for session in lowered:
            session.SimpleAudioVolume.SetMasterVolume(self.saved[session.Identifier][1], None)

    def _restore(self):
        if not self.saved:
            return
        saved, self.saved = self.saved, {}
        for session in self.sessions():
            volume, low = saved.get(session.Identifier, (None, None))
            # Si alguien cambió el volumen mientras tanto, se respeta su cambio.
            if volume is not None and abs(session.SimpleAudioVolume.GetMasterVolume() - low) < 0.02:
                session.SimpleAudioVolume.SetMasterVolume(volume, None)
        self._remember()

    def _remember(self):
        if self.path is None:
            return
        try:
            if self.saved:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.saved), "utf-8")
            else:
                self.path.unlink(missing_ok=True)
        except OSError:
            pass
