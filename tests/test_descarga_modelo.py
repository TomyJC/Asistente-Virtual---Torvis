"""Descargar un modelo de Ollama desde la ventana de la IA."""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from torvis import cli, sistema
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


class InstallOllamaTests(unittest.TestCase):
    def ollama_row(self, data=None):
        rows = ia.conectar({}, data if data is not None else {"ok": True, "grupos": []}, translate)
        return next(row for row in rows if row["id"] == "ollama")

    def test_missing_on_windows_gets_the_install_button(self):
        with patch.object(sistema, "WINDOWS", True), patch.object(ia.shutil, "which", return_value=None), \
                patch.object(ia.Path, "exists", return_value=False):
            self.assertEqual(self.ollama_row()["boton"], "engine.install_ollama")

    def test_installed_in_its_own_folder_counts_without_restarting(self):
        with patch.object(sistema, "WINDOWS", True), patch.object(ia.shutil, "which", return_value=None), \
                patch.object(ia.Path, "exists", return_value=True):
            self.assertEqual(self.ollama_row()["boton"], "")

    def test_installed_or_not_on_windows_no_button(self):
        with patch.object(sistema, "WINDOWS", True), patch.object(ia.shutil, "which", return_value="ollama"):
            self.assertEqual(self.ollama_row()["boton"], "")
        with patch.object(sistema, "WINDOWS", False), patch.object(ia.shutil, "which", return_value=None):
            self.assertEqual(self.ollama_row()["boton"], "")

    def test_the_install_command_only_runs_from_the_panel_on_windows(self):
        from torvis import mcp_propios
        out = io.StringIO()
        with patch.object(mcp_propios, "from_panel", return_value=False), redirect_stdout(out), \
                patch.object(cli.subprocess, "run") as run:
            self.assertEqual(cli.engine_install_ollama(), 1)
            run.assert_not_called()
        with patch.object(mcp_propios, "from_panel", return_value=True), patch.object(sistema, "WINDOWS", False), \
                redirect_stdout(out), patch.object(cli.subprocess, "run") as run:
            self.assertEqual(cli.engine_install_ollama(), 1)
            run.assert_not_called()

    def test_winget_runs_silently_and_a_failure_is_reported(self):
        from torvis import mcp_propios
        out = io.StringIO()
        failed = type("Done", (), {"returncode": 1})()
        with patch.object(mcp_propios, "from_panel", return_value=True), patch.object(sistema, "WINDOWS", True), \
                patch.object(cli.shutil, "which", return_value="winget"), \
                patch.object(cli.subprocess, "run", return_value=failed) as run, redirect_stdout(out):
            self.assertEqual(cli.engine_install_ollama(), 1)
        self.assertIn("Ollama.Ollama", run.call_args.args[0])
        self.assertIn("ollama.com", out.getvalue())


if __name__ == "__main__":
    unittest.main()
