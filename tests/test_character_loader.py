"""Character pack loading, scaling, mirroring, and extension fallback."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.character_loader import (
    MARKER_BLUE,
    MARKER_RED,
    CharacterLibrary,
    premultiply_bgra,
    write_minimal_pack,
)
from PIL import Image


class CharacterLoaderTests(unittest.TestCase):
    def test_load_scale_cache_and_directional_flip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_minimal_pack(root, "demo")
            library = CharacterLibrary(root)
            first = library.load("demo", 1)
            second = library.load("demo", 1)
            scaled = library.load("demo", 2)
            self.assertIs(first, second)
            self.assertIsNot(first, scaled)
            self.assertEqual(first.pixel_size, (8, 8))
            self.assertEqual(scaled.pixel_size, (16, 16))
            self.assertEqual(first.states["idle"].frames, 4)
            self.assertEqual(first.states["walk"].frames, 6)
            self.assertEqual(first.states["idle"].images_right[2].getpixel((2, 0))[0], 40)
            idle = first.states["idle"]
            walk = first.states["walk"]
            self.assertIs(idle.images_left[0], idle.images_right[0])
            self.assertIsNot(walk.images_left[0], walk.images_right[0])
            self.assertEqual(walk.images_right[0].getpixel((0, 0)), MARKER_RED)
            self.assertEqual(walk.images_left[0].getpixel((7, 0)), MARKER_RED)
            self.assertNotEqual(walk.images_left[0].getpixel((0, 0)), MARKER_RED)
            self.assertEqual(idle.images_left[0].getpixel((0, 0)), MARKER_RED)

    def test_premultiplied_alpha(self) -> None:
        opaque = Image.new("RGBA", (1, 1), (255, 0, 0, 255))
        clear = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
        self.assertEqual(premultiply_bgra(opaque), bytes((0, 0, 255, 255)))
        self.assertEqual(premultiply_bgra(clear), bytes((0, 0, 0, 0)))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_minimal_pack(root, "demo")
            character = CharacterLibrary(root).load("demo", 1)
            blob, _w, _h = character.bgra_frame("idle", 0, "right")
            index = (1 * 8 + 1) * 4
            self.assertEqual(blob[index : index + 4], bytes((128, 0, 0, 128)))
            self.assertEqual(MARKER_BLUE[2], 255)

    def test_missing_extensions_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = write_minimal_pack(root, "plain", include_extensions=False)
            raw = json.loads((folder / "character.json").read_text(encoding="utf-8"))
            self.assertNotIn("extensions", raw)
            character = CharacterLibrary(root).load("plain", 1)
            self.assertEqual(character.idle_weights, {})
            self.assertEqual(character.app_triggers, [])
            self.assertNotIn("wave", character.states)
            self.assertIn("idle", character.states)
            self.assertIsNone(character.match_app_trigger("notepad.exe", "Untitled"))

    def test_custom_extensions_and_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_minimal_pack(
                root,
                "demo",
                extensions={
                    "custom_states": {
                        "wave": {
                            "sprite": "sprites/wave.png",
                            "frames": 2,
                            "fps": 6,
                            "loop": False,
                            "directional": False,
                        }
                    },
                    "app_triggers": [{"process": "notepad.exe", "title_contains": "untitled", "state": "sit"}],
                    "idle_weights": {"walk": 5, "idle": 1},
                },
            )
            character = CharacterLibrary(root).load("demo", 1)
            self.assertIn("wave", character.states)
            self.assertEqual(character.states["wave"].frames, 2)
            self.assertFalse(character.states["wave"].loop)
            self.assertEqual(character.idle_weights["walk"], 5.0)
            self.assertEqual(character.match_app_trigger("C:/Windows/notepad.exe", "Untitled - Notepad"), "sit")
            self.assertIsNone(character.match_app_trigger("explorer.exe", "Untitled - Notepad"))
            self.assertIsNone(character.match_app_trigger("notepad.exe", "Document"))

    def test_invalid_pack_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_minimal_pack(root, "demo")
            broken = root / "broken"
            broken.mkdir()
            (broken / "character.json").write_text('{"id":"broken","frame_size":[8,8]}', encoding="utf-8")
            library = CharacterLibrary(root)
            ids = library.discover()
            self.assertIn("demo", ids)
            self.assertNotIn("broken", ids)
            self.assertTrue(any("broken" in issue for issue in library.issues))


if __name__ == "__main__":
    unittest.main()
