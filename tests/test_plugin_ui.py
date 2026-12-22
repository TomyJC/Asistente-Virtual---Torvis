"""Interacciones del panel real con UI y bus simulados, sin abrir procesos."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torvis import config

PLUGIN = Path(__file__).resolve().parents[1] / "src" / "torvis" / "noctalia_plugin"


def lua_value(value):
    """Serializa los valores públicos usados por el panel, sin dependencias."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "{" + ",".join(lua_value(v) for v in value) + "}"
    if isinstance(value, dict):
        return "{" + ",".join(f"[{lua_value(k)}]={lua_value(v)}" for k, v in value.items()) + "}"
    return str(value)


class PanelInteractionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("lua"), "Requiere Lua para simular el servicio")
    def test_service_discovery_preview_and_retries(self):
        result = subprocess.run(
            ["lua", str(Path(__file__).parent / "fixtures" / "plugin_service.lua"), str(PLUGIN)],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("lua"), "Requiere Lua para simular el panel")
    def test_navigation_settings_approval_history_and_widget(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {"HOME": directory, "XDG_CONFIG_HOME": directory}):
            # Sin leer el llavero real: el catálogo sale sin sesión.
            with patch("torvis.catalogo_estado.session", return_value={"connected": False}):
                values = config.public_values(Path(directory) / "config.toml")
            fixture = Path(directory) / "config.lua"
            fixture.write_text("return {" + ",".join(
                f"[{lua_value(key)}]={lua_value(value)}" for key, value in values.items()
            ) + "}")
            result = subprocess.run(
                ["lua", str(Path(__file__).parent / "fixtures" / "plugin_ui.lua"), str(PLUGIN), str(fixture)],
                capture_output=True, text=True, timeout=15,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        # También comprueba las claves construidas durante las interacciones.
        for lang in ("es", "en"):
            translations = json.loads((PLUGIN / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(result.stdout.splitlines()) - set(translations), set(), lang)

    def test_panel_and_widget_agree_on_state(self):
        sources = [(PLUGIN / file).read_text(encoding="utf-8") for file in ("panel.luau", "widget.luau", "compact.luau")]
        looks = [text.split("local LOOKS =", 1)[1].split("local function current", 1)[0] for text in sources]
        current = [text.split("local function current()", 1)[1].split("\nend", 1)[0] for text in sources]
        self.assertEqual(looks[0], looks[1])
        self.assertEqual(current[0], current[1])
        self.assertEqual(looks[0], looks[2])
        self.assertEqual(current[0], current[2])
