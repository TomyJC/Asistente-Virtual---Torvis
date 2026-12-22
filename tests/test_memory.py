"""La memoria personal duradera."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import memory, sistema


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / memory.FILENAME

    def tearDown(self):
        self.temp.cleanup()

    def test_the_first_run_creates_a_readable_template(self):
        memory.ensure(self.path)
        text = self.path.read_text("utf-8")
        self.assertIn("# Memoria de Torvis", text)
        self.assertIn("## Sobre ti", text)
        # El usuario debe saber que esto viaja a Claude.
        self.assertIn("se envía a Claude", text)

    def test_existing_memory_is_never_overwritten(self):
        self.path.write_text("## Sobre ti\n- Se llama Andre.\n", encoding="utf-8")
        memory.ensure(self.path)
        self.assertIn("Se llama Andre", self.path.read_text("utf-8"))
        self.assertNotIn("## Preferencias", self.path.read_text("utf-8"))

    def test_content_reaches_the_prompt(self):
        self.path.write_text("## Sobre ti\n- Usa CachyOS con Niri.\n", encoding="utf-8")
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
        self.path.write_text("   \n\n", encoding="utf-8")
        self.assertIn("todavía no sabes nada", memory.section(self.path))

    def test_a_runaway_memory_is_capped_and_flagged(self):
        self.path.write_text("x" * (memory.LIMIT + 500))
        content, recortado = memory.load(self.path)
        self.assertEqual(content, "")
        self.assertEqual(len(self.path.read_text("utf-8")), memory.LIMIT + 500)
        self.assertTrue(recortado)

    def test_memory_within_the_cap_is_not_flagged(self):
        self.path.write_text("x" * 100, encoding="utf-8")
        content, recortado = memory.load(self.path)
        self.assertEqual(len(content), 100)
        self.assertFalse(recortado)

    def test_an_unreadable_memory_does_not_stop_torvis(self):
        content, recortado = memory.load(Path(self.temp.name) / "no-existe.md")
        self.assertEqual(content, "")
        self.assertFalse(recortado)

    def test_pressure_removes_temporary_before_personal_and_explicit_memories(self):
        text = ("## Recordar siempre\n- Una petición explícita.\n"
                "## Preferencias\n- Prefiere respuestas breves.\n"
                "## En curso\n- " + "x" * memory.LIMIT + "\n")
        result = memory.prune(text)
        self.assertIn("Una petición explícita", result)
        self.assertIn("Prefiere respuestas breves", result)
        self.assertNotIn("xxx", result)
        self.assertLessEqual(len(result), memory.TARGET)

    def test_oldest_entries_go_first_and_new_entries_stay_whole(self):
        text = "## Preferencias\n" + "".join(f"- {i:02}: " + "x" * 190 + "\n" for i in range(25))
        result = memory.prune(text)
        self.assertNotIn("- 00:", result)
        self.assertIn("- 24: " + "x" * 190 + "\n", result)
        self.assertLessEqual(len(result), memory.TARGET)
        self.assertEqual(memory.prune(result), result)

    def test_explicit_memories_have_priority_but_are_still_bounded(self):
        text = "## Recordar siempre\n- " + "x" * 2500 + "\n## Preferencias\n- " + "y" * 1800
        result = memory.prune(text)
        self.assertIn("xxx", result)
        self.assertNotIn("yyy", result)
        self.assertLessEqual(len(memory.prune("## Recordar siempre\n- " + "x" * 5000)), memory.TARGET)

    def test_multiline_entries_are_removed_with_their_continuations(self):
        text = "## En curso\n- Temporal\n  " + "x" * 4100 + "\n## Sobre ti\n- Dato estable.\n"
        result = memory.prune(text)
        self.assertNotIn("Temporal", result)
        self.assertNotIn("xxx", result)
        self.assertIn("Dato estable", result)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_section_persists_pruning_with_private_permissions(self):
        self.path.write_text("## En curso\n- " + "x" * 5000 + "\n## Preferencias\n- Habla español.\n", encoding="utf-8")
        prompt = memory.section(self.path)
        self.assertIn("Habla español", prompt)
        self.assertNotIn("xxx", self.path.read_text("utf-8"))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_pruned_entries_are_archived_not_lost(self):
        text = "## En curso\n- Viejo: " + "x" * 5000 + "\n## Preferencias\n- Habla español.\n"
        self.path.write_text(text, encoding="utf-8")
        memory.section(self.path)
        archived = self.path.with_name(memory.PRUNED)
        self.assertIn("- Viejo: xxx", archived.read_text("utf-8"))
        self.assertNotIn("Habla español", archived.read_text("utf-8"))
        self.assertEqual(archived.stat().st_mode & 0o777, 0o600)
        memory.section(self.path)   # ya podada: no se vuelve a copiar
        self.assertEqual(archived.read_text("utf-8").count("Viejo"), 1)

    def test_failed_save_still_limits_prompt_and_keeps_original(self):
        text = "- " + "x" * 5000
        self.path.write_text(text, encoding="utf-8")
        with patch("torvis.memory.os.replace", side_effect=OSError("sin permiso")):
            self.assertEqual(memory.maintain(self.path), "")
        self.assertEqual(self.path.read_text("utf-8"), text)
        self.assertFalse(self.path.with_name(memory.PRUNED).exists())
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_under_limit_does_not_rewrite_or_age_out_memories(self):
        text = "## En curso\n- Un objetivo pendiente.\n"
        self.path.write_text(text, encoding="utf-8")
        with patch("torvis.memory.os.replace") as replace:
            self.assertEqual(memory.maintain(self.path), text)
        replace.assert_not_called()

    def test_headers_alone_and_invalid_encoding_do_not_break_budget(self):
        self.assertLessEqual(len(memory.prune("## Título\n" * 1000)), memory.TARGET)
        self.path.write_bytes(b"\xff")
        self.assertEqual(memory.load(self.path), ("", False))

    def test_prompt_requires_selective_autonomous_memory(self):
        prompt = memory.section(self.path)
        self.assertIn("por iniciativa propia", prompt)
        self.assertIn("sin duplicar", prompt)
        self.assertIn("No infieras datos", prompt)
