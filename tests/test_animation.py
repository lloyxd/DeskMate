"""Fluid animation controller, loader metadata, and behavior chaining."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.animation import (
    PRESET_NAMES,
    AnimationController,
    MotionContext,
    Transform,
    apply_transform,
    resolve_preset,
)
from app.behavior import Behavior, SurfaceSignals
from app.character_loader import CharacterLibrary, write_minimal_pack
from PIL import Image


def _signals() -> SurfaceSignals:
    return SurfaceSignals(
        on_surface=True,
        surface_kind="taskbar",
        at_left_edge=False,
        at_right_edge=False,
        can_hop=False,
        peek_available=False,
        system_idle_s=0.0,
    )


class AnimationControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        write_minimal_pack(self.root, "demo", frame_size=(16, 16))
        self.character = CharacterLibrary(self.root).load("demo", 1)
        self.controller = AnimationController(self.character)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clip_playback_and_pause(self) -> None:
        self.controller.play("walk", repetitions=None)
        self.assertEqual(self.controller.animation_name, "walk")
        self.assertEqual(self.controller.current_time, 0.0)
        self.controller.update(0.1, MotionContext(state="walk", facing="right"))
        self.assertGreater(self.controller.current_time, 0.0)
        paused_at = self.controller.current_time
        self.controller.paused = True
        self.controller.update(0.2, MotionContext(state="walk", facing="right"))
        self.assertAlmostEqual(self.controller.current_time, paused_at)
        self.assertGreaterEqual(self.controller.frame_index(), 0)

    def test_time_scale_positive_fractional_negative_and_ping_pong(self) -> None:
        self.controller.play("idle", repetitions=None, time_scale=0.5)
        self.controller.base_time_scale = 0.5
        self.controller.time_scale = 0.5
        self.controller.update(0.4, MotionContext(state="idle"))
        slow = self.controller.current_time
        self.assertGreater(slow, 0.0)
        self.assertLess(slow, 0.4)

        self.controller.play("idle", repetitions=None, time_scale=2.0)
        self.controller.update(0.2, MotionContext(state="idle"))
        self.assertGreater(self.controller.current_time, 0.2)

        duration = self.controller.duration()
        self.controller.play("idle", repetitions=None, time_scale=-1.0)
        self.assertAlmostEqual(self.controller.current_time, duration)
        self.controller.update(0.1, MotionContext(state="idle"))
        self.assertLess(self.controller.current_time, duration)

        self.controller.ping_pong = True
        self.controller.play("idle", repetitions=None, time_scale=1.0)
        self.controller.ping_pong = True
        self.controller.current_time = duration - 0.01
        self.controller.time_scale = 1.0
        self.controller.update(0.05, MotionContext(state="idle"))
        self.assertLess(self.controller.time_scale, 0.0)
        self.assertLessEqual(self.controller.current_time, duration)

    def test_play_once_emits_finished_and_can_chain(self) -> None:
        finished: list[str] = []
        chained: list[str] = []

        def on_finished(name: str) -> None:
            finished.append(name)
            chained.append("sleep")

        self.controller.play("react", repetitions=1, on_finished=on_finished)
        self.assertEqual(self.controller.current_time, 0.0)
        duration = self.controller.duration()
        done = self.controller.update(duration + 0.05, MotionContext(state="react"))
        self.assertTrue(done)
        self.assertEqual(finished, ["react"])
        self.assertEqual(chained, ["sleep"])
        self.assertTrue(self.controller._finished)

    def test_crossfade_blends_and_interpolates_origin(self) -> None:
        outgoing = self.character.rgba_frame("idle", 0, "right")
        self.controller.set_clip("sit", restart=True)
        self.controller.begin_crossfade(outgoing, (10.0, 20.0), "right", "idle", duration=0.22)
        self.assertLess(self.controller._crossfade_t, 1.0)
        start = self.controller.blended_origin((40.0, 80.0))
        self.assertAlmostEqual(start[0], 10.0)
        self.controller.update(0.11, MotionContext(state="sit"))
        mid = self.controller.blended_origin((40.0, 80.0))
        self.assertGreater(mid[0], 10.0)
        self.assertLess(mid[0], 40.0)
        blob, width, height, ox, oy = self.controller.render("right", (40.0, 80.0))
        self.assertEqual((width, height), self.character.pixel_size)
        self.assertEqual(len(blob), width * height * 4)
        self.controller.update(0.22, MotionContext(state="sit"))
        self.assertGreaterEqual(self.controller._crossfade_t, 1.0)
        self.assertIsNone(self.controller._crossfade_from)

    def test_append_animation_weighted_layers(self) -> None:
        for name in list(self.controller.layers):
            self.controller.set_layer_weight(name, 0.0)
            self.controller.layers[name].weight = 0.0
        identity = self.controller.composed_transform()
        self.assertTrue(identity.is_identity())
        self.controller.append_animation("breathe", weight=1.0)
        self.controller.layers["breathe"].weight = 1.0
        self.controller.update(0.4, MotionContext(state="idle"))
        posed = self.controller.composed_transform()
        self.assertFalse(posed.is_identity())
        self.controller.set_layer_weight("breathe", 0.0)
        self.controller.layers["breathe"].weight = 0.0
        quiet = self.controller.composed_transform()
        self.assertTrue(quiet.is_identity())

    def test_all_five_presets_resolve(self) -> None:
        self.assertEqual(
            set(PRESET_NAMES),
            {"default", "heavy_plush", "energetic_waddle", "darting_hop", "soot_scurry", "curious_cel"},
        )
        for name in PRESET_NAMES:
            preset = resolve_preset(name)
            self.assertEqual(preset.name, name)
            self.assertIn("breathe", preset.layers)
            controller = AnimationController(self.character, preset=name)
            self.assertEqual(controller.preset.name, name)
        self.assertEqual(resolve_preset("missing").name, "default")
        self.assertEqual(resolve_preset(None).name, "default")

    def test_land_squash_impulse(self) -> None:
        self.controller.set_layer_weight("land_squash", 1.0)
        self.controller.layers["land_squash"].weight = 1.0
        before = self.controller._land_sy
        self.controller.impulse_land(400.0)
        self.assertLess(self.controller._land_sy, before)
        self.controller.update(0.05, MotionContext(state="land", just_landed=False))
        sampled = self.controller._sample_layer("land_squash", self.controller.layers["land_squash"])
        self.assertLess(sampled.sy, 1.0)

    def test_grab_pendulum_responds_to_drag(self) -> None:
        self.controller.set_clip("grab", restart=True)
        self.controller.set_layer_weight("grab_pendulum", 1.0)
        self.controller.layers["grab_pendulum"].weight = 1.0
        for _ in range(8):
            self.controller.update(
                0.04,
                MotionContext(state="grab", grabbed=True, vx=520.0, ax=1800.0, facing="right"),
            )
        self.assertNotAlmostEqual(self.controller._grab_angle, 0.0, places=3)
        posed = self.controller._sample_layer("grab_pendulum", self.controller.layers["grab_pendulum"])
        self.assertNotAlmostEqual(posed.angle_deg, 0.0, places=3)

    def test_transform_rendering_and_fast_path(self) -> None:
        for name in list(self.controller.layers):
            self.controller.set_layer_weight(name, 0.0)
            self.controller.layers[name].weight = 0.0
        self.controller._crossfade_from = None
        self.controller._crossfade_t = 1.0
        blob, width, height, _ox, _oy = self.controller.render("right", (0.0, 0.0))
        cached, _, _ = self.character.bgra_frame("idle", self.controller.frame_index(), "right")
        self.assertEqual(blob, cached)
        image = self.character.rgba_frame("idle", 0, "right")
        moved = apply_transform(image, Transform(dx=2.0, dy=-1.0, sx=1.08, sy=0.92, angle_deg=6.0), (8.0, 15.0))
        self.assertEqual(moved.size, image.size)
        self.assertEqual(moved.mode, "RGBA")
        self.controller.append_animation("idle_sway", 1.0)
        self.controller.layers["idle_sway"].weight = 1.0
        self.controller.update(0.3, MotionContext(state="idle"))
        rendered, width, height, _, _ = self.controller.render("right", (3.0, 4.0))
        self.assertEqual(len(rendered), width * height * 4)

    def test_velocity_coupled_time_scale(self) -> None:
        self.controller.play("walk", repetitions=None)
        self.controller.update(0.05, MotionContext(state="walk", vx=0.0))
        slow = abs(self.controller.time_scale)
        self.controller.update(0.05, MotionContext(state="walk", vx=90.0))
        fast = abs(self.controller.time_scale)
        self.assertGreater(fast, slow)


class LoaderAndBehaviorAnimationTests(unittest.TestCase):
    def test_loader_parses_animation_and_companions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_minimal_pack(root, "chu_totoro")
            folder = write_minimal_pack(
                root,
                "totoro",
                extensions={
                    "custom_states": {
                        "yawn": {
                            "sprite": "sprites/yawn.png",
                            "frames": 2,
                            "fps": 6,
                            "loop": False,
                            "directional": False,
                            "chain_next": "sleep",
                            "hold_seconds": [1.0, 2.0],
                        }
                    },
                    "animation": {
                        "preset": "heavy_plush",
                        "crossfade_duration": 0.3,
                        "walk_speed": 36.0,
                        "gravity_scale": 0.55,
                        "layers": {"float_drift": 1.0},
                        "state_overrides": {"idle": {"ping_pong": True, "time_scale": 0.8}},
                    },
                    "companions": [
                        {
                            "id": "chu_totoro",
                            "scale_ratio": 0.7,
                            "follow_distance": 90,
                            "follow_speed_ratio": 1.1,
                            "y_offset": 2,
                        },
                        {"id": "missing_pack"},
                    ],
                },
            )
            raw = json.loads((folder / "character.json").read_text(encoding="utf-8"))
            self.assertEqual(raw["extensions"]["animation"]["preset"], "heavy_plush")
            character = CharacterLibrary(root).load("totoro", 1)
            self.assertEqual(character.animation.preset, "heavy_plush")
            self.assertAlmostEqual(character.animation.crossfade_duration, 0.3)
            self.assertAlmostEqual(character.walk_speed or 0.0, 36.0)
            self.assertAlmostEqual(character.gravity_scale, 0.55)
            self.assertEqual(character.animation.layers["float_drift"], 1.0)
            self.assertTrue(character.states["idle"].ping_pong)
            self.assertAlmostEqual(character.states["idle"].time_scale, 0.8)
            self.assertEqual(character.states["yawn"].chain_next, "sleep")
            self.assertEqual(len(character.companions), 2)
            self.assertEqual(character.companions[0].id, "chu_totoro")
            self.assertAlmostEqual(character.companions[0].follow_distance, 90.0)
            frame = character.rgba_frame("idle", 0, "right")
            self.assertIsInstance(frame, Image.Image)
            self.assertEqual(frame.size, character.pixel_size)

    def test_missing_animation_block_uses_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_minimal_pack(root, "plain", include_extensions=False)
            character = CharacterLibrary(root).load("plain", 1)
            self.assertEqual(character.animation.preset, "default")
            self.assertEqual(character.companions, [])
            self.assertIsNone(character.walk_speed)
            self.assertAlmostEqual(character.gravity_scale, 1.0)
            controller = AnimationController(character)
            self.assertEqual(controller.preset.name, "default")

    def test_behavior_chain_next_and_hold_seconds(self) -> None:
        yawn = SimpleNamespace(
            frames=2,
            fps=8,
            loop=False,
            directional=False,
            chain_next="sleep",
            hold_seconds=None,
            time_scale=1.0,
            ping_pong=False,
        )
        idle = SimpleNamespace(frames=4, fps=5, loop=True, directional=False, hold_seconds=1.25)
        sleep = SimpleNamespace(frames=4, fps=3, loop=True, directional=False)
        states = {
            "idle": idle,
            "walk": SimpleNamespace(frames=6, fps=10, loop=True, directional=True),
            "sit": SimpleNamespace(frames=4, fps=4, loop=True, directional=False),
            "grab": SimpleNamespace(frames=4, fps=8, loop=True, directional=False),
            "fall": SimpleNamespace(frames=2, fps=8, loop=True, directional=False),
            "land": SimpleNamespace(frames=3, fps=10, loop=False, directional=False),
            "peek": SimpleNamespace(frames=4, fps=4, loop=True, directional=True),
            "react": SimpleNamespace(frames=4, fps=9, loop=False, directional=False),
            "sleep": sleep,
            "yawn": yawn,
        }
        character = SimpleNamespace(
            states=states,
            facing_default="right",
            idle_weights={},
            app_triggers=[],
            match_app_trigger=lambda _process, _title: None,
        )
        behavior = Behavior(character)
        behavior.transition("idle")
        self.assertAlmostEqual(behavior._hold_for, 1.25)
        behavior.transition("yawn")
        behavior.update(0.3, _signals())
        self.assertEqual(behavior.state, "sleep")


if __name__ == "__main__":
    unittest.main()
