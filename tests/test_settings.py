"""Settings JSON roundtrip and the startup command string."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.settings import Settings, windows_run_command


class SettingsTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = Settings(path)
            settings.character = "zelda"
            settings.mode = "stay"
            settings.scale = 1.25
            settings.always_on_top = False
            settings.hide_in_fullscreen = False
            settings.start_with_windows = True
            settings.hidden = True
            settings.save()
            loaded = Settings.load(path)
            self.assertEqual(loaded.character, "zelda")
            self.assertEqual(loaded.mode, "stay")
            self.assertEqual(loaded.scale, 1.25)
            self.assertFalse(loaded.always_on_top)
            self.assertFalse(loaded.hide_in_fullscreen)
            self.assertTrue(loaded.start_with_windows)
            self.assertTrue(loaded.hidden)
            self.assertIsNot(settings, loaded)

    def test_missing_and_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            defaults = Settings.load(missing)
            self.assertEqual(defaults.character, "link")
            self.assertEqual(defaults.mode, "active")
            self.assertEqual(defaults.scale, 0.75)
            self.assertTrue(defaults.always_on_top)

            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{", encoding="utf-8")
            recovered = Settings.load(corrupt)
            self.assertEqual(recovered.character, "link")
            self.assertEqual(recovered.scale, 0.75)

            invalid = Path(tmp) / "invalid.json"
            invalid.write_text(
                json.dumps({"mode": "fly", "scale": -3, "always_on_top": "yes", "character": "  "}),
                encoding="utf-8",
            )
            cleaned = Settings.load(invalid)
            self.assertEqual(cleaned.mode, "active")
            self.assertEqual(cleaned.scale, 0.75)
            self.assertTrue(cleaned.always_on_top)
            self.assertEqual(cleaned.character, "link")

    def test_startup_command_string(self) -> None:
        command = windows_run_command(Path(r"C:\Games\LinkClick"))
        self.assertIn("-m app", command)
        self.assertIn("pythonw.exe", command.lower())
        self.assertIn(r"C:\Games\LinkClick", command)


if __name__ == "__main__":
    unittest.main()
