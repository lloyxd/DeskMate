"""Tests for smart desktop window parkour planning and TrioDirector choreography."""

from __future__ import annotations

import random
import unittest

from app.director import TrioDirector, plan_parkour
from app.physics import Body
from app.window_tracker import MonitorArea, TrackedWindow

ANCHORS = {
    "foot_y": 236,
    "sit_y": 204,
    "grab_point": (128, 132),
    "peek_edge_x": 96,
    "body_half_width": 45,
    "body_height": 140,
}


class ParkourPlannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.monitors = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)]

    def test_ignores_maximized_window_and_targets_small_app(self) -> None:
        body = Body((256, 256), ANCHORS, scale=1.0, x=500, y=1040)
        body.attach_taskbar(self.monitors[0], 500)
        # Maximized window has top=0 (no headroom inside interior display); small window sits at top=300
        windows = [
            TrackedWindow(1, (0, 0, 1920, 1040), z=1),
            TrackedWindow(2, (620, 300, 1180, 760), z=0),
        ]
        plan = plan_parkour(body, windows, self.monitors, rng=random.Random(1))
        self.assertIsNotNone(plan)
        self.assertEqual(plan.hwnd, 2)
        self.assertGreaterEqual(plan.min_top, 140.0)
        self.assertGreaterEqual(plan.target_x, 620.0)
        self.assertLessEqual(plan.target_x, 1180.0)

    def test_chooses_climb_near_reachable_window_wall(self) -> None:
        body = Body((256, 256), ANCHORS, scale=1.0, x=565, y=1040)
        body.attach_taskbar(self.monitors[0], 565)
        # Small tall app window touching near the taskbar, right next to the character
        windows = [TrackedWindow(5, (600, 320, 1100, 1010), z=0)]
        actions = {
            plan_parkour(body, windows, self.monitors, rng=random.Random(seed)).action
            for seed in range(25)
        }
        self.assertIn("climb", actions)

    def test_chooses_fly_for_high_floating_small_window(self) -> None:
        body = Body((256, 256), ANCHORS, scale=1.0, x=250, y=1040)
        body.attach_taskbar(self.monitors[0], 250)
        # Floating small window high up and across the desktop (cannot wall-climb or short-jump)
        windows = [TrackedWindow(6, (900, 220, 1450, 620), z=0)]
        plan = plan_parkour(body, windows, self.monitors, rng=random.Random(3))
        self.assertIsNotNone(plan)
        self.assertEqual(plan.action, "fly")

    def test_chooses_jump_or_fly_for_medium_window(self) -> None:
        body = Body((256, 256), ANCHORS, scale=1.0, x=500, y=1040)
        body.attach_taskbar(self.monitors[0], 500)
        windows = [TrackedWindow(7, (580, 840, 1080, 1020), z=0)]
        actions = {
            plan_parkour(body, windows, self.monitors, rng=random.Random(seed)).action
            for seed in range(30)
        }
        self.assertIn("jump", actions)


class TrioDirectorTests(unittest.TestCase):
    def test_parade_then_one_by_one_distraction_then_roam_then_gather(self) -> None:
        director = TrioDirector(actor_count=3, rng=random.Random(42))
        self.assertEqual(director.phase, "parade")
        self.assertEqual(director.parade_members, {0, 1, 2})

        # Step through parade until all 3 have peeled off; verify distractions happen strictly one by one
        peel_events: list[tuple[float, list[int]]] = []
        t = 0.0
        while director.phase != "roam" and t < 40.0:
            distracted = director.update(0.25)
            t += 0.25
            if distracted:
                peel_events.append((t, distracted))

        self.assertEqual(director.phase, "roam")
        self.assertEqual(len(peel_events), 3)
        # Strictly one character distracted per event, spaced out in time!
        for _ts, batch in peel_events:
            self.assertEqual(len(batch), 1)
        self.assertGreater(peel_events[1][0] - peel_events[0][0], 2.5)
        self.assertGreater(peel_events[2][0] - peel_events[1][0], 2.5)
        self.assertEqual({batch[0] for _, batch in peel_events}, {0, 1, 2})

        # Advance through roam until gather triggers
        while director.phase == "roam" and t < 120.0:
            director.update(0.5)
            t += 0.5
        self.assertEqual(director.phase, "gather")

        # Once everyone is gathered back on taskbar, director returns smoothly to parade
        director.update(0.1, all_gathered=True)
        self.assertEqual(director.phase, "parade")
        self.assertEqual(director.parade_members, {0, 1, 2})

    def test_user_interaction_frees_only_interacted_actor(self) -> None:
        director = TrioDirector(actor_count=3, rng=random.Random(7))
        director.notify_user_interaction(2)
        self.assertFalse(director.is_in_parade(2))
        self.assertTrue(director.is_in_parade(0))
        self.assertTrue(director.is_in_parade(1))

    def test_fullscreen_unhide_restores_companions_as_well_as_leader(self) -> None:
        from types import SimpleNamespace
        from app.main import App

        shown: list[str] = []

        class FakeOverlay:
            def __init__(self, tag: str) -> None:
                self.tag = tag
                self.visible = True

            def hide(self) -> None:
                self.visible = False

            def show(self) -> None:
                self.visible = True
                shown.append(self.tag)

        class FakeComp:
            def __init__(self, tag: str) -> None:
                self.overlay = FakeOverlay(tag)

            def present(self) -> None:
                pass

        app = App.__new__(App)
        app.user_hidden = False
        app.auto_hidden = False
        app._fs_at = 0.0
        app.settings = SimpleNamespace(hide_in_fullscreen=True, show_companions=True)
        app.overlay = FakeOverlay("leader")
        app.companions = [FakeComp("chu"), FakeComp("chibi")]
        fullscreen = [True]
        app.tracker = SimpleNamespace(is_fullscreen_app_active=lambda: fullscreen[0])

        app._apply_fullscreen()
        self.assertTrue(app.auto_hidden)
        self.assertFalse(app.overlay.visible)
        self.assertFalse(app.companions[0].overlay.visible)
        self.assertFalse(app.companions[1].overlay.visible)

        # Exit fullscreen: ALL three overlays must become visible again!
        fullscreen[0] = False
        app._fs_at = 0.0
        app._apply_fullscreen()
        self.assertFalse(app.auto_hidden)
        self.assertTrue(app.overlay.visible)
        self.assertTrue(app.companions[0].overlay.visible)
        self.assertTrue(app.companions[1].overlay.visible)
        self.assertEqual(shown, ["leader", "chu", "chibi"])


if __name__ == "__main__":
    unittest.main()
