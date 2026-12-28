"""Sesión de Google del catálogo: llavero, copia en memoria y sincronización."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from torvis import catalogo, cli, config, google_cuenta, lanzador, sistema
from torvis.agent import Agent

LEVEL_SCOPES = list(catalogo.GOOGLE.scopes["leer"])


def session(**changes):
    value = {"account": "ana@ejemplo.com", "level": "leer", "token": "acceso", "refresh_token": "renovar",
             "token_uri": "https://oauth2.googleapis.com/token", "client_id": "id", "client_secret": "secreto",
             "scopes": LEVEL_SCOPES, "expiry": "2026-11-17T10:00:00"}
    value.update(changes)
    return value


class FakeKeyring:
    class errors:
        class PasswordDeleteError(Exception):
            pass

    def __init__(self, stored=None):
        self.stored = {} if stored is None else stored

    def get_password(self, service, user):
        return self.stored.get((service, user))

    def set_password(self, service, user, value):
        self.stored[(service, user)] = value

    def delete_password(self, service, user):
        if (service, user) not in self.stored:
            raise self.errors.PasswordDeleteError()
        del self.stored[(service, user)]


class FakeStore:
    """La interfaz de google_cuenta que usa el lanzador, sin llavero."""
    covers = staticmethod(google_cuenta.covers)
    server_file = staticmethod(google_cuenta.server_file)
    merge = staticmethod(google_cuenta.merge)

    def __init__(self, value):
        self.value = value
        self.saved = []

    def read(self):
        return self.value

    def save(self, value):
        self.saved.append(value)
        self.value = value


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.keyring = FakeKeyring()
        patcher = mock.patch.object(google_cuenta, "_keyring", return_value=self.keyring)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_read_and_status_without_the_token(self):
        self.assertIsNone(google_cuenta.read())
        self.assertEqual(google_cuenta.status(), {"connected": False})
        google_cuenta.save(session())
        self.assertEqual(google_cuenta.read()["refresh_token"], "renovar")
        state = google_cuenta.status()
        self.assertEqual(state, {"connected": True, "account": "ana@ejemplo.com", "level": "leer"})
        self.assertNotIn("renovar", json.dumps(state))

    def test_a_damaged_entry_is_no_session(self):
        self.keyring.set_password(google_cuenta.KEYRING_SERVICE, google_cuenta.KEYRING_USER, "{no json")
        self.assertIsNone(google_cuenta.read())

    def test_logout_revokes_and_deletes(self):
        google_cuenta.save(session())
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.assertTrue(google_cuenta.logout())
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, google_cuenta.REVOKE)
        self.assertIn(b"token=renovar", request.data)
        self.assertIsNone(google_cuenta.read())

    def test_logout_without_network_still_deletes(self):
        google_cuenta.save(session())
        with mock.patch("urllib.request.urlopen", side_effect=OSError):
            self.assertTrue(google_cuenta.logout())
        self.assertIsNone(google_cuenta.read())
        self.assertFalse(google_cuenta.logout())

    def test_covers_needs_every_scope_of_the_level(self):
        self.assertTrue(google_cuenta.covers(session(), "leer"))
        self.assertFalse(google_cuenta.covers(session(), "enviar"))
        self.assertFalse(google_cuenta.covers(session(scopes=LEVEL_SCOPES[1:]), "leer"))

    def test_server_file_has_only_its_fields(self):
        written = google_cuenta.server_file(session())
        self.assertEqual(set(written), set(google_cuenta.FIELDS))
        self.assertNotIn("account", written)

    def test_merge_keeps_the_refresh_token(self):
        merged = google_cuenta.merge(session(), {"token": "nuevo", "refresh_token": None, "otro": "x"})
        self.assertEqual(merged["token"], "nuevo")
        self.assertEqual(merged["refresh_token"], "renovar")
        self.assertNotIn("otro", merged)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime = self.root / "run"
        self.runtime.mkdir(mode=0o700)
        self.environ = {"XDG_RUNTIME_DIR": str(self.runtime)}

    def tearDown(self):
        self.temp.cleanup()

    def test_without_runtime_dir_nothing_is_copied(self):
        with mock.patch.object(lanzador, "default_runtime", return_value=None), \
                self.assertRaisesRegex(ValueError, "XDG_RUNTIME_DIR"):
            lanzador.runtime_folder("google", {})

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: el bus de sesión de D-Bus")
    def test_the_session_bus_falls_back_to_the_standard_socket(self):
        (self.runtime / "bus").write_text("", encoding="utf-8")
        environ = dict(self.environ)
        lanzador.session_bus(environ)
        self.assertEqual(environ["DBUS_SESSION_BUS_ADDRESS"], f"unix:path={self.runtime}/bus")
        environ = {**self.environ, "DBUS_SESSION_BUS_ADDRESS": "unix:path=/otro"}
        lanzador.session_bus(environ)
        self.assertEqual(environ["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/otro")

    def test_the_standard_runtime_dir_is_the_fallback(self):
        with mock.patch.object(lanzador, "default_runtime", return_value=str(self.runtime)):
            folder = lanzador.runtime_folder("google", {})
        self.assertEqual(folder.parent, self.runtime / "torvis" / "conectores")

    def test_windows_uses_the_local_data_of_the_user(self):
        environ = {"LOCALAPPDATA": str(self.runtime)}
        with mock.patch.object(sistema, "WINDOWS", True), mock.patch.object(lanzador, "alive", return_value=False):
            old = lanzador.runtime_folder("google", environ).with_name("google-999999")
            old.mkdir()
            self.assertEqual(old.parent, self.runtime / "torvis" / "conectores")
            lanzador.sweep(environ)          # lo que hace Torvis al arrancar
            self.assertFalse(old.exists())

    def test_sweeping_without_a_folder_does_nothing(self):
        lanzador.sweep(self.environ)
        self.assertEqual(list(self.runtime.iterdir()), [])

    def test_uv_does_the_work_of_uvx(self):
        """El instalador de Windows deja uv.exe junto al entorno, sin uvx."""
        (self.root / "uv.exe").write_text("", encoding="utf-8")
        environ = {"PATH": "", "XDG_DATA_HOME": str(self.root / "datos")}
        with mock.patch.object(lanzador.sys, "prefix", str(self.root / "entorno")):
            with mock.patch.object(sistema, "WINDOWS", False):
                self.assertFalse(lanzador.available("uvx", environ))
            with mock.patch.object(sistema, "WINDOWS", True):
                command, _ = lanzador.catalog("google", "leer", environ)
        self.assertEqual(command[:3], [str(self.root / "uv.exe"), "tool", "run"])
        self.assertTrue(command[3].startswith("workspace-mcp@"))

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_folders_of_dead_launches_are_removed(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        stale = self.runtime / "torvis" / "conectores" / f"google-{dead.pid}"
        stale.mkdir(parents=True)
        (stale / "x.json").write_text("{}", encoding="utf-8")
        folder = lanzador.runtime_folder("google", self.environ)
        self.assertFalse(stale.exists())
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)

    @unittest.skipIf(sistema.WINDOWS, "Permisos POSIX (0600): en Windows los decide la ACL de la carpeta del usuario")
    def test_session_copy_is_private_and_checked(self):
        folder = lanzador.runtime_folder("google", self.environ)
        with self.assertRaisesRegex(ValueError, "--conectar google"):
            lanzador.google_session(None, folder, FakeStore(None))
        with self.assertRaisesRegex(ValueError, "--nivel enviar"):
            lanzador.google_session("enviar", folder, FakeStore(session()))
        path, _, extra = lanzador.google_session(None, folder, FakeStore(session()))
        self.assertEqual(path, folder / "ana@ejemplo.com.json")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(json.loads(path.read_text("utf-8"))["refresh_token"], "renovar")
        self.assertEqual(extra["WORKSPACE_MCP_CREDENTIALS_DIR"], str(folder))
        self.assertEqual(extra["USER_GOOGLE_EMAIL"], "ana@ejemplo.com")
        self.assertEqual(extra["ALLOWED_FILE_DIRS"].split(os.pathsep), lanzador.visible_folders() or [""])

    @unittest.skipIf(sistema.WINDOWS, "El uvx falso es un script con #!: Windows no lo ejecuta")
    def test_a_renewed_token_reaches_the_keyring_and_the_copy_is_removed(self):
        """De punta a punta: un «uvx» falso reescribe su archivo como haría
        workspace-mcp al renovar el token y sale con un código propio."""
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        uvx = bin_dir / "uvx"
        uvx.write_text(f"#!{sys.executable}\n"
                       "import json, os, pathlib, sys, time\n"
                       "assert sys.argv[1] == 'workspace-mcp@2.5.0'\n"
                       "path = next(pathlib.Path(os.environ['WORKSPACE_MCP_CREDENTIALS_DIR']).glob('*.json'))\n"
                       "data = json.loads(path.read_text(encoding='utf-8')); data['token'] = 'renovado'\n"
                       "path.write_text(json.dumps(data))\n"
                       "time.sleep(0.3)\n"
                       "sys.exit(3)\n")
        uvx.chmod(0o755)
        store = FakeStore(session())
        environ = {**self.environ, "PATH": str(bin_dir), "HOME": str(self.root)}
        with mock.patch.object(lanzador, "supervise", wraps=lanzador.supervise) as supervise:
            code = lanzador.run_catalog("google", None, environ, store)
        self.assertEqual(code, 3)
        self.assertEqual(store.value["token"], "renovado")
        self.assertEqual(store.value["refresh_token"], "renovar")
        self.assertEqual(store.value["account"], "ana@ejemplo.com")
        folder = supervise.call_args[0][5]
        self.assertFalse(folder.exists())
        self.assertEqual(list((self.runtime / "torvis" / "conectores").iterdir()), [])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config.toml"
        self.path.write_text("", encoding="utf-8")
        os.chmod(self.path, 0o600)

    def tearDown(self):
        self.temp.cleanup()

    def values(self):
        return config.resolve(self.path, {})[0]

    def test_set_active_adds_once_and_removes(self):
        cli.set_active(self.path, self.values(), "google", True)
        cli.set_active(self.path, self.values(), "google", True)
        self.assertEqual(self.values()["catalog"], ["google"])
        cli.set_active(self.path, self.values(), "spotify", True)
        cli.set_active(self.path, self.values(), "google", False)
        self.assertEqual(self.values()["catalog"], ["spotify"])

    def test_connect_explains_what_cannot_connect_yet(self):
        for name, message in (("inventado", "no está en el catálogo"),):
            early = types.SimpleNamespace(conectar=name, desconectar=None, nivel=None, config=self.path)
            with self.assertRaises(SystemExit) as raised:
                cli.connect_command(early, {})
            self.assertIn(message, str(raised.exception))

    def test_connect_google_saves_level_and_activates(self):
        early = types.SimpleNamespace(conectar="google", desconectar=None, nivel="borradores", config=self.path,
                                      segundo_plano=False)
        with mock.patch.object(google_cuenta, "login", return_value="ana@ejemplo.com") as login, \
                mock.patch.object(cli.lanzador, "fetch") as fetch, \
                mock.patch.object(cli, "echo"), self.assertRaises(SystemExit) as raised:
            cli.connect_command(early, {})
        self.assertEqual(raised.exception.code, 0)
        login.assert_called_once_with("borradores")
        fetch.assert_called_once_with("google")     # para que la primera orden no espere la descarga
        self.assertEqual(self.values()["catalog"], ["google"])
        self.assertEqual(self.values()["catalog_google_level"], "borradores")

    def test_fetch_downloads_the_pinned_version_and_never_fails(self):
        origin = catalogo.GOOGLE.origen
        with mock.patch.object(lanzador, "uvx", return_value=["uv", "tool", "run"]), \
                mock.patch.object(lanzador.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertTrue(lanzador.fetch("google"))
            self.assertEqual(run.call_args.args[0],
                             ["uv", "tool", "run", f"{origin.paquete}@{origin.version}", "--help"])
            run.side_effect = OSError
            self.assertFalse(lanzador.fetch("google"))
        with mock.patch.object(lanzador, "uvx", return_value=[]):
            self.assertFalse(lanzador.fetch("google"))

    def test_disconnect_google_deactivates(self):
        cli.set_active(self.path, self.values(), "google", True)
        early = types.SimpleNamespace(conectar=None, desconectar="google", nivel=None, config=self.path)
        saved = self.path.parent / "calendario.json"
        saved.write_text("{}", encoding="utf-8")
        with mock.patch.object(google_cuenta, "logout", return_value=True), \
                mock.patch.object(cli, "state_dir", return_value=self.path.parent), \
                mock.patch.object(cli, "echo"), self.assertRaises(SystemExit):
            cli.connect_command(early, {})
        self.assertEqual(self.values()["catalog"], [])
        self.assertFalse(saved.exists())


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cli = self.root / "claude"
        self.cli.write_text("#!/bin/sh\n", encoding="utf-8")
        self.cli.chmod(0o700)

    def tearDown(self):
        self.temp.cleanup()

    def test_moodle_deadlines_are_checked_with_gmail_of_the_catalog(self):
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google"])
        self.assertIn("search_gmail_messages", agent.moodle_mail_check())
        agent.catalog = {}
        self.assertEqual(agent.moodle_mail_check(), "")

    def test_startup_warns_about_a_missing_session(self):
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google"],
                      catalog_levels={"google": "enviar"})
        with mock.patch.object(google_cuenta, "read", return_value=session()), \
                mock.patch.object(lanzador, "program", return_value="/usr/bin/uvx"):
            self.assertTrue(any("--nivel enviar" in w for w in cli.catalog_warnings(agent)))
        # Sin los permisos del nivel no arranca: fallaría en cada orden.
        self.assertNotIn("cat-google", agent.servers())

    def test_a_package_without_session_does_not_start(self):
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google"])
        with mock.patch.object(google_cuenta, "read", return_value=None), \
                mock.patch.object(lanzador, "program", return_value="/usr/bin/uvx"):
            self.assertTrue(any("sin sesión" in w for w in cli.catalog_warnings(agent)))
        self.assertNotIn("cat-google", agent.servers())

    def test_a_connected_package_starts(self):
        agent = Agent(self.cli, self.root, self.root / "state", catalog=["google"])
        with mock.patch.object(google_cuenta, "read", return_value=session()), \
                mock.patch.object(lanzador, "program", return_value="/usr/bin/uvx"):
            self.assertEqual(cli.catalog_warnings(agent), ["Catálogo: Google."])
        self.assertIn("cat-google", agent.servers())



class RetiredMailTests(unittest.TestCase):
    """El antiguo conector de correo se retiró: nada de lo que dejó impide
    arrancar, y sus órdenes explican qué hacer."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config.toml"
        self.keyring = FakeKeyring()
        patcher = mock.patch.object(google_cuenta, "_keyring", return_value=self.keyring)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def early(self, **flags):
        values = {"correo_login": False, "correo_logout": False, "correo_status": False}
        values.update(flags)
        return types.SimpleNamespace(**values)

    def test_old_mail_domains_warn_but_do_not_stop_torvis(self):
        self.path.write_text('[mail]\ndomains = ["uni.edu"]\n', encoding="utf-8")
        os.chmod(self.path, 0o600)
        values, warnings = config.resolve(self.path, {})
        self.assertNotIn("mail_domains", values)
        self.assertTrue(any("mail.domains" in w and "--conectar google" in w for w in warnings))

    def test_old_commands_point_to_google_and_clean_the_old_session(self):
        with self.assertRaisesRegex(SystemExit, "--conectar google"):
            cli.mail_command(self.early(correo_login=True))
        with mock.patch.object(cli, "print_json") as printed, self.assertRaises(SystemExit):
            cli.mail_command(self.early(correo_status=True))
        printed.assert_called_once_with({"available": False, "retired": True})
        self.keyring.set_password(google_cuenta.KEYRING_SERVICE, google_cuenta.OLD_MAIL_USER, "{}")
        with mock.patch.object(cli, "echo") as echo, self.assertRaises(SystemExit):
            cli.mail_command(self.early(correo_logout=True))
        self.assertIn("Borré", echo.call_args[0][0])
        self.assertFalse(google_cuenta.forget_old_mail())

    def test_connecting_google_removes_the_old_session(self):
        self.keyring.set_password(google_cuenta.KEYRING_SERVICE, google_cuenta.OLD_MAIL_USER, "{}")
        cli.forget_old_mail_quietly()
        self.assertIsNone(self.keyring.get_password(google_cuenta.KEYRING_SERVICE, google_cuenta.OLD_MAIL_USER))

    def test_an_expired_google_session_is_announced_at_startup(self):
        args = types.SimpleNamespace(catalog=["google"])
        with mock.patch.object(google_cuenta, "check", return_value="expired"):
            self.assertTrue(any("caducó" in n for n in cli.startup_notices(args)))
        with mock.patch.object(google_cuenta, "check", return_value="connected"):
            self.assertEqual(cli.startup_notices(args), [])
        with mock.patch.object(google_cuenta, "check") as check:
            self.assertEqual(cli.startup_notices(types.SimpleNamespace(catalog=[])), [])
        check.assert_not_called()

    def test_check_without_session_needs_no_network(self):
        self.assertEqual(google_cuenta.check(), "disconnected")


class VisibleFoldersTests(unittest.TestCase):
    """De qué carpetas puede subir archivos el conector: las visibles, nunca la personal entera."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "ana"
        for name in ("Documentos", "Mis cosas", ".config/torvis", ".local/share/keyrings", "AppData/Roaming",
                     "snap/firefox", "Proyectos/.privado"):
            (self.home / name).mkdir(parents=True)
        (self.home / "suelto.txt").write_text("x")

    def names(self):
        return [Path(path).name for path in lanzador.visible_folders(self.home)]

    def test_only_the_visible_ones(self):
        self.assertEqual(self.names(), ["Documentos", "Mis cosas", "Proyectos"])
        self.assertNotIn(str(self.home), lanzador.visible_folders(self.home))
        self.assertEqual(lanzador.visible_folders(self.home / "no-existe"), [])

    @unittest.skipIf(sistema.WINDOWS, "Crear enlaces pide privilegios")
    def test_a_link_counts_for_where_it_leads(self):
        other = self.home.parent / "disco"
        other.mkdir()
        for name, target in (("Configuracion", ".config"), ("Datos de programa", "AppData/Roaming"), ("Todo", "."),
                             ("Raiz", "/"), ("Privado", "Proyectos/.privado"), ("Bucle", "Bucle"), ("Disco", other)):
            (self.home / name).symlink_to(target)
        self.assertEqual(self.names(), ["disco", "Documentos", "Mis cosas", "Proyectos"])

    @unittest.skipIf(sistema.WINDOWS, "«:» no cabe en un nombre de Windows")
    def test_a_name_that_would_split_the_list_is_left_out(self):
        (self.home / f"a{os.pathsep}b").mkdir()
        self.assertEqual(self.names(), ["Documentos", "Mis cosas", "Proyectos"])


if __name__ == "__main__":
    unittest.main()
