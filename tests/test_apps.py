"""Apps instaladas por tipo y habilidades aprendidas que sobreviven a la sesión."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import apps, learned, sistema
from torvis.agent import Agent
from torvis.multimedia import Media

ENTRIES = {
    "spotifast.desktop": "Name=Spotifast\nExec=spotifast %u\nCategories=AudioVideo;Audio;Player;Music;\n"
                         "MimeType=x-scheme-handler/spotify;",
    "pavucontrol.desktop": "Name=Volume Control\nExec=pavucontrol\nCategories=AudioVideo;Audio;Mixer;Settings;",
    "zen.desktop": "Name=Zen Browser\nExec=/opt/zen/zen %u\nCategories=Network;WebBrowser;",
    "org.mozilla.Thunderbird.desktop": "Name=Thunderbird\nExec=/usr/bin/flatpak run org.mozilla.Thunderbird @@u %u @@"
                                       "\nCategories=Network;Email;",
    "hidden.desktop": "Name=Oculta\nExec=oculta\nNoDisplay=true",
    "missing.desktop": "Name=Falta\nExec=falta\nTryExec=no-existe-este-programa-xyz",
    "vlc.desktop": "Name=VLC\nExec=env QT_X=1 /usr/bin/vlc --started-from-file %U\nCategories=AudioVideo;Player;Video;",
    "steam.desktop": "Name=Steam\nExec=steam %U\nCategories=Game;",
}


class InstalledTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name) / "applications"
        root.mkdir()
        for name, body in ENTRIES.items():
            (root / name).write_text("[Desktop Entry]\nType=Application\n" + body + "\n", encoding="utf-8")
        patcher = patch("torvis.apps.application_dirs", return_value=[root])
        patcher.start()
        self.addCleanup(patcher.stop)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: aplicaciones de escritorio (.desktop)")
    def test_kinds_come_from_standard_categories(self):
        kinds = {item["name"]: item["kind"] for item in apps.installed()}
        self.assertEqual(kinds["Spotifast"], "reproductores")
        self.assertEqual(kinds["Volume Control"], "sistema")   # un mezclador no es un reproductor
        self.assertEqual(kinds["Zen Browser"], "navegadores")
        self.assertEqual(kinds["Thunderbird"], "comunicacion")
        self.assertEqual(kinds["Steam"], "juegos")

    def test_hidden_and_missing_apps_are_left_out(self):
        names = {item["name"] for item in apps.installed()}
        self.assertNotIn("Oculta", names)
        self.assertNotIn("Falta", names)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: aplicaciones de escritorio (.desktop)")
    def test_commands_lose_field_codes_and_env(self):
        commands = {item["name"]: item["command"] for item in apps.installed()}
        self.assertEqual(commands["Spotifast"], "spotifast")
        self.assertEqual(commands["Thunderbird"], "/usr/bin/flatpak run org.mozilla.Thunderbird")
        self.assertEqual(commands["VLC"], "/usr/bin/vlc --started-from-file")

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: aplicaciones de escritorio (.desktop)")
    def test_summary_groups_by_kind_and_is_bounded(self):
        text = apps.summary()
        self.assertIn("- Reproductores de música y vídeo: Spotifast (spotifast, abre enlaces spotify); VLC", text)
        self.assertLessEqual(len(apps.summary(limit=80)), 160)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: aplicaciones de escritorio (.desktop)")
    def test_a_preferred_player_without_adapter_can_be_opened(self):
        adapter = Media(bus=object(), adapters={}).installed_player("vlc")
        self.assertEqual(adapter.launch, ["/usr/bin/vlc", "--started-from-file"])


class LearnedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_skills_and_installed_apps_reach_the_prompt(self):
        path = learned.ensure(self.root / learned.FILENAME)
        extra = "\n## Spotifast\n- Poner: spotifast play-search <texto>\n"
        path.write_text(path.read_text("utf-8") + extra, encoding="utf-8")
        text = learned.section(path, "- Juegos: Steam (steam)")
        self.assertIn("spotifast play-search", text)
        self.assertIn("- Juegos: Steam (steam)", text)
        self.assertIn(str(path), text)

    def test_the_skills_file_survives_a_new_conversation(self):
        with patch("torvis.agent.installed_apps.summary", return_value=""):
            agent = Agent("claude", self.root, self.root / "s")
        agent.skills_file.write_text("## App\n- truco\n", encoding="utf-8")
        agent.reset()
        self.assertIn("truco", agent.skills_file.read_text("utf-8"))

    def test_the_skills_are_bounded(self):
        path = self.root / learned.FILENAME
        path.write_text("x" * (learned.LIMIT * 2))
        self.assertEqual(len(learned.load(path)), learned.LIMIT)

    def test_a_broken_detection_does_not_stop_the_agent(self):
        agent = Agent("claude", self.root, self.root / "s")
        with patch("torvis.agent.installed_apps.summary", side_effect=OSError("roto")):
            self.assertEqual(agent.installed_summary(), "")


if __name__ == "__main__":
    unittest.main()
