"""Los paquetes de pacman, apt y Windows: qué llevan y cómo se preparan por usuario."""
import hashlib
import importlib.util
import io
import os
import re
import subprocess
import sys as _sys
import tarfile
import tempfile
import unittest
import zipfile

if _sys.platform == "win32":
    raise unittest.SkipTest("Solo Linux: paquetes pacman y apt")
from pathlib import Path
from unittest.mock import patch

from torvis import service

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("paquetes", ROOT / "scripts" / "paquetes.py")
paquetes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paquetes)


def members(data):
    """Los archivos de un .deb."""
    found, at = {}, 8
    while at < len(data):
        head = data[at:at + 60].decode()
        size = int(head[48:58])
        found[head[:16].strip()] = data[at + 60:at + 60 + size]
        at += 60 + size + size % 2
    return found


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = paquetes.contents()

    def test_only_what_is_in_git(self):
        names = set(self.files)
        for name in ("usr/bin/torvis", "usr/share/torvis/instalar.sh", "usr/share/torvis/uv.lock",
                     "usr/share/torvis/src/torvis/cli.py", "usr/share/torvis/.paquete"):
            self.assertIn(name, names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".onnx", "AGENTS.md"))])
        self.assertEqual(self.files["usr/share/torvis/instalar.sh"][1], 0o755)

    def test_the_deb_is_well_formed_and_owned_by_root(self):
        with tempfile.TemporaryDirectory() as folder:
            path = paquetes.deb(self.files, "9.9", Path(folder))
            self.assertEqual(path.name, "torvis_9.9_all.deb")
            parts = members(path.read_bytes())
        self.assertEqual(list(parts), ["debian-binary", "control.tar.xz", "data.tar.xz"])
        with tarfile.open(fileobj=io.BytesIO(parts["control.tar.xz"])) as tar:
            self.assertIn("Version: 9.9\n", tar.extractfile("./control").read().decode())
            self.assertEqual(tar.getmember("./postinst").mode, 0o755)
        with tarfile.open(fileobj=io.BytesIO(parts["data.tar.xz"])) as tar:
            self.assertEqual({(m.uid, m.gid, m.uname) for m in tar}, {(0, 0, "root")})
            self.assertEqual(tar.getmember("./usr/bin/torvis").mode, 0o755)


    def test_a_beta_goes_before_its_final_version(self):
        self.assertIn(b"Version: 2.2.0~beta.1\n", paquetes.control({}, "2.2.0-beta.1")["control"][0])


class WebInstallerTests(unittest.TestCase):
    """curl … | sh: descarga, comprueba la suma y sigue con el instalador de siempre."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.web, self.bin, self.log = self.root / "web", self.root / "bin", self.root / "log"
        self.web.mkdir()
        self.bin.mkdir()
        for name in ("sh", "uname", "id", "mktemp", "chmod", "rm", "sha256sum", "cut", "tar", "gzip", "mkdir", "curl"):
            (self.bin / name).symlink_to(paquetes.shutil.which(name))
        self.program("instalar", "instalador")
        installer = (self.bin / "instalar").read_bytes(), 0o755
        (self.bin / "instalar").unlink()

        def package(name):
            def make(_files, number, folder):
                (folder / f"{name}-{number}").write_text(name)
                return folder / f"{name}-{number}"
            return make
        self.script = paquetes.web({f"{paquetes.PROGRAM}/instalar.sh": installer,
                                    f"{paquetes.PROGRAM}/src/nuevo.py": (b"", 0o644),
                                    f"{paquetes.PROGRAM}/.paquete": (b"x", 0o644)}, "9.9", self.web,
                                   (package("pacman"), package("deb"), paquetes.code))

    def program(self, name, says=None):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{says or name} $*" >> {self.log}\n')
        path.chmod(0o755)

    def run_script(self, *args):
        env = {"PATH": str(self.bin), "HOME": str(self.root), "TORVIS_DESCARGAS": self.web.as_uri()}
        done = subprocess.run([str(self.bin / "sh"), "-s", "--", *args], input=self.script.read_bytes(), env=env,
                              capture_output=True, timeout=20, start_new_session=True)
        return done, self.log.read_text().splitlines() if self.log.exists() else []

    def test_nothing_is_left_to_fill_in(self):
        self.assertNotRegex(self.script.read_text(), r"@[A-Z_]+@")

    def test_with_a_package_it_installs_the_package(self):
        self.program("torvis")
        for tool, order in (("apt-get", "sudo apt-get install -y"), ("pacman", "sudo pacman -U --noconfirm")):
            self.program(tool)
            self.program("sudo")
            done, log = self.run_script("--si")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(order, log[-2])
            self.assertEqual(log[-1], "torvis --instalar --si")

    def test_without_one_it_uses_the_code_and_replaces_the_old(self):
        folder = self.root / ".local/share/torvis-programa"
        (folder / "src").mkdir(parents=True)
        (folder / "src" / "viejo.py").touch()
        (folder / ".venv").mkdir()
        done, log = self.run_script("--si")
        self.assertEqual((done.returncode, log), (0, ["instalador --si"]), done.stderr)
        self.assertEqual([p.name for p in (folder / "src").iterdir()], ["nuevo.py"])
        self.assertTrue((folder / ".venv").exists())
        self.assertFalse((folder / ".paquete").exists(), "no es un paquete: se ejecuta desde ahí")

    def test_something_else_is_never_installed(self):
        self.program("sudo")
        self.program("apt-get")
        (self.web / "deb-9.9").write_text("otra cosa")
        done, log = self.run_script()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("no es el esperado", done.stderr.decode())
        self.assertEqual(log, [])

    def test_a_download_cut_short_does_nothing(self):
        text = self.script.read_bytes()
        self.script.write_bytes(text[:text.rindex(b"principal")])
        self.assertEqual(self.run_script()[1], [])


class WindowsInstallerTests(unittest.TestCase):
    """Torvis-….exe: qué lleva y qué promete. Crearlo de verdad necesita makensis."""

    @classmethod
    def setUpClass(cls):
        cls.script = (paquetes.PARTS / "torvis.nsi").read_text("utf-8")

    def test_it_carries_the_program_and_nothing_local(self):
        names = set(paquetes.windows_files())
        for name in ("src/torvis/cli.py", "uv.lock", "pyproject.toml", "README.md", "LICENSE"):
            self.assertIn(name, names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".onnx", "AGENTS.md", ".sh"))])

    def test_it_installs_the_same_parts_as_the_script(self):
        extras = re.findall(r'"--extra", "(\w+)"', (ROOT / "instalar.ps1").read_text("utf-8-sig"))
        self.assertEqual(set(extras) - {"cuda"}, set(paquetes.WINDOWS_PARTS))

    def test_a_different_uv_is_never_packed(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(SystemExit):
            paquetes.windows_uv(Path(folder), fetch=lambda *_, **__: io.BytesIO(b"otro"))
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as file:
            file.writestr("uv.exe", b"uv")
        good, calls = zipped.getvalue(), []

        def fetch(*_, **__):
            calls.append(1)
            return io.BytesIO(good)
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(paquetes, "UV_SHA256", hashlib.sha256(good).hexdigest()):
            self.assertEqual([paquetes.windows_uv(Path(folder), fetch) for _ in range(2)], [b"uv", b"uv"])
        self.assertEqual(len(calls), 1, "la segunda vez usa el que ya bajó")

    def test_every_value_reaches_the_script(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(paquetes, "find_nsis", return_value="makensis"), \
                patch.object(paquetes, "windows_uv", return_value=b"uv"), \
                patch.object(paquetes.subprocess, "run") as run, \
                patch.object(paquetes, "windows_files", return_value={"src/torvis/cli.py": b""}):
            path = paquetes.exe({}, "9.9.9", Path(folder))
        self.assertEqual(path.name, "Torvis-9.9.9.exe")
        given = {arg[2:].split("=")[0] for arg in run.call_args.args[0] if arg.startswith("-D")}
        own = set(re.findall(r"!define (\w+)", self.script))
        used = {name for name in re.findall(r"\$\{([A-Z]+)\}", self.script)}
        self.assertEqual(used - own - {"LANG"}, given)

    def test_each_text_is_in_both_languages(self):
        texts = re.findall(r"LangString (\w+) \$\{LANG_(\w+)\}", self.script)
        self.assertEqual({n for n, lang in texts if lang == "SPANISH"}, {n for n, lang in texts if lang == "ENGLISH"})

    def test_it_only_deletes_its_own_folders(self):
        """Lo que alguien guarde en la carpeta de Torvis no se borra con él."""
        deleted = set(re.findall(r'RMDir /r "([^"]+)"', self.script))
        self.assertEqual(deleted, {rf"$INSTDIR\{name}" for name in ("programa", "entorno", "python", "cache")})

    def test_the_percentage_never_goes_back_and_ends_at_100(self):
        """Cada paso largo mueve la barra y cuenta entero al acabar; el 100 % solo sale al final."""
        advance = self.script[self.script.index("Function Avanza"):].split("FunctionEnd")[0]
        self.assertIn("${If} $1 > $Puesto", advance)
        self.assertIn("StrCpy $1 990", advance)
        install = self.script[self.script.index("; --- Instalar ---"):self.script.index("; --- Quitar ---")]
        self.assertEqual(install.count("!insertmacro Ejecuta "), 4)
        self.assertEqual(install.count("Call Cumplido"), 4)
        self.assertNotIn("nsExec", install)
        self.assertLess(install.rindex("Call Cumplido"), install.index("StrCpy $Puesto 1000"))

    def test_it_closes_only_torvis_and_with_the_64_bit_powershell(self):
        close = self.script[self.script.index("!macro Cierra"):].split("!macroend")[0]
        self.assertIn(r"$WINDIR\Sysnative\WindowsPowerShell", close)
        self.assertIn(r"'entorno\'", close)
        self.assertIn(r"'python\'", close)
        self.assertNotIn("taskkill", close)


class PerUserTests(unittest.TestCase):
    """instalar.sh dentro de un paquete, con uv y systemd de mentira."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.program, self.log = self.root / "programa", self.root / "log"
        self.env_dir = self.root / "datos/torvis/entorno"
        self.program.mkdir()
        for name in ("instalar.sh", "pyproject.toml"):
            (self.program / name).write_bytes((ROOT / name).read_bytes())
        (self.program / ".paquete").write_text("1.0-aaa\n", encoding="utf-8")
        fakes = self.root / "bin"
        fakes.mkdir()
        bodies = {"uv": f'echo "uv $UV_PROJECT_ENVIRONMENT $*" >> {self.log}; [ ! -f {self.root}/sinred ] || exit 1\n'
                        f'mkdir -p {self.env_dir}/bin; printf "#!/bin/sh\\necho python \\$* >> {self.log}\\n" '
                        f'> {self.env_dir}/bin/python; chmod +x {self.env_dir}/bin/python',
                  "systemctl": "", "id": "echo 1000", "noctalia": "", "pacman": "",
                  "uname": '[ "$1" = -s ] && echo Linux || echo x86_64'}
        for name, body in bodies.items():
            (fakes / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
            (fakes / name).chmod(0o755)
        for tool in ("sh", "dirname", "tr", "cat", "grep", "mktemp", "rm", "sed", "mkdir", "chmod"):
            (fakes / tool).symlink_to(Path("/usr/bin") / tool)
        self.env = {"PATH": str(fakes), "HOME": temp.name, "XDG_DATA_HOME": str(self.root / "datos"),
                    "XDG_CURRENT_DESKTOP": "niri"}

    def script(self, *args):
        self.log.write_text("", encoding="utf-8")
        done = subprocess.run(["/bin/sh", str(self.program / "instalar.sh"), *args], capture_output=True, text=True,
                              env=self.env, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.log.read_text("utf-8").splitlines()

    @unittest.skipUnless(Path("/run/systemd/system").is_dir(), "Requiere systemd")
    def test_the_environment_belongs_to_the_user_and_follows_the_package(self):
        log = self.script("--si", "--con", "moodle")
        self.assertIn(f"uv {self.env_dir} sync --no-dev --frozen --no-editable", log[0])
        self.assertIn("--extra moodle", log[0])
        self.assertEqual(log[1], "python -m torvis --instalar")
        self.assertFalse((self.program / ".venv").exists())
        self.assertEqual(self.script("--poner-al-dia"), [])
        (self.program / ".paquete").write_text("1.1-bbb\n", encoding="utf-8")
        (self.root / "sinred").touch()
        self.assertEqual(len(self.script("--poner-al-dia")), 1)     # sin red arranca con lo anterior…
        (self.root / "sinred").unlink()
        self.assertIn("--extra moodle", self.script("--poner-al-dia")[0])   # …y lo reintenta
        self.assertEqual(self.script("--poner-al-dia"), [])
        self.assertEqual(self.script("--desinstalar"), ["python -m torvis --desinstalar"])
        self.assertFalse(self.env_dir.exists())

    def test_an_unknown_part_is_refused(self):
        for name in ("inventada", "", "a b"):
            done = subprocess.run(["/bin/sh", str(self.program / "instalar.sh"), "--con", name], capture_output=True,
                                  env=self.env, timeout=20)
            self.assertNotEqual(done.returncode, 0)

    def test_the_service_checks_the_package_only_if_it_comes_from_one(self):
        self.assertNotIn("ExecStartPre", service.unit_text())
        self.assertIn("uv sync", service.extra_command("moodle"))
        with patch.dict(os.environ, self.env), patch.object(service.sys, "prefix", str(self.env_dir)):
            self.assertIn("ExecStartPre=/usr/bin/torvis --poner-al-dia\n", service.unit_text())
            self.assertEqual(service.extra_command("moodle"), "torvis --instalar --con moodle")


if __name__ == "__main__":
    unittest.main()
