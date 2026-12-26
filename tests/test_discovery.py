"""Detección local sin abrir aplicaciones, capturar audio ni acceder a la red."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from torvis import discovery, sistema


class BrowserDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.user = self.root / "user"
        self.system = self.root / "system"
        paths = patch.object(discovery, "application_dirs", return_value=[self.user, self.system])
        paths.start()
        self.addCleanup(paths.stop)
        command = patch.object(discovery.shutil, "which", side_effect=lambda x: None if x == "missing" else "/bin/" + x)
        command.start()
        self.addCleanup(command.stop)
        self.run = patch.object(discovery.subprocess, "run", return_value=SimpleNamespace(
            returncode=0, stdout="rare.desktop\n")).start()
        self.addCleanup(patch.stopall)

    def entry(self, root, name, extra="", label="Explorador"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"[Desktop Entry]\nType=Application\nName={label}\n"
                        "MimeType=x-scheme-handler/https;\nExec=do-not-run %U\n" + extra)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_uncommon_and_flatpak_entries_are_listed_without_executing_them(self):
        self.entry(self.system, "rare.desktop", label="Navegador poco común")
        self.entry(self.system, "org.example.Browser.desktop", "Exec=flatpak run org.example.Browser %U\n")
        data = discovery.linux_browsers()
        self.assertEqual({item["value"] for item in data["items"]}, {"rare.desktop", "org.example.Browser.desktop"})
        self.assertTrue(next(item for item in data["items"] if item["value"] == "rare.desktop")["default"])
        self.assertEqual(self.run.call_count, 1)
        self.assertEqual(self.run.call_args.args[0], ["xdg-settings", "get", "default-web-browser"])
        self.assertEqual(self.run.call_args.kwargs["timeout"], 2)

    def test_hidden_override_masks_system_entry(self):
        self.entry(self.system, "rare.desktop")
        self.entry(self.user, "rare.desktop", "Hidden=true\n")
        self.assertEqual(discovery.linux_browsers()["items"], [])

    def test_invalid_missing_and_nonbrowser_entries_are_skipped(self):
        self.entry(self.system, "missing.desktop", "TryExec=missing\n")
        self.entry(self.system, "hidden.desktop", "NoDisplay=true\n")
        self.entry(self.system, "editor.desktop", "MimeType=text/plain;\n")
        self.entry(self.system, "bad.desktop", label="Bad\nName[en]=x")
        (self.system / "bad.desktop").write_text("not a desktop entry", encoding="utf-8")
        self.assertEqual(discovery.linux_browsers()["items"], [])

    def test_missing_default_lookup_does_not_hide_other_browsers(self):
        self.run.side_effect = subprocess.TimeoutExpired("xdg-settings", 2)
        self.entry(self.system, "rare.desktop")
        data = discovery.linux_browsers()
        self.assertEqual(data["default"], "")
        self.assertEqual(len(data["items"]), 1)

    @unittest.skipIf(sistema.WINDOWS, "Solo Linux: permisos POSIX, sockets Unix, proc o XDG")
    def test_xdg_precedence_and_flatpak_export_paths(self):
        with patch.dict(os.environ, {"XDG_DATA_HOME": str(self.root / "data"),
                                    "XDG_DATA_DIRS": str(self.root / "share")}):
            # Se consulta la función real, sin el parche de setUp.
            paths = self.original_dirs()
        self.assertEqual(paths[0], self.root / "data/applications")
        self.assertEqual(paths[1], self.root / "share/applications")
        self.assertTrue(any("flatpak/exports/share/applications" in str(p) for p in paths))

    original_dirs = staticmethod(discovery.application_dirs)

    def test_other_platforms_report_unsupported(self):
        with patch.object(discovery.sys, "platform", "win32"):
            self.assertEqual(discovery.browsers()["status"], "unsupported")
        self.run.assert_not_called()


class MicrophoneDiscoveryTests(unittest.TestCase):
    def audio(self, devices):
        return SimpleNamespace(query_devices=Mock(return_value=devices),
                               query_hostapis=Mock(return_value=[{"name": "Audio"}]),
                               default=SimpleNamespace(device=(1, 0)))

    def test_only_inputs_are_listed_with_stable_names(self):
        audio = self.audio([
            {"name": "Altavoz", "max_input_channels": 0, "hostapi": 0},
            {"name": "Micrófono USB", "max_input_channels": 1, "hostapi": 0},
        ])
        with patch.dict("sys.modules", sounddevice=audio):
            data = discovery.microphones()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["items"], [{"value": "Micrófono USB, Audio", "label": "Micrófono USB, Audio",
                                         "index": "1", "default": True}])
        # La simulación no ofrece InputStream: descubrir no puede grabar.
        audio.query_devices.assert_called_once_with()

    def test_duplicate_names_use_distinct_indices(self):
        device = {"name": "USB", "max_input_channels": 1, "hostapi": 0}
        with patch.dict("sys.modules", sounddevice=self.audio([device, device])):
            data = discovery.microphones()
        self.assertEqual([item["value"] for item in data["items"]], ["0", "1"])

    def test_portaudio_failure_keeps_manual_configuration_available(self):
        audio = self.audio([])
        audio.query_devices.side_effect = RuntimeError("falló PortAudio")
        with patch.dict("sys.modules", sounddevice=audio):
            self.assertEqual(discovery.microphones(), {"items": [], "status": "unavailable"})


class VoiceDiscoveryTests(unittest.TestCase):
    def test_only_models_with_companion_config_are_offered_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "torvis/voz.onnx"
            model.parent.mkdir()
            model.touch()
            Path(str(model) + ".json").write_text("{}", encoding="utf-8")
            (model.parent / "incompleta.onnx").touch()
            with patch.dict(os.environ, XDG_DATA_HOME=directory), patch.object(Path, "cwd", return_value=model.parent):
                items = discovery.piper_models()
            self.assertEqual(sum(item["value"] == str(model.resolve()) for item in items), 1)
            self.assertNotIn("incompleta", json.dumps(items))

    def test_options_contract_has_no_credentials(self):
        with patch.object(discovery, "browsers", return_value={"items": []}), \
                patch.object(discovery, "microphones", return_value={"items": []}), \
                patch.object(discovery, "piper_models", return_value=[]):
            result = discovery.options()
        self.assertEqual(set(result), {"browsers", "microphones", "piper", "azure_voices", "voiceprint", "voces"})
        self.assertIn("es-ES-AlvaroNeural", json.dumps(result))
        self.assertNotIn("key", json.dumps(result))
