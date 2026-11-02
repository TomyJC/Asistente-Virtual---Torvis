"""La memoria personal duradera."""
import tempfile
import unittest
from pathlib import Path

from torvis import memory


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / memory.FILENAME

    def tearDown(self):
        self.temp.cleanup()

    def test_the_first_run_creates_a_readable_template(self):
        memory.ensure(self.path)
        text = self.path.read_text()
        self.assertIn("# Memoria de Torvis", text)
        self.assertIn("## Sobre ti", text)
        # El usuario debe saber que esto viaja a Claude.
        self.assertIn("se envía a Claude", text)

    def test_existing_memory_is_never_overwritten(self):
        self.path.write_text("## Sobre ti\n- Se llama Andre.\n")
        memory.ensure(self.path)
        self.assertIn("Se llama Andre", self.path.read_text())
        self.assertNotIn("## Preferencias", self.path.read_text())

    def test_content_reaches_the_prompt(self):
        self.path.write_text("## Sobre ti\n- Usa CachyOS con Niri.\n")
        bloque = memory.section(self.path)
        self.assertIn("Usa CachyOS con Niri", bloque)
        # Claude necesita la ruta para poder añadir cosas.
        self.assertIn(str(self.path), bloque)

    def test_an_empty_memory_still_gives_a_usable_prompt(self):
        memory.ensure(self.path)
        bloque = memory.section(self.path)
        self.assertIn("MEMORIA PERSONAL", bloque)
        self.assertNotIn("(todavía no sabes nada", bloque)

    def test_a_blank_memory_says_so_instead_of_leaving_a_hole(self):
        self.path.write_text("   \n\n")
        self.assertIn("todavía no sabes nada", memory.section(self.path))

    def test_a_runaway_memory_is_capped_and_flagged(self):
        self.path.write_text("x" * (memory.LIMIT + 500))
        content, recortado = memory.load(self.path)
        self.assertEqual(len(content), memory.LIMIT)
        self.assertTrue(recortado)

    def test_memory_within_the_cap_is_not_flagged(self):
        self.path.write_text("x" * 100)
        content, recortado = memory.load(self.path)
        self.assertEqual(len(content), 100)
        self.assertFalse(recortado)

    def test_an_unreadable_memory_does_not_stop_torvis(self):
        content, recortado = memory.load(Path(self.temp.name) / "no-existe.md")
        self.assertEqual(content, "")
        self.assertFalse(recortado)
