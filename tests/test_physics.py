"""Gravity, landing, occlusion, ride-along, and anchor math."""

from __future__ import annotations

import unittest

from app.physics import (
    GRAVITY,
    MAX_THROW_SPEED,
    TERMINAL_VELOCITY,
    Body,
    anchor_to_origin,
    origin_to_anchor,
)
from app.window_tracker import Landing, MonitorArea, SurfaceRef, TrackedWindow, find_landing_surface

ANCHORS = {
    "foot_y": 182,
    "sit_y": 140,
    "grab_point": (96, 86),
    "peek_edge_x": 64,
}


class FakeTracker:
    def __init__(self) -> None:
        self._monitors = [MonitorArea(0, (0, 0, 1920, 200000), (0, 0, 1920, 100000), True)]
        self.wins: list[TrackedWindow] = []
        self.rects: dict[int, tuple[int, int, int, int]] = {}

    def monitors(self):
        return self._monitors

    def monitor_by_index(self, index):
        for monitor in self._monitors:
            if monitor.index == index:
                return monitor
        return None

    def find_landing_surface(self, x, prev_y, new_y, min_y=None) -> Landing | None:
        return find_landing_surface(x, prev_y, new_y, self.wins, self._monitors, min_y)

    def get_window_rect(self, hwnd):
        return self.rects.get(int(hwnd))


class PhysicsTests(unittest.TestCase):
    def test_gravity_and_terminal_velocity(self) -> None:
        self.assertEqual(GRAVITY, 1600.0)
        tracker = FakeTracker()
        body = Body((32, 32), ANCHORS, scale=1, x=100, y=100)
        body.step(0.25, tracker, 0, "right")
        self.assertAlmostEqual(body.vy, GRAVITY * 0.25)
        self.assertAlmostEqual(body.y, 200.0)
        self.assertIsNone(body.attached)
        body.vy = 0.0
        body.y = 100.0
        body.step(10.0, tracker, 0, "right")
        self.assertAlmostEqual(body.vy, TERMINAL_VELOCITY)
        self.assertLess(body.y, 100000)

    def test_window_top_landing(self) -> None:
        tracker = FakeTracker()
        tracker.wins = [TrackedWindow(3, (0, 200, 400, 500), z=0)]
        body = Body((32, 32), ANCHORS, scale=1, x=100, y=180)
        body.step(0.1, tracker, 0, "right")
        self.assertIsNone(body.attached)
        body.step(0.1, tracker, 0, "right")
        self.assertIsNotNone(body.attached)
        self.assertEqual(body.attached.kind, "window")
        self.assertEqual(body.attached.hwnd, 3)
        self.assertEqual(body.y, 200)
        self.assertEqual(body.vy, 0)

    def test_occlusion_blocks_lower_window(self) -> None:
        tracker = FakeTracker()
        tracker.wins = [
            TrackedWindow(1, (0, 100, 500, 400), z=0),
            TrackedWindow(2, (0, 300, 500, 700), z=1),
        ]
        blocked = Body((32, 32), ANCHORS, scale=1, x=200, y=250)
        blocked.step(0.2, tracker, 0, "right")
        self.assertIsNone(blocked.attached)
        self.assertGreater(blocked.y, 250)

        tracker.wins = [TrackedWindow(2, (0, 300, 500, 700), z=1)]
        clear = Body((32, 32), ANCHORS, scale=1, x=200, y=250)
        clear.step(0.2, tracker, 0, "right")
        self.assertIsNotNone(clear.attached)
        self.assertEqual(clear.attached.hwnd, 2)
        self.assertEqual(clear.y, 300)

    def test_taskbar_floor_landing(self) -> None:
        tracker = FakeTracker()
        tracker._monitors = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 300), True)]
        body = Body((32, 32), ANCHORS, scale=1, x=100, y=280)
        body.step(0.1, tracker, 0, "right")
        self.assertIsNone(body.attached)
        body.step(0.1, tracker, 0, "right")
        self.assertIsNotNone(body.attached)
        self.assertEqual(body.attached.kind, "taskbar")
        self.assertEqual(body.y, 300)
        self.assertEqual(body.vy, 0)

    def test_ride_along_window_movement(self) -> None:
        tracker = FakeTracker()
        tracker.rects[7] = (100, 200, 500, 600)
        body = Body((32, 32), ANCHORS, scale=1, x=0, y=0)
        body.attach_window((100, 200, 500, 600), 7, 160)
        body.step(0.02, tracker, 0, "right")
        self.assertAlmostEqual(body.x, 160)
        self.assertAlmostEqual(body.y, 200)
        tracker.rects[7] = (140, 230, 540, 630)
        body.step(0.02, tracker, 0, "right")
        self.assertEqual(body.attached.hwnd, 7)
        self.assertAlmostEqual(body.x, 200)
        self.assertAlmostEqual(body.y, 230)

    def test_minimize_drops_into_fall(self) -> None:
        tracker = FakeTracker()
        tracker.rects[7] = (100, 200, 500, 600)
        body = Body((32, 32), ANCHORS, scale=1)
        body.attach_window((100, 200, 500, 600), 7, 160)
        del tracker.rects[7]
        y0 = body.y
        body.step(0.1, tracker, 0, "right")
        self.assertIsNone(body.attached)
        self.assertTrue(body.lost_surface)
        self.assertGreater(body.y, y0)
        self.assertGreater(body.vy, 0)

    def test_hop_does_not_reland_immediately(self) -> None:
        tracker = FakeTracker()
        rect = (0, 400, 800, 900)
        tracker.wins = [TrackedWindow(1, rect, z=0)]
        body = Body((32, 32), ANCHORS, scale=1)
        body.attach_window(rect, 1, 200)
        body.hop_down(90)
        self.assertIsNone(body.attached)
        body.step(0.05, tracker, 0, "right")
        self.assertIsNone(body.attached)
        self.assertGreater(body.y, 400)

    def test_upward_motion_does_not_land(self) -> None:
        tracker = FakeTracker()
        tracker.wins = [TrackedWindow(1, (0, 200, 400, 500), z=0)]
        body = Body((32, 32), ANCHORS, scale=1, x=100, y=260)
        body.vy = -400
        body.step(0.05, tracker, 0, "right")
        self.assertIsNone(body.attached)
        self.assertLess(body.y, 260)

    def test_monitor_edge_bounce(self) -> None:
        tracker = FakeTracker()
        body = Body((192, 192), ANCHORS, scale=1, x=10, y=400)
        body.vx = -500
        body.step(0.05, tracker, 0, "right")
        self.assertGreaterEqual(body.x, 96)
        self.assertGreater(body.vx, 0)

    def test_throw_velocity_is_clamped(self) -> None:
        body = Body((32, 32), ANCHORS, scale=1)
        body.begin_grab(10, 10)
        body.release_throw(3000, 4000)
        speed = (body.vx ** 2 + body.vy ** 2) ** 0.5
        self.assertLessEqual(speed, MAX_THROW_SPEED + 1e-6)
        self.assertAlmostEqual(speed, MAX_THROW_SPEED)
        self.assertEqual(body.posture, "fall")
        self.assertIsNone(body.attached)

    def test_anchor_facing_and_retarget(self) -> None:
        anchors = {"foot_y": 90, "sit_y": 70, "grab_point": (30, 40), "peek_edge_x": 20}
        frame = (100, 100)
        right = anchor_to_origin(0, 0, "grab", "right", 1, frame, anchors)
        left = anchor_to_origin(0, 0, "grab", "left", 1, frame, anchors)
        self.assertEqual(right, (-30, -40))
        self.assertEqual(left, (-70, -40))
        back_x, back_y = origin_to_anchor(left[0], left[1], "grab", "left", 1, frame, anchors)
        self.assertAlmostEqual(back_x, 0)
        self.assertAlmostEqual(back_y, 0)
        body = Body(frame, anchors, scale=1, x=200, y=300)
        origin_before = body.window_origin()
        body.retarget_anchor("grab")
        origin_after = body.window_origin()
        self.assertAlmostEqual(origin_before[0], origin_after[0])
        self.assertAlmostEqual(origin_before[1], origin_after[1])
        self.assertIsInstance(SurfaceRef("taskbar", monitor_index=0), SurfaceRef)


if __name__ == "__main__":
    unittest.main()
