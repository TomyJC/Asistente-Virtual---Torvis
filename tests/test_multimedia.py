"""Multimedia por MPRIS: elegir reproductor, controlar, buscar y permisos."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import multimedia
from torvis.agent import Agent
from torvis.multimedia import Adapter, Media, MediaError
from torvis.policy import automatic, describe

SPOT = "org.mpris.MediaPlayer2.spotifast"
VLC = "org.mpris.MediaPlayer2.vlc"


class FakeBus:
    def __init__(self, players):
        self.players = players      # nombre → {"status":…, "title":…, "track":…}
        self.calls = []

    def names(self):
        return ["org.freedesktop.DBus", "dev.noctalia.Mpris", *self.players]

    def get(self, name, interface, prop):
        p = self.players[name]
        if prop == "PlaybackStatus":
            return p["status"]
        if prop == "Identity":
            return p.get("identity")
        if prop == "DesktopEntry":
            return p.get("desktop")
        return {"xesam:title": {"type": "s", "data": p.get("title", "")},
                "xesam:artist": {"type": "as", "data": p.get("artist", [])},
                "mpris:trackid": {"type": "o", "data": p.get("track", "")}}

    def call(self, name, method):
        self.calls.append((name, method))
        if method == "Pause":
            self.players[name]["status"] = "Paused"
        if method in {"Play", "PlayPause"}:
            self.players[name]["status"] = "Playing"
        return True


def media(players, adapters=None, **kw):
    return Media(bus=FakeBus(players), adapters=adapters if adapters is not None else {},
                 sleep=lambda s: None, **kw)


class ChooseTests(unittest.TestCase):
    def test_the_playing_one_wins(self):
        m = media({SPOT: {"status": "Paused"}, VLC: {"status": "Playing"}}, preferred="spotifast")
        self.assertEqual(m.choose(), VLC)

    def test_then_the_preferred_one(self):
        m = media({VLC: {"status": "Paused"}, SPOT: {"status": "Paused"}}, preferred="spotifast")
        self.assertEqual(m.choose(), SPOT)

    def test_non_mpris_names_are_ignored(self):
        self.assertEqual(media({}).players(), [])

    def test_instance_suffix(self):
        self.assertEqual(multimedia.key("org.mpris.MediaPlayer2.firefox.instance_1_2"), "firefox")


class ControlTests(unittest.TestCase):
    def test_now_playing_reads_metadata(self):
        m = media({SPOT: {"status": "Playing", "identity": "Spotifast", "title": "Pictures of You",
                          "artist": ["The Cure"]}})
        self.assertEqual(m.now_playing(), {"reproductor": "Spotifast", "estado": "reproduciendo",
                                           "titulo": "Pictures of You", "artista": "The Cure"})

    def test_pause(self):
        m = media({SPOT: {"status": "Playing"}})
        self.assertEqual(m.control("pausar")["estado"], "en pausa")
        self.assertEqual(m.bus.calls, [(SPOT, "Pause")])

    def test_unknown_action(self):
        with self.assertRaises(MediaError):
            media({SPOT: {"status": "Playing"}}).control("rm -rf")

    def test_nothing_open_and_nothing_to_open(self):
        self.assertEqual(media({}).control("pausar"), {"estado": "No hay ningún reproductor abierto."})
        with self.assertRaises(MediaError):
            media({}).control("reproducir")


class PlayTests(unittest.TestCase):
    def adapter(self, installed=True):
        a = Adapter("Spotifast", "spotifast", launch=["spotifast", "--start-hidden"],
                    search=multimedia._spotifast_search)
        a.installed = lambda: installed
        return a

    def test_searches_with_the_adapter_and_reports_the_new_track(self):
        players = {SPOT: {"status": "Paused", "title": "Bodysnatchers", "track": "/a"}}
        m = media(players, adapters={"spotifast": self.adapter()})

        def fake_run(cmd, timeout=5):
            self.assertEqual(cmd, ["spotifast", "play-search", "--kind", "track", "--",
                                   "pictures", "of", "you"])
            players[SPOT].update(status="Playing", title="Pictures of You", track="/b")
            return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

        with patch("torvis.multimedia.run", fake_run):
            self.assertEqual(m.play("pictures  of you")["titulo"], "Pictures of You")

    def test_launches_the_player_when_closed(self):
        players = {}
        m = media(players, adapters={"spotifast": self.adapter()})

        def popen(cmd, **kw):
            self.assertEqual(cmd, ["spotifast", "--start-hidden"])
            players[SPOT] = {"status": "Stopped"}

        ok = type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        with patch("torvis.multimedia.subprocess.Popen", popen), \
                patch("torvis.multimedia.run", lambda *a, **k: ok):
            m.play("soda stereo", "artista")
        self.assertIn(SPOT, players)

    def test_no_player_can_search(self):
        with self.assertRaises(MediaError):
            media({VLC: {"status": "Paused"}}).play("algo")

    def test_bad_kind_and_empty_text(self):
        m = media({}, adapters={"spotifast": self.adapter()})
        with self.assertRaises(MediaError):
            m.play("algo", "podcast")
        with self.assertRaises(MediaError):
            m.play("   ")

    def test_search_failure_is_explained(self):
        m = media({SPOT: {"status": "Paused"}}, adapters={"spotifast": self.adapter()})
        bad = type("R", (), {"returncode": 1, "stdout": "", "stderr": "No results for query"})()
        with patch("torvis.multimedia.run", lambda *a, **k: bad), self.assertRaises(MediaError) as ctx:
            m.play("zzzz")
        self.assertIn("No results", str(ctx.exception))


class PolicyAndWiringTests(unittest.TestCase):
    def test_media_tools_are_approved_without_asking(self):
        for tool in ("mcp__torvis-multimedia__que_suena", "mcp__torvis-multimedia__controlar_musica",
                     "mcp__torvis-multimedia__poner_musica"):
            self.assertTrue(automatic(tool, {}), tool)
        self.assertEqual(describe("mcp__torvis-multimedia__poner_musica", {"buscar": "the cure"})[0],
                         "Poner música")

    def test_the_connector_reaches_the_engine_and_the_prompt(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch("torvis.agent.media_available", return_value=True):
            agent = Agent("claude", Path(temp), Path(temp) / "s", media_player="spotifast")
            server = json.loads(agent.mcp_config())["mcpServers"]["torvis-multimedia"]
            self.assertEqual(server["args"], ["-m", "torvis.multimedia_mcp", "--preferido", "spotifast"])
            self.assertIn("poner_musica", agent.system_prompt())

    def test_without_busctl_or_mcp_there_is_no_connector(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch("torvis.agent.media_available", return_value=False):
            agent = Agent("claude", Path(temp), Path(temp) / "s")
            self.assertNotIn("torvis-multimedia", json.loads(agent.mcp_config())["mcpServers"])
            self.assertNotIn("poner_musica", agent.system_prompt())


if __name__ == "__main__":
    unittest.main()


class HonestReplyTests(unittest.TestCase):
    def test_an_unchanged_track_is_not_announced_as_the_new_one(self):
        from torvis.rapidas import Quick
        players = {SPOT: {"status": "Playing", "identity": "Spotifast", "title": "Luna", "track": "/a"}}
        a = Adapter("Spotifast", "spotifast", search=multimedia._spotifast_search)
        a.installed = lambda: True
        m = media(players, adapters={"spotifast": a})
        ok = type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        with patch("torvis.multimedia.run", lambda *a, **k: ok):
            state = m.play("pictures of you")
            reply = Quick(media=m).now_playing(state, started=True)
        self.assertTrue(state["sin_confirmar"])
        self.assertEqual(reply, "Se lo pedí a Spotifast, pero no pude confirmar la reproducción.")

    def test_the_same_song_already_playing_is_fine(self):
        self.assertTrue(multimedia.matches("pictures of you", "Pictures Of You - Remastered"))
        self.assertFalse(multimedia.matches("pictures of you", "Luna - En Vivo"))


class ReliabilityTests(unittest.TestCase):
    BROWSER = "org.mpris.MediaPlayer2.browser.instance_12"

    def setUp(self):
        apps = patch("torvis.apps.installed", return_value=[{
            "id": "browser.desktop", "kind": "navegadores", "command": "browser",
        }])
        apps.start()
        self.addCleanup(apps.stop)

    def test_resume_prefers_music_but_pause_still_controls_what_is_playing(self):
        m = media({self.BROWSER: {"status": "Playing", "desktop": "browser"},
                   SPOT: {"status": "Paused"}})
        m.control("pausar")
        self.assertEqual(m.bus.calls[-1], (self.BROWSER, "Pause"))
        m.control("reproducir")
        self.assertEqual(m.bus.calls[-1], (SPOT, "Play"))

    def test_only_browser_open_launches_music_before_resuming(self):
        m = media({self.BROWSER: {"status": "Playing", "desktop": "browser"}})
        def launch(wanted=None):
            m.bus.players[SPOT] = {"status": "Stopped"}
            return SPOT
        with patch.object(m, "launch", side_effect=launch) as opening:
            m.control("reproducir")
        opening.assert_called_once_with()
        self.assertEqual(m.bus.calls, [(SPOT, "Play")])

    def test_browser_is_a_fallback_when_no_music_app_is_available(self):
        m = media({self.BROWSER: {"status": "Paused", "desktop": "browser"}})
        m.control("reproducir")
        self.assertEqual(m.bus.calls, [(self.BROWSER, "Play")])

    def test_closed_preferred_player_takes_priority(self):
        m = media({VLC: {"status": "Playing"}}, preferred="spotifast")
        with patch.object(m, "launch", return_value=SPOT) as opening:
            self.assertEqual(m.choose_music(), SPOT)
        opening.assert_called_once_with("spotifast")

    def test_launch_waits_for_the_requested_player_and_its_interface(self):
        adapter = PlayTests().adapter()
        m = media({}, adapters={"spotifast": adapter})
        ticks = []
        def progress(seconds):
            ticks.append(seconds)
            m.bus.players[SPOT] = {"status": None if len(ticks) == 1 else "Stopped"}
        m.sleep = progress
        def popen(*args, **kwargs):
            m.bus.players[self.BROWSER] = {"status": "Playing", "desktop": "browser"}
        with patch("torvis.multimedia.subprocess.Popen", side_effect=popen):
            self.assertEqual(m.launch(), SPOT)
        self.assertEqual(len(ticks), 2)

    def test_launch_failure_is_a_user_facing_error(self):
        m = media({}, adapters={"spotifast": PlayTests().adapter()})
        with patch("torvis.multimedia.subprocess.Popen", side_effect=OSError), \
                self.assertRaisesRegex(MediaError, "No pude abrir Spotifast"):
            m.launch()

    def test_desktop_identity_matches_a_player_with_a_different_bus_name(self):
        m = media({})
        app = {"id": "org.example.Player.desktop", "name": "Mi reproductor",
               "command": "flatpak run org.example.Player", "kind": "reproductores"}
        name = "org.mpris.MediaPlayer2.othername"
        def popen(*args, **kwargs):
            m.bus.players[name] = {"status": "Stopped", "desktop": "org.example.Player"}
        with patch("torvis.apps.installed", return_value=[app]), \
                patch("torvis.multimedia.subprocess.Popen", side_effect=popen):
            self.assertEqual(m.launch("player"), name)

    def test_launch_timeout_does_not_claim_success(self):
        m = media({}, adapters={"spotifast": PlayTests().adapter()}, launch_wait=0)
        with patch("torvis.multimedia.subprocess.Popen"), \
                self.assertRaisesRegex(MediaError, "Intenté abrir.*no respondió"):
            m.launch()

    def test_successful_call_without_playback_is_not_success(self):
        from torvis.rapidas import Quick
        m = media({SPOT: {"status": "Stopped"}})
        with patch.object(m.bus, "call", return_value=True):
            state = m.control("reproducir")
        self.assertTrue(state["sin_confirmar"])
        self.assertIn("no pude confirmar", Quick(media=m).media_reply("reproducir", state))

    def test_search_matching_a_paused_track_is_not_success(self):
        from torvis.rapidas import Quick
        m = media({SPOT: {"status": "Paused", "title": "Luna"}},
                  adapters={"spotifast": PlayTests().adapter()})
        with patch("torvis.multimedia.run") as run:
            run.return_value.returncode = 0
            state = m.play("Luna")
        self.assertTrue(state["sin_confirmar"])
        self.assertIn("no pude confirmar", Quick(media=m).now_playing(state, started=True))

    def test_spotifast_uses_native_play_and_checks_the_result(self):
        m = media({SPOT: {"status": "Paused"}}, adapters=multimedia.ADAPTERS)
        def run(cmd, **kwargs):
            self.assertEqual(cmd, ["spotifast", "play"])
            m.bus.players[SPOT]["status"] = "Playing"
            return type("R", (), {"returncode": 0})()
        with patch("torvis.multimedia.run", side_effect=run):
            state = m.control("reproducir")
        self.assertNotIn("sin_confirmar", state)
        self.assertEqual(m.bus.calls, [])

    def test_failed_native_control_does_not_repeat_through_mpris(self):
        m = media({SPOT: {"status": "Paused"}}, adapters=multimedia.ADAPTERS)
        with patch("torvis.multimedia.run") as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(MediaError, "no aceptó"):
                m.control("reproducir")
        self.assertEqual(m.bus.calls, [])


class MusicPlayingTests(unittest.TestCase):
    def test_only_a_playing_player_counts(self):
        name = "org.mpris.MediaPlayer2.spotifast"
        self.assertTrue(multimedia.music_playing(FakeBus({name: {"status": "Playing"}})))
        self.assertFalse(multimedia.music_playing(FakeBus({name: {"status": "Paused"}})))
        self.assertFalse(multimedia.music_playing(FakeBus({})))

    def test_a_bus_failure_never_blocks_the_conversation(self):
        class Broken(FakeBus):
            def names(self):
                raise multimedia.MediaError("sin bus")
        self.assertFalse(multimedia.music_playing(Broken({})))


class DuckerTests(unittest.TestCase):
    def bus(self, players):
        bus = FakeBus(players)
        bus.volumes = {n: p.get("volume", 0.6) for n, p in players.items()}
        orig = bus.get
        bus.get = lambda name, iface, prop: bus.volumes[name] if prop == "Volume" else orig(name, iface, prop)
        bus.set_volume = lambda name, v: bus.volumes.__setitem__(name, v) or True
        return bus

    def test_only_playing_players_are_lowered_and_restored(self):
        bus = self.bus({SPOT: {"status": "Playing"}, VLC: {"status": "Paused"}})
        ducker = multimedia.Ducker(bus=bus)
        ducker.duck()
        self.assertAlmostEqual(bus.volumes[SPOT], 0.18)
        self.assertEqual(bus.volumes[VLC], 0.6)
        ducker.duck()   # dos veces no lo baja más
        self.assertAlmostEqual(bus.volumes[SPOT], 0.18)
        ducker.restore()
        self.assertEqual(bus.volumes[SPOT], 0.6)

    def test_a_change_by_the_user_is_respected(self):
        bus = self.bus({SPOT: {"status": "Playing"}})
        ducker = multimedia.Ducker(bus=bus)
        ducker.duck()
        bus.volumes[SPOT] = 0.9   # «sube el volumen» mientras tanto
        ducker.restore()
        self.assertEqual(bus.volumes[SPOT], 0.9)


class RecordDuckingTests(unittest.TestCase):
    def test_the_music_comes_back_even_after_noise_or_timeout(self):
        from tests.test_escucha import LOUD, QUIET, speak_later, voice
        events = []

        class Spy:
            def duck(self):
                events.append("baja")

            def restore(self):
                events.append("sube")
        v = voice()
        v.ducker = Spy()
        v.duck_now = True
        speak_later(v, [(LOUD, 10), (QUIET, 12)])
        self.assertIsNotNone(v.record(timeout=3))
        self.assertEqual(events[:1], ["baja"])
        self.assertEqual(events[-1], "sube")
        events.clear()
        self.assertIsNone(v.record(timeout=0.2))   # nadie habla: no se toca nada salvo el seguro final
        self.assertNotIn("baja", events)


class DuckOnlyWhenExpectedTests(unittest.TestCase):
    def spy_voice(self):
        from tests.test_escucha import voice
        self.events = []

        class Spy:
            def duck(inner):
                self.events.append("baja")

            def restore(inner):
                pass
        v = voice()
        v.ducker = Spy()
        return v

    def test_any_voice_outside_a_window_does_not_lower_the_music(self):
        from tests.test_escucha import LOUD, QUIET, speak_later
        v = self.spy_voice()
        speak_later(v, [(LOUD, 10), (QUIET, 12)])   # cantas o hablas con alguien
        v.record(timeout=3)
        self.assertEqual(self.events, [])

    def test_the_assistant_lowers_it_only_while_waiting_for_you(self):
        import tempfile

        from tests.test_app import FakeAgent, FakeEars
        from torvis.app import Assistant
        seen = []

        class Ears(FakeEars):
            duck_now = False

            def hear(self, timeout=None, max_seconds=20, stop=None):
                seen.append(self.duck_now)
                return super().hear(timeout, max_seconds, stop)
        with tempfile.TemporaryDirectory() as temp:
            ears = Ears(["Torvis", "pon música", "otra frase"])
            Assistant(FakeAgent(temp), ears, "Andre", out=lambda *_: None).converse()
        # 1.ª escucha: nadie te llamó → no baja. 2.ª: tras «Torvis» a secas → baja.
        # 3.ª: la ventana se consumió → no baja.
        self.assertEqual(seen[:3], [False, True, False])
