"""El formato Markdown no se dice en voz alta; el texto en pantalla no cambia."""
import unittest

from tests.test_narrator import SlowEars
from torvis.narrator import Narrator
from torvis.voz import CODE_NOTICE, Limpiador, para_voz


class ParaVozTests(unittest.TestCase):
    def test_plain_text_is_unchanged(self):
        self.assertEqual(para_voz("Ya abrí el navegador. Son las 3:30."), "Ya abrí el navegador. Son las 3:30.")

    def test_emphasis_and_inline_code_lose_their_symbols(self):
        self.assertEqual(para_voz("Abrí **Firefox** y *luego* `htop`."), "Abrí Firefox y luego htop.")

    def test_headings_lists_and_quotes(self):
        self.assertEqual(para_voz("# Correos\n1. **Prof. Ramírez**: entrega el viernes\n- Aviso\n> cita"),
                         "Correos Prof. Ramírez: entrega el viernes Aviso cita")

    def test_links_keep_their_text_and_bare_urls_are_not_dictated(self):
        self.assertEqual(para_voz("Mira [la guía](https://x.org/a?b=1) o https://pucp.edu.pe/x/y"),
                         "Mira la guía o el enlace")

    def test_rules_tables_and_signature_symbols(self):
        text = "Hola\n---\n| Día | Hora |\n|---|---|\n| lunes | 9 |\n===== Firma ====="
        self.assertEqual(para_voz(text), "Hola Día, Hora lunes, 9 Firma")

    def test_code_blocks_are_announced_not_read(self):
        self.assertEqual(para_voz("Ejecuta esto:\n```bash\nsudo pacman -Syu\n```\nY listo."),
                         f"Ejecuta esto: {CODE_NOTICE} Y listo.")

    def test_snake_case_and_numbers_survive(self):
        self.assertEqual(para_voz("El archivo mi_nota.txt pesa 2.5 MB y C# es 3*4."),
                         "El archivo mi_nota.txt pesa 2.5 MB y C# es 3*4.")

    def test_a_code_block_spans_several_calls(self):
        clean = Limpiador()
        self.assertEqual([clean(t) for t in ["Mira:", "```", "rm -rf build", "```", "Hecho."]],
                         ["Mira:", CODE_NOTICE, "", "", "Hecho."])


class NarratorCleansTests(unittest.TestCase):
    def test_screen_keeps_markdown_and_voice_does_not(self):
        printed, ears = [], SlowEars(delay=0)
        narrator = Narrator(ears, printed.append)
        narrator.feed("Tienes **2 correos**:\n---\n- Prof. Ramírez pide la entrega del viernes.\n")
        narrator.finish()
        self.assertEqual(ears.spoken, ["Tienes 2 correos:", "Prof. Ramírez pide la entrega del viernes."])
        self.assertEqual(printed[0], "Torvis: Tienes **2 correos**:")
        self.assertIn("        ---", printed)


if __name__ == "__main__":
    unittest.main()
