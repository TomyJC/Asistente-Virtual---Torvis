"""Spotify en Windows: elegir el resultado, saber qué suena y ponerlo. Sin PowerShell ni Spotify."""
import unittest

from torvis import spotify_windows as sw

PAGE = ["Reproducir", "Reproducir", "Reproducir Be Yourself - Live from Sessions@AOL Music",
        "Reproducir Be Yourself", "Reproducir Be Yourself - Audioslave", "Reproducir Englishman In New York"]


class ChooseTests(unittest.TestCase):
    def test_the_first_result_whose_title_was_asked_for(self):
        self.assertEqual(sw.choose(PAGE, "be yourself audioslave"), "Reproducir Be Yourself")
        self.assertEqual(sw.choose(["Play Soda Stereo", "Play Otra"], "Soda Stéreo"), "Play Soda Stereo")

    def test_without_an_exact_title_the_closest_or_the_first(self):
        self.assertEqual(sw.choose(PAGE, "yourself"), "Reproducir Be Yourself - Live from Sessions@AOL Music")
        self.assertEqual(sw.choose(PAGE, "algo que no está"), PAGE[2])
        self.assertIsNone(sw.choose(["Reproducir", "Pausar"], "x"))


class MeaningTests(unittest.TestCase):
    def test_little_words_do_not_choose_a_song(self):
        page = ["Reproducir I Am the Highway", "Reproducir Mint Car", "Reproducir The Same Deep Water As You"]
        self.assertEqual(sw.choose(page, "Mint Car The Cure"), "Reproducir Mint Car")

    def test_what_plays_must_be_what_was_asked(self):
        for query, title, artist, expected in (
                ("Mint Car The Cure", "Mint Car", "The Cure", True),
                ("Mint Car The Cure", "I Am the Highway", "Audioslave", False),
                ("soda stereo", "De música ligera", "Soda Stereo", True),
                ("pictures of you the cure", "Lovesong", "The Cure", False)):
            with self.subTest(query=query, title=title):
                self.assertEqual(sw.asked_for({"titulo": title, "artista": artist}, query), expected)


class NowPlayingTests(unittest.TestCase):
    def test_the_window_title_says_what_plays(self):
        self.assertEqual(sw.now_playing(lambda: ["Audioslave - Be Yourself"]),
                         {"artista": "Audioslave", "titulo": "Be Yourself"})
        for stopped in (["Spotify Premium"], ["Spotify"], ["Spotify Free"], []):
            self.assertIsNone(sw.now_playing(lambda stopped=stopped: stopped))


class PlayTests(unittest.TestCase):
    def fake(self, pages, after="Audioslave - Be Yourself", pressed=True):
        self.opened, self.scripts, self.reads = [], [], 0
        pages = list(pages)

        def script(env):
            self.scripts.append(env)
            if "TORVIS_BOTON" in env:
                return {"pulsado": env["TORVIS_BOTON"]} if pressed else {}
            return {"botones": pages.pop(0) if len(pages) > 1 else pages[0]}

        def read():
            self.reads += 1
            return ["Spotify Premium"] if self.reads == 1 else [after]
        return dict(opener=self.opened.append, script=script, read=read, sleep=lambda s: None)

    def test_it_searches_presses_and_confirms(self):
        result = sw.play("be yourself audioslave", **self.fake([PAGE]))
        self.assertEqual(self.opened, ["spotify:search:be%20yourself%20audioslave"])
        self.assertEqual(self.scripts[-1]["TORVIS_BOTON"], "Reproducir Be Yourself")
        self.assertEqual(result, {"estado": "reproduciendo", "artista": "Audioslave", "titulo": "Be Yourself"})

    def test_the_previous_search_still_on_screen_is_not_played(self):
        sw.play("be yourself audioslave", **self.fake([["Reproducir Despacito"], PAGE]))
        self.assertEqual(self.scripts[-1]["TORVIS_BOTON"], "Reproducir Be Yourself")

    def test_another_song_is_reported_not_announced(self):
        fake = self.fake([["Reproducir Mint Car"]], after="Audioslave - I Am the Highway")
        result = sw.play("mint car the cure", **fake)
        self.assertTrue(result["sin_confirmar"])
        self.assertIn("no parece lo pedido", result["aviso"])

    def test_pausing_only_when_something_plays(self):
        pressed = []

        def script(env):
            pressed.append(env["TORVIS_BOTON"])
            return {"pulsado": env["TORVIS_BOTON"]}
        self.assertFalse(sw.pause(script, read=lambda: ["Spotify Premium"]))
        self.assertEqual(pressed, [])
        self.assertTrue(sw.pause(script, read=lambda: ["The Cure - Mint Car"], control=lambda *a: False))
        self.assertEqual(pressed, ["Pausar"])

    def test_nothing_to_press_or_unconfirmed_is_said(self):
        with self.assertRaisesRegex(sw.SpotifyError, "no vi resultados"):
            sw.play("x", **self.fake([["Reproducir"]]))
        with self.assertRaisesRegex(sw.SpotifyError, "no pude pulsar"):
            sw.play("be yourself", **self.fake([PAGE], pressed=False))
        result = sw.play("be yourself", **self.fake([PAGE], after="Spotify Premium"))
        self.assertTrue(result["sin_confirmar"])
        self.assertEqual(result["estado"], "pedido")


if __name__ == "__main__":
    unittest.main()
