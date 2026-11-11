"""Micrófono sin eco: se crea si se puede, se usa, y si falla Torvis sigue."""
import unittest
from unittest.mock import patch

from torvis import eco


def node(name, **extra):
    node_id = extra.pop("id", 1)
    return {"type": "PipeWire:Interface:Node", "id": node_id, "info": {"props": {"node.name": name, **extra}}}


class EchoCancelTests(unittest.TestCase):
    def test_without_pipewire_it_falls_back(self):
        printed = []
        with patch("torvis.eco.available", return_value=False):
            self.assertFalse(eco.EchoCancel(out=printed.append).start())
        self.assertIn("micrófono tal cual", printed[0])

    def test_an_existing_node_is_reused(self):
        with patch("torvis.eco.available", return_value=True), \
                patch("torvis.eco.pw_dump", return_value=[node(eco.NODE)]), \
                patch("torvis.eco.subprocess.Popen") as popen:
            self.assertTrue(eco.EchoCancel().start())
        popen.assert_not_called()

    def test_a_filter_that_dies_is_reported(self):
        printed = []
        with patch("torvis.eco.available", return_value=True), \
                patch("torvis.eco.pw_dump", return_value=[]), \
                patch("torvis.eco.subprocess.Popen") as popen:
            popen.return_value.poll.return_value = 1
            self.assertFalse(eco.EchoCancel(out=printed.append, wait=0.5).start())
        self.assertIn("no pude crear", printed[0])

    def test_attach_moves_only_our_input_streams(self):
        dump = [node(eco.NODE, id=5),
                node("ALSA plug-in", id=7, **{"application.process.id": 42, "media.class": "Stream/Input/Audio"}),
                node("ALSA plug-in", id=8, **{"application.process.id": 42, "media.class": "Stream/Output/Audio"}),
                node("Discord", id=9, **{"application.process.id": 99, "media.class": "Stream/Input/Audio"})]
        with patch("torvis.eco.pw_dump", return_value=dump), patch("torvis.eco.subprocess.run") as run:
            run.return_value.returncode = 0
            self.assertTrue(eco.EchoCancel().attach(pid=42))
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [["pw-metadata", "7", "target.object", eco.NODE]])

    def test_the_config_ships_with_the_package(self):
        text = eco.CONFIG.read_text()
        self.assertIn("libpipewire-module-echo-cancel", text)
        self.assertIn(f'node.name        = "{eco.NODE}"', text)
        self.assertIn("priority.session = 100", text)   # nunca el predeterminado de otras apps


if __name__ == "__main__":
    unittest.main()
