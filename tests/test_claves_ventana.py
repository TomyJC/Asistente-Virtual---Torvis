"""Las claves de las IA y del buscador, puestas desde la ventana."""
import importlib.util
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


class McpSecretTests(unittest.TestCase):
    """--mcp-secreto: tecleado en una terminal, o pegado en la ventana; nunca desde la IA."""

    def run_secret(self, stdin, terminal=False, panel=False, claude=False):
        import types

        from torvis import mcp_propios
        early = types.SimpleNamespace(mcp_secreto=["notas", "API_KEY"])
        out = io.StringIO()
        with patch.object(cli.sistema, "is_terminal", return_value=terminal), \
                patch.object(mcp_propios, "from_panel", return_value=panel), \
                patch.object(mcp_propios, "from_claude", return_value=claude), \
                patch.object(mcp_propios, "find", return_value=None), \
                patch.object(mcp_propios, "set_secret") as set_secret, \
                patch("getpass.getpass", return_value="tecleado"), \
                patch.object(cli.sys, "stdin", io.StringIO(stdin)), redirect_stdout(out):
            code = cli.mcp_command(early)
        return code, set_secret

    def test_the_window_pastes_the_value_over_stdin(self):
        code, set_secret = self.run_secret('{"valor": " s3creto "}', panel=True)
        self.assertEqual(code, 0)
        set_secret.assert_called_once_with("notas", "API_KEY", "s3creto")

    def test_a_terminal_still_types_it(self):
        code, set_secret = self.run_secret("", terminal=True)
        self.assertEqual(code, 0)
        set_secret.assert_called_once_with("notas", "API_KEY", "tecleado")

    def test_the_ai_cannot_set_it(self):
        for terminal in (False, True):
            code, set_secret = self.run_secret('{"valor": "x"}', terminal=terminal, claude=True)
            self.assertEqual(code, 1)
            set_secret.assert_not_called()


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
            self.assertIn("WinVaultKeyring", [kind.__name__ for kind in type(credentials.backend()).__mro__])
        with patch.object(sistema, "WINDOWS", False):
            self.assertEqual(type(credentials.backend()).__module__, "keyring.backends.SecretService")


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "sin PySide6")
class VoiceKeyTests(unittest.TestCase):
    """Las claves de Azure y ElevenLabs, pegadas en la ventana en vez de en una terminal."""

    def save(self, service, key, region="", reply=None):
        from types import SimpleNamespace

        from torvis.interfaz.preferencias import Ajustes
        sent, said, loaded = [], [], []

        def ask(done, *args, por):
            done(por(*args))
        fake = SimpleNamespace(
            _ask=ask, _refresh=lambda: None, _load=lambda *a: loaded.append(a), eleven={"voces": []},
            _torvis_input=lambda args, text: sent.append((list(args), text)) or (reply or {"ok": True}),
            t=lambda key, **_: key, puente=SimpleNamespace(notice=SimpleNamespace(emit=said.append)))
        Ajustes.guardarClaveVoz(fake, service, key, region)
        return sent, said, loaded, fake

    def test_the_key_goes_through_standard_input_never_the_arguments(self):
        sent, said, loaded, fake = self.save("elevenlabs", "  sk-secreta  ")
        self.assertEqual(sent, [(["--set", "elevenlabs.key", "-"], "sk-secreta\n")])
        self.assertEqual(said, ["voices.key_saved"])
        self.assertIn(("config", "--get-config"), loaded)
        self.assertIsNone(fake.eleven, "con otra clave se vuelven a pedir sus voces")

    def test_azure_also_saves_its_region(self):
        sent, *_ = self.save("azure", "clave", " westeurope ")
        self.assertEqual(sent, [(["--set", "azure.key", "-", "--set", "azure.region", "westeurope"], "clave\n")])

    def test_nothing_is_sent_without_a_key_or_for_another_service(self):
        for service, key in (("azure", "   "), ("groq", "x")):
            sent, said, *_ = self.save(service, key)
            self.assertEqual((sent, said), ([], []))

    def test_a_refused_key_says_why(self):
        sent, said, loaded, _ = self.save("azure", "x", "eu", reply={"ok": False, "error": "no válida"})
        self.assertEqual(said, ["no válida"])
        self.assertEqual(loaded, [])


if __name__ == "__main__":
    unittest.main()
