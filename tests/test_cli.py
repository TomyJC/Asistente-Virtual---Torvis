"""Arranque: argumentos y localización del modelo de voz."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import cli


class ArgumentTests(unittest.TestCase):
    def test_defaults(self):
        with patch("torvis.config.default_name", return_value="Ana"):
            args = cli.parse_args([])
        self.assertEqual(args.name, "Ana")
        self.assertEqual(args.timeout, 600)
        self.assertEqual(args.whisper_device, "cuda")

    def test_rejects_out_of_range_values(self):
        for argv in (["--threshold", "0"], ["--threshold", "1.5"], ["--timeout", "5"]):
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                cli.parse_args(argv)


class VoiceLookupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cwd = os.getcwd()
        os.chdir(self.root)
        env = patch.dict(os.environ, {"XDG_DATA_HOME": str(self.root / "data")})
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        os.chdir(self.cwd)
        self.temp.cleanup()

    def test_the_data_directory_comes_first(self):
        model = self.root / "data" / "torvis" / cli.VOICE_MODEL
        model.parent.mkdir(parents=True)
        model.touch()
        (self.root / cli.VOICE_MODEL).touch()
        self.assertEqual(cli.find_voice(), model)

    def test_the_current_directory_still_works(self):
        (self.root / cli.VOICE_MODEL).touch()
        self.assertEqual(cli.find_voice(), self.root / cli.VOICE_MODEL)

    def test_missing_voice_explains_how_to_download_it(self):
        with patch.object(cli, "__file__", str(self.root / "a" / "b" / "cli.py")):
            with self.assertRaises(SystemExit) as error:
                cli.find_voice()
        self.assertIn("--data-dir", str(error.exception))

    def test_an_explicit_path_must_exist(self):
        with self.assertRaises(SystemExit):
            cli.find_voice(str(self.root / "no-existe.onnx"))
