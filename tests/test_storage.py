"""Escritura atómica del estado."""
import json
import tempfile
import unittest
from pathlib import Path

from torvis import sistema
from torvis.storage import atomic_json


class StorageTests(unittest.TestCase):
    def test_atomic_json_survives_stale_temp(self):
        """Un .tmp huérfano de un cierre abrupto no debe bloquear la ruta."""
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "session.json"
            (Path(directory) / "session.json.tmp").write_text("basura de un cierre anterior", encoding="utf-8")
            atomic_json(target, {"session_id": "x"})
            self.assertEqual(json.loads(target.read_text("utf-8")), {"session_id": "x"})
            atomic_json(target, {"session_id": "y"})
            self.assertEqual(json.loads(target.read_text("utf-8")), {"session_id": "y"})

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_atomic_json_is_private(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "session.json"
            atomic_json(target, {"a": 1})
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_atomic_json_leaves_no_debris(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "session.json"
            atomic_json(target, {"a": 1})
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["session.json"])
