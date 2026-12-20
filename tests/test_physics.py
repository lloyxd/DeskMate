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

    def test_tight_border_reachability_and_interior_bounds(self) -> None:
        tracker = FakeTracker()
        tracker._monitors = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)]
        tight_anchors = {**ANCHORS, "body_half_width": 50, "body_height": 150}
        body = Body((256, 256), tight_anchors, scale=1.0, x=200, y=1040)
        body.attach_taskbar(tracker._monitors[0], 200)
        # Walk all the way to the exact left interior display border
        for _ in range(30):
            body.step(0.1, tracker, 120.0, "left")
        self.assertAlmostEqual(body.x, 50.0)
        self.assertTrue(body.at_left_edge)
        # Walk all the way to the exact right interior display border
        body.attach_taskbar(tracker._monitors[0], 1800)
        for _ in range(30):
            body.step(0.1, tracker, 120.0, "right")
        self.assertAlmostEqual(body.x, 1870.0)
        self.assertTrue(body.at_right_edge)

    def test_never_falls_off_bottom_even_under_maximized_window(self) -> None:
        tracker = FakeTracker()
        tracker._monitors = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)]
        # Full-height window overlapping the taskbar edge previously caused characters to fall through!
        tracker.wins = [TrackedWindow(9, (0, 0, 1920, 1080), z=0)]
        tight_anchors = {**ANCHORS, "body_half_width": 50, "body_height": 150}
        body = Body((256, 256), tight_anchors, scale=1.0, x=500, y=980)
        body.vy = 600.0
        for _ in range(20):
            body.step(0.05, tracker, 0.0, "right")
        self.assertIsNotNone(body.attached)
        self.assertEqual(body.attached.kind, "taskbar")
        self.assertAlmostEqual(body.y, 1040.0)

        # Throwing upward respects top_clearance so ears stay inside the interior display
        body.detach_fall(0.0, -1600.0)
        body.y = 200.0
        body.step(0.2, tracker, 0.0, "right")
        self.assertGreaterEqual(body.y, 150.0)

    def test_partially_offscreen_window_clamps_inside_display(self) -> None:
        tracker = FakeTracker()
        tracker._monitors = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)]
        tracker.rects[5] = (-200, 400, 300, 800)
        tight_anchors = {**ANCHORS, "body_half_width": 50, "body_height": 150}
        body = Body((256, 256), tight_anchors, scale=1.0)
        body.attach_window((-200, 400, 300, 800), 5, 100)
        # Drag window further left off-screen
        tracker.rects[5] = (-280, 400, 220, 800)
        body.step(0.05, tracker, 0.0, "left")
        self.assertGreaterEqual(body.x, 50.0)
        self.assertLessEqual(body.x, 220.0 - 50.0)

    def test_parkour_climb_and_fly_land_on_small_window(self) -> None:
        tracker = FakeTracker()
        tracker._monitors = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)]
        small_rect = (600, 420, 1100, 980)
        tracker.rects[11] = small_rect
        tight_anchors = {**ANCHORS, "body_half_width": 45, "body_height": 140}

        # Wall-climb from taskbar up the left edge of the window
        climber = Body((256, 256), tight_anchors, scale=1.0, x=560, y=1040)
        self.assertTrue(climber.start_climb(11, small_rect, "left", speed=180.0))
        self.assertTrue(climber.is_parkour_moving)
        landed = False
        for _ in range(120):
            climber.step(0.05, tracker, 0.0, climber.facing)
            self.assertGreaterEqual(climber.x, 45.0)
            self.assertGreaterEqual(climber.y, 140.0)
            if climber.just_landed:
                landed = True
                break
        self.assertTrue(landed)
        self.assertFalse(climber.is_parkour_moving)
        self.assertIsNotNone(climber.attached)
        self.assertEqual(climber.attached.hwnd, 11)
        self.assertAlmostEqual(climber.y, 420.0)

        # Buoyant fly-up onto a high floating small window
        high_rect = (700, 220, 1200, 620)
        tracker.rects[12] = high_rect
        flier = Body((256, 256), tight_anchors, scale=1.0, x=300, y=1040)
        self.assertTrue(flier.start_fly_to(12, 950.0, 220.0, duration=0.8, min_top=140.0))
        landed = False
        for _ in range(40):
            flier.step(0.05, tracker, 0.0, flier.facing)
            self.assertGreaterEqual(flier.y, 140.0)
            if flier.just_landed:
                landed = True
                break
        self.assertTrue(landed)
        self.assertEqual(flier.attached.hwnd, 12)
        self.assertAlmostEqual(flier.y, 220.0)

    def test_maximize_window_while_perched_drops_cleanly_to_taskbar(self) -> None:
        tracker = FakeTracker()
        tracker._monitors = [MonitorArea(0, (0, 0, 2560, 1600), (0, 0, 2560, 1528), True)]
        small_rect = (300, 260, 1600, 1100)
        tracker.rects[20] = small_rect
        tracker.wins = [TrackedWindow(20, small_rect, z=0)]
        tight_anchors = {**ANCHORS, "foot_y": 238, "sit_y": 238, "body_half_width": 45, "body_height": 140}

        body = Body((256, 256), tight_anchors, scale=0.85)
        body.attach_window(small_rect, 20, 1450)
        body.set_posture("sit")
        # Sitting must keep exact same window origin as standing (no downward dip)
        sit_origin = body.window_origin()
        body.set_posture("idle")
        idle_origin = body.window_origin()
        self.assertAlmostEqual(sit_origin[1], idle_origin[1])

        # Now user maximizes the window to cover the full work area!
        max_rect = (0, 0, 2560, 1528)
        tracker.rects[20] = max_rect
        tracker.wins = [TrackedWindow(20, max_rect, z=0)]
        for _ in range(120):
            body.step(0.033, tracker, 0.0, "right")
            self.assertGreaterEqual(body.x, body.margin_x - 1e-6)
            self.assertLessEqual(body.x, 2560.0 - body.margin_x + 1e-6)
            self.assertLessEqual(body.y, 1528.0 + 1e-6)
        self.assertIsNotNone(body.attached)
        self.assertEqual(body.attached.kind, "taskbar")
        self.assertAlmostEqual(body.y, 1528.0)


if __name__ == "__main__":
    unittest.main()
