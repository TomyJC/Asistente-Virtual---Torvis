"""Migración de secretos: verificar antes de retirar el original y no filtrarlo."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from torvis import cli, config, credentials, sistema


class SmallVault:
    """Como el de Windows: 2560 bytes por entrada, dos por letra."""

    def __init__(self):
        self.entries = {}

    def get_password(self, service, user):
        return self.entries.get((service, user))

    def set_password(self, service, user, value):
        if len(value.encode("utf-16-le")) > 2560:
            raise OSError("no cabe")
        self.entries[service, user] = value

    def delete_password(self, service, user):
        del self.entries[service, user]


class LongSecretTests(unittest.TestCase):
    def setUp(self):
        self.vault = credentials.splitting(SmallVault)()

    def test_what_fits_is_stored_as_always(self):
        self.vault.set_password("torvis", "ana", "corta")
        self.assertEqual(self.vault.entries, {("torvis", "ana"): "corta"})
        self.assertIsNone(self.vault.get_password("torvis", "otra"))

    def test_a_long_session_comes_back_whole_and_leaves_nothing(self):
        for value in ("x" * 1201, json.dumps({"token": "y" * 9000}), "ñ😀" * 2000, "corta"):
            self.vault.set_password("torvis", "ana", value)
            self.assertEqual(self.vault.get_password("torvis", "ana"), value)
        self.assertEqual(len(self.vault.entries), 1, "no quedan trozos de las anteriores")
        self.vault.set_password("torvis", "ana", "z" * 5000)
        self.vault.delete_password("torvis", "ana")
        self.assertEqual(self.vault.entries, {})

    def test_a_missing_piece_is_no_session(self):
        self.vault.set_password("torvis", "ana", "z" * 5000)
        self.vault.entries.pop(next(k for k in self.vault.entries if k[1].endswith("#1")))
        self.assertIsNone(self.vault.get_password("torvis", "ana"))

    def test_a_failure_halfway_keeps_the_previous_one(self):
        self.vault.set_password("torvis", "ana", "v" * 3000)
        save, calls = SmallVault.set_password, []

        def broken(vault, service, user, value):
            calls.append(user)
            if len(calls) == 2:
                raise OSError
            save(vault, service, user, value)
        with patch.object(SmallVault, "set_password", broken), self.assertRaises(OSError):
            self.vault.set_password("torvis", "ana", "n" * 5000)
        self.assertEqual(self.vault.get_password("torvis", "ana"), "v" * 3000)


class CredentialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.toml"
        self.original = '# secreto-antiguo\nname = "Ana"\n[azure]\nkey = "secreto-antiguo"\nregion = "eastus"\n'
        self.path.write_text(self.original, encoding="utf-8")
        self.entries = {}
        self.store = Mock()
        self.store.get_password.side_effect = lambda service, user: self.entries.get((service, user))
        self.store.set_password.side_effect = (
            lambda service, user, value: self.entries.__setitem__((service, user), value))
        self.store.delete_password.side_effect = lambda service, user: self.entries.pop((service, user), None)
        backend = patch("torvis.credentials.backend", return_value=self.store)
        backend.start()
        self.addCleanup(backend.stop)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_migration_verifies_and_removes_plaintext_including_comments(self):
        self.assertTrue(config.migrate_azure_key(self.path))
        self.assertNotIn("secreto-antiguo", self.path.read_text("utf-8"))
        values, _ = config.resolve(self.path, environ={})
        self.assertEqual(values["azure_key"], "secreto-antiguo")
        self.assertEqual(values["azure_region"], "eastus")
        self.assertEqual(values["name"], "Ana")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_migration_is_idempotent(self):
        config.migrate_azure_key(self.path)
        self.assertFalse(config.migrate_azure_key(self.path))
        self.store.set_password.assert_called_once()

    def test_write_failure_does_not_remove_original_or_expose_backend_error(self):
        self.store.set_password.side_effect = RuntimeError("secreto-antiguo")
        with self.assertRaises(config.ConfigError) as error:
            config.migrate_azure_key(self.path)
        self.assertNotIn("secreto-antiguo", str(error.exception))
        self.assertEqual(self.path.read_text("utf-8"), self.original)

    def test_verification_mismatch_preserves_original(self):
        self.store.get_password.side_effect = lambda *_: "otro"
        with self.assertRaisesRegex(config.ConfigError, "verificar"):
            config.migrate_azure_key(self.path)
        self.assertEqual(self.path.read_text("utf-8"), self.original)

    def test_atomic_replace_failure_preserves_original_and_cleans_temporary(self):
        with patch("torvis.config.os.replace", side_effect=OSError), \
                self.assertRaisesRegex(config.ConfigError, "llavero se actualizó"):
            config.migrate_azure_key(self.path)
        self.assertEqual(self.path.read_text("utf-8"), self.original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(credentials.read(self.path), "secreto-antiguo")

    def test_elevenlabs_key_has_its_own_entry_and_keeps_azure(self):
        config.migrate_azure_key(self.path)
        config.set_value("elevenlabs.key", "clave-eleven", self.path, from_stdin=True)
        text = self.path.read_text("utf-8")
        self.assertNotIn("clave-eleven", text)
        services = {service for service, _ in self.entries}
        self.assertEqual(services, {"torvis.azure", "torvis.elevenlabs"})
        values, _ = config.resolve(self.path, environ={})
        self.assertEqual((values["azure_key"], values["elevenlabs_key"]), ("secreto-antiguo", "clave-eleven"))
        public = config.public_values(self.path)
        self.assertTrue(public["elevenlabs_key_set"] and public["azure_key_set"])
        self.assertNotIn("clave-eleven", json.dumps(public))
        # Borrarla quita solo la suya.
        config.set_value("elevenlabs.key", "", self.path, from_stdin=True)
        self.assertEqual({service for service, _ in self.entries}, {"torvis.azure"})
        self.assertIsNone(config.resolve(self.path, environ={})[0]["elevenlabs_key"])

    def test_in_a_terminal_the_key_is_typed_without_echo(self):
        stdin = Mock()
        stdin.isatty.return_value = True
        with patch("sys.stdin", stdin), patch("torvis.sistema.is_terminal", return_value=True), \
                patch("getpass.getpass", return_value="clave-tecleada") as typed, \
                redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as done:
            cli.parse_args(["--config", str(self.path), "--set", "elevenlabs.key", "-"])
        self.assertEqual(done.exception.code, 0)
        typed.assert_called_once()
        stdin.readline.assert_not_called()
        self.assertEqual(credentials.read(self.path, "elevenlabs_key"), "clave-tecleada")
        self.assertNotIn("clave-tecleada", self.path.read_text("utf-8"))

    def test_elevenlabs_key_is_never_an_argument(self):
        with self.assertRaisesRegex(config.ConfigError, "entrada estándar"):
            config.set_value("elevenlabs.key", "clave", self.path)

    def test_public_config_does_not_open_the_keyring(self):
        config.migrate_azure_key(self.path)
        self.store.get_password.side_effect = AssertionError("no abrir el llavero")
        values = config.public_values(self.path)
        self.assertTrue(values["azure_key_set"])
        self.assertNotIn("secreto-antiguo", json.dumps(values))

    def test_unavailable_keyring_never_returns_reference_as_password(self):
        config.migrate_azure_key(self.path)
        self.store.get_password.side_effect = RuntimeError("secreto-antiguo")
        with self.assertRaisesRegex(config.ConfigError, "Desbloquea") as error:
            config.resolve(self.path, environ={})
        self.assertNotIn("secreto-antiguo", str(error.exception))

    def test_missing_entry_is_not_a_success(self):
        config.migrate_azure_key(self.path)
        self.entries.clear()
        with self.assertRaisesRegex(config.ConfigError, "no está en el llavero"):
            config.resolve(self.path, environ={})

    def test_environment_override_still_works_without_opening_keyring(self):
        config.migrate_azure_key(self.path)
        self.store.get_password.side_effect = AssertionError("no abrir")
        values, _ = config.resolve(self.path, {"AZURE_SPEECH_KEY": "temporal"})
        self.assertEqual(values["azure_key"], "temporal")

    def test_stdin_save_replaces_secret_and_clear_removes_it(self):
        config.set_value("azure.key", "nueva", self.path, from_stdin=True)
        self.assertEqual(credentials.read(self.path), "nueva")
        self.assertNotIn("nueva", self.path.read_text("utf-8"))
        config.set_value("azure.key", "", self.path, from_stdin=True)
        self.assertEqual(self.entries, {})
        self.assertFalse(config.public_values(self.path)["azure_key_set"])
        self.assertNotIn("secreto-antiguo", self.path.read_text("utf-8"))

    def test_failed_delete_does_not_claim_secret_removed(self):
        config.migrate_azure_key(self.path)
        before = self.path.read_text("utf-8")
        self.store.delete_password.side_effect = RuntimeError("privado")
        with self.assertRaises(config.ConfigError):
            config.set_value("azure.key", "", self.path, from_stdin=True)
        self.assertEqual(self.path.read_text("utf-8"), before)

    def test_config_files_have_distinct_keyring_entries(self):
        config.migrate_azure_key(self.path)
        other = self.path.with_name("otro.toml")
        config.set_value("azure.key", "otra", other, from_stdin=True)
        self.assertEqual(credentials.read(self.path), "secreto-antiguo")
        self.assertEqual(credentials.read(other), "otra")

    def test_dotted_and_quoted_toml_keys_do_not_leave_a_plaintext_copy(self):
        self.path.write_text('"azure"."key" = "secreto-antiguo"\n', encoding="utf-8")
        config.migrate_azure_key(self.path)
        self.assertNotIn("secreto-antiguo", self.path.read_text("utf-8"))

    @unittest.skipIf(sistema.WINDOWS, "Windows no deja crear enlaces simbólicos sin privilegios")
    def test_symlink_keeps_the_reference_and_removes_plaintext_in_the_target(self):
        link = self.path.with_name("enlace.toml")
        link.symlink_to(self.path)
        config.migrate_azure_key(link)
        self.assertTrue(link.is_symlink())
        self.assertNotIn("secreto-antiguo", self.path.read_text("utf-8"))
        config.set_value("azure.region", "westeurope", link)
        self.assertTrue(link.is_symlink())
        self.assertEqual(config.resolve(link, environ={})[0]["azure_key"], "secreto-antiguo")

    def test_invalid_config_is_not_written_to_keyring(self):
        self.path.write_text('unknown = "x"\n', encoding="utf-8")
        with self.assertRaises(config.ConfigError):
            config.migrate_azure_key(self.path)
        self.store.set_password.assert_not_called()

    def test_cli_migration_output_contains_no_secret(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as done:
            cli.parse_args(["--config", str(self.path), "--migrate-azure-key"])
        self.assertEqual(done.exception.code, 0)
        self.assertEqual(json.loads(output.getvalue()), {"ok": True, "migrated": True})

    def test_reserved_reference_cannot_be_saved_as_a_secret(self):
        with self.assertRaises(config.ConfigError):
            config.set_value("azure.key", credentials.REFERENCE, self.path, from_stdin=True)
        self.store.set_password.assert_not_called()

    def test_cancelled_secret_input_does_not_delete_the_existing_key(self):
        output = io.StringIO()
        with patch("sys.stdin", io.StringIO("")), redirect_stdout(output), \
                self.assertRaises(SystemExit) as done:
            cli.parse_args(["--config", str(self.path), "--set", "azure.key", "-"])
        self.assertEqual(done.exception.code, 1)
        self.assertEqual(self.path.read_text("utf-8"), self.original)
        self.store.delete_password.assert_not_called()


class BackendTests(unittest.TestCase):
    def test_backend_is_secret_service_even_if_default_is_unsafe(self):
        from torvis import sistema
        with patch("keyring.get_keyring") as autodetect, patch.object(sistema, "WINDOWS", False):
            self.assertEqual(type(credentials.backend()).__module__, "keyring.backends.SecretService")
        with patch("keyring.get_keyring") as autodetect_windows, patch.object(sistema, "WINDOWS", True):
            self.assertIn("WinVaultKeyring", [kind.__name__ for kind in type(credentials.backend()).__mro__])
        autodetect.assert_not_called()
        autodetect_windows.assert_not_called()
