"""El robot es de Torvis: robot.json es el contrato para cualquier interfaz."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from torvis import service

ROBOT = Path(service.robot_source())
SPEC = json.loads((ROBOT / "robot.json").read_text())
WIDGET = (Path(service.plugin_source()) / "widget.luau").read_text()


def widget_looks():
    """La tabla LOOKS del widget de Noctalia, como diccionario."""
    table = WIDGET.split("local LOOKS =", 1)[1].split("local function current", 1)[0]
    looks = {}
    for state, body in re.findall(r"(\w+) = \{([^}]*)\}", table):
        looks[state] = {k: (v == "true" if v in ("true", "false") else v.strip('"'))
                        for k, v in re.findall(r'(\w+) = ("[^"]*"|true|false)', body)}
    return looks


class RobotSpecTests(unittest.TestCase):
    def test_every_face_has_its_image(self):
        for face in SPEC["faces"]:
            self.assertTrue((ROBOT / f"torvis-{face}.png").exists(), face)

    def test_noctalia_follows_the_contract(self):
        looks = widget_looks()
        self.assertEqual(set(looks), set(SPEC["states"]))
        for state, rule in SPEC["states"].items():
            look = looks[state]
            self.assertEqual(look.get("face"), rule["face"], state)
            self.assertEqual(look.get("motion"), rule["motion"], state)
            self.assertEqual(look.get("ring"), rule.get("ring"), state)
            self.assertEqual(look.get("blink", False), rule.get("blink", False), state)

    def test_faces_and_motions_are_declared(self):
        for state, rule in SPEC["states"].items():
            self.assertIn(rule["face"], SPEC["faces"] + ["talk"], state)
            self.assertIn(rule["motion"], SPEC["motions"], state)

    def test_the_states_torvis_publishes_are_covered(self):
        source = "".join((ROBOT.parent / f).read_text() for f in ("app.py", "events.py"))
        published = set(re.findall(r'set_state\("(\w+)"\)', source))
        self.assertLessEqual(published, set(SPEC["states"]))

    def test_installing_the_plugin_copies_the_robot(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = service.install_noctalia(Path(temp) / "torvis", python="/usr/bin/python3")
            for face in SPEC["faces"]:
                self.assertTrue((dest / "assets" / f"torvis-{face}.png").exists(), face)
            self.assertTrue((dest / "assets" / "robot.json").exists())


if __name__ == "__main__":
    unittest.main()
