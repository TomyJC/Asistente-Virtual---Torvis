"""Estado del catálogo para el panel e inicio de sesión de Google en segundo plano."""
import json
import os
import sys as _sys
import tempfile
import types
import unittest

if _sys.platform == "win32":
    raise unittest.SkipTest("Solo Linux: el inicio de sesión en segundo plano usa os.fork")
from pathlib import Path
from unittest import mock

from torvis import catalogo_estado, cli, config, google_cuenta


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        patcher = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_rows_say_what_the_panel_can_do_and_never_carry_tokens(self):
        sessions = {"google": {"connected": True, "account": "ana@ejemplo.com", "level": "leer"},
                    "spotify": {"connected": False}}
        with mock.patch.object(catalogo_estado, "session", side_effect=sessions.get):
            rows = {row["id"]: row for row in catalogo_estado.rows({"google"}, {"google": "enviar"})}
        self.assertTrue(rows["google"]["activo"] and rows["google"]["panel"])
        self.assertEqual(rows["google"]["nivel"], "enviar")
        self.assertEqual(rows["google"]["niveles"], ["leer", "organizar", "borradores", "enviar"])
        self.assertFalse(rows["spotify"]["panel"], "el Client Secret no pasa por el panel")
        self.assertEqual(rows["spotify"]["terminal"], "torvis --conectar spotify")
        self.assertNotIn("token", json.dumps(rows).lower())

    def test_a_keyring_error_is_shown_not_raised(self):
        with mock.patch.object(google_cuenta, "status", side_effect=google_cuenta.GoogleError("x")):
            self.assertEqual(catalogo_estado.session("google")["connected"], False)

    def test_the_last_panel_login_is_reported(self):
        catalogo_estado.save_login("google", {"estado": "en curso"})
        with mock.patch.object(catalogo_estado, "session", return_value={"connected": False}):
            rows = {row["id"]: row for row in catalogo_estado.rows(set())}
        self.assertEqual(rows["google"]["login"], {"estado": "en curso"})
        self.assertNotIn("login", rows["spotify"])

    def test_public_config_includes_the_catalog(self):
        path = self.root / "config.toml"
        path.write_text('[catalogo]\nactivos = ["google"]\n', encoding="utf-8")
        os.chmod(path, 0o600)
        with mock.patch.object(catalogo_estado, "session", return_value={"connected": False}):
            values = config.public_values(path)
        self.assertEqual([row["id"] for row in values["catalogo"] if row["activo"]], ["google"])


class BackgroundLoginTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "config.toml"
        self.path.write_text("", encoding="utf-8")
        os.chmod(self.path, 0o600)
        patcher = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def early(self):
        return types.SimpleNamespace(conectar="google", desconectar=None, nivel="borradores", config=self.path,
                                     segundo_plano=True, borrar=False, nueva_app=False)

    def child(self, **login):
        """Ejecuta la rama del hijo de fork sin bifurcar de verdad."""
        with mock.patch("os.fork", return_value=0), mock.patch("os.setsid"), mock.patch("os.dup2"), \
                mock.patch("os._exit", side_effect=SystemExit), mock.patch.object(google_cuenta, "login", **login), \
                self.assertRaises(SystemExit):
            cli.connect_command(self.early(), {})

    def test_a_login_whose_process_died_is_not_waited_for(self):
        catalogo_estado.save_login("moodle", {"estado": "en curso", "pid": os.getpid()})
        self.assertEqual(catalogo_estado.last_login("moodle")["estado"], "en curso")
        with mock.patch.object(catalogo_estado.sistema, "alive", return_value=False):
            state = catalogo_estado.last_login("moodle")
        self.assertEqual(state["estado"], "error")
        self.assertIn("se cortó", state["error"])
        self.assertEqual(catalogo_estado.last_login("nadie"), {})

    def test_the_parent_answers_at_once(self):
        with mock.patch("os.fork", return_value=1234), mock.patch.object(cli, "print_json") as printed, \
                self.assertRaises(SystemExit):
            cli.connect_command(self.early(), {})
        printed.assert_called_once_with({"ok": True, "started": True})
        self.assertEqual(catalogo_estado.read_login()["google"]["estado"], "en curso")

    def test_the_child_connects_activates_and_reports(self):
        self.child(return_value="ana@ejemplo.com")
        self.assertEqual(catalogo_estado.read_login()["google"], {"estado": "conectado", "cuenta": "ana@ejemplo.com"})
        values = config.resolve(self.path, {})[0]
        self.assertEqual((values["catalog"], values["catalog_google_level"]), (["google"], "borradores"))

    def test_the_child_reports_a_known_error_and_hides_others(self):
        self.child(side_effect=google_cuenta.GoogleError("Faltan permisos"))
        self.assertEqual(catalogo_estado.read_login()["google"]["error"], "Faltan permisos")
        self.child(side_effect=KeyError("dato privado"))
        self.assertEqual(catalogo_estado.read_login()["google"]["error"], "No se pudo iniciar sesión.")
        self.assertEqual(config.resolve(self.path, {})[0]["catalog"], [])


if __name__ == "__main__":
    unittest.main()
