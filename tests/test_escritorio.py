import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import escritorio, learned, sistema
from torvis.agent import Agent
from torvis.policy import automatic

APART = "setsid -f systemd-run --user --scope -q --"


class DetectTests(unittest.TestCase):
    def test_each_desktop_by_its_variable(self):
        cases = {"niri": "niri", "KDE": "kde", "GNOME": "gnome", "ubuntu:GNOME": "gnome",
                 "GNOME-Classic:GNOME": "gnome", "Hyprland": "hyprland", "sway": "sway", "XFCE": "otro",
                 "": "otro"}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(escritorio.detect({"XDG_CURRENT_DESKTOP": value}).id, expected)

    def test_niri_socket_or_kde_session_without_the_variable(self):
        self.assertEqual(escritorio.detect({"NIRI_SOCKET": "/run/user/1000/niri.sock"}).id, "niri")
        self.assertEqual(escritorio.detect({"KDE_FULL_SESSION": "true"}).id, "kde")
        self.assertEqual(escritorio.detect({"HYPRLAND_INSTANCE_SIGNATURE": "x"}).id, "hyprland")
        self.assertEqual(escritorio.detect({"SWAYSOCK": "/run/user/1000/sway.sock"}).id, "sway")
        self.assertEqual(escritorio.detect({}).id, "otro")


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def prompt(self, desktop):
        return Agent("claude", self.root, self.root / "s", desktop=desktop, screen=False).system_prompt()

    def test_niri_keeps_its_rules(self):
        prompt = self.prompt(escritorio.NIRI)
        self.assertIn("con el compositor Niri", prompt)
        self.assertIn("niri msg action spawn -- <programa>", prompt)

    def test_kde_and_gnome_never_mention_niri(self):
        for desktop in (escritorio.KDE, escritorio.GNOME, escritorio.HYPRLAND, escritorio.SWAY, escritorio.OTRO):
            with self.subTest(desktop=desktop.id):
                prompt = self.prompt(desktop)
                self.assertNotIn("niri", prompt.lower())
                self.assertIn(desktop.nombre, prompt)
                self.assertIn(f"{escritorio.ABRIR} <programa>", prompt)

    def test_installed_apps_use_the_desktop_launcher(self):
        path = learned.ensure(self.root / learned.FILENAME)
        text = learned.section(path, "- Navegador: Firefox (firefox)", escritorio.GNOME.abrir)
        self.assertIn(f"Ábrelas con {escritorio.ABRIR} seguido", text)


class LaunchTests(unittest.TestCase):
    def test_the_launcher_of_every_desktop_opens_listed_apps_without_asking(self):
        for desktop in escritorio.TODOS.values():
            with self.subTest(desktop=desktop.id):
                command = f"{desktop.abrir} firefox"
                self.assertTrue(automatic("Bash", {"command": command}, apps=("firefox",)))
                self.assertFalse(automatic("Bash", {"command": command}, apps=("kitty",)))

    def test_both_launchers_open_a_listed_app(self):
        for launcher in ("setsid -f", APART):
            with self.subTest(launcher=launcher):
                self.assertTrue(automatic("Bash", {"command": f"{launcher} firefox"}, apps=("firefox",)))

    def test_systemd_run_only_with_the_exact_options(self):
        for command in (f"{APART} firefox --new-tab x", f"{APART} sh -c x", f"{APART} firefox; rm x",
                        "systemd-run --user --scope -q -- firefox", "setsid -f systemd-run --user firefox",
                        "setsid -f systemd-run --scope -q -- firefox",
                        "setsid -f systemd-run --user --scope -q -p ExecStartPre=x -- firefox",
                        "setsid -f systemd-run --user --scope -q -E LD_PRELOAD=x -- firefox"):
            with self.subTest(command=command):
                self.assertFalse(automatic("Bash", {"command": command}, apps=("firefox",)))

    @unittest.skipIf(sistema.WINDOWS, "systemd")
    def test_programs_torvis_opens_leave_its_group(self):
        with patch.object(escritorio, "systemd", return_value=True):
            self.assertEqual(escritorio.aparte(["sh", "x"]),
                             ["systemd-run", "--user", "--scope", "-q", "--", "sh", "x"])
            self.assertEqual(escritorio.aparte(["no-existe-torvis"]), ["no-existe-torvis"])
        with patch.object(escritorio, "systemd", return_value=False):
            self.assertEqual(escritorio.aparte(["sh", "x"]), ["sh", "x"])

    def test_setsid_cannot_carry_more_than_the_program(self):
        for command in ("setsid -f firefox --new-tab x", "setsid -f sh -c x", "setsid firefox",
                        "setsid -f firefox; rm x", "setsid -f fire"):
            with self.subTest(command=command):
                self.assertFalse(automatic("Bash", {"command": command}, apps=("firefox", "fire.*")))


if __name__ == "__main__":
    unittest.main()
