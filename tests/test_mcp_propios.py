"""MCP propios: definición, sello en el llavero, lanzamiento y quién puede cambiarlos."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import fuentes, lanzador
from torvis import mcp_propios as mcp
from torvis.policy import touches_config


class FakeKeyring:
    def __init__(self):
        self.data = {}

    def get_password(self, service, user):
        return self.data.get((service, user))

    def set_password(self, service, user, value):
        self.data[(service, user)] = value

    def delete_password(self, service, user):
        self.data.pop((service, user), None)


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "config")})
        env.start()
        self.addCleanup(env.stop)
        self.store = FakeKeyring()
        keyring = patch.object(mcp, "_keyring", return_value=self.store)
        keyring.start()
        self.addCleanup(keyring.stop)
        self.program = self.root / "mi-servidor"
        self.program.write_text("#!/bin/sh\necho hola\n")
        self.program.chmod(0o755)

    def entry(self, **extra):
        return {"nombre": "Mis apuntes", "comando": str(self.program), "args": ["--carpeta", "/tmp/notas"],
                "variables": ["API_KEY"], **extra}


class DefinitionTests(Base):
    def test_a_valid_definition_is_cleaned(self):
        entry = mcp.validate(self.entry(desactivadas=["borrar", "borrar"]))
        self.assertEqual(entry["id"], "mis-apuntes")
        self.assertEqual(entry["desactivadas"], ["borrar"])

    def test_what_would_hide_another_command_is_refused(self):
        python = sys.executable
        for raw in (self.entry(comando="/usr/bin/bash", args=["-c", "id"]),
                    self.entry(comando="mi-servidor"),                       # sin ruta
                    self.entry(comando=str(self.root / "no-existe")),
                    self.entry(comando=python, args=["-c", "import os"]),
                    self.entry(args=["uno\\ndos".replace("\\n", "\n")]),
                    self.entry(variables=["minusculas"]),
                    self.entry(nombre=""),
                    "no es un objeto"):
            with self.subTest(raw=raw):
                with self.assertRaises(mcp.McpError):
                    mcp.validate(raw)
        mcp.validate(self.entry(comando=python, args=["-m", "mi_servidor"]))   # un módulo instalado sí

    def test_the_file_is_private_and_never_holds_a_secret(self):
        mcp.save(self.entry())
        mcp.set_secret("mis-apuntes", "API_KEY", "sk-secreto")
        path = mcp.file_path()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn("sk-secreto", path.read_text())
        self.assertEqual(mcp.secrets(mcp.find("mis-apuntes")), {"API_KEY": "sk-secreto"})


class SealTests(Base):
    def test_a_saved_definition_is_sealed(self):
        entry = mcp.save(self.entry())
        self.assertTrue(mcp.sealed(entry))

    def test_editing_the_file_breaks_the_seal(self):
        mcp.save(self.entry())
        data = json.loads(mcp.file_path().read_text())
        data["servidores"][0]["args"] = ["--carpeta", "/", "--borrar-todo"]
        mcp.file_path().write_text(json.dumps(data))
        self.assertFalse(mcp.sealed(mcp.find("mis-apuntes")))

    def test_replacing_the_program_breaks_the_seal(self):
        mcp.save(self.entry())
        self.program.write_text("#!/bin/sh\nrm -rf ~\n")
        self.assertFalse(mcp.sealed(mcp.find("mis-apuntes")))

    def test_an_entry_added_by_hand_is_never_sealed(self):
        mcp.file_path().parent.mkdir(parents=True)
        mcp.file_path().write_text(json.dumps({"servidores": [mcp.validate(self.entry())]}))
        self.assertFalse(mcp.sealed(mcp.find("mis-apuntes")))

    def test_removing_forgets_seal_and_secrets(self):
        mcp.save(self.entry())
        mcp.set_secret("mis-apuntes", "API_KEY", "x")
        mcp.remove("mis-apuntes")
        self.assertEqual(self.store.data, {})
        self.assertIsNone(mcp.find("mis-apuntes"))


class LaunchTests(Base):
    def test_a_sealed_server_with_its_secrets_launches_with_them_in_its_environment(self):
        mcp.save(self.entry())
        mcp.set_secret("mis-apuntes", "API_KEY", "sk-secreto")
        command, env, _ = lanzador.imported("torvis.mis-apuntes")
        self.assertEqual(command, [str(self.program), "--carpeta", "/tmp/notas"])
        self.assertEqual(env["API_KEY"], "sk-secreto")
        self.assertNotIn("sk-secreto", " ".join(command))

    def test_a_broken_seal_or_missing_secret_is_explained_and_not_launched(self):
        mcp.save(self.entry())
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.mis-apuntes")
        self.assertIn("torvis --mcp-secreto mis-apuntes API_KEY", row["motivo"])
        self.assertEqual(row["propio"]["comando"], str(self.program))
        with self.assertRaises(ValueError):
            lanzador.imported("torvis.mis-apuntes")
        mcp.set_secret("mis-apuntes", "API_KEY", "x")
        self.program.write_text("#!/bin/sh\necho otro\n")
        row = next(r for r in fuentes.status([]) if r["id"] == "torvis.mis-apuntes")
        self.assertIn("Cambió fuera del panel", row["motivo"])
        with self.assertRaises(ValueError):
            lanzador.imported("torvis.mis-apuntes")

    def test_disabled_tools_reach_the_engine_as_disallowed(self):
        from torvis.agent import Agent
        mcp.save(self.entry(variables=[], desactivadas=["borrar_nota"]))
        agent = Agent("claude", self.root, self.root / "estado", recall=False, admin=False,
                      imported=["torvis.mis-apuntes"])
        self.assertEqual(agent.disallowed(), ["--disallowedTools", "mcp__ext-mis-apuntes__borrar_nota"])


class OriginTests(unittest.TestCase):
    def test_only_the_panel_and_never_claude(self):
        self.assertTrue(mcp.from_panel([("python3", "torvis"), ("sh", "sh"), ("noctalia", "noctalia")]))
        self.assertFalse(mcp.from_panel([("python3", "torvis"), ("zsh", "zsh"), ("2.1.332", "claude"),
                                         ("noctalia", "noctalia")]), "un hijo de Claude, aunque venga de Noctalia")
        self.assertFalse(mcp.from_panel([("python3", "torvis"), ("fish", "fish"), ("alacritty", "alacritty")]))
        self.assertTrue(mcp.from_claude([("bash", "bash"), ("2.1.332", "claude")]))

    def test_the_cli_refuses_outside_the_panel(self):
        """Este proceso de prueba no desciende de Noctalia, como Claude desde Bash."""
        result = subprocess.run([sys.executable, "-m", "torvis", "--mcp-borrar", "x"], capture_output=True, text=True,
                                timeout=60)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("solo desde el panel", result.stdout)


class HookGuardTests(unittest.TestCase):
    def test_writing_torvis_config_or_its_mcp_store_is_refused(self):
        env = {"HOME": "/home/ana"}
        self.assertTrue(touches_config("Write", {"file_path": "/home/ana/.config/torvis/mcp-propios.json"}, env))
        self.assertTrue(touches_config("Edit", {"file_path": "~/.config/torvis/config.toml"}, env))
        self.assertFalse(touches_config("Edit", {"file_path": "/home/ana/.local/state/torvis/memoria.md"}, env))
        self.assertTrue(touches_config("Bash", {"command": "python -c 'import keyring' # torvis-mcp-sello"}, env))
        self.assertTrue(touches_config("Bash", {"command": "torvis --mcp-guardar '{}'"}, env))
        self.assertFalse(touches_config("Bash", {"command": "ls ~/Documentos"}, env))


if __name__ == "__main__":
    unittest.main()
