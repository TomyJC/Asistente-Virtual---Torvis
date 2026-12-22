"""El robot es de Torvis: robot.json es el contrato para cualquier interfaz."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from torvis import service

ROBOT = Path(service.robot_source())
SPEC = json.loads((ROBOT / "robot.json").read_text(encoding="utf-8"))
PLUGIN = Path(service.plugin_source())


class RobotSpecTests(unittest.TestCase):
    def test_every_frame_exists_in_both_sets(self):
        for kind in ("cabeza", "cuerpo"):
            for frame in SPEC["frames"]:
                self.assertTrue((ROBOT / kind / f"torvis-{frame}.png").exists(), f"{kind}/{frame}")

    def test_loops_only_use_declared_frames(self):
        for state, rule in SPEC["states"].items():
            self.assertTrue(rule["loop"], state)
            for frame, ms in rule["loop"]:
                self.assertIn(frame, SPEC["frames"], state)
                self.assertGreaterEqual(ms, 0, state)
            # una secuencia con varios fotogramas necesita tiempos; una fija, no
            if len(rule["loop"]) > 1:
                self.assertTrue(all(ms >= 100 for _, ms in rule["loop"]), state)

    def test_noctalia_carries_the_generated_table(self):
        table = service.robot_lua()
        for script in ("widget.luau", "panel.luau", "compact.luau"):
            self.assertIn(table, (PLUGIN / script).read_text(encoding="utf-8"), script)

    def test_every_state_of_the_plugin_has_its_animation(self):
        looks = (PLUGIN / "widget.luau").read_text(encoding="utf-8").split("local LOOKS =", 1)[1].split("local function current", 1)[0]
        anims = dict(re.findall(r'(\w+) = \{[^}]*anim = "(\w+)"', looks))
        self.assertEqual(set(anims), set(SPEC["states"]))
        self.assertEqual(set(anims.values()), set(SPEC["states"]))

    def test_the_states_torvis_publishes_are_covered(self):
        source = "".join((ROBOT.parent / f).read_text(encoding="utf-8") for f in ("app.py", "events.py"))
        published = set(re.findall(r'set_state\("(\w+)"\)', source))
        self.assertLessEqual(published, set(SPEC["states"]))

    def test_installing_the_plugin_copies_the_robot(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = service.install_noctalia(Path(temp) / "torvis", python="/usr/bin/python3")
            for kind in ("cabeza", "cuerpo"):
                for frame in SPEC["frames"]:
                    self.assertTrue((dest / "assets" / kind / f"torvis-{frame}.png").exists(), frame)
            self.assertTrue((dest / "assets" / "robot.json").exists())


if __name__ == "__main__":
    unittest.main()
