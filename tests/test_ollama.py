"""Ollama listo desde Torvis: lo instala su instalador oficial, se enciende y tiene un modelo."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from torvis import cli
from torvis.motores import ollama


class ProgramTests(unittest.TestCase):
    def test_on_windows_it_is_found_where_its_installer_leaves_it(self):
        """Su instalador lo añade al PATH, pero el Torvis ya abierto no lo ve."""
        with tempfile.TemporaryDirectory() as local, mock.patch.object(ollama.sistema, "WINDOWS", True), \
                mock.patch.dict(ollama.os.environ, {"LOCALAPPDATA": local}), \
                mock.patch.object(ollama.shutil, "which", return_value=None):
            self.assertIsNone(ollama.program())
            own = Path(local) / "Programs/Ollama/ollama.exe"
            own.parent.mkdir(parents=True)
            own.write_bytes(b"")
            self.assertEqual(ollama.program(), str(own))

    def test_it_is_installed_with_the_official_installer(self):
        for windows, url, shell in ((False, "https://ollama.com/install.sh", "sh"),
                                    (True, "https://ollama.com/install.ps1", "powershell.exe")):
            fetched, ran = [], []

            def fetch(address, target, fetched=fetched):
                fetched.append(address)
                Path(target).write_text("guion", encoding="utf-8")

            def run(command, ran=ran, **options):
                self.assertTrue(Path(command[-1]).is_file(), "ejecuta lo que acaba de bajar")
                self.assertNotIn("stdin", options, "en Linux, sudo pide la contraseña en la terminal")
                ran.append(command)
            with self.subTest(windows=windows), mock.patch.object(ollama.sistema, "WINDOWS", windows), \
                    mock.patch.object(ollama, "program", return_value="/usr/local/bin/ollama"):
                self.assertEqual(ollama.install(fetch=fetch, run=run), "/usr/local/bin/ollama")
            self.assertEqual((fetched, ran[0][0]), ([url], shell))

    def test_if_it_does_not_answer_it_is_started(self):
        answers, started = iter([None] * 5 + [[]]), []
        with mock.patch.object(ollama, "models", side_effect=lambda _=None: next(answers)):
            found = ollama.wait_running("/usr/bin/ollama", popen=lambda command, **_: started.append(command),
                                        sleep=lambda _: None)
        self.assertEqual(found, [])
        self.assertEqual(started, [["/usr/bin/ollama", "serve"]])

    def test_it_gives_up_if_it_never_answers(self):
        with mock.patch.object(ollama, "models", return_value=None):
            self.assertIsNone(ollama.wait_running(None, popen=lambda *_, **__: self.fail("sin programa"),
                                                  sleep=lambda _: None, tries=5))


class PrepareTests(unittest.TestCase):
    def prepare(self, program, running, installed="/usr/local/bin/ollama", pulled=True):
        with mock.patch.object(ollama, "program", return_value=program), \
                mock.patch.object(ollama, "install", return_value=installed) as install, \
                mock.patch.object(ollama, "wait_running", return_value=running), \
                mock.patch.object(ollama, "pull", return_value=pulled) as pull, \
                mock.patch.object(cli.config, "resolve", return_value=({}, None)), \
                mock.patch.object(cli, "echo"):
            return cli.ollama_prepare(), install, pull

    def test_without_ollama_it_installs_it_and_downloads_the_recommended_model(self):
        done, install, pull = self.prepare(None, running=[])
        self.assertTrue(done)
        install.assert_called_once()
        pull.assert_called_once_with("/usr/local/bin/ollama")

    def test_with_a_model_already_there_nothing_is_downloaded(self):
        done, install, pull = self.prepare("/usr/bin/ollama", running=[{"value": "llama3"}])
        self.assertTrue(done)
        install.assert_not_called()
        pull.assert_not_called()

    def test_a_failed_install_stops_before_anything_else(self):
        done, _, pull = self.prepare(None, running=[], installed=None)
        self.assertFalse(done)
        pull.assert_not_called()

    def test_if_it_does_not_answer_no_model_is_downloaded(self):
        done, _, pull = self.prepare("/usr/bin/ollama", running=None)
        self.assertFalse(done)
        pull.assert_not_called()

    def test_from_the_panel_it_opens_a_terminal(self):
        from torvis import mcp_propios
        from torvis.motores import modelos
        with mock.patch.object(mcp_propios, "from_claude", return_value=False), \
                mock.patch.object(mcp_propios, "from_panel", return_value=True), \
                mock.patch.object(cli.sistema, "is_terminal", return_value=False), \
                mock.patch.object(cli.config, "resolve", return_value=({"admin_terminal": "auto"}, None)), \
                mock.patch.object(modelos, "in_terminal") as terminal, mock.patch.object(cli, "print_json"):
            self.assertEqual(cli.engine_connect("ollama"), 0)
        self.assertEqual(terminal.call_args[0][0], ["--conectar-ia", "ollama"])


if __name__ == "__main__":
    unittest.main()
