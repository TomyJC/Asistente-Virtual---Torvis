"""Activación por palabra clave, confirmaciones y política de modo manual."""
import unittest

from torvis.policy import TOOLS, automatic, confirmation, describe, extract_command, reset_requested


class PolicyTests(unittest.TestCase):
    def test_activation(self):
        self.assertEqual(extract_command("Hola Torvis, abre Zen"), "abre Zen")
        self.assertIsNone(extract_command("estoy hablando de Torvis"))

    def test_confirmation_is_exact(self):
        for text in ("Confirmo.", "Sí, confirmo", "Torvis, confirmo", "Sí.", "Adelante", "Sí, hazlo"):
            self.assertIs(confirmation(text), True)
        for text in ("no confirmo", "Cancelar.", "No"):
            self.assertIs(confirmation(text), False)
        for text in ("si no sé", "tal vez confirmo", "no sé si confirmo", ""):
            self.assertIsNone(confirmation(text))

    def test_the_name_before_the_answer_does_not_count(self):
        """Lo que dijo el usuario en la prueba real: «Torvis, si hazlo» y «Torvis sí»."""
        for text in ("Torvis, si hazlo.", "Torvis sí.", "Torbis, dale", "Torvis, sí, por favor"):
            self.assertIs(confirmation(text), True, text)
        for text in ("Torvis, no.", "Torvis, no lo hagas", "Torvis cancelar"):
            self.assertIs(confirmation(text), False, text)
        for text in ("Torvis, sí pero luego", "Torvis", "Torvis, abre el navegador"):
            self.assertIsNone(confirmation(text), text)

    def test_reading(self):
        for tool in ("Read", "Glob", "Grep"):
            self.assertTrue(automatic(tool, {}))

    def test_changes_require_confirmation(self):
        for tool in ("Write", "Edit", "Unknown"):
            self.assertFalse(automatic(tool, {}))
        self.assertFalse(automatic("Bash", {"command": "mkdir /tmp/example"}))

    def test_shell_injection_not_autoapproved(self):
        for command in ("pwd; touch /tmp/x", "pwd > /tmp/x", "$(pwd)",
                        "niri msg action focus-workspace 2 && echo x",
                        "niri msg action focus-workspace 2\necho x",
                        "niri msg action spawn sh", "sudo ls"):
            self.assertFalse(automatic("Bash", {"command": command}))

    def test_simple_actions(self):
        self.assertTrue(automatic("Bash", {"command": "niri msg action focus-workspace 2"}))
        self.assertTrue(automatic("Bash", {"command": "niri msg -j windows"}))
        self.assertFalse(automatic("Bash", {"command": "pwd", "run_in_background": True}))
        self.assertTrue(automatic("Bash", {"command": "command -v zen-browser"}))
        self.assertTrue(automatic("Bash", {"command": "niri msg action spawn -- zen-browser"}))
        self.assertFalse(automatic("Bash", {"command": "niri msg action spawn -- alacritty -e rm -rf x"}))

    def test_the_web_is_reachable(self):
        self.assertIn("WebSearch", TOOLS)
        self.assertIn("WebFetch", TOOLS)

    def test_a_search_is_a_read_but_fetching_a_url_is_not(self):
        # Una búsqueda es una lectura; una dirección concreta puede venir de un
        # archivo o de otra página, así que en modo manual se confirma.
        self.assertTrue(automatic("WebSearch", {"query": "tiempo en Madrid"}))
        self.assertFalse(automatic("WebFetch", {"url": "https://ejemplo.invalid"}))

    def test_web_actions_are_described_in_spanish(self):
        self.assertEqual(describe("WebSearch", {"query": "tiempo"}),
                         ("Buscar en internet", "tiempo"))
        self.assertEqual(describe("WebFetch", {"url": "https://x.invalid"}),
                         ("Leer una página de internet", "https://x.invalid"))

    def test_reset(self):
        self.assertTrue(reset_requested("Nueva conversación."))
        self.assertFalse(reset_requested("borra todos mis archivos"))
