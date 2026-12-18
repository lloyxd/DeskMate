"""Behavior transitions: grab, click, stay, land, and triggers."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.behavior import Behavior, SurfaceSignals


def _spec(frames: int, fps: float, loop: bool, directional: bool = False):
    return SimpleNamespace(frames=frames, fps=fps, loop=loop, directional=directional)


def make_character(idle_weights=None, matcher=None):
    states = {
        "idle": _spec(4, 5, True),
        "walk": _spec(6, 10, True, True),
        "sit": _spec(4, 4, True),
        "grab": _spec(4, 8, True),
        "fall": _spec(2, 8, True),
        "land": _spec(3, 10, False),
        "peek": _spec(4, 4, True, True),
        "react": _spec(4, 9, False),
        "sleep": _spec(4, 3, True),
    }
    return SimpleNamespace(
        states=states,
        facing_default="right",
        idle_weights=idle_weights or {},
        app_triggers=[],
        match_app_trigger=matcher or (lambda _process, _title: None),
    )


class ZeroRng:
    def random(self) -> float:
        return 0.0


def signals(**overrides) -> SurfaceSignals:
    values = dict(
        on_surface=True,
        surface_kind="taskbar",
        at_left_edge=False,
        at_right_edge=False,
        can_hop=False,
        peek_available=False,
        system_idle_s=0.0,
    )
    values.update(overrides)
    return SurfaceSignals(**values)


class BehaviorTests(unittest.TestCase):
    def test_grab_release_enters_fall(self) -> None:
        behavior = Behavior(make_character(), rng=ZeroRng())
        behavior.on_grab()
        self.assertEqual(behavior.state, "grab")
        behavior.update(1.0, signals())
        self.assertEqual(behavior.state, "grab")
        behavior.on_release(True)
        self.assertEqual(behavior.state, "fall")

    def test_click_react_returns_to_previous_posture(self) -> None:
        behavior = Behavior(make_character(), rng=ZeroRng())
        behavior.transition("sit")
        behavior.on_click()
        self.assertEqual(behavior.state, "react")
        self.assertEqual(behavior.previous_posture, "sit")
        behavior.update(0.5, signals())
        self.assertEqual(behavior.state, "sit")

    def test_stay_mode_does_not_wander(self) -> None:
        character = make_character(idle_weights={"walk": 100})
        behavior = Behavior(character, mode="stay", rng=ZeroRng())
        behavior.update(10.0, signals())
        self.assertEqual(behavior.state, "idle")

    def test_active_mode_can_walk(self) -> None:
        character = make_character(idle_weights={"walk": 100})
        behavior = Behavior(character, mode="active", rng=ZeroRng())
        behavior.update(10.0, signals())
        self.assertEqual(behavior.state, "walk")

    def test_land_oneshot_returns_to_idle(self) -> None:
        behavior = Behavior(make_character(), rng=ZeroRng())
        behavior.transition("land")
        self.assertEqual(behavior.state, "land")
        behavior.update(0.31, signals())
        self.assertEqual(behavior.state, "idle")

    def test_sleep_mode_stays_asleep(self) -> None:
        character = make_character(idle_weights={"walk": 100})
        behavior = Behavior(character, mode="sleep", rng=ZeroRng())
        self.assertEqual(behavior.state, "sleep")
        behavior.update(20.0, signals())
        self.assertEqual(behavior.state, "sleep")

    def test_walk_reverses_at_edge(self) -> None:
        behavior = Behavior(make_character(), rng=ZeroRng())
        behavior.transition("walk")
        behavior.facing = "right"
        behavior.update(0.1, signals(at_right_edge=True))
        self.assertEqual(behavior.state, "walk")
        self.assertEqual(behavior.facing, "left")

    def test_app_trigger_holds_state(self) -> None:
        def matcher(process, _title):
            return "sit" if process == "notepad.exe" else None

        character = make_character(idle_weights={"walk": 100}, matcher=matcher)
        behavior = Behavior(character, mode="active", rng=ZeroRng())
        behavior.update(0.1, signals(), process="notepad.exe", title="Notes")
        self.assertEqual(behavior.state, "sit")
        behavior.update(10.0, signals(), process="notepad.exe", title="Notes")
        self.assertEqual(behavior.state, "sit")

    def test_peek_hold_expiry_drops_cleanly(self) -> None:
        behavior = Behavior(make_character(), mode="active", rng=ZeroRng())
        behavior.transition("peek")
        intent = behavior.update(6.0, signals(on_surface=False, surface_kind="peek"))
        self.assertTrue(intent.drop)
        self.assertEqual(behavior.state, "fall")


if __name__ == "__main__":
    unittest.main()
