"""La muestra usa el borrador sin guardar, sin entrada de audio y sin secretos públicos."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from torvis import cli, config, preview


class VoicePreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "config.toml"
        self.source = '[azure]\nkey = "secreto-de-prueba"\nregion = "eastus"\n'
        self.path.write_text(self.source)
        self.path.chmod(0o600)

    def test_draft_is_validated_without_writing(self):
        values = preview.settings({"azure.rate": "-12%", "azure.voice": "es-MX-DaliaNeural"}, self.path)
        self.assertEqual(values["azure_rate"], "-12%")
        self.assertEqual(values["azure_voice"], "es-MX-DaliaNeural")
        self.assertEqual(self.path.read_text(), self.source)

    def test_empty_value_resets_to_default(self):
        self.assertEqual(preview.settings({"azure.rate": ""}, self.path)["azure_rate"], "0%")

    def test_secrets_unknown_keys_and_invalid_types_are_rejected(self):
        for changes in ({"azure.key": "nueva"}, {"model": "sonnet"}, {"azure.rate": 3},
                        {"azure.rate": "rápido"}, [], None):
            with self.subTest(changes=changes), self.assertRaises(config.ConfigError):
                preview.settings(changes, self.path)
        self.assertEqual(self.path.read_text(), self.source)

    def test_azure_uses_the_draft_and_only_a_fixed_sample(self):
        with patch.object(preview, "AzureSpeaker") as speaker, patch.object(preview, "play") as play:
            engine = preview.speak({"azure.rate": "+5%"}, self.path)
        self.assertEqual(engine, "azure")
        self.assertEqual(speaker.call_args.kwargs["rate"], "+5%")
        speaker.return_value.synthesize.assert_called_once_with(preview.SAMPLE)
        play.assert_called_once_with(speaker.return_value.synthesize.return_value)
        self.assertNotIn("Torvis", preview.SAMPLE)
        self.assertEqual(self.path.read_text(), self.source)

    def test_failure_does_not_silently_preview_another_engine(self):
        with patch.object(preview, "AzureSpeaker") as azure, patch.object(preview, "PiperSpeaker") as piper:
            azure.return_value.synthesize.side_effect = RuntimeError("red no disponible")
            with self.assertRaises(RuntimeError):
                preview.speak({}, self.path)
        piper.assert_not_called()

    def test_piper_does_not_load_whisper(self):
        with patch.object(cli, "find_voice", return_value=Path("voz.onnx")), \
                patch.object(preview, "PiperSpeaker") as piper, patch.object(preview, "play"), \
                patch.object(cli, "Voice") as voice:
            self.assertEqual(preview.speak({"voice.engine": "piper"}, self.path), "piper")
        piper.assert_called_once_with(Path("voz.onnx"))
        voice.assert_not_called()

    def run_cli(self, *argv):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as done:
            cli.parse_args(["--config", str(self.path), *argv])
        return done.exception.code, json.loads(output.getvalue())

    def test_cli_returns_json_and_hides_external_errors(self):
        with patch.object(preview, "speak", side_effect=RuntimeError("secreto-de-prueba")):
            code, result = self.run_cli("--preview-voice", "{}")
        self.assertEqual(code, 1)
        self.assertNotIn("secreto-de-prueba", json.dumps(result))
        with patch.object(preview, "speak", return_value="azure"):
            self.assertEqual(self.run_cli("--preview-voice", "{}"), (0, {"ok": True, "engine": "azure"}))

    def test_get_options_does_not_start_the_assistant(self):
        with patch("torvis.discovery.options", return_value={"browsers": {"items": []}}), \
                patch.object(cli, "Voice") as voice:
            code, result = self.run_cli("--get-options")
        self.assertEqual((code, result), (0, {"browsers": {"items": []}}))
        voice.assert_not_called()
