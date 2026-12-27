"""Paquete Spotify: instalación verificada, sesión con la app del usuario y
arranque con su configuración en memoria."""
import io
import json
import os
import shutil
import socket
import sys
import tarfile
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from torvis import catalogo, cli, config, instalar, lanzador, sistema, spotify_cuenta

SCOPES = " ".join(catalogo.SPOTIFY_SCOPES)


def script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return path


def session(**changes):
    value = {"account": "ana@ejemplo.com", "product": "premium", "clientId": "abc123", "clientSecret": "def456",
             "redirectUri": spotify_cuenta.REDIRECT, "accessToken": "acceso", "refreshToken": "renovar",
             "expiresAt": 1}
    value.update(changes)
    return value


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class Temp(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.environ = {"XDG_DATA_HOME": str(self.root / "data"), "HOME": str(self.root),
                        "PATH": str(self.root / "bin")}

    def tearDown(self):
        self.temp.cleanup()


class NodeTests(Temp):
    def node_archive(self, arch="x64"):
        """Un tar.xz con la forma del de nodejs.org."""
        top = f"node-v{instalar.NODE_VERSION}-linux-{arch}"
        archive = self.root / "node.tar.xz"
        with tarfile.open(archive, "w:xz") as tar:
            data = b"#!/bin/sh\necho v26.13.1\n"
            info = tarfile.TarInfo(f"{top}/bin/node")
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
        return archive

    def fetch_from(self, archive):
        return lambda url, target: Path(target).write_bytes(archive.read_bytes())

    def windows_archive(self, arch="x64"):
        """Un .zip con la forma del de Windows de nodejs.org: node.exe arriba y npm en node_modules."""
        top = f"node-v{instalar.NODE_VERSION}-win-{arch}"
        archive = self.root / "node.zip"
        with zipfile.ZipFile(archive, "w") as packed:
            packed.writestr(f"{top}/node.exe", b"MZ")
            packed.writestr(f"{top}/node_modules/npm/bin/npm-cli.js", b"")
        return archive

    def test_on_windows_its_own_node_is_installed_and_replaces_the_linux_one(self):
        """Antes se bajaba el de Linux también en Windows, y Windows no lo ejecuta."""
        archive = self.windows_archive()
        old = self.root / f"data/torvis/runtime/node-v{instalar.NODE_VERSION}/bin/node"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"ELF")
        urls = []

        def fetch(url, target):
            urls.append(url)
            Path(target).write_bytes(archive.read_bytes())
        with mock.patch.object(instalar.sistema, "WINDOWS", True), \
                mock.patch.dict(instalar.NODE_SHA256_WINDOWS, {"x64": instalar.sha256(archive)}):
            self.assertIsNone(instalar.own_node(self.environ), "la copia de Linux no cuenta")
            node = instalar.install_node(self.environ, fetch, "AMD64")
            self.assertEqual(node, instalar.own_node(self.environ))
            self.assertEqual(Path(node).name, "node.exe")
            self.assertFalse(old.exists())
            self.assertEqual(urls, [instalar.NODE_URL_WINDOWS.format(version=instalar.NODE_VERSION, arch="x64")])
            self.assertTrue(instalar.npm_command(node)[-1].endswith("npm-cli.js"))

    def test_node_is_installed_only_if_its_hash_matches(self):
        archive = self.node_archive()
        good = instalar.sha256(archive)
        windows = mock.patch.object(instalar.sistema, "WINDOWS", False)     # el tar.xz es el de Linux
        windows.start()
        self.addCleanup(windows.stop)
        with mock.patch.dict(instalar.NODE_SHA256, {"x64": "0" * 64}), \
                self.assertRaisesRegex(instalar.InstallError, "SHA-256"):
            instalar.install_node(self.environ, self.fetch_from(archive), "x86_64")
        self.assertIsNone(instalar.own_node(self.environ))
        with mock.patch.dict(instalar.NODE_SHA256, {"x64": good}):
            node = instalar.install_node(self.environ, self.fetch_from(archive), "x86_64")
        self.assertEqual(node, instalar.own_node(self.environ))
        self.assertEqual(list((self.root / "data/torvis/runtime").iterdir()),
                         [Path(node).parents[1]])   # sin restos de la descarga

    def test_unknown_architecture(self):
        with self.assertRaisesRegex(instalar.InstallError, "arquitectura"):
            instalar.install_node(self.environ, self.fetch_from(self.node_archive()), "riscv64")

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: git, node y npm falsos son scripts con #!")
    def test_an_old_system_node_is_not_used(self):
        script(self.root / "bin" / "node", "print('v20.1.0')\n")
        self.assertIsNone(instalar.find_node("26.8.1", self.environ))
        own = self.root / "data/torvis/runtime" / f"node-v{instalar.NODE_VERSION}" / "bin" / "node"
        script(own, "print('v26.13.1')\n")
        self.assertEqual(instalar.find_node("26.8.1", self.environ), str(own))
        script(self.root / "bin" / "node", "print('v26.14.0')\n")
        self.assertEqual(instalar.find_node("26.8.1", self.environ), str(self.root / "bin" / "node"))


@unittest.skipIf(sistema.WINDOWS, "Solo Linux: los git, node y npm falsos son scripts con #! (Windows no los ejecuta)")
class PackageTests(Temp):
    def fake_tools(self, commit):
        """git, node y npm falsos que imitan una instalación."""
        bin_dir = self.root / "bin"
        script(bin_dir / "git", f"""import os, sys
args = sys.argv[1:]
if args[0] == "clone":
    os.makedirs(args[-1])
elif args[0] == "rev-parse":
    print({commit!r})
""")
        node = script(self.root / "node" / "bin" / "node", """import os, sys
if sys.argv[1] == "node_modules/typescript/bin/tsc":
    os.makedirs("build")
    open("build/index.js", "w").close()
""")
        script(self.root / "node" / "lib/node_modules/npm/bin/npm-cli.js", "")
        return node

    def test_install_checks_the_commit_and_leaves_no_half_install(self):
        node = self.fake_tools("otro-commit")
        with mock.patch.dict(os.environ, {"PATH": str(self.root / "bin")}), \
                self.assertRaisesRegex(instalar.InstallError, "commit fijado"):
            instalar.install_package(catalogo.SPOTIFY, str(node), self.environ)
        self.assertFalse(instalar.installed(catalogo.SPOTIFY, self.environ))
        self.assertEqual(list((self.root / "data/torvis/paquetes/spotify").iterdir()), [])

    def test_install_and_remove(self):
        node = self.fake_tools(catalogo.SPOTIFY.origen.commit)
        with mock.patch.dict(os.environ, {"PATH": str(self.root / "bin")}):
            folder = instalar.install_package(catalogo.SPOTIFY, str(node), self.environ)
        self.assertTrue((folder / "build/index.js").is_file())
        self.assertTrue(instalar.installed(catalogo.SPOTIFY, self.environ))
        instalar.remove(catalogo.SPOTIFY, self.environ)
        self.assertFalse(instalar.installed(catalogo.SPOTIFY, self.environ))


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.stored = {}
        keyring = types.SimpleNamespace(
            get_password=lambda s, u: self.stored.get((s, u)),
            set_password=lambda s, u, v: self.stored.__setitem__((s, u), v),
            delete_password=lambda s, u: self.stored.pop((s, u)),
            errors=types.SimpleNamespace(PasswordDeleteError=KeyError))
        patcher = mock.patch.object(spotify_cuenta, "_keyring", return_value=keyring)
        patcher.start()
        self.addCleanup(patcher.stop)

    def opener(self, token=None, me=None, me_error=None):
        token = {"access_token": "a", "refresh_token": "r", "expires_in": 3600, "scope": SCOPES} \
            if token is None else token
        me = {"email": "ana@ejemplo.com", "product": "premium"} if me is None else me
        calls = []

        def open_(request, timeout=None):
            calls.append(request)
            if request.full_url == spotify_cuenta.TOKEN:
                return Response(json.dumps(token).encode())
            if me_error:
                raise urllib.error.HTTPError(request.full_url, me_error, "", {}, None)
            return Response(json.dumps(me).encode())
        open_.calls = calls
        return open_

    @staticmethod
    def wait(state, url=""):
        assert f"state={state}" in url and "client_id=abc123" in url
        return "codigo"

    def test_login_saves_everything_in_the_keyring(self):
        opener = self.opener()
        account, product = spotify_cuenta.login(" abc123 ", "def456", self.wait, opener, now=lambda: 1000)
        self.assertEqual((account, product), ("ana@ejemplo.com", "premium"))
        saved = spotify_cuenta.read()
        self.assertEqual(saved["refreshToken"], "r")
        self.assertEqual(saved["clientSecret"], "def456")
        self.assertEqual(saved["expiresAt"], (1000 + 3600) * 1000)
        self.assertIn("Basic ", opener.calls[0].headers["Authorization"])
        self.assertEqual(spotify_cuenta.status(),
                         {"connected": True, "account": "ana@ejemplo.com", "product": "premium"})

    def test_missing_scopes_and_users_outside_the_app_are_explained(self):
        with self.assertRaisesRegex(spotify_cuenta.SpotifyError, "permisos"):
            spotify_cuenta.login("abc123", "def456", self.wait,
                                 self.opener(token={"access_token": "a", "refresh_token": "r", "scope": ""}))
        with self.assertRaisesRegex(spotify_cuenta.SpotifyError, "User Management"):
            spotify_cuenta.login("abc123", "def456", self.wait, self.opener(me_error=403))
        self.assertIsNone(spotify_cuenta.read())

    def test_garbage_credentials_are_rejected_before_the_browser(self):
        with self.assertRaisesRegex(spotify_cuenta.SpotifyError, "letras y números"):
            spotify_cuenta.login("abc 123", "x", lambda *a, **k: self.fail("no debía abrir el navegador"))

    def test_merge_keeps_the_refresh_token(self):
        merged = spotify_cuenta.merge(session(), {"accessToken": "nuevo", "refreshToken": "", "otro": 1})
        self.assertEqual((merged["accessToken"], merged["refreshToken"]), ("nuevo", "renovar"))
        self.assertNotIn("otro", merged)
        self.assertEqual(set(spotify_cuenta.server_file(session())), set(spotify_cuenta.FIELDS))

    def test_logout(self):
        spotify_cuenta.save(session())
        self.assertTrue(spotify_cuenta.logout())
        self.assertFalse(spotify_cuenta.logout())


class CallbackTests(unittest.TestCase):
    def callback(self, query):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        result = {}

        def serve():
            try:
                result["code"] = spotify_cuenta.wait_for_code("bueno", timeout=10, port=port)
            except spotify_cuenta.SpotifyError as exc:
                result["error"] = str(exc)
        thread = threading.Thread(target=serve)
        thread.start()
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/callback?{query}", timeout=5).close()
                break
            except OSError:
                threading.Event().wait(0.05)
        thread.join(10)
        return result

    def test_only_the_expected_state_is_accepted(self):
        self.assertEqual(self.callback("state=bueno&code=xyz"), {"code": "xyz"})
        self.assertIn("no corresponde", self.callback("state=malo&code=xyz")["error"])
        self.assertIn("access_denied", self.callback("state=bueno&error=access_denied")["error"])


class FakeStore:
    server_file = staticmethod(spotify_cuenta.server_file)
    merge = staticmethod(spotify_cuenta.merge)

    def __init__(self, value):
        self.value = value

    def read(self):
        return self.value

    def save(self, value):
        self.value = value


@unittest.skipIf(sistema.WINDOWS, "Solo Linux: los git, node y npm falsos son scripts con #! (Windows no los ejecuta)")
class LaunchTests(Temp):
    def test_the_config_lives_in_memory_and_a_renewed_token_reaches_the_keyring(self):
        runtime = self.root / "run"
        runtime.mkdir(mode=0o700)
        install = instalar.package_dir(catalogo.SPOTIFY, self.environ)
        for name in ("build/index.js", "node_modules/x.js", "package.json"):
            (install / name).parent.mkdir(parents=True, exist_ok=True)
            (install / name).write_text("", encoding="utf-8")
        seen = self.root / "seen.json"
        # Un «node» falso: comprueba que arranca desde la carpeta en memoria y
        # reescribe su configuración como al renovar el token.
        node = script(self.root / "bin" / "node", f"""import json, os, sys
assert sys.argv[1:3] == ["--preserve-symlinks", "--preserve-symlinks-main"]
folder = os.path.dirname(os.path.dirname(sys.argv[3]))
path = os.path.join(folder, "spotify-config.json")
data = json.load(open(path))
json.dump({{"folder": folder, "links": sorted(os.readlink(os.path.join(folder, n))
          for n in ("build", "node_modules", "package.json"))}}, open({str(seen)!r}, "w"))
data["accessToken"] = "renovado"
open(path, "w").write(json.dumps(data))
import time; time.sleep(0.3)
""")
        store = FakeStore(session())
        environ = {**self.environ, "XDG_RUNTIME_DIR": str(runtime)}
        with mock.patch.object(instalar, "find_node", return_value=str(node)):
            code = lanzador.run_catalog("spotify", None, environ, store)
        self.assertEqual(code, 0)
        self.assertEqual(store.value["accessToken"], "renovado")
        self.assertEqual(store.value["refreshToken"], "renovar")
        info = json.loads(seen.read_text("utf-8"))
        self.assertTrue(info["folder"].startswith(str(runtime)))
        self.assertEqual(info["links"], sorted(str(install / n) for n in ("build", "node_modules", "package.json")))
        self.assertFalse(Path(info["folder"]).exists())
        self.assertFalse((install / "spotify-config.json").exists())

    def test_without_session_it_does_not_start(self):
        runtime = self.root / "run"
        runtime.mkdir(mode=0o700)
        (instalar.package_dir(catalogo.SPOTIFY, self.environ) / "build").mkdir(parents=True)
        (instalar.package_dir(catalogo.SPOTIFY, self.environ) / "build/index.js").write_text("", encoding="utf-8")
        with mock.patch.object(instalar, "find_node", return_value="/opt/node"), \
                self.assertRaisesRegex(ValueError, "--conectar spotify"):
            lanzador.run_catalog("spotify", None, {**self.environ, "XDG_RUNTIME_DIR": str(runtime)},
                                 FakeStore(None))
        self.assertEqual(list((runtime / "torvis" / "conectores").iterdir()), [])


class SuperviseTests(Temp):
    def test_the_server_runs_and_its_folder_is_removed_on_any_system(self):
        """En Windows fallaba antes de empezar: signal no tiene SIGHUP."""
        folder = self.root / "memoria"
        folder.mkdir()
        path = folder / "sesion.json"
        path.write_text("{}", encoding="utf-8")
        code = lanzador.supervise([sys.executable, "-c", "pass"], None, path, {}, FakeStore({}), folder, interval=0.1)
        self.assertEqual(code, 0)
        self.assertFalse(folder.exists())

    def test_links_work_without_privileges_and_removing_them_keeps_the_original(self):
        installed, folder = self.root / "instalado", self.root / "memoria"
        (installed / "build").mkdir(parents=True)
        (installed / "build" / "index.js").write_text("x", encoding="utf-8")
        (installed / "package.json").write_text("{}", encoding="utf-8")
        folder.mkdir()
        for name in ("build", "package.json"):
            lanzador.link(folder / name, installed / name)
        self.assertEqual((folder / "build" / "index.js").read_text("utf-8"), "x")
        self.assertEqual((folder / "package.json").read_text("utf-8"), "{}")
        shutil.rmtree(folder)
        self.assertTrue((installed / "build" / "index.js").is_file() and (installed / "package.json").is_file())


class CliTests(Temp):
    def setUp(self):
        super().setUp()
        self.path = self.root / "config.toml"
        self.path.write_text("", encoding="utf-8")
        os.chmod(self.path, 0o600)

    def early(self, **changes):
        values = {"conectar": "spotify", "desconectar": None, "nivel": None, "config": self.path,
                  "borrar": False, "nueva_app": False}
        values.update(changes)
        return types.SimpleNamespace(**values)

    def test_nothing_is_installed_without_permission(self):
        with mock.patch.object(instalar, "find_node", return_value=None), \
                mock.patch.object(instalar, "install_node") as install_node, \
                mock.patch.object(cli, "ask", return_value=False), mock.patch.object(cli, "echo"), \
                self.assertRaisesRegex(SystemExit, "No instalé nada"):
            cli.connect_spotify(self.early(), {})
        install_node.assert_not_called()

    def test_connect_installs_asks_for_the_app_and_activates(self):
        with mock.patch.object(instalar, "find_node", return_value="/opt/node"), \
                mock.patch.object(instalar, "installed", return_value=False), \
                mock.patch.object(instalar, "install_package") as install_package, \
                mock.patch.object(cli, "ask", return_value=True), mock.patch.object(cli, "echo"), \
                mock.patch.object(spotify_cuenta, "read", return_value=None), \
                mock.patch.object(spotify_cuenta, "login", return_value=("ana@ejemplo.com", "free")) as login, \
                mock.patch("builtins.input", return_value="abc123"), \
                mock.patch("getpass.getpass", return_value="def456"), \
                self.assertRaises(SystemExit) as raised:
            cli.connect_command(self.early(), {})
        self.assertEqual(raised.exception.code, 0)
        install_package.assert_called_once_with(catalogo.SPOTIFY, "/opt/node")
        login.assert_called_once_with("abc123", "def456")
        self.assertEqual(config.resolve(self.path, {})[0]["catalog"], ["spotify"])

    def background(self, stdin, panel=True, fork=1234):
        """--conectar spotify --segundo-plano: (salida, salida JSON, llavero, estados apuntados)."""
        stored, states, out = {}, [], io.StringIO()
        keyring = types.SimpleNamespace(
            get_password=lambda s, u: stored.get((s, u)), set_password=lambda s, u, v: stored.__setitem__((s, u), v),
            delete_password=lambda s, u: stored.pop((s, u)), errors=types.SimpleNamespace(PasswordDeleteError=KeyError))
        from torvis import catalogo_estado, mcp_propios

        class Exited(Exception):
            pass

        def leave(code):
            raise Exited(code)
        with mock.patch.object(spotify_cuenta, "_keyring", return_value=keyring), \
                mock.patch.object(mcp_propios, "from_panel", return_value=panel), \
                mock.patch.object(catalogo_estado, "save_login", side_effect=lambda i, v: states.append((i, v))), \
                mock.patch.object(sistema, "handed", return_value=None), \
                mock.patch.object(sistema, "fork", return_value=fork), mock.patch.object(sistema, "go_background"), \
                mock.patch.object(cli.sys, "stdin", io.StringIO(stdin)), mock.patch("sys.stdout", out), \
                mock.patch.object(cli, "install_spotify") as install, \
                mock.patch.object(spotify_cuenta, "login", return_value=("ana@ejemplo.com", "premium")) as login, \
                mock.patch.object(cli.os, "_exit", side_effect=leave):
            try:
                cli.connect_command(self.early(segundo_plano=True), {})
            except (SystemExit, Exited) as exc:
                code = exc.code if isinstance(exc, SystemExit) else exc.args[0]
        return code, out.getvalue(), stored, states, install, login

    def test_the_window_hands_the_app_over_stdin_and_the_child_signs_in(self):
        app = '{"client_id": "abc123", "client_secret": "def456"}'
        code, out, stored, states, _, _ = self.background(app)
        self.assertEqual((code, json.loads(out)), (0, {"ok": True, "started": True}))
        # El hijo de Windows es otro proceso: la app lo espera en el llavero, no en su entorno.
        self.assertIn("def456", stored[(spotify_cuenta.KEYRING_SERVICE, spotify_cuenta.KEYRING_APP)])
        self.assertEqual(states, [("spotify", {"estado": "en curso"})])
        code, _, stored, states, install, login = self.background(app, fork=0)
        self.assertEqual(code, 0)
        install.assert_called_once_with()
        login.assert_called_once_with("abc123", "def456")
        self.assertNotIn((spotify_cuenta.KEYRING_SERVICE, spotify_cuenta.KEYRING_APP), stored)   # se borra al usarla
        self.assertEqual(states[-1], ("spotify", {"estado": "conectado", "cuenta": "ana@ejemplo.com",
                                                  "producto": "premium"}))
        self.assertEqual(config.resolve(self.path, {})[0]["catalog"], ["spotify"])

    def test_only_the_window_hands_over_an_app_and_it_must_look_right(self):
        app = '{"client_id": "abc123", "client_secret": "def456"}'
        code, out, stored, states, _, _ = self.background(app, panel=False)
        self.assertEqual((code, json.loads(out)["ok"], stored, states), (1, False, {}, []))
        code, out, stored, _, _, _ = self.background('{"client_id": "abc 123", "client_secret": "x"}')
        self.assertEqual((code, stored), (1, {}))
        self.assertIn("letras y números", json.loads(out)["error"])

    def test_disconnect_can_remove_what_was_installed(self):
        cli.set_active(self.path, config.resolve(self.path, {})[0], "spotify", True)
        with mock.patch.object(spotify_cuenta, "logout", return_value=True), \
                mock.patch.object(instalar, "remove") as remove, mock.patch.object(cli, "echo") as echo, \
                self.assertRaises(SystemExit):
            cli.connect_command(self.early(conectar=None, desconectar="spotify", borrar=True), {})
        remove.assert_called_once_with(catalogo.SPOTIFY)
        self.assertIn(spotify_cuenta.APPS, echo.call_args[0][0])
        self.assertEqual(config.resolve(self.path, {})[0]["catalog"], [])


if __name__ == "__main__":
    unittest.main()
