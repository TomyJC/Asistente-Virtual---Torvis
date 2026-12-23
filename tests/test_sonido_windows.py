"""Qué suena en Windows y bajar la música mientras hablas. Con reproductores y mezclador de mentira:
ni Windows ni ningún sonido de verdad."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from torvis import multimedia, sonido_windows
from torvis import spotify_windows as sw


def later(value):
    return SimpleNamespace(get=lambda: value)


class Player:
    def __init__(self, app, status=4, title="", artist=""):
        self.source_app_user_model_id, self.status, self.done = app, status, []
        self.song = SimpleNamespace(title=title, artist=artist, album_title="")

    def get_playback_info(self):
        return SimpleNamespace(playback_status=self.status)

    def try_get_media_properties_async(self):
        return later(self.song)

    def try_pause_async(self):
        self.done.append("pausar")
        self.status = 5
        return later(True)

    def try_skip_next_async(self):
        self.done.append("siguiente")
        return later(True)


class PlayersTests(unittest.TestCase):
    def setUp(self):
        prepare = patch.object(sonido_windows, "_prepare", lambda: None)     # sin COM en Linux
        prepare.start()
        self.addCleanup(prepare.stop)
        patcher = patch.object(sonido_windows, "_thread", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_names_are_readable(self):
        for identifier, name in (("Spotify.exe", "Spotify"),
                                 ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify"),
                                 ("Chrome", "Chrome"), ("MSEdge", "Edge"), ("308046B0AF4A39CB", "Firefox"),
                                 ("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", "Reproductor multimedia"),
                                 ("", "otro reproductor")):
            self.assertEqual(sonido_windows.player_name(identifier), name)

    def test_the_one_that_plays_goes_before_the_current_one(self):
        paused, playing = Player("Chrome", 5, "Un vídeo"), Player("Spotify.exe", 4, "Mint Car", "The Cure")
        found = sonido_windows.now_playing(lambda: ([paused, playing], paused))
        self.assertEqual(found, {"estado": "reproduciendo", "reproductor": "Spotify", "titulo": "Mint Car",
                                 "artista": "The Cure"})
        self.assertTrue(sonido_windows.music_playing(lambda: ([paused, playing], paused)))
        self.assertFalse(sonido_windows.music_playing(lambda: ([paused], paused)))
        self.assertTrue(sonido_windows.control("pausar", players=lambda: ([paused, playing], paused)))
        self.assertEqual((playing.done, paused.done), (["pausar"], []))

    def test_nothing_open_is_not_the_same_as_not_knowing(self):
        self.assertEqual(sonido_windows.now_playing(lambda: ([], None)), {})

        def broken():
            raise OSError("sin controles multimedia")
        self.assertIsNone(sonido_windows.now_playing(broken))
        self.assertFalse(sonido_windows.music_playing(broken))
        self.assertFalse(sonido_windows.control("siguiente", players=broken))

    def test_only_the_player_asked_for(self):
        chrome, spotify = Player("Chrome", 4), Player("Spotify.exe", 5)
        self.assertFalse(sonido_windows.control("pausar", "Spotify", lambda: ([chrome, spotify], chrome)))
        self.assertEqual(chrome.done, [])

    def test_the_media_connector_uses_it_and_keeps_the_keys_as_a_spare(self):
        pressed = []
        sound = SimpleNamespace(control=lambda action: True, now_playing=lambda: {"titulo": "Mint Car"})
        media = multimedia.WindowsMedia(press=lambda *a: pressed.append(a), spotify=object(), opener=object(),
                                        apps=list, sound=sound)
        self.assertEqual(media.now_playing(), {"titulo": "Mint Car"})
        self.assertNotIn("sin_confirmar", media.control("pausar"))
        self.assertEqual(pressed, [])
        sound.control = lambda action: False
        self.assertTrue(media.control("pausar")["sin_confirmar"])
        self.assertEqual(pressed, [("alternar",)])

    def test_pausing_spotify_does_not_need_powershell(self):
        def script(env):
            self.fail("no hacía falta")
        self.assertTrue(sw.pause(script, lambda: ["The Cure - Mint Car"], control=lambda *a: True))


class Session:
    State = 1

    def __init__(self, name, volume=1.0, pid=500):
        self.Identifier, self.ProcessId, self.volume = name, pid, volume
        self.Process = SimpleNamespace(name=lambda: name + ".exe")
        self.SimpleAudioVolume = self

    def GetMasterVolume(self):
        return self.volume

    def SetMasterVolume(self, value, _context):
        self.volume = value


class DuckerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "torvis" / "musica-bajada.json"
        self.spotify = Session("Spotify", 0.8)
        self.sessions = [self.spotify]
        self.playing = True

    def ducker(self):
        with patch.object(sonido_windows.atexit, "register"):
            return sonido_windows.Ducker(self.path, sessions=lambda: self.sessions, run=lambda f: f(),
                                         players=lambda: ([Player("Spotify.exe", 4 if self.playing else 5)], None))

    def test_music_goes_down_and_comes_back(self):
        ducker = self.ducker()
        ducker.duck()
        self.assertAlmostEqual(self.spotify.volume, 0.24)
        ducker.duck()                       # dos veces no baja el doble
        self.assertAlmostEqual(self.spotify.volume, 0.24)
        ducker.restore()
        self.assertEqual(self.spotify.volume, 0.8)
        self.assertFalse(self.path.exists())

    def test_a_change_made_by_the_user_stays(self):
        ducker = self.ducker()
        ducker.duck()
        self.spotify.volume = 0.5
        ducker.restore()
        self.assertEqual(self.spotify.volume, 0.5)

    def test_neither_torvis_nor_calls_nor_system_sounds(self):
        others = [Session("python", pid=os.getpid()), Session("Discord"), Session("sistema", pid=0)]
        self.sessions += others
        self.ducker().duck()
        self.assertEqual([s.volume for s in others], [1.0, 1.0, 1.0])

    def test_without_music_nothing_is_touched(self):
        self.playing = False
        self.ducker().duck()
        self.assertEqual(self.spotify.volume, 0.8)

    def test_what_a_dead_torvis_left_low_comes_back(self):
        self.ducker().duck()
        self.assertEqual(json.loads(self.path.read_text("utf-8")), {"Spotify": [0.8, 0.8 * 0.3]})
        self.ducker()                       # el siguiente Torvis
        self.assertEqual(self.spotify.volume, 0.8)
        self.path.write_text("roto", "utf-8")
        self.ducker()


if __name__ == "__main__":
    unittest.main()
