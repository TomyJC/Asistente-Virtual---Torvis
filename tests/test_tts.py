"""Motores de voz: Azure por REST, respaldo con Piper y elección desde la CLI."""
import io
import json
import os
import tempfile
import unittest
import urllib.error
import wave
from unittest.mock import MagicMock, patch

from torvis import cli
from torvis.tts import AzureAuthError, AzureSpeaker, ElevenLabsSpeaker, FallbackSpeaker, VoiceAuthError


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


def wav_bytes(frames=b"\x00\x01" * 50, width=2, rate=24000):
    data = io.BytesIO()
    with wave.open(data, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(width)
        out.setframerate(rate)
        out.writeframes(frames)
    return data.getvalue()


def eleven_error(code, detail=None):
    body = io.BytesIO(json.dumps({"detail": detail}).encode()) if detail is not None else None
    return urllib.error.HTTPError("https://x", code, "error", {}, body)


class ElevenLabsTests(unittest.TestCase):
    def speaker(self, **kwargs):
        return ElevenLabsSpeaker("clave-secreta", "abc123XYZ", sleep=lambda s: None, **kwargs)

    def test_the_request_carries_the_key_in_a_header_and_the_voice_in_the_path(self):
        with patch("urllib.request.urlopen", return_value=response(wav_bytes())) as urlopen:
            audio = self.speaker().synthesize("Hola")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url,
                         "https://api.elevenlabs.io/v1/text-to-speech/abc123XYZ?output_format=wav_24000")
        self.assertEqual(request.get_header("Xi-api-key"), "clave-secreta")
        self.assertNotIn("clave-secreta", request.full_url)
        self.assertEqual(json.loads(request.data), {"text": "Hola", "model_id": "eleven_flash_v2_5",
                                                    "language_code": "es"})
        with wave.open(io.BytesIO(audio)) as out:
            self.assertEqual((out.getsampwidth(), out.getframerate()), (2, 24000))

    def test_multilingual_does_not_get_a_language_code(self):
        body = json.loads(self.speaker(model="eleven_multilingual_v2").body("Hola"))
        self.assertNotIn("language_code", body)

    def test_the_voice_cannot_change_the_path(self):
        for voice in ("../v1/user", "abc?x=1", "", None, "a" * 65):
            with self.assertRaises(ValueError):
                ElevenLabsSpeaker("k", voice)
        with self.assertRaises(ValueError):
            ElevenLabsSpeaker("k", "abc", model="otro")

    def test_a_refused_key_or_no_credit_disables_it_without_repeating_the_service(self):
        with patch("urllib.request.urlopen", side_effect=eleven_error(401, {"status": "invalid_api_key",
                                                                          "message": "texto del servicio"})):
            with self.assertRaises(VoiceAuthError) as error:
                self.speaker().synthesize("Hola")
        self.assertNotIn("texto del servicio", str(error.exception))
        with patch("urllib.request.urlopen", side_effect=eleven_error(401, {"status": "quota_exceeded"})):
            with self.assertRaisesRegex(VoiceAuthError, "caracteres"):
                self.speaker().synthesize("Hola")

    def test_too_many_requests_waits_and_retries(self):
        answers = [eleven_error(429), response(wav_bytes())]
        with patch("urllib.request.urlopen", side_effect=answers) as urlopen:
            self.speaker().synthesize("Hola")
        self.assertEqual(urlopen.call_count, 2)

    def test_audio_that_is_not_a_16_bit_wav_is_an_error(self):
        for body in (b"", b"no es audio", wav_bytes(b"\x00" * 10, width=1)):
            with patch("urllib.request.urlopen", return_value=response(body)):
                with self.assertRaisesRegex(RuntimeError, "no se puede leer"):
                    self.speaker().synthesize("Hola")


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
    def build(self, argv, env, **extra):
        printed = []
        # Una configuración propia y vacía: la de otras pruebas no debe colarse.
        env = {**env, "XDG_CONFIG_HOME": tempfile.mkdtemp(prefix="torvis-voz-")}
        with patch.dict(os.environ, env, clear=False), \
             patch.object(cli, "PiperSpeaker", lambda path: FakeSpeaker("Piper")), \
             patch.object(cli, "find_voice", return_value="voz.onnx"):
            for name in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "ELEVENLABS_API_KEY"):
                if name not in env:
                    os.environ.pop(name, None)
            args = cli.parse_args(argv)
            for name, value in extra.items():
                setattr(args, name, value)
            return cli.build_speaker(args, out=printed.append), printed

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

    def test_elevenlabs_with_piper_as_fallback(self):
        speaker, _ = self.build(["--tts", "elevenlabs"], {"ELEVENLABS_API_KEY": "k"},
                                elevenlabs_voice="abc123", elevenlabs_model="eleven_flash_v2_5")
        self.assertIsInstance(speaker, FallbackSpeaker)
        self.assertEqual((speaker.name, speaker.fallback.name), ("ElevenLabs", "Piper"))

    def test_elevenlabs_explains_what_is_missing(self):
        with self.assertRaisesRegex(SystemExit, "elevenlabs.key"):
            self.build(["--tts", "elevenlabs"], {}, elevenlabs_key=None)
        with self.assertRaisesRegex(SystemExit, "Elige una voz"):
            self.build(["--tts", "elevenlabs"], {}, elevenlabs_key="k", elevenlabs_voice=None)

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
