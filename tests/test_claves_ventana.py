"""Las claves de las IA y del buscador, puestas desde la ventana."""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from torvis import cli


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


class KeyringTests(unittest.TestCase):
    def test_windows_keeps_keys_in_its_credential_manager_and_linux_in_secret_service(self):
        from torvis import credentials, sistema
        with patch.object(sistema, "WINDOWS", True):
            self.assertEqual(type(credentials.backend()).__name__, "WinVaultKeyring")
        with patch.object(sistema, "WINDOWS", False):
            self.assertEqual(type(credentials.backend()).__module__, "keyring.backends.SecretService")


if __name__ == "__main__":
    unittest.main()
