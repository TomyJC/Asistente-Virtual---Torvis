"""Motores de voz: Azure por REST, respaldo con Piper y elección desde la CLI."""
import io
import os
import unittest
import urllib.error
import wave
from unittest.mock import MagicMock, patch

from torvis import cli
from torvis.tts import AzureAuthError, AzureSpeaker, FallbackSpeaker


def response(body):
    fake = MagicMock()
    fake.__enter__.return_value.read.return_value = body
    return fake


def http_error(code, headers=None):
    return urllib.error.HTTPError("https://x", code, "error", headers or {}, None)


class AzureTests(unittest.TestCase):
    def speaker(self, **kwargs):
        return AzureSpeaker("clave-secreta", "westeurope", **kwargs)

    def test_the_request_carries_ssml_and_the_key_in_a_header(self):
        with patch("urllib.request.urlopen", return_value=response(b"\x00\x01" * 100)) as urlopen:
            self.speaker().synthesize("Hola")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url,
                         "https://westeurope.tts.speech.microsoft.com/cognitiveservices/v1")
        self.assertEqual(request.get_header("Ocp-apim-subscription-key"), "clave-secreta")
        self.assertNotIn("clave-secreta", request.full_url)
        body = request.data.decode()
        self.assertIn('<voice name="es-ES-AlvaroNeural">Hola</voice>', body)
        self.assertIn('xml:lang="es-ES"', body)

    def test_text_is_escaped_so_it_cannot_inject_ssml(self):
        ssml = self.speaker().ssml("Tom & Jerry <break time='9s'/>")
        self.assertIn("Tom &amp; Jerry &lt;break", ssml)
        self.assertNotIn("<break", ssml)

    def test_the_language_follows_the_voice(self):
        self.assertIn('xml:lang="es-MX"', self.speaker(voice="es-MX-JorgeNeural").ssml("Hola"))

    def test_raw_pcm_comes_back_as_a_valid_wav(self):
        pcm = b"\x10\x00" * 2400
        with patch("urllib.request.urlopen", return_value=response(pcm)):
            audio = self.speaker().synthesize("Hola")
        with wave.open(io.BytesIO(audio)) as wav:
            self.assertEqual((wav.getframerate(), wav.getsampwidth(), wav.getnchannels()), (24000, 2, 1))
            self.assertEqual(wav.readframes(wav.getnframes()), pcm)

    def test_bad_credentials_are_their_own_error(self):
        for code in (401, 403):
            with patch("urllib.request.urlopen", side_effect=http_error(code)):
                with self.assertRaises(AzureAuthError):
                    self.speaker().synthesize("Hola")

    def test_too_many_requests_waits_and_retries_instead_of_switching_voice(self):
        waits = []
        speaker = self.speaker(sleep=waits.append)
        answers = [http_error(429, {"Retry-After": "2"}), http_error(429), response(b"\x00\x01" * 10)]
        with patch("urllib.request.urlopen", side_effect=answers):
            self.assertTrue(speaker.synthesize("Hola"))
        self.assertEqual(waits, [2.0, AzureSpeaker.BUSY_WAIT])

    def test_a_long_retry_after_is_capped_and_retries_are_limited(self):
        waits = []
        speaker = self.speaker(sleep=waits.append)
        with patch("urllib.request.urlopen", side_effect=[http_error(429, {"Retry-After": "60"})] * 3):
            with self.assertRaises(RuntimeError):
                speaker.synthesize("Hola")
        self.assertEqual(waits, [AzureSpeaker.BUSY_MAX_WAIT] * AzureSpeaker.BUSY_RETRIES)

    def test_other_errors_are_not_retried(self):
        waits = []
        with patch("urllib.request.urlopen", side_effect=[http_error(500)]) as urlopen:
            with self.assertRaises(RuntimeError):
                self.speaker(sleep=waits.append).synthesize("Hola")
        self.assertEqual((urlopen.call_count, waits), (1, []))

    def test_empty_audio_is_an_error(self):
        with patch("urllib.request.urlopen", return_value=response(b"")):
            with self.assertRaises(RuntimeError):
                self.speaker().synthesize("Hola")

    def test_the_region_cannot_change_the_host(self):
        for region in ("evil.com/x", "west europe", "WestEurope?", ""):
            with self.assertRaises(ValueError):
                AzureSpeaker("k", region)


class FakeSpeaker:
    def __init__(self, name, error=None):
        self.name = name
        self.error = error
        self.calls = 0

    def synthesize(self, text):
        self.calls += 1
        if self.error:
            raise self.error
        return self.name.encode()


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.printed = []

    def test_the_primary_is_used_while_it_works(self):
        speaker = FallbackSpeaker(FakeSpeaker("Azure"), FakeSpeaker("Piper"), out=self.printed.append)
        self.assertEqual(speaker.synthesize("x"), b"Azure")
        self.assertEqual(self.printed, [])

    def test_a_network_failure_falls_back_and_retries_next_time(self):
        azure = FakeSpeaker("Azure", error=TimeoutError("timed out"))
        speaker = FallbackSpeaker(azure, FakeSpeaker("Piper"), out=self.printed.append)
        self.assertEqual(speaker.synthesize("x"), b"Piper")
        self.assertEqual(speaker.synthesize("y"), b"Piper")
        self.assertEqual(azure.calls, 2)
        self.assertEqual(len(self.printed), 1, "una caída larga avisa una vez, no en cada frase")

    def test_bad_credentials_disable_the_primary_for_the_session(self):
        azure = FakeSpeaker("Azure", error=AzureAuthError("HTTP 401"))
        speaker = FallbackSpeaker(azure, FakeSpeaker("Piper"), out=self.printed.append)
        speaker.synthesize("x")
        speaker.synthesize("y")
        self.assertEqual(azure.calls, 1)
        self.assertEqual(speaker.name, "Piper")

    def test_without_fallback_a_failure_is_silence_not_a_crash(self):
        speaker = FallbackSpeaker(FakeSpeaker("Azure", error=OSError("sin red")), None,
                                  out=self.printed.append)
        self.assertIsNone(speaker.synthesize("x"))
        self.assertIn("Sigo sin voz", self.printed[0])


class EngineChoiceTests(unittest.TestCase):
    def build(self, argv, env):
        printed = []
        with patch.dict(os.environ, env, clear=False), \
             patch.object(cli, "PiperSpeaker", lambda path: FakeSpeaker("Piper")), \
             patch.object(cli, "find_voice", return_value="voz.onnx"):
            for name in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
                if name not in env:
                    os.environ.pop(name, None)
            return cli.build_speaker(cli.parse_args(argv), out=printed.append), printed

    def test_auto_picks_piper_without_a_key(self):
        speaker, _ = self.build([], {})
        self.assertEqual(speaker.name, "Piper")

    def test_auto_picks_azure_with_piper_as_fallback(self):
        speaker, _ = self.build([], {"AZURE_SPEECH_KEY": "k", "AZURE_SPEECH_REGION": "westeurope"})
        self.assertIsInstance(speaker, FallbackSpeaker)
        self.assertEqual(speaker.name, "Azure")
        self.assertEqual(speaker.fallback.name, "Piper")

    def test_the_voice_can_be_chosen(self):
        speaker, _ = self.build(["--azure-voice", "es-MX-DaliaNeural"],
                                {"AZURE_SPEECH_KEY": "k", "AZURE_SPEECH_REGION": "westeurope"})
        self.assertEqual(speaker.primary.voice, "es-MX-DaliaNeural")

    def test_forced_piper_ignores_the_key(self):
        speaker, _ = self.build(["--tts", "piper"], {"AZURE_SPEECH_KEY": "k", "AZURE_SPEECH_REGION": "x"})
        self.assertEqual(speaker.name, "Piper")

    def test_forced_azure_without_credentials_explains_what_is_missing(self):
        with self.assertRaises(SystemExit) as error:
            self.build(["--tts", "azure"], {})
        self.assertIn("AZURE_SPEECH_KEY", str(error.exception))


class JarvisStyleTests(unittest.TestCase):
    """Voz multilingüe británica leyendo español, con ritmo y tono ajustados."""

    def test_a_foreign_multilingual_voice_reads_spanish(self):
        ssml = AzureSpeaker("k", "eastus", "en-GB-OllieMultilingualNeural").ssml("Buenas tardes")
        self.assertIn('xml:lang="es-ES"', ssml)
        self.assertIn('<lang xml:lang="es-ES">Buenas tardes</lang>', ssml)

    def test_a_spanish_voice_keeps_its_own_variant(self):
        ssml = AzureSpeaker("k", "eastus", "es-MX-JorgeNeural").ssml("Hola")
        self.assertIn('xml:lang="es-MX"', ssml)
        self.assertNotIn("<lang", ssml)

    def test_the_language_can_be_forced(self):
        speaker = AzureSpeaker("k", "eastus", "en-GB-OllieMultilingualNeural", language="es-MX")
        self.assertIn('<lang xml:lang="es-MX">', speaker.ssml("Hola"))

    def test_rate_and_pitch_wrap_the_text(self):
        ssml = AzureSpeaker("k", "eastus", rate="-8%", pitch="-5%").ssml("Hola")
        self.assertIn('<prosody rate="-8%" pitch="-5%">Hola</prosody>', ssml)

    def test_no_adjustment_means_no_prosody(self):
        self.assertNotIn("prosody", AzureSpeaker("k", "eastus").ssml("Hola"))

    def test_adjustments_cannot_inject_ssml(self):
        for bad in ("-8", "'/><x", "-800%", "lento"):
            with self.assertRaises(ValueError):
                AzureSpeaker("k", "eastus", rate=bad)
        with self.assertRaises(ValueError):
            AzureSpeaker("k", "eastus", language="es-ES'><x")

    def test_the_cli_passes_the_style_through(self):
        speaker, _ = EngineChoiceTests().build(
            ["--azure-voice", "en-GB-OllieMultilingualNeural", "--azure-rate=-8%", "--azure-pitch=-5%"],
            {"AZURE_SPEECH_KEY": "k", "AZURE_SPEECH_REGION": "eastus"})
        azure = speaker.primary
        self.assertEqual((azure.language, azure.rate, azure.pitch), ("es-ES", "-8%", "-5%"))
