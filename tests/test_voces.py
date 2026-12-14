import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from torvis import cli, discovery, voces

CONFIG = json.dumps({"audio": {"sample_rate": 22050}}).encode()
MODEL = b"modelo de prueba" * 100


def fake_catalog():
    """Una voz con las huellas de los archivos falsos de abajo."""
    return [{"id": "es_ES-prueba-medium", "nombre": "Prueba", "pais": "España", "calidad": "media",
             "ruta": "es/es_ES/prueba/medium/", "tamano": len(MODEL),
             "sha256": {".onnx": hashlib.sha256(MODEL).hexdigest(),
                        ".onnx.json": hashlib.sha256(CONFIG).hexdigest()}}]


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Opener:
    def __init__(self, files):
        self.files, self.urls = files, []

    def __call__(self, request, timeout=None):
        url = request.full_url
        self.urls.append(url)
        for ending, data in self.files.items():
            if url.endswith(ending):
                return Response(data)
        raise OSError("sin red")


class VoiceDownloadTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        catalog = fake_catalog()
        patcher = mock.patch.multiple(voces, CATALOG=catalog, BY_ID={v["id"]: v for v in catalog})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_downloads_from_the_pinned_revision_and_checks_each_file(self):
        opener = Opener({".onnx.json": CONFIG, ".onnx": MODEL})
        path = voces.download("es_ES-prueba-medium", root=self.root, opener=opener)
        self.assertEqual(Path(path).read_bytes(), MODEL)
        self.assertEqual((self.root / "es_ES-prueba-medium.onnx.json").read_bytes(), CONFIG)
        self.assertTrue(all(url.startswith(voces.BASE) and voces.REVISION in url for url in opener.urls))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["es_ES-prueba-medium.onnx", "es_ES-prueba-medium.onnx.json"], "sin restos")
        self.assertEqual(voces.status(voces.CATALOG[0], self.root)["estado"], "instalada")

    def test_a_file_that_does_not_match_is_thrown_away(self):
        opener = Opener({".onnx.json": CONFIG, ".onnx": b"otra cosa"})
        with self.assertRaisesRegex(voces.VoiceError, "no coincide"):
            voces.download("es_ES-prueba-medium", root=self.root, opener=opener)
        self.assertFalse((self.root / "es_ES-prueba-medium.onnx").exists())
        self.assertFalse((self.root / "es_ES-prueba-medium.onnx.json").exists(), "ni la configuración suelta")
        state = voces.status(voces.CATALOG[0], self.root)
        self.assertEqual(state["estado"], "error")
        self.assertIn("no coincide", state["error"])

    def test_a_file_larger_than_expected_stops_early(self):
        opener = Opener({".onnx.json": CONFIG, ".onnx": MODEL + b"x" * voces.CHUNK * 2})
        with self.assertRaisesRegex(voces.VoiceError, "más grande"):
            voces.download("es_ES-prueba-medium", root=self.root, opener=opener)

    def test_network_errors_are_explained_simply(self):
        with self.assertRaisesRegex(voces.VoiceError, "revisa la conexión"):
            voces.download("es_ES-prueba-medium", root=self.root, opener=Opener({}))

    def test_only_voices_of_the_catalog(self):
        opener = Opener({".onnx.json": CONFIG, ".onnx": MODEL})
        for name in ("../../etc/passwd", "es_ES-otra-medium", ""):
            with self.assertRaises(voces.VoiceError):
                voces.download(name, root=self.root, opener=opener)
        self.assertEqual(opener.urls, [])

    def test_an_installed_voice_is_left_alone(self):
        (self.root / "es_ES-prueba-medium.onnx").write_bytes(b"la del usuario")
        (self.root / "es_ES-prueba-medium.onnx.json").write_bytes(b"{}")
        opener = Opener({})
        voces.download("es_ES-prueba-medium", root=self.root, opener=opener)
        self.assertEqual(opener.urls, [])
        self.assertEqual((self.root / "es_ES-prueba-medium.onnx").read_bytes(), b"la del usuario")

    def test_progress_while_downloading(self):
        (self.root / "es_ES-prueba-medium.descarga").write_text("1234")
        (self.root / "es_ES-prueba-medium.onnx.part").write_bytes(MODEL[: len(MODEL) // 2])
        state = voces.status(voces.CATALOG[0], self.root, alive=lambda pid: True)
        self.assertEqual((state["estado"], state["porcentaje"]), ("descargando", 50))
        # Si el proceso murió, no se queda «descargando» para siempre.
        state = voces.status(voces.CATALOG[0], self.root, alive=lambda pid: False)
        self.assertEqual(state["estado"], "disponible")

    def test_the_real_catalog_is_pinned_and_hashed(self):
        self.assertRegex(voces.REVISION, r"^[0-9a-f]{40}$")
        for voice in voces.BY_ID.values():
            self.assertRegex(voice["id"], r"^es_[A-Z]{2}-[a-z0-9_]+-[a-z_]+$")
            for digest in voice["sha256"].values():
                self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_the_panel_gets_the_catalog_with_the_options(self):
        with mock.patch.object(voces, "folder", return_value=self.root):
            self.assertEqual(discovery.options()["voces"][0]["estado"], "disponible")


class VoiceCommandTests(unittest.TestCase):
    def test_unknown_voice_is_rejected_before_forking(self):
        fork = mock.Mock()
        with mock.patch.object(cli, "print_json") as out:
            self.assertEqual(cli.voice_download_in_background("../x", fork=fork), 1)
        fork.assert_not_called()
        self.assertFalse(out.call_args[0][0]["ok"])

    def test_not_from_claude(self):
        fork = mock.Mock()
        with mock.patch("torvis.mcp_propios.from_claude", return_value=True), \
                mock.patch.object(cli, "print_json") as out:
            self.assertEqual(cli.voice_download_in_background("es_ES-sharvard-medium", fork=fork), 1)
        fork.assert_not_called()
        self.assertIn("panel", out.call_args[0][0]["error"])

    def test_the_parent_answers_at_once(self):
        with mock.patch("torvis.mcp_propios.from_claude", return_value=False), \
                mock.patch.object(cli, "print_json") as out:
            self.assertEqual(cli.voice_download_in_background("es_ES-sharvard-medium", fork=lambda: 4321), 0)
        self.assertEqual(out.call_args[0][0], {"ok": True, "started": True})


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main()
