"""Micrófono sin eco: se crea si se puede, se usa, y si falla Torvis sigue."""
import re
import unittest
from unittest.mock import patch

from torvis import eco


def node(name, **extra):
    node_id = extra.pop("id", 1)
    return {"type": "PipeWire:Interface:Node", "id": node_id, "info": {"props": {"node.name": name, **extra}}}


class EchoCancelTests(unittest.TestCase):
    def test_without_pipewire_it_falls_back(self):
        printed = []
        # El aviso es de Linux (PipeWire): se mira como Linux; en Windows no se dice nada.
        with patch("torvis.eco.available", return_value=False), patch.object(eco.sistema, "WINDOWS", False):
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
        text = eco.CONFIG.read_text("utf-8")
        self.assertIn("libpipewire-module-echo-cancel", text)
        self.assertIn(f'node.name        = "{eco.NODE}"', text)
        self.assertIn("priority.session = 100", text)   # nunca el predeterminado de otras apps

    def test_it_only_removes_the_echo(self):
        """Suprimir el ruido o los graves deforma la voz: Whisper falla el doble."""
        values = dict(re.findall(r"^\s*webrtc\.(\w+)\s*=\s*(\w+)", eco.CONFIG.read_text("utf-8"), re.M))
        for name in ("noise_suppression", "high_pass_filter", "gain_control"):
            self.assertEqual(values[name], "false", name)


class SourceTests(unittest.TestCase):
    """Qué micrófono real alimenta al filtro: el panel lo muestra."""

    @staticmethod
    def link(output, input_):
        return {"type": "PipeWire:Interface:Link", "id": 99,
                "info": {"output-node-id": output, "input-node-id": input_}}

    def test_the_microphone_linked_to_the_filter_is_named(self):
        dump = [node("alsa_input.usb-mic", id=5, **{"node.description": "Micrófono USB"}),
                node(eco.CAPTURE, id=7), self.link(5, 7)]
        self.assertEqual(eco.EchoCancel().source(dump), "Micrófono USB")

    def test_garbage_bytes_in_the_name_are_removed(self):
        dump = [node("alsa_input.usb-mic", id=5, **{"node.description": "\u00ff\u00ff\u00ffeiren Mini Mono"}),
                node(eco.CAPTURE, id=7), self.link(5, 7)]
        self.assertEqual(eco.EchoCancel().source(dump), "eiren Mini Mono")
        self.assertIsNone(eco.clean_name("\u00ff\u00ff"))

    def test_without_a_link_there_is_no_microphone(self):
        dump = [node("alsa_input.usb-mic", id=5), node(eco.CAPTURE, id=7)]
        self.assertIsNone(eco.EchoCancel().source(dump))

    def test_links_to_other_nodes_are_ignored(self):
        dump = [node("alsa_input.usb-mic", id=5, **{"node.description": "Micrófono USB"}),
                node("zoom", id=8), node(eco.CAPTURE, id=7), self.link(5, 8)]
        self.assertIsNone(eco.EchoCancel().source(dump))


if __name__ == "__main__":
    unittest.main()


class EchoWindowsTests(unittest.TestCase):
    def test_windows_has_no_pipewire_warning(self):
        said = []
        with patch("torvis.eco.available", return_value=False), patch.object(eco.sistema, "WINDOWS", True):
            self.assertFalse(eco.EchoCancel(out=said.append).start())
        self.assertEqual(said, [])
