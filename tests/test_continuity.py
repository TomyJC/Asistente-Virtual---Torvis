"""Presupuesto, caducidad y persistencia de los pendientes entre sesiones."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from torvis import continuity, sistema


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / continuity.FILENAME
        self.today = date(2026, 11, 13)

    def write(self, entries):
        self.path.write_text(json.dumps(entries), encoding="utf-8")

    def entry(self, summary, age=0):
        return {"fecha": (self.today - timedelta(days=age)).isoformat(), "resumen": summary}

    def load(self):
        return continuity.load(self.path, today=self.today)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_creation_is_private_and_preserves_existing_data(self):
        continuity.ensure(self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.load(), "")
        self.write([self.entry("Falta revisar la conclusión.")])
        continuity.ensure(self.path)
        self.assertIn("conclusión", self.load())

    def test_each_entry_expires_independently_without_refreshing_dates(self):
        current = self.entry("Preparar dos ejemplos.", age=13)
        self.write([self.entry("Objetivo vencido.", age=14), current])
        self.assertIn("Preparar dos ejemplos", self.load())
        self.assertEqual(json.loads(self.path.read_text("utf-8")), [current])
        self.assertEqual(continuity.load(self.path, today=self.today + timedelta(days=1)), "")

    def test_recent_entries_win_and_the_budget_keeps_whole_entries(self):
        recent = self.entry("Nueva: " + "x" * 900)
        self.write([self.entry("Vieja: " + "y" * 900, age=3), recent])
        content = self.load()
        self.assertLessEqual(len(content), continuity.LIMIT)
        self.assertIn(recent["resumen"], content)
        self.assertNotIn("Vieja", content)
        self.assertEqual(json.loads(self.path.read_text("utf-8")), [recent])

    def test_oversized_entries_do_not_hide_valid_short_ones(self):
        self.write([self.entry("x" * 2000), self.entry("Pendiente pequeño.", age=1)])
        self.assertIn("Pendiente pequeño", self.load())
        self.assertNotIn("xxx", self.load())

    def test_invalid_and_future_entries_are_ignored(self):
        self.write([None, {}, {"fecha": 0, "resumen": "mal"}, self.entry(123),
                    {"fecha": "fecha falsa", "resumen": "mal"}, self.entry("Futuro", age=-1),
                    self.entry("   "), self.entry("Válido")])
        self.assertEqual(self.load(), "- 2026-11-13: Válido")

    def test_duplicates_are_removed_and_whitespace_normalized(self):
        self.write([self.entry("Dos\n ejemplos."), self.entry("dos ejemplos.", age=1)])
        self.assertEqual(self.load(), "- 2026-11-13: Dos ejemplos.")

    def test_missing_invalid_json_and_encoding_do_not_break_a_request(self):
        self.assertEqual(self.load(), "")
        for content in (b"{", b"\xff", b'"texto"'):
            self.path.write_bytes(content)
            self.assertEqual(self.load(), "")
            self.assertEqual(self.path.read_bytes(), content)

    def test_failed_write_still_excludes_expired_content(self):
        original = [self.entry("Vencido", age=20), self.entry("Actual")]
        self.write(original)
        with patch("torvis.continuity.atomic_json", side_effect=OSError("solo lectura")):
            self.assertEqual(self.load(), "- 2026-11-13: Actual")
        self.assertEqual(json.loads(self.path.read_text("utf-8")), original)

    def test_reading_valid_entries_does_not_rewrite_them(self):
        self.write([self.entry("Actual")])
        with patch("torvis.continuity.atomic_json") as save:
            self.load()
        save.assert_not_called()
