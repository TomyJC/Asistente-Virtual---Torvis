"""Torvis lo prepara solo: analiza el equipo, recomienda un modelo gratuito y lo deja en uso."""
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from torvis import cli, equipo
from torvis.motores import ollama_local


class RecommendTests(unittest.TestCase):
    def test_the_biggest_free_model_the_machine_handles(self):
        self.assertEqual(equipo.recommend(ram=16, vram=8), "qwen3.5:9b")      # el equipo de referencia
        self.assertEqual(equipo.recommend(ram=32, vram=24), "qwen3.5:27b")
        self.assertEqual(equipo.recommend(ram=16, vram=0), "qwen3.5:4b")      # sin tarjeta, con RAM
        self.assertEqual(equipo.recommend(ram=8, vram=0), "qwen3.5:2b")
        self.assertEqual(equipo.recommend(ram=4, vram=0), "qwen3.5:0.8b")

    def test_nvidia_memory_is_read_from_nvidia_smi(self):
        def run(*args, **kwargs):
            return SimpleNamespace(returncode=0, stdout="8188\n")
        self.assertEqual(equipo.vram_gb(run=run), 8.0)

    def test_no_nvidia_tool_means_no_graphics_memory(self):
        def missing(*a, **k):
            raise OSError("no está")
        self.assertEqual(equipo.vram_gb(run=missing), 0.0)
        def failed(*args, **kwargs):
            return SimpleNamespace(returncode=9, stdout="")
        self.assertEqual(equipo.vram_gb(run=failed), 0.0)

    def test_profile_says_what_it_found_and_what_it_recommends(self):
        self.assertEqual(equipo.profile(ram=15.8, vram=8.0),
                         {"ram_gb": 15.8, "vram_gb": 8.0, "modelo": "qwen3.5:9b"})


class OllamaLocalTests(unittest.TestCase):
    def test_an_address_nobody_answers_means_not_running(self):
        self.assertIsNone(ollama_local.models("http://127.0.0.1:1", timeout=1))
        self.assertFalse(ollama_local.running("http://127.0.0.1:1"))

    def test_start_returns_at_once_when_it_already_answers(self):
        with patch.object(ollama_local, "running", return_value=True):
            self.assertTrue(ollama_local.start("ollama.exe", popen=lambda *a, **k: self.fail("no debe arrancar")))

    def test_install_does_nothing_outside_windows(self):
        from torvis import sistema
        with patch.object(sistema, "WINDOWS", False):
            self.assertFalse(ollama_local.install())


class PrepareCommandTests(unittest.TestCase):
    def test_only_the_window_can_prepare_it(self):
        from torvis import mcp_propios
        out = io.StringIO()
        with patch.object(mcp_propios, "from_panel", return_value=False), redirect_stdout(out), \
                patch.object(cli.config, "set_value") as set_value:
            self.assertEqual(cli.engine_prepare(), 1)
            set_value.assert_not_called()
        self.assertIn("ventana", out.getvalue())


class KeyCommandTests(unittest.TestCase):
    def test_a_key_is_only_taken_from_the_window(self):
        from torvis import mcp_propios
        out = io.StringIO()
        with patch.object(mcp_propios, "from_panel", return_value=False), redirect_stdout(out), \
                patch.object(cli.sys, "stdin", io.StringIO('{"clave": "x"}')), \
                patch.object(cli.config, "set_value") as set_value:
            self.assertEqual(cli.engine_key("groq"), 1)
            set_value.assert_not_called()

    def test_an_empty_key_is_refused_before_asking_the_service(self):
        from torvis.motores import modelos
        with patch.object(modelos, "Client") as client:
            ok, why, count = modelos.save_key("groq", "   ", path=None)
        self.assertFalse(ok)
        self.assertIn("Escribe una clave", why)
        client.assert_not_called()

    def test_a_service_without_a_plain_key_is_refused(self):
        from torvis.motores import modelos
        with self.assertRaises(ValueError):
            modelos.save_key("claude", "x")


class SearchKeyTests(unittest.TestCase):
    def test_an_empty_or_refused_search_key_is_not_saved(self):
        from torvis.motores import busqueda
        with patch.object(busqueda.config, "set_value") as set_value:
            self.assertEqual(busqueda.save_key("  "), (False, "Escribe una clave.", None))

            class Refused:
                def __init__(self, key):
                    pass

                def left(self):
                    raise busqueda.SearchError("clave no válida")
            ok, why, left = busqueda.save_key("tvly-mala", client=Refused)
            set_value.assert_not_called()
        self.assertFalse(ok)
        self.assertIn("clave no válida", why)

    def test_a_good_search_key_is_saved_and_reports_what_is_left(self):
        from torvis.motores import busqueda

        class Good:
            def __init__(self, key):
                self.key = key

            def left(self):
                return 990
        with patch.object(busqueda.config, "set_value") as set_value:
            self.assertEqual(busqueda.save_key("tvly-buena", client=Good), (True, "", 990))
        self.assertEqual(set_value.call_args.args[:2], (busqueda.SETTING, "tvly-buena"))

    def test_the_search_key_is_only_taken_from_the_window(self):
        from torvis import mcp_propios
        out = io.StringIO()
        with patch.object(mcp_propios, "from_panel", return_value=False), redirect_stdout(out), \
                patch.object(cli.sys, "stdin", io.StringIO('{"clave": "tvly-x"}')), \
                patch.object(cli.config, "set_value") as set_value:
            self.assertEqual(cli.engine_search_key(), 1)
            set_value.assert_not_called()


class OpenAiKeyTests(unittest.TestCase):
    def test_openai_takes_a_key_like_the_others(self):
        from torvis.motores import modelos
        with patch.object(modelos, "Client") as client, patch.object(modelos.config, "set_value"):
            client.return_value.models.return_value = [1, 2]
            self.assertEqual(modelos.save_key("openai", "sk-x", path="C:/x/config.toml"), (True, "", 2))

    def test_every_key_service_in_the_window_takes_a_key(self):
        from torvis.motores import modelos
        for provider in ("gemini", "xai", "anthropic", "openrouter", "groq", "mistral", "deepseek"):
            with patch.object(modelos, "Client") as client, patch.object(modelos.config, "set_value"):
                client.return_value.models.return_value = [1]
                self.assertEqual(modelos.save_key(provider, "clave", path="C:/x/c.toml"), (True, "", 1), provider)

    def test_chatgpt_still_refuses_a_plain_key(self):
        from torvis.motores import modelos
        with self.assertRaises(ValueError):
            modelos.save_key("chatgpt", "x")


class AutoStartTests(unittest.TestCase):
    def test_ollama_as_the_chosen_ia_is_started_in_the_background(self):
        from torvis import config
        from torvis.motores import ollama_local
        started = []

        class Thread:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def start(self):
                started.append(self.kwargs)
        ollama = ({"motor.tipo": "abierto", "motor.proveedor": "ollama"}, [])
        with patch.object(config, "resolve", return_value=ollama), \
                patch.object(ollama_local, "executable", return_value="ollama.exe"), \
                patch.object(ollama_local, "running", return_value=False):
            self.assertTrue(cli.ensure_local_engine("c.toml", start_thread=Thread))
        self.assertEqual(started[0]["args"], ("ollama.exe",))

    def test_nothing_starts_for_claude_or_when_ollama_already_answers(self):
        from torvis import config
        from torvis.motores import ollama_local
        with patch.object(config, "resolve", return_value=({"motor.tipo": "claude"}, [])), \
                patch.object(cli.threading, "Thread") as thread:
            self.assertFalse(cli.ensure_local_engine("c.toml"))
            thread.assert_not_called()
        ollama = ({"motor.tipo": "abierto", "motor.proveedor": "ollama"}, [])
        with patch.object(config, "resolve", return_value=ollama), \
                patch.object(ollama_local, "executable", return_value="ollama.exe"), \
                patch.object(ollama_local, "running", return_value=True):
            self.assertFalse(cli.ensure_local_engine("c.toml", start_thread=lambda **k: self.fail("no")))


class KeyringTests(unittest.TestCase):
    def test_windows_keeps_keys_in_its_credential_manager_and_linux_in_secret_service(self):
        from torvis import credentials, sistema
        with patch.object(sistema, "WINDOWS", True):
            self.assertEqual(type(credentials.backend()).__name__, "WinVaultKeyring")
        with patch.object(sistema, "WINDOWS", False):
            self.assertEqual(type(credentials.backend()).__module__, "keyring.backends.SecretService")


if __name__ == "__main__":
    unittest.main()
