"""Arranque: argumentos y localización del modelo de voz."""
import os
import tempfile
import unittest
from pathlib import Path
from types import ModuleType as types_module
from unittest.mock import patch

from torvis import cli, sistema


class ArgumentTests(unittest.TestCase):
    def test_defaults(self):
        with patch("torvis.config.default_name", return_value="Ana"):
            args = cli.parse_args([])
        self.assertEqual(args.name, "Ana")
        self.assertEqual(args.timeout, 600)
        self.assertEqual(args.whisper_device, "auto")
        self.assertEqual(args.whisper_model, "auto")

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


class AutoWhisperDeviceTests(unittest.TestCase):
    def ready(self, count=1, types=("float16", "int8"), missing=()):
        def load(name):
            if name in missing:
                raise OSError(name)
        fake = types_module("ctranslate2")
        fake.get_cuda_device_count = count if callable(count) else lambda: count
        fake.get_supported_compute_types = lambda device: set(types)
        with patch.dict("sys.modules", {"ctranslate2": fake}), patch("ctypes.CDLL", load):
            return cli.gpu_ready()

    def test_auto_takes_the_gpu_only_if_it_works(self):
        with patch("torvis.cli.echo"):
            self.assertEqual(cli.whisper_device("auto", ready=lambda: True), "cuda")
            self.assertEqual(cli.whisper_device("auto", ready=lambda: False), "cpu")

    def test_a_chosen_device_is_not_checked(self):
        for name in ("cuda", "cpu"):
            self.assertEqual(cli.whisper_device(name, ready=self.fail), name)

    def test_what_makes_a_gpu_usable(self):
        def old_driver():
            raise RuntimeError("CUDA driver version is insufficient")
        self.assertTrue(self.ready())
        self.assertFalse(self.ready(count=0))
        self.assertFalse(self.ready(count=old_driver))
        self.assertFalse(self.ready(types=("int8",)))
        cudnn = "cudnn64_9.dll" if sistema.WINDOWS else "libcudnn.so.9"
        self.assertFalse(self.ready(missing=(cudnn,)))


class AutoWhisperModelTests(unittest.TestCase):
    def test_a_big_gpu_gets_medium(self):
        with patch("torvis.cli.echo"):
            self.assertEqual(cli.whisper_model("auto", "cuda", memory=lambda: 8188), "medium")

    def test_a_small_gpu_or_the_cpu_get_small(self):
        with patch("torvis.cli.echo"):
            self.assertEqual(cli.whisper_model("auto", "cuda", memory=lambda: 4096), "small")
            self.assertEqual(cli.whisper_model("auto", "cuda", memory=lambda: None), "small")
            self.assertEqual(cli.whisper_model("auto", "cpu", memory=lambda: 24000), "small")

    def test_a_chosen_model_is_respected(self):
        self.assertEqual(cli.whisper_model("base", "cuda", memory=lambda: 24000), "base")

    def test_reading_the_gpu_memory(self):
        ok = type("R", (), {"returncode": 0, "stdout": "8188\n"})()
        with patch("torvis.cli.shutil.which", return_value="/usr/bin/nvidia-smi"):
            self.assertEqual(cli.gpu_memory_mib(run=lambda *a, **k: ok), 8188)
        with patch("torvis.cli.shutil.which", return_value=None):
            self.assertIsNone(cli.gpu_memory_mib())
