"""El instalador: los pasos en Python y las decisiones de instalar.sh."""
import os
import subprocess
import sys as _sys
import tempfile
import unittest

if _sys.platform == "win32":
    raise unittest.SkipTest("Solo Linux: el instalador crea enlaces y menús de Linux")
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from torvis import cli, config, escritorio, instalador, service, voces
from torvis.motores.ninguno import NoEngine

SCRIPT = Path(__file__).resolve().parents[1] / "instalar.sh"


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = {"HOME": temp.name, "PATH": "/nada", **{f"XDG_{k}_HOME": str(self.home / v) for k, v in (
            ("CONFIG", ".config"), ("DATA", ".local/share"), ("STATE", ".local/state"))}}
        for patcher in (patch.dict(os.environ, env), patch.object(instalador, "ensure_whisper"),
                        patch.object(instalador.atajos, "uninstall"),
                        patch.object(instalador.atajos, "refresh"),
                        patch.object(instalador.atajos, "install", side_effect=lambda desktop: self.shortcuts()),
                        patch.object(service.subprocess, "run")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.said, self.ctl, self.asked = [], [], 0

    def shortcuts(self):
        self.asked += 1

    def install(self, desktop=escritorio.KDE, works=True, **kwargs):
        def ctl(*args):
            self.ctl.append(args)
            return works
        with patch.object(voces, "download") as download:
            pending = instalador.install(self.said.append, desktop, ctl, noctalia=False, **kwargs)
        self.downloaded = [c.args[0] for c in download.call_args_list]
        return pending


class InstallTests(Base):
    def test_a_new_user_gets_everything(self):
        self.assertEqual(self.install(), [])
        self.assertEqual(self.downloaded, [instalador.VOICE])
        self.assertTrue(config.config_path().exists())
        self.assertTrue(instalador.link_path().is_symlink())
        self.assertTrue(service.desktop_path().exists())
        self.assertIn(service.MARKER, service.unit_path().read_text("utf-8"))
        self.assertEqual(self.ctl, [("enable", "torvis.service"), ("restart", "torvis.service")])
        self.assertFalse(service.gnome_extension_dir().exists())

    def test_repeating_keeps_the_settings_and_the_service_options(self):
        self.install()
        config.config_path().write_text('name = "Ana"\n', encoding="utf-8")
        service.install(["--verbose", "--config", "/un sitio/c.toml"])
        self.install()
        self.assertEqual(config.config_path().read_text("utf-8"), 'name = "Ana"\n')
        self.assertEqual(self.asked, 1)     # los atajos, solo la primera vez
        self.assertEqual(instalador.service_args(), ["--verbose", "--config", "/un sitio/c.toml"])

    def test_gnome_asks_to_log_in_again_only_when_the_extension_changes(self):
        with patch.object(service, "enable_gnome", return_value=True):
            self.assertIn("vuelve a entrar", self.install(escritorio.GNOME)[0])
            self.assertEqual(self.install(escritorio.GNOME), [])

    def test_where_the_user_sets_the_shortcuts_it_says_how(self):
        self.assertIn("torvis --atajos", self.install(escritorio.SWAY)[0])
        self.assertEqual(self.install(escritorio.SWAY), [], "solo la primera vez")

    def test_if_it_does_not_start_it_says_how(self):
        self.assertIn("systemctl --user enable --now torvis", self.install(works=False)[0])

    def test_a_foreign_command_is_not_replaced(self):
        link = instalador.link_path()
        link.parent.mkdir(parents=True)
        link.write_text("otro programa", encoding="utf-8")
        self.install()
        self.assertEqual(link.read_text("utf-8"), "otro programa")
        instalador.uninstall(self.said.append, lambda *a: True)
        self.assertTrue(link.exists())

    def test_without_the_voice_it_stops(self):
        with patch.object(voces, "download", side_effect=voces.VoiceError("sin red.")), \
                self.assertRaisesRegex(instalador.InstallError, "sin red"):
            instalador.install(self.said.append, escritorio.KDE, lambda *a: True, noctalia=False)
        self.assertFalse(service.unit_path().exists())

    def test_uninstall_leaves_the_data(self):
        with patch.object(service, "enable_gnome", return_value=True):
            self.install(escritorio.GNOME)
            instalador.uninstall(self.said.append, lambda *a: self.ctl.append(a))
        for path in (service.unit_path(), service.desktop_path(), instalador.link_path(),
                     service.gnome_extension_dir()):
            self.assertFalse(os.path.lexists(path), path)
        self.assertTrue(config.config_path().exists())
        self.assertIn(("disable", "--now", "torvis.service"), self.ctl)


class WhisperTests(unittest.TestCase):
    def fetch(self, text, cuda, local=False, broken=False):
        calls, said = [], []

        def download(name, local_files_only=False):
            calls.append((name, local_files_only))
            if local_files_only and not local or broken:
                raise OSError("no está")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text(text, encoding="utf-8")
            with patch.object(config, "config_path", return_value=path), patch.object(cli, "echo"), \
                    patch.object(cli, "whisper_model", lambda name, device: "medium" if name == "auto" and
                                 device == "cuda" else "small" if name == "auto" else name):
                instalador.ensure_whisper(said.append, download, cuda)
        return calls, said

    def test_it_downloads_the_one_torvis_will_use(self):
        for text, cuda, name in (("", False, "small"), ("", True, "medium"),
                                 ('[whisper]\ndevice = "cpu"\n', True, "small"),
                                 ('[whisper]\nmodel = "base"\n', True, "base")):
            self.assertEqual(self.fetch(text, cuda)[0], [(name, True), (name, False)])
        self.assertEqual(self.fetch("", False, local=True), ([("small", True)], []))

    def test_without_a_connection_the_installation_goes_on(self):
        self.assertIn("lo intentará al arrancar", self.fetch("", False, broken=True)[1][-1])


class ScriptTests(unittest.TestCase):
    """instalar.sh con programas de mentira: qué pediría, sin instalar nada."""

    def run_script(self, programs, *args, desktop="GNOME", answer=""):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / "torvis" / "instalar.sh"
            script.parent.mkdir()
            script.write_text(SCRIPT.read_text("utf-8"))
            python = script.parent / ".venv/bin/python"
            python.parent.mkdir(parents=True)
            fakes = root / "bin"
            fakes.mkdir()
            log = root / "log"
            base = {"systemctl": "", "sudo": f'echo "sudo $*" >> {log}',
                    "uv": f'echo "uv $*" >> {log}', "id": "echo 1000",
                    "uname": '[ "$1" = -s ] && echo Linux || echo x86_64'}
            for name, body in {**base, **programs}.items():
                if body is not None:
                    (fakes / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                    (fakes / name).chmod(0o755)
            python.write_text(f'#!/bin/sh\necho "python $*" >> {log}\n', encoding="utf-8")
            python.chmod(0o755)
            for tool in ("sh", "dirname", "tr", "cat", "grep", "mktemp", "rm", "sed"):
                (fakes / tool).symlink_to(Path("/usr/bin") / tool)
            result = subprocess.run(["/bin/sh", str(script), *args], capture_output=True, text=True, timeout=20,
                                    input=answer, env={"PATH": str(fakes), "HOME": folder,
                                                       "XDG_CURRENT_DESKTOP": desktop})
            return result, log.read_text("utf-8").splitlines() if log.exists() else []

    @unittest.skipUnless(Path("/run/systemd/system").is_dir(), "Requiere systemd")
    def test_each_family_gets_its_packages(self):
        cases = (
            ({"apt-get": "", "dpkg-query": '[ "$3" = git ] && echo installed'}, "GNOME",
             ["sudo apt-get update", "gstreamer1.0-pipewire"], "sudo apt-get install -y curl"),
            ({"dnf": "", "rpm": "exit 1"}, "KDE", ["spectacle", "tesseract-langpack-spa"], "sudo dnf install -y"),
            ({"pacman": '[ "$1" = -T ] && shift && printf "%s\\n" "$@"'}, "niri", ["ydotool", "portaudio"],
             "sudo pacman -S --needed --noconfirm git"),
        )
        for programs, desktop, texts, start in cases:
            result, log = self.run_script(programs, "--si", desktop=desktop)
            self.assertEqual(result.returncode, 0, result.stderr)
            for text in texts:
                self.assertIn(text, "\n".join(log))
            self.assertTrue(any(line.startswith(start) for line in log), log)
            self.assertIn("--extra interfaz", log[-2])
            self.assertNotIn("cuda", log[-2])
            self.assertEqual(log[-1], "python -m torvis --instalar")

    @unittest.skipUnless(Path("/run/systemd/system").is_dir(), "Requiere systemd")
    def test_what_is_already_there_is_not_asked_for(self):
        result, log = self.run_script({"dnf": "", "rpm": "", "noctalia": "", "nvidia-smi": "echo GPU 0"}, "--si",
                                      desktop="niri")
        self.assertEqual(len(log), 2, log)      # ni sudo ni ventana propia
        self.assertNotIn("interfaz", log[0])
        self.assertIn("--extra cuda", log[0])

    @unittest.skipUnless(Path("/run/systemd/system").is_dir(), "Requiere systemd")
    def test_it_changes_nothing_without_an_answer(self):
        result, log = self.run_script({"dnf": "", "rpm": "exit 1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(log, [])

    def test_it_refuses_root_and_unknown_options(self):
        for programs, args in (({"id": "echo 0"}, ["--si"]), ({}, ["--otra"])):
            result, log = self.run_script(programs, *args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(log, [])


class NoAiTests(unittest.TestCase):
    """Sin IA, Torvis arranca solo si puede enseñar dónde elegirla."""

    def choose(self, interface="siempre", text=False, qt=True):
        args = SimpleNamespace(text=text, interface=interface, verbose=False)
        with patch.object(cli, "build_engine", return_value=None), patch.object(cli, "echo"), \
                patch.object(cli, "find_claude", side_effect=SystemExit("Falta elegir IA")), \
                patch.object(cli.importlib.util, "find_spec", return_value=qt or None):
            return cli.choose_engine(args)

    def test_with_the_window_it_starts_and_explains(self):
        build, cli_path, chosen = self.choose()
        self.assertEqual((cli_path, chosen), ("", False))
        engine = build(None)
        self.assertIsInstance(engine, NoEngine)
        heard = []
        self.assertEqual(engine.run(SimpleNamespace(on_text=heard.append)).answer, "Falta elegir IA")
        self.assertEqual(heard, ["Falta elegir IA"])

    def test_without_a_window_it_stops_as_before(self):
        for options in ({"interface": "nunca"}, {"text": True}, {"qt": False}):
            with self.assertRaises(SystemExit):
                self.choose(**options)


if __name__ == "__main__":
    unittest.main()
