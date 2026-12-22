"""Descargar un modelo de Ollama desde la ventana de la IA."""
import unittest

from torvis.interfaz import ia
from torvis.motores import proveedores


def translate(key, **values):
    return key + (" " + " ".join(f"{k}={v}" for k, v in values.items()) if values else "")


def listing(models):
    return {"ok": True, "grupos": [{"id": "ollama", "modelos": [{"value": m} for m in models]}],
            "favoritos": [], "recientes": []}


class DownloadRowTests(unittest.TestCase):
    def download_rows(self, models):
        rows = ia.modelos(listing(models), {}, translate, only="ollama")
        return [row for row in rows if row.get("tipo") == "descargar"]

    def test_offers_the_recommended_model_when_missing(self):
        rows = self.download_rows(["llama3:8b"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["valor"], ia.RECOMMENDED)
        self.assertEqual(rows[0]["proveedor"], "ollama")

    def test_no_offer_when_it_is_already_installed(self):
        self.assertEqual(self.download_rows([ia.RECOMMENDED, "llama3:8b"]), [])

    def test_no_models_at_all_still_offers_it_next_to_the_command(self):
        rows = ia.modelos(listing([]), {}, translate, only="ollama")
        self.assertTrue(any(row.get("tipo") == "copiar" for row in rows))
        self.assertEqual(len(self.download_rows([])), 1)


class PullTests(unittest.TestCase):
    def test_a_bad_model_name_is_refused_without_calling_ollama(self):
        with self.assertRaises(proveedores.ProviderError):
            proveedores.pull("http://127.0.0.1:1", "../../etc")

    def test_an_unreachable_ollama_says_so(self):
        with self.assertRaises(proveedores.ProviderError) as caught:
            proveedores.pull("http://127.0.0.1:1", ia.RECOMMENDED, timeout=2)
        self.assertIn("Ollama", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
