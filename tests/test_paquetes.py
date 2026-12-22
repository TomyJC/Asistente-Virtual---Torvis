"""Los paquetes de pacman y apt: qué llevan y cómo se preparan por usuario."""
import importlib.util
import io
import os
import subprocess
import sys as _sys
import tarfile
import tempfile
import unittest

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
