"""poner_musica por la API web de Spotify: rápido, y si no puede, lo dice para usar el método local."""
import io
import json
import unittest

from torvis import spotify_api, spotify_cuenta

SESSION = {"account": "ana@ejemplo.com", "product": "premium", "clientId": "abc123", "clientSecret": "def456",
           "accessToken": "acceso", "refreshToken": "renovar", "expiresAt": 10_000_000}


def track(uri, name, artist):
    return {"uri": uri, "name": name, "type": "track", "artists": [{"name": artist}]}


MINT = track("spotify:track:mint", "Mint Car", "The Cure")
HIGHWAY = track("spotify:track:highway", "I Am the Highway", "Audioslave")


class FakeSpotify:
    """La API de mentira: ruta → (estado, JSON) o una lista de respuestas en orden. Cada petición
    gasta `latency` segundos del reloj falso; las que no están en la tabla contestan 204."""

    def __init__(self, routes, latency=0.1):
        self.routes, self.latency, self.calls, self.clock = dict(routes), latency, [], 0.0

    def send(self, method, path, headers, body, timeout):
        self.calls.append((method, path, json.loads(body) if body else None))
        self.clock += self.latency
        if self.latency > timeout:
            raise TimeoutError("timed out")
        key = f"{method} {path.split('?')[0]}"
        reply = self.routes.get(key, (204, None))
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, BaseException):
            raise reply
        status, payload = reply
        return status, json.dumps(payload).encode() if payload is not None else b""

    def client(self, session=None, budget=spotify_api.BUDGET, **kwargs):
        return spotify_api.Client(session or SESSION, send=self.send, budget=budget, clock=lambda: self.clock,
                                  now=lambda: 1000, sleep=self.wait, **kwargs)

    def wait(self, seconds):
        self.clock += seconds


def found(*items, kind="tracks"):
    return (200, {kind: {"items": list(items)}})


def playing(item, context=None, device=None):
    return (200, {"is_playing": True, "item": item, "device": device or {"type": "Computer", "name": "PC"},
                  **({"context": {"uri": context}} if context else {})})


class PlayTests(unittest.TestCase):
    def test_search_and_play_is_two_requests_and_confirms(self):
        api = FakeSpotify({"GET /v1/search": found(HIGHWAY, MINT),
                           "GET /v1/me/player": playing(MINT)})
        result = spotify_api.play("mint car the cure", client=api.client())
        self.assertEqual(result, {"estado": "reproduciendo", "titulo": "Mint Car", "artista": "The Cure"})
        # Elige el que encaja, no el primero («the» no cuenta).
        self.assertEqual(api.calls[1], ("PUT", "/v1/me/player/play", {"uris": ["spotify:track:mint"]}))
        self.assertEqual([c[0] for c in api.calls], ["GET", "PUT", "GET"])

    def test_an_album_or_artist_plays_from_its_context(self):
        album = {"uri": "spotify:album:x", "name": "Disintegration", "type": "album", "artists": [{"name": "The Cure"}]}
        api = FakeSpotify({"GET /v1/search": found(album, kind="albums"),
                           "GET /v1/me/player": playing(MINT, context="spotify:album:x")})
        result = spotify_api.play("disintegration", "album", client=api.client())
        self.assertEqual(api.calls[1][2], {"context_uri": "spotify:album:x"})
        self.assertIn("type=album", api.calls[0][1])
        self.assertEqual(result["estado"], "reproduciendo")

    def test_an_idle_spotify_is_found_among_the_devices(self):
        api = FakeSpotify({
            "GET /v1/search": found(MINT),
            "PUT /v1/me/player/play": [(404, {"error": {"status": 404, "reason": "NO_ACTIVE_DEVICE"}}), (204, None)],
            "GET /v1/me/player/devices": (200, {"devices": [{"id": "movil", "type": "Smartphone"},
                                                            {"id": "pc", "type": "Computer"}]}),
            "GET /v1/me/player": playing(MINT)})
        spotify_api.play("mint car", client=api.client())
        self.assertIn("device_id=pc", api.calls[3][1])

    def test_no_device_at_all_hands_over_to_the_local_method(self):
        api = FakeSpotify({"GET /v1/search": found(MINT),
                           "PUT /v1/me/player/play": (404, {"error": {"reason": "NO_ACTIVE_DEVICE"}}),
                           "GET /v1/me/player/devices": (200, {"devices": []})})
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("mint car", client=api.client())
        self.assertEqual(raised.exception.reason, "dispositivo")

    def test_an_idle_phone_is_never_chosen(self):
        api = FakeSpotify({"GET /v1/search": found(MINT),
                           "PUT /v1/me/player/play": (404, {"error": {"reason": "NO_ACTIVE_DEVICE"}}),
                           "GET /v1/me/player/devices": (200, {"devices": [{"id": "movil", "type": "Smartphone"}]})})
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("mint car", client=api.client())
        self.assertEqual(raised.exception.reason, "dispositivo")
        self.assertEqual(sum(1 for c in api.calls if c[0] == "PUT"), 1)

    def test_this_computer_goes_before_another_one(self):
        other, mine = ({"id": i, "type": "Computer", "name": n} for i, n in (("a", "OFICINA"), ("b", "MI-PC")))
        self.assertEqual(spotify_api.pick_device([other, mine], here="mi-pc"), mine)
        self.assertEqual(spotify_api.pick_device([other], here="mi-pc"), other)

    def test_it_says_when_it_sounds_somewhere_else(self):
        api = FakeSpotify({"GET /v1/search": found(MINT),
                           "GET /v1/me/player": playing(MINT, device={"type": "Smartphone", "name": "Móvil"})})
        result = spotify_api.play("mint car", client=api.client())
        self.assertEqual((result["estado"], result["dispositivo"]), ("reproduciendo", "Móvil"))
        self.assertIn("no en este equipo", result["aviso"])

    def test_a_broken_answer_is_a_network_error(self):
        import http.client
        for broken in (http.client.IncompleteRead(b""), http.client.BadStatusLine("x")):
            api = FakeSpotify({"GET /v1/search": broken})
            with self.subTest(broken=broken), self.assertRaises(spotify_api.ApiError) as raised:
                spotify_api.play("mint car", client=api.client())
            self.assertEqual(raised.exception.reason, "red")

    def test_errors_say_why(self):
        for status, reason in ((401, "sesion"), (403, "premium"), (429, "limite"), (500, "red")):
            api = FakeSpotify({"GET /v1/search": found(MINT), "PUT /v1/me/player/play": (status, None)})
            with self.subTest(status=status), self.assertRaises(spotify_api.ApiError) as raised:
                spotify_api.play("mint car", client=api.client())
            self.assertEqual(raised.exception.reason, reason)

    def test_without_premium_it_does_not_even_ask(self):
        api = FakeSpotify({})
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("mint car", client=api.client({**SESSION, "product": "free"}))
        self.assertEqual((raised.exception.reason, api.calls), ("premium", []))

    def test_a_slow_spotify_gives_up_within_the_budget(self):
        api = FakeSpotify({"GET /v1/search": found(MINT)}, latency=10)
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("mint car", client=api.client())
        self.assertEqual(raised.exception.reason, "tiempo")
        self.assertEqual(len(api.calls), 1)

    def test_an_order_that_arrived_is_not_repeated(self):
        # Spotify aceptó, pero lo que suena no cambia antes del límite: se dice, sin repetir la orden.
        api = FakeSpotify({"GET /v1/search": found(MINT), "GET /v1/me/player": playing(HIGHWAY)})
        result = spotify_api.play("mint car", client=api.client())
        self.assertEqual((result["estado"], result["sin_confirmar"], result["titulo"]), ("pedido", True, "Mint Car"))
        self.assertEqual(sum(1 for c in api.calls if c[0] == "PUT"), 1)
        self.assertLessEqual(api.clock, spotify_api.BUDGET + 0.2)

    def test_the_first_check_is_at_once(self):
        api = FakeSpotify({"GET /v1/search": found(MINT), "GET /v1/me/player": playing(MINT)})
        spotify_api.play("mint car", client=api.client())
        self.assertAlmostEqual(api.clock, 0.3)          # tres peticiones de 0,1 s, sin esperas

    def test_simulated_timing_of_the_api_path(self):
        # Con la latencia medida (búsqueda ~0,5 s, orden ~0,5 s, confirmación ~0,3 s) cabe en el presupuesto.
        api = FakeSpotify({"GET /v1/search": found(MINT),
                           "GET /v1/me/player": [playing(HIGHWAY), playing(MINT)]}, latency=0.45)
        self.assertEqual(spotify_api.play("mint car", client=api.client())["estado"], "reproduciendo")
        self.assertLess(api.clock, spotify_api.BUDGET)

    def test_an_idle_connection_is_opened_again(self):
        times = [0.0]
        connection = spotify_api.Connection(clock=lambda: times[0])
        opened = []

        class Conn:
            sock = None

            def __init__(self, *args, **kwargs):
                opened.append(self)

            def request(self, *args, **kwargs):
                pass

            def getresponse(self):
                return type("R", (), {"status": 200, "read": lambda self: b"{}"})()

            def close(self):
                pass
        from unittest import mock
        with mock.patch.object(spotify_api.http.client, "HTTPSConnection", Conn):
            connection.send("GET", "/v1/search", {}, None, 1)
            times[0] = 5
            connection.send("GET", "/v1/search", {}, None, 1)
            self.assertEqual(len(opened), 1)                # reutilizada
            times[0] = 5 + spotify_api.IDLE + 1
            connection.send("GET", "/v1/search", {}, None, 1)
            self.assertEqual(len(opened), 2)                # quieta demasiado: nueva

    def test_nothing_found(self):
        api = FakeSpotify({"GET /v1/search": found()})
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("zzqx", client=api.client())
        self.assertEqual(raised.exception.reason, "sin_resultados")

    def test_an_expired_token_is_renewed_and_kept(self):
        saved, asked = [], []

        def token_opener(request, timeout=None):
            asked.append(timeout)
            body = {"access_token": "nuevo", "refresh_token": "rotado", "expires_in": 3600}
            return Response(json.dumps(body).encode())
        api = FakeSpotify({"GET /v1/search": found(MINT), "GET /v1/me/player": playing(MINT)})
        client = api.client({**SESSION, "expiresAt": 0}, save=saved.append, token_opener=token_opener)
        spotify_api.play("mint car", client=client)
        self.assertEqual((saved[0]["accessToken"], saved[0]["refreshToken"]), ("nuevo", "rotado"))
        self.assertLessEqual(asked[0], spotify_api.BUDGET)

    def test_a_refused_renewal_is_an_expired_session(self):
        def token_opener(request, timeout=None):
            import urllib.error
            raise urllib.error.HTTPError(spotify_cuenta.TOKEN, 400, "", {}, None)
        client = FakeSpotify({}).client({**SESSION, "expiresAt": 0}, token_opener=token_opener)
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("mint car", client=client)
        self.assertEqual(raised.exception.reason, "sesion")

    def test_without_a_session(self):
        with self.assertRaises(spotify_api.ApiError) as raised:
            spotify_api.play("mint car", session={})
        self.assertEqual(raised.exception.reason, "sesion")


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


if __name__ == "__main__":
    unittest.main()
