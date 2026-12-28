"""Poner música con la API web de Spotify, con la sesión del paquete «spotify».

Es el camino rápido de poner_musica en Windows cuando el usuario conectó
Spotify (spotify_cuenta): buscar y reproducir son dos peticiones, sin abrir ni
pulsar nada en la aplicación. Todo el intento tiene un tiempo máximo (BUDGET):
si la sesión caducó, no hay dispositivo, la cuenta no es Premium o Spotify no
contesta a tiempo, se lanza ApiError y multimedia.WindowsMedia usa el método
local (spotify_windows).

Las peticiones van por una misma conexión HTTPS: el saludo TLS se hace una vez.
Solo biblioteca estándar.
"""
import http.client
import json
import platform
import ssl
import threading
import time
import urllib.parse

from . import spotify_cuenta, spotify_windows

HOST = "api.spotify.com"
BUDGET = 3.5            # segundos para todo el intento, antes de pasar al método local
CONFIRM_EVERY = 0.25    # cada cuánto se mira si ya suena lo pedido
# Una conexión quieta más de esto se abre de nuevo: Spotify cierra las inactivas, y
# descubrirlo en la petición costaba el doble (1,0 s frente a 0,6 s, medido el 27 de diciembre).
IDLE = 10.0
SEARCH_LIMIT = 5
TYPES = {"cancion": "track", "album": "album", "artista": "artist", "lista": "playlist"}


class ApiError(RuntimeError):
    """motivo: sesion, premium, dispositivo, sin_resultados, tiempo, red o limite."""

    def __init__(self, reason, message=""):
        super().__init__(message or reason)
        self.reason = reason


class Connection:
    """Una conexión HTTPS que se reutiliza; send() devuelve (estado, cuerpo)."""

    def __init__(self, host=HOST, clock=time.monotonic):
        self.host, self.conn, self.clock, self.used = host, None, clock, 0.0
        self.lock = threading.Lock()        # dos órdenes a la vez no comparten una petición

    def send(self, method, path, headers, body, timeout):
        with self.lock:
            return self._send(method, path, headers, body, timeout)

    def _send(self, method, path, headers, body, timeout):
        if self.conn is not None and self.clock() - self.used > IDLE:
            self.close()
        self.used = self.clock()
        for attempt in (0, 1):
            if self.conn is None:
                self.conn = http.client.HTTPSConnection(self.host, timeout=timeout,
                                                        context=ssl.create_default_context())
            self.conn.timeout = timeout
            if self.conn.sock is not None:
                self.conn.sock.settimeout(timeout)
            try:
                self.conn.request(method, path, body=body, headers=headers)
                response = self.conn.getresponse()
                answer = response.status, response.read()
                self.used = self.clock()
                return answer
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
                # Una conexión que Spotify cerró mientras esperaba: otra, una vez.
                self.close()
                if attempt:
                    raise
            except BaseException:
                self.close()
                raise
        raise ApiError("red")

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None


_connection = Connection()


class Client:
    def __init__(self, session, send=None, budget=BUDGET, clock=time.monotonic, now=time.time,
                 sleep=time.sleep, save=spotify_cuenta.save, token_opener=None):
        self.session = dict(session)
        self.send = send or _connection.send
        self.deadline = clock() + budget
        self.clock, self.now, self.sleep, self.save = clock, now, sleep, save
        self.token_opener = token_opener

    def left(self):
        remaining = self.deadline - self.clock()
        if remaining <= 0.05:
            raise ApiError("tiempo", "Spotify no contestó a tiempo.")
        return remaining

    def token(self):
        """El token de acceso; si caducó, uno nuevo, que se guarda en el llavero."""
        if self.session.get("accessToken") and int(self.session.get("expiresAt") or 0) > (self.now() + 60) * 1000:
            return self.session["accessToken"]
        import urllib.request
        opener = self.token_opener or urllib.request.urlopen
        left = self.left()
        try:
            tokens = spotify_cuenta.post_token(
                self.session.get("clientId", ""), self.session.get("clientSecret", ""),
                {"grant_type": "refresh_token", "refresh_token": self.session.get("refreshToken", "")},
                lambda request, timeout=None: opener(request, timeout=min(timeout or left, left)))
        except spotify_cuenta.SpotifyError as exc:
            raise ApiError("sesion", str(exc)) from None
        if not tokens.get("access_token"):
            raise ApiError("sesion", "Spotify no renovó la sesión.")
        self.session.update(accessToken=tokens["access_token"],
                            expiresAt=int((self.now() + int(tokens.get("expires_in") or 3600)) * 1000))
        if tokens.get("refresh_token"):         # Spotify puede rotarlo
            self.session["refreshToken"] = tokens["refresh_token"]
        try:
            self.save(self.session)
        except spotify_cuenta.SpotifyError:
            pass                                # el token sirve igual para esta vez
        return self.session["accessToken"]

    def call(self, method, path, query=None, body=None):
        """(estado, JSON o None). Los errores de Spotify, como ApiError."""
        target = "/v1" + path + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"Authorization": "Bearer " + self.token()}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        elif method == "PUT":
            headers["Content-Length"] = "0"
        try:
            status, raw = self.send(method, target, headers, data, self.left())
        except TimeoutError:
            raise ApiError("tiempo", "Spotify no contestó a tiempo.") from None
        except (OSError, http.client.HTTPException):    # también una respuesta cortada o sin sentido
            raise ApiError("red", "No pude hablar con Spotify.") from None
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = None
        if status < 300:
            return status, payload
        why = str(((payload or {}).get("error") or {}).get("reason") or "") if isinstance(payload, dict) else ""
        if status == 401:
            raise ApiError("sesion", "La sesión de Spotify caducó.")
        if status == 403 and why != "NO_ACTIVE_DEVICE":
            raise ApiError("premium", "Spotify pide Premium para elegir qué suena.")
        if status == 404 or why == "NO_ACTIVE_DEVICE":
            raise ApiError("dispositivo", "No hay ningún Spotify abierto donde ponerla.")
        if status == 429:
            raise ApiError("limite", "Spotify pidió esperar un poco.")
        raise ApiError("red", f"Spotify respondió {status}.")


def _artists(item):
    return ", ".join(a.get("name", "") for a in item.get("artists") or [] if isinstance(a, dict))


def described(item):
    """{"titulo", "artista"} de un resultado, como lo que dice spotify_windows.now_playing()."""
    owner = (item.get("owner") or {}).get("display_name", "") if item.get("type") == "playlist" else ""
    return {"titulo": str(item.get("name") or ""), "artista": _artists(item) or owner}


def choose(items, text, kind):
    """El primer resultado que encaja con lo pedido; si ninguno, el primero."""
    items = [i for i in items if isinstance(i, dict) and i.get("uri")]
    if not items:
        return None
    if kind == "cancion":
        for item in items:
            if spotify_windows.asked_for(described(item), text):
                return item
    return items[0]


def pick_device(devices, here=None):
    """El Spotify de un ordenador donde poner la música: mejor el de este equipo (Spotify le
    da su nombre). Nunca un móvil o un altavoz parado: sonaría en otro sitio sin que nadie lo
    pidiera. Sin ninguno, None, y se abre la aplicación de aquí."""
    here = (platform.node() if here is None else here).casefold()
    usable = [d for d in devices if isinstance(d, dict) and d.get("id") and not d.get("is_restricted")
              and d.get("type") == "Computer"]
    return next((d for d in usable if str(d.get("name") or "").casefold() == here), usable[0] if usable else None)


def elsewhere(device):
    """El aviso de que suena en otro aparato (el móvil, un altavoz…), o {}."""
    if not isinstance(device, dict) or device.get("type") in (None, "", "Computer"):
        return {}
    name = " ".join(str(device.get("name") or "otro aparato").split())[:60]
    return {"dispositivo": name, "aviso": f"Suena en «{name}», no en este equipo: es donde Spotify estaba activo. "
                                          "Díselo al usuario."}


def play(text, kind="cancion", client=None, session=None):
    """Busca y pone lo pedido. Devuelve lo que suena (estado, titulo, artista) o,
    si Spotify aceptó la orden pero no la confirmó a tiempo, lo pedido con
    sin_confirmar: la orden llegó y no se repite. Lanza ApiError si no se pudo."""
    if client is None:
        session = session if session is not None else spotify_cuenta.read()
        if not session:
            raise ApiError("sesion", "Spotify no está conectado.")
        client = Client(session)
    product = str(client.session.get("product") or "")
    if product and product != "premium":
        # Se sabe sin preguntar: la API no deja elegir qué suena sin Premium.
        raise ApiError("premium", "Spotify pide Premium para elegir qué suena.")
    kind_api = TYPES.get(kind, "track")
    _, found = client.call("GET", "/search", {"q": text, "type": kind_api, "limit": SEARCH_LIMIT,
                                              "market": "from_token"})
    items = ((found or {}).get(kind_api + "s") or {}).get("items") or []
    item = choose(items, text, kind)
    if item is None:
        raise ApiError("sin_resultados", f"Spotify no encontró «{text}».")
    uri = item["uri"]
    body = {"uris": [uri]} if kind_api == "track" else {"context_uri": uri}
    try:
        client.call("PUT", "/me/player/play", body=body)
    except ApiError as exc:
        if exc.reason != "dispositivo":
            raise
        # Spotify abierto pero parado no cuenta como activo: se le manda a él.
        _, listed = client.call("GET", "/me/player/devices")
        device = pick_device((listed or {}).get("devices") or [])
        if device is None:
            raise
        client.call("PUT", "/me/player/play", {"device_id": device["id"]}, body=body)
    asked = {"estado": "reproduciendo", **described(item)}
    first = True
    while True:
        try:
            # La primera vez se mira en seguida: con la respuesta a la orden, Spotify suele haber cambiado ya.
            if not first:
                client.sleep(min(CONFIRM_EVERY, max(0.0, client.left() - 0.1)))
            first = False
            # /me/player y no /currently-playing: cuesta lo mismo y además dice en qué aparato suena.
            _, now = client.call("GET", "/me/player", {"market": "from_token"})
        except ApiError:
            break
        now = now or {}
        playing = now.get("item") or {}
        here = playing.get("uri") == uri or (now.get("context") or {}).get("uri") == uri
        if here and now.get("is_playing"):
            return {"estado": "reproduciendo", **described(playing), **elsewhere(now.get("device"))}
    return {**asked, "estado": "pedido", "sin_confirmar": True}
