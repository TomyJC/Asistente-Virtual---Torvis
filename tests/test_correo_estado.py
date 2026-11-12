"""Estado de la sesión del correo para el panel: nunca el token."""
import json
import os
import tempfile
import types
import unittest
from unittest.mock import patch

from tests.test_app import FakeAgent, FakeEars
from torvis import cli, correo
from torvis.app import Assistant


class FakeKeyring:
    def __init__(self, stored):
        self.stored = stored
        self.saved = None

    def get_password(self, *_):
        return self.stored

    def set_password(self, *args):
        self.saved = args[-1]


class FakeCreds:
    def __init__(self, valid, refresh_error=False):
        self.valid = valid
        self.refresh_error = refresh_error

    def refresh(self, request):
        if self.refresh_error:
            raise RefreshError()
        self.valid = True

    def to_json(self):
        return "{}"


class RefreshError(Exception):
    pass


def source(stored, creds):
    gmail = correo.GmailSource()
    credentials = types.SimpleNamespace(from_authorized_user_info=lambda info, scopes: creds)
    keyring = FakeKeyring(stored)
    gmail._libraries = lambda: (keyring, RefreshError, lambda: None, credentials, None, None)
    return gmail


class StatusTests(unittest.TestCase):
    def test_states(self):
        self.assertEqual(source(None, None).status(), "disconnected")
        self.assertEqual(source("{}", FakeCreds(valid=True)).status(), "connected")
        self.assertEqual(source("{}", FakeCreds(valid=False)).status(), "connected")   # renovada
        self.assertEqual(source("{}", FakeCreds(valid=False, refresh_error=True)).status(), "expired")

    def test_a_hanging_network_is_unknown_not_a_freeze(self):
        class Slow(FakeCreds):
            def refresh(self, request):
                import time
                time.sleep(1)
        self.assertEqual(source("{}", Slow(valid=False)).status(wait=0.05), "unknown")


class PanelStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = patch.dict(os.environ, {"XDG_STATE_HOME": self.temp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def status(self, state, saved=None):
        if saved is not None:
            cli.save_mail_state(saved)
        fake = types.SimpleNamespace(status=lambda: state, account=lambda: "ana@universidad.edu")
        # La CI no instala el extra «correo»: aquí se prueba lo que hace con él.
        with patch("torvis.correo.source", return_value=fake), patch("torvis.cli.mail_available", return_value=True):
            return cli.mail_status()

    def test_without_the_extra_the_mail_is_unavailable(self):
        with patch("torvis.cli.mail_available", return_value=False):
            self.assertEqual(cli.mail_status(), {"available": False, "state": "disconnected"})

    def test_connected_with_account_and_never_a_token(self):
        result = self.status("connected", {"account": "ana@universidad.edu"})
        self.assertEqual(result, {"available": True, "state": "connected", "account": "ana@universidad.edu"})
        self.assertNotIn("token", json.dumps(result))

    def test_the_account_is_looked_up_once_and_saved(self):
        self.status("connected", {})
        self.assertEqual(cli.load_mail_state()["account"], "ana@universidad.edu")
        path = os.path.join(self.temp.name, "torvis", cli.MAIL_STATE)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_a_login_in_progress_and_its_error_are_shown(self):
        self.assertEqual(self.status("disconnected", {"login": "en curso"})["login"], "en curso")
        self.assertEqual(self.status("disconnected", {"login_error": "Google no concedió el permiso."})["error"],
                         "Google no concedió el permiso.")
        self.assertNotIn("login", self.status("connected", {"login": "en curso", "account": "a@b.c"}))


class StartupNoticeTests(unittest.TestCase):
    def test_an_expired_session_is_said_at_startup(self):
        args = types.SimpleNamespace(mail_domains=["universidad.edu"])
        with patch("torvis.cli.mail_status", return_value={"state": "expired"}):
            notices = cli.startup_notices(args)
        with tempfile.TemporaryDirectory() as temp:
            ears = FakeEars([])
            Assistant(FakeAgent(temp), ears, "Ana", out=lambda *_: None, notices=notices).converse()
        self.assertTrue(any("caducó" in s for s in ears.spoken))

    def test_without_mail_nothing_is_checked(self):
        with patch("torvis.cli.mail_status", side_effect=AssertionError("no debe mirar el correo")):
            self.assertEqual(cli.startup_notices(types.SimpleNamespace(mail_domains=[])), [])


if __name__ == "__main__":
    unittest.main()
