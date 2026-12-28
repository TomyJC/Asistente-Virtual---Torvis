"""Multimedia: cualquier reproductor de Linux por MPRIS, el estándar de D-Bus.

Reproducir, pausar, pasar de canción y saber qué suena funciona igual con
Spotifast, Spotify, VLC, mpv o el navegador. Lo que MPRIS no ofrece, como
buscar una canción, lo da un adaptador del reproductor (ADAPTERS), solo
cuando lo tiene.

Se habla con D-Bus mediante busctl, que viene con systemd: no hace falta
playerctl ni una biblioteca de D-Bus en Python.
"""
import json
import logging
import os
import shlex
import shutil
import subprocess
import time

from . import escritorio, sistema

log = logging.getLogger(__name__)

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"

ACTIONS = {
    "reproducir": "Play", "pausar": "Pause", "alternar": "PlayPause",
    "siguiente": "Next", "anterior": "Previous", "detener": "Stop",
}
STATES = {"Playing": "reproduciendo", "Paused": "en pausa", "Stopped": "detenido"}
KINDS = {"cancion": "track", "album": "album", "artista": "artist", "lista": "playlist"}


class Adapter:
    """Lo que un reproductor concreto añade a MPRIS."""

    def __init__(self, name, executable, launch=(), search=None, controls=None, desktop=None):
        self.name = name
        self.executable = executable
        self.launch = list(launch)   # cómo abrirlo sin ventana, si se puede
        self.search = search         # (texto, tipo) → orden; None si no busca
        self.controls = controls or {}  # órdenes nativas cuando MPRIS no basta
        self.desktop = desktop or executable

    def installed(self):
        return shutil.which(self.executable) is not None


def _spotifast_search(text, kind):
    return ["spotifast", "play-search", "--kind", KINDS[kind], "--", *text.split()]


# Clave: lo que sigue a org.mpris.MediaPlayer2. en el nombre del bus.
ADAPTERS = {
    "spotifast": Adapter("Spotifast", "spotifast", launch=["spotifast", "--start-hidden"],
                         search=_spotifast_search,
                         controls={action: ["spotifast", command] for action, command in {
                             "reproducir": "play", "pausar": "pause", "alternar": "play-pause",
                             "siguiente": "next", "anterior": "previous",
                         }.items()}),
}


class MediaError(Exception):
    """Un fallo que se explica al usuario con palabras sencillas."""


def session_env():
    """El entorno con el bus de la sesión. Un servidor MCP puede arrancar con
    un entorno mínimo, sin XDG_RUNTIME_DIR: sin él, busctl --user no
    encuentra el bus ni los reproductores."""
    env = os.environ.copy()
    runtime = env.get("XDG_RUNTIME_DIR") or (None if sistema.WINDOWS else f"/run/user/{os.getuid()}")
    if not runtime:
        return env
    env["XDG_RUNTIME_DIR"] = runtime
    if "DBUS_SESSION_BUS_ADDRESS" not in env and os.path.exists(os.path.join(runtime, "bus")):
        env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + os.path.join(runtime, "bus")
    return env


def run(cmd, timeout=5):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                                env=session_env(), stdin=subprocess.DEVNULL)
    except OSError:
        raise MediaError(f"No pude ejecutar {cmd[0]} en el equipo.") from None
    except subprocess.TimeoutExpired:
        raise MediaError("El reproductor no respondió a tiempo.") from None
    return result


class Bus:
    """D-Bus de la sesión, mediante busctl. Aparte para poder simularlo."""

    def _json(self, *args):
        result = run(["busctl", "--user", "--json=short", *args])
        if result.returncode:
            return None
        try:
            return json.loads(result.stdout)
        except ValueError:
            return None

    def names(self):
        value = self._json("call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                           "org.freedesktop.DBus", "ListNames")
        return list(value["data"][0]) if value else []

    def get(self, name, interface, prop):
        value = self._json("get-property", name, PATH, interface, prop)
        return value.get("data") if value else None

    def call(self, name, method):
        return run(["busctl", "--user", "call", name, PATH, PLAYER, method]).returncode == 0

    def set_volume(self, name, volume):
        return run(["busctl", "--user", "set-property", name, PATH, PLAYER, "Volume", "d",
                    f"{volume:.3f}"]).returncode == 0


def key(name):
    """«org.mpris.MediaPlayer2.firefox.instance_1_2» → «firefox»."""
    return name[len(PREFIX):].split(".")[0]


def _text(entry):
    value = (entry or {}).get("data")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if v)
    return str(value) if value else ""


def matches(query, title):
    """¿El título contiene las palabras pedidas? Para cuando ya sonaba."""
    from .policy import normalized
    words = set(normalized(query).split())
    return bool(words) and words <= set(normalized(title).split())


class Media:
    def __init__(self, bus=None, preferred=None, adapters=None, launch_wait=8.0, search_wait=8.0,
                 sleep=time.sleep):
        self.bus = bus or Bus()
        self.preferred = preferred      # clave del reproductor preferido, si se configuró
        self.adapters = ADAPTERS if adapters is None else adapters
        self.launch_wait = launch_wait
        self.search_wait = search_wait
        self.sleep = sleep

    # Reproductores --------------------------------------------------------

    def players(self):
        return [n for n in self.bus.names() if n.startswith(PREFIX)]

    def status_of(self, name):
        return self.bus.get(name, PLAYER, "PlaybackStatus")

    def choose(self, players=None):
        """El que suena; si no, el preferido; si no, el primero."""
        players = self.players() if players is None else players
        if not players:
            return None
        for name in players:
            if self.status_of(name) == "Playing":
                return name
        for name in players:
            if key(name) == self.preferred:
                return name
        return players[0]

    def launchable(self):
        """El adaptador que conviene abrir si no hay ningún reproductor."""
        order = sorted(self.adapters.items(), key=lambda item: item[0] != self.preferred)
        for name, adapter in order:
            if adapter.launch and adapter.installed():
                return name, adapter
        return None, None

    def choose_music(self):
        """Al pedir música, preferir un reproductor al vídeo del navegador."""
        from . import apps
        players = self.players()
        if self.preferred:
            preferred = next((n for n in players if key(n) == self.preferred), None)
            preferred = preferred or self.launch(self.preferred)
            if preferred:
                return preferred
        browsers = {item["id"].removesuffix(".desktop")
                    for item in apps.by_kind(apps.installed(), "navegadores")}
        music = []
        for name in players:
            desktop = self.bus.get(name, "org.mpris.MediaPlayer2", "DesktopEntry")
            if key(name) in self.adapters or desktop not in browsers and key(name) not in browsers:
                music.append(name)
        return self.choose(music) or self.launch() or self.choose(players)

    def installed_player(self, wanted):
        """Un reproductor instalado sin adaptador, por su .desktop: el
        preferido del usuario aunque Torvis no lo conozca (vlc, rhythmbox…)."""
        from . import apps
        for item in apps.by_kind(apps.installed(), "reproductores"):
            program = os.path.basename(shlex.split(item["command"])[0])
            if wanted in {item["id"].removesuffix(".desktop").split(".")[-1].lower(), program.lower()}:
                return Adapter(item["name"], program, launch=shlex.split(item["command"]),
                               desktop=item["id"].removesuffix(".desktop"))
        return None

    def launch(self, wanted=None):
        """Abre un reproductor y espera a que aparezca en D-Bus."""
        if not wanted:
            wanted, adapter = self.launchable()
            if not adapter and self.preferred:
                wanted, adapter = self.preferred, self.installed_player(self.preferred)
        else:
            adapter = self.adapters.get(wanted) or self.installed_player(wanted)
        if not (adapter and adapter.launch and (adapter.installed() or wanted not in self.adapters)):
            return None
        try:
            subprocess.Popen(escritorio.aparte(adapter.launch), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, **sistema.apart(), env=session_env())
        except OSError:
            raise MediaError(f"No pude abrir {adapter.name}.") from None
        deadline = time.monotonic() + self.launch_wait
        while time.monotonic() < deadline:
            current = self.players()
            for name in current:
                desktop = self.bus.get(name, "org.mpris.MediaPlayer2", "DesktopEntry")
                identity = self.bus.get(name, "org.mpris.MediaPlayer2", "Identity")
                belongs = (key(name) == wanted or desktop == adapter.desktop
                           or identity == adapter.name)
                if belongs and self.status_of(name) in STATES:
                    return name
            self.sleep(0.3)
        raise MediaError(f"Intenté abrir {adapter.name}, pero no respondió a tiempo. "
                         "Comprueba si terminó de abrirse y admite control remoto (MPRIS).")

    # Lo que ven las herramientas -----------------------------------------

    def describe(self, name):
        meta = self.bus.get(name, PLAYER, "Metadata") or {}
        identity = self.bus.get(name, "org.mpris.MediaPlayer2", "Identity") or key(name)
        result = {"reproductor": identity,
                  "estado": STATES.get(self.status_of(name), "desconocido")}
        for field, label in (("xesam:title", "titulo"), ("xesam:artist", "artista"),
                             ("xesam:album", "album")):
            text = _text(meta.get(field))
            if text:
                result[label] = text
        return result

    def now_playing(self):
        name = self.choose()
        if not name:
            return {"estado": "No hay ningún reproductor abierto."}
        result = self.describe(name)
        others = [key(n) for n in self.players() if n != name]
        if others:
            result["otros_reproductores"] = others
        return result

    def control(self, action):
        if action not in ACTIONS:
            raise MediaError("Acción desconocida. Usa: " + ", ".join(ACTIONS) + ".")
        name = self.choose_music() if action == "reproducir" else self.choose()
        if not name:
            if action not in {"reproducir", "alternar"}:
                return {"estado": "No hay ningún reproductor abierto."}
            name = self.launch() if action == "alternar" else None
            if not name:
                raise MediaError("No hay ningún reproductor abierto ni sé abrir uno.")
        before_status, before_track = self.status_of(name), self.track(name)
        adapter = self.adapters.get(key(name))
        native = adapter.controls.get(action) if adapter else None
        accepted = run(native).returncode == 0 if native else self.bus.call(name, ACTIONS[action])
        if not accepted:
            raise MediaError(f"{key(name)} no aceptó la orden «{action}».")
        expected = {"reproducir": "Playing", "pausar": "Paused", "detener": "Stopped",
                    "alternar": "Paused" if before_status == "Playing" else "Playing"}.get(action)
        confirmed = False
        for _ in range(max(1, round(self.search_wait / 0.3))):
            self.sleep(0.3)
            status = self.status_of(name)
            confirmed = (status == expected if expected else
                         status == "Playing" and self.track(name) != before_track)
            if confirmed:
                break
        result = self.describe(name)
        if not confirmed:
            result["sin_confirmar"] = True
        return result

    def play(self, text, kind="cancion"):
        """Busca y reproduce con el reproductor que sepa buscar."""
        text = " ".join(str(text or "").split())[:200]
        if not text:
            raise MediaError("Dime qué quieres escuchar.")
        if kind not in KINDS:
            raise MediaError("Tipo desconocido. Usa: " + ", ".join(KINDS) + ".")
        running = {key(n): n for n in self.players()}
        searchers = [k for k, a in self.adapters.items() if a.search and a.installed()]
        if not searchers:
            raise MediaError("Ningún reproductor instalado sabe buscar canciones. "
                             "Puedo pausar, reanudar o pasar de canción.")
        searchers.sort(key=lambda k: (k != self.preferred, k not in running))
        wanted = searchers[0]
        name = running.get(wanted) or self.launch(wanted)
        before = self.track(name)
        result = run(self.adapters[wanted].search(text, kind), timeout=15)
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()
            raise MediaError(f"{self.adapters[wanted].name} no pudo ponerlo"
                             + (f": {detail[-1][:200]}" if detail else "."))
        # Esperar a que cambie la pista para decir lo que de verdad suena, y
        # no la canción que había antes. Spotifast suele tardar unos 2 s, a
        # veces más (la primera búsqueda tras un rato renueva su sesión).
        changed = False
        for _ in range(max(1, round(self.search_wait / 0.3))):
            self.sleep(0.3)
            if self.status_of(name) == "Playing" and self.track(name) != before:
                changed = True
                break
        result = self.describe(name)
        if result["estado"] != "reproduciendo" or (
                not changed and not matches(text, result.get("titulo", ""))):
            # Pedido, pero sin confirmar: no se anuncia la canción anterior.
            result["sin_confirmar"] = True
        return result

    def track(self, name):
        meta = self.bus.get(name, PLAYER, "Metadata") or {}
        return _text(meta.get("mpris:trackid")) or _text(meta.get("xesam:url"))


class WindowsMedia:
    """Windows: las teclas multimedia, que entiende cualquier reproductor. No
    dicen si obedeció: las respuestas lo dicen (sin_confirmar). Con los controles
    multimedia de Windows (sonido_windows) sí se sabe; las teclas son el repuesto."""

    KEYS = {"alternar": "alternar", "reproducir": "alternar", "pausar": "alternar", "siguiente": "siguiente",
            "anterior": "anterior", "detener": "detener"}
    VOLUME = {"subir": "subir", "bajar": "bajar", "silenciar": "silenciar"}

    def __init__(self, press=None, apps=None, opener=None, spotify=None, sound=None, api=None, clock=None):
        from . import escritorio_windows, sonido_windows, spotify_windows
        self.sound = sound or sonido_windows
        self.press = press or escritorio_windows.press
        self.apps = apps or escritorio_windows.installed
        self.opener = opener or os.startfile
        self.spotify = spotify or spotify_windows
        self.api = api              # spotify_api, o un doble en las pruebas; None: se carga si hace falta
        self.clock = clock or time.monotonic

    def now_playing(self):
        found = self.sound.now_playing()
        if found:
            return found
        playing = self.spotify.now_playing()
        if playing:
            return {"estado": "reproduciendo", "reproductor": "Spotify", **playing}
        return {"estado": "No hay ningún reproductor abierto." if found is not None else
                "No sé de nada que esté sonando: Spotify está parado o cerrado."}

    def control(self, action):
        if action not in ACTIONS:
            raise MediaError("Acción desconocida. Usa: " + ", ".join(ACTIONS) + ".")
        if self.sound.control(action):
            return {"estado": f"Hecho: {action}.", **(self.sound.now_playing() or {})} \
                if action in ("pausar", "reproducir", "detener") else {"estado": f"Hecho: {action}."}
        self.press(self.KEYS[action])
        note = {"reproducir": " Es la tecla de reproducir o pausar: si ya sonaba, lo habré pausado.",
                "pausar": " Es la tecla de reproducir o pausar: si no sonaba, lo habré puesto."}.get(action, "")
        return {"estado": f"Pulsé la tecla multimedia «{action}».{note}", "sin_confirmar": True}

    def volume(self, action, points=10):
        if action not in self.VOLUME:
            raise MediaError("Acción desconocida. Usa: " + ", ".join(self.VOLUME) + ".")
        from .escritorio_windows import VOLUME_STEP
        steps = 1 if action == "silenciar" else max(1, min(int(points or 10), 100) // VOLUME_STEP)
        self.press(self.VOLUME[action], steps)
        done = "Silencié o devolví el sonido" if action == "silenciar" else \
            f"{'Subí' if action == 'subir' else 'Bajé'} el volumen del equipo unos {steps * VOLUME_STEP} puntos"
        return {"estado": done + "."}

    def _api(self):
        if self.api is None:
            from . import spotify_api
            self.api = spotify_api
        return self.api

    def _by_api(self, text, kind):
        """Con Spotify conectado: buscar y poner por su API, lo más rápido. None si no
        se pudo (sin sesión, caducada, sin dispositivo, sin Premium o sin respuesta a
        tiempo) y hay que usar el método local."""
        api = self._api()
        try:
            session = api.spotify_cuenta.read()
        except api.spotify_cuenta.SpotifyError:
            return None
        if not session:
            return None
        before = self._playing()
        start = self.clock()
        try:
            result = api.play(text, kind, session=session)
        except api.ApiError as exc:
            log.info("poner_musica: la API de Spotify no pudo (%s) en %.2f s", exc.reason, self.clock() - start)
            # Antes de reintentar: si la orden llegó igualmente y ya suena lo pedido, no se pisa.
            if exc.reason in ("tiempo", "red"):
                now = self._playing()
                from .spotify_windows import asked_for
                if now and now != before and asked_for(now, text):
                    return {"reproductor": "Spotify", "estado": "reproduciendo", **now}
            return None
        log.info("poner_musica: API de Spotify en %.2f s", self.clock() - start)
        return {"reproductor": "Spotify", **result}

    def _playing(self):
        """{"titulo", "artista"} de lo que suena en Spotify según su ventana, o None. Es local: no tarda."""
        try:
            return self.spotify.now_playing()
        except Exception:
            return None

    def play(self, text, kind="cancion"):
        """Con Spotify conectado, primero su API (spotify_api); si no responde, la aplicación
        de Spotify (spotify_windows); si no está, YouTube Music en el navegador."""
        from urllib.parse import quote
        text = " ".join(str(text or "").split())[:200]
        if not text:
            raise MediaError("Dime qué quieres escuchar.")
        if kind not in KINDS:
            raise MediaError("Tipo desconocido. Usa: " + ", ".join(KINDS) + ".")
        done = self._by_api(text, kind)
        if done is not None:
            return done
        spotify = any(item["name"].casefold().startswith("spotify") for item in self.apps())
        if spotify:
            start = self.clock()
            try:
                return {"reproductor": "Spotify", **self.spotify.play(text, kind, opener=self.opener)}
            except self.spotify.SpotifyError as exc:
                return {"estado": f"{exc} Elige ahí qué escuchar.", "sin_confirmar": True}
            finally:
                log.info("poner_musica: aplicación de Spotify en %.2f s", self.clock() - start)
        address = f"https://music.youtube.com/search?q={quote(text)}"
        try:
            self.opener(address)
        except OSError:
            raise MediaError("No pude abrir el reproductor.") from None
        return {"estado": f"Abrí la búsqueda de «{text}» en YouTube Music, en el navegador. Elige ahí qué escuchar.",
                "sin_confirmar": True}


def music_playing(bus=None):
    """Si algún reproductor (MPRIS) está sonando. Ante cualquier fallo, False:
    es solo una pista para el modo conversación."""
    bus = bus or Bus()
    try:
        return any(bus.get(n, PLAYER, "PlaybackStatus") == "Playing"
                   for n in bus.names() if n.startswith(PREFIX))
    except MediaError:
        return False


class Ducker:
    """Baja la música mientras el usuario habla y la devuelve al terminar,
    como un altavoz inteligente: tu voz llega al micrófono con menos música.

    Solo toca los reproductores que están sonando y su volumen propio (MPRIS),
    no el del sistema: la voz de Torvis no cambia. Si el usuario cambió el
    volumen mientras tanto, se respeta su cambio.
    """

    FACTOR = 0.3

    def __init__(self, bus=None, factor=FACTOR):
        self.bus = bus or Bus()
        self.factor = factor
        self.saved = {}   # reproductor → (volumen original, volumen bajado)

    def duck(self):
        if self.saved:
            return
        try:
            for name in [n for n in self.bus.names() if n.startswith(PREFIX)]:
                if self.bus.get(name, PLAYER, "PlaybackStatus") != "Playing":
                    continue
                volume = self.bus.get(name, PLAYER, "Volume")
                if not isinstance(volume, (int, float)) or volume <= 0:
                    continue
                low = volume * self.factor
                if self.bus.set_volume(name, low):
                    self.saved[name] = (float(volume), low)
        except MediaError:
            pass   # bajar la música es un extra: nunca impide escuchar

    def restore(self):
        saved, self.saved = self.saved, {}
        for name, (volume, low) in saved.items():
            try:
                current = self.bus.get(name, PLAYER, "Volume")
                if isinstance(current, (int, float)) and abs(current - low) < 0.02:
                    self.bus.set_volume(name, volume)
            except MediaError:
                pass
