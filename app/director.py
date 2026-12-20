"""Smart desktop window parkour planner and Trio taskbar-parade director.

Pure Python logic (no Win32 imports) so both window parkour decisions and
the trio walk -> one-by-one distraction -> free roam -> regroup lifecycle
can be verified deterministically in unit tests.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from app.window_tracker import MonitorArea, TrackedWindow, monitor_for_x


@dataclass(frozen=True)
class ParkourPlan:
    action: str  # "climb" | "jump" | "fly"
    hwnd: int
    rect: tuple[int, int, int, int]
    target_x: float
    target_y: float
    min_top: float
    side: str | None = None
    climb_speed: float = 120.0
    fly_duration: float = 1.05


def _point_occluded(
    x: float,
    y: float,
    target_z: int,
    windows: list[TrackedWindow],
    ignore_hwnd: int,
) -> bool:
    for other in windows:
        if other.z >= target_z or other.hwnd == ignore_hwnd:
            continue
        left, top, right, bottom = other.rect
        if left <= x <= right and top <= y <= bottom:
            return True
    return False


def _window_parkour_candidates(
    body,
    windows: list[TrackedWindow],
    monitors: list[MonitorArea],
) -> list[tuple[float, TrackedWindow, MonitorArea, float, float, float]]:
    """Return scored reachable windows inside the interior display work area."""
    if not windows or not monitors:
        return []
    current_hwnd = (
        body.attached.hwnd
        if (body.attached is not None and body.attached.kind == "window")
        else None
    )
    on_window = current_hwnd is not None
    min_width = max(90.0, body.margin_x * 2.15)
    scored: list[tuple[float, TrackedWindow, MonitorArea, float, float, float]] = []

    for win in windows:
        if current_hwnd and win.hwnd == current_hwnd:
            continue
        left, top, right, bottom = win.rect
        if right <= left or bottom <= top:
            continue
        mid_x = (float(left) + float(right)) * 0.5
        mon = monitor_for_x(mid_x, monitors)
        if mon is None:
            continue
        vis_left = max(float(left), float(mon.work[0]))
        vis_right = min(float(right), float(mon.work[2]))
        vis_width = vis_right - vis_left
        if vis_width < min_width:
            continue

        min_top = float(mon.work[1]) + max(36.0, body.top_clearance)
        max_top = float(mon.work[3]) - 24.0
        if float(top) < min_top or float(top) > max_top:
            continue

        dy = body.y - float(top)
        # From taskbar: target must be above; from another window: allow horizontal/downward parkour too.
        if not on_window and dy < 32.0:
            continue
        if on_window and dy < -240.0:
            continue

        pad = min(max(body.margin_x + 6.0, 28.0), vis_width * 0.35)
        span_lo = vis_left + pad
        span_hi = vis_right - pad
        if span_hi < span_lo:
            span_lo = span_hi = (vis_left + vis_right) * 0.5

        nearest_x = min(max(body.x, span_lo), span_hi)
        # Ensure at least one landing spot on the visible window top is unoccluded.
        probes = [nearest_x, (span_lo + span_hi) * 0.5, span_lo, span_hi]
        open_x = next(
            (px for px in probes if not _point_occluded(px, float(top), win.z, windows, win.hwnd)),
            None,
        )
        if open_x is None:
            continue

        mon_w = max(1.0, float(mon.work[2] - mon.work[0]))
        mon_h = max(1.0, float(mon.work[3] - mon.work[1]))
        width_ratio = vis_width / mon_w
        area_ratio = (vis_width * float(bottom - top)) / (mon_w * mon_h)

        # Strongly prioritize restored / smaller application windows for parkour!
        score = 1.0
        if width_ratio < 0.84 and area_ratio < 0.72:
            score += 3.2
            if width_ratio < 0.60:
                score += 1.2
        elif width_ratio < 0.94:
            score += 1.0

        horiz_dist = abs(open_x - body.x)
        score += max(0.0, 2.2 - horiz_dist / 360.0)
        if 40.0 <= dy <= 420.0:
            score += 1.0
        # Slight bonus for higher z-order (front-most) apps
        score += max(0.0, 1.0 - win.z * 0.12)
        scored.append((score, win, mon, span_lo, span_hi, min_top))

    scored.sort(key=lambda item: item[0], reverse=True)
    return scored


def has_parkour_window(
    body,
    windows: list[TrackedWindow],
    monitors: list[MonitorArea],
) -> bool:
    """Fast check whether at least one open window is reachable for parkour."""
    return bool(_window_parkour_candidates(body, windows, monitors))


def plan_parkour(
    body,
    windows: list[TrackedWindow],
    monitors: list[MonitorArea],
    rng=None,
    climb_speed: float = 120.0,
) -> ParkourPlan | None:
    """Pick the smartest parkour move (wall climb, parabolic jump, or buoyant fly-up)."""
    candidates = _window_parkour_candidates(body, windows, monitors)
    if not candidates:
        return None
    rng = rng or random.Random()

    # Pick weighted from the top 3 highest-scoring windows (favoring small restored apps)
    pool = candidates[:3]
    total = sum(max(0.1, item[0]) for item in pool)
    roll = float(rng.random()) * total
    chosen = pool[0]
    acc = 0.0
    for item in pool:
        acc += max(0.1, item[0])
        if roll <= acc:
            chosen = item
            break

    _score, win, mon, span_lo, span_hi, min_top = chosen
    left, top, right, bottom = win.rect
    dy = body.y - float(top)

    # Choose a varied target landing point on the window top (avoiding occluded spots)
    nearest_x = min(max(body.x, span_lo), span_hi)
    span = max(0.0, span_hi - span_lo)
    jitter = (float(rng.random()) - 0.5) * min(160.0, span)
    target_x = min(max(nearest_x + jitter, span_lo), span_hi)
    if _point_occluded(target_x, float(top), win.z, windows, win.hwnd):
        target_x = nearest_x

    # 1. Check if wall-climbing up the left or right edge of this window is physically possible
    climb_side: str | None = None
    if dy >= 48.0 and body.y <= float(bottom) + 95.0:
        left_ok = (
            float(left) >= float(mon.work[0]) + body.margin_x * 0.5
            and abs(body.x - float(left)) <= 145.0
            and not _point_occluded(float(left), (float(top) + min(body.y, float(bottom))) * 0.5, win.z, windows, win.hwnd)
        )
        right_ok = (
            float(right) <= float(mon.work[2]) - body.margin_x * 0.5
            and abs(body.x - float(right)) <= 145.0
            and not _point_occluded(float(right), (float(top) + min(body.y, float(bottom))) * 0.5, win.z, windows, win.hwnd)
        )
        if left_ok and right_ok:
            climb_side = "left" if abs(body.x - float(left)) <= abs(body.x - float(right)) else "right"
        elif left_ok:
            climb_side = "left"
        elif right_ok:
            climb_side = "right"

    if climb_side is not None:
        # Very likely to climb when right beside a window wall (especially taller ones)
        climb_chance = 0.85 if dy > 260.0 else 0.65
        if float(rng.random()) < climb_chance:
            return ParkourPlan(
                action="climb",
                hwnd=win.hwnd,
                rect=win.rect,
                target_x=target_x,
                target_y=float(top),
                min_top=min_top,
                side=climb_side,
                climb_speed=float(climb_speed),
            )

    # 2. Decide between parabolic parkour jump vs buoyant high fly-up
    dx = abs(target_x - body.x)
    can_jump = (-240.0 <= dy <= 265.0) and dx <= 390.0
    if not can_jump or float(rng.random()) < 0.38:
        dist = (dx * dx + dy * dy) ** 0.5
        fly_dur = max(0.70, min(1.60, 0.55 + dist / 480.0))
        return ParkourPlan(
            action="fly",
            hwnd=win.hwnd,
            rect=win.rect,
            target_x=target_x,
            target_y=float(top),
            min_top=min_top,
            fly_duration=fly_dur,
        )

    return ParkourPlan(
        action="jump",
        hwnd=win.hwnd,
        rect=win.rect,
        target_x=target_x,
        target_y=float(top),
        min_top=min_top,
    )


def execute_parkour(body, behavior, plan: ParkourPlan) -> bool:
    """Apply a ParkourPlan to a Body and sync its Behavior animation state."""
    if plan.action == "climb" and plan.side in ("left", "right"):
        if body.start_climb(plan.hwnd, plan.rect, plan.side, speed=plan.climb_speed):
            behavior.facing = body.facing
            behavior.transition("walk")
            return True
        return False
    if plan.action == "fly":
        if body.start_fly_to(
            plan.hwnd,
            plan.target_x,
            plan.target_y,
            duration=plan.fly_duration,
            min_top=plan.min_top,
        ):
            behavior.facing = body.facing
            behavior.transition("fall")
            return True
        return False
    # Parabolic jump
    behavior.facing = "right" if plan.target_x >= body.x else "left"
    body.facing = behavior.facing
    arc_extra = min(105.0, max(36.0, abs(body.y - plan.target_y) * 0.35 + 48.0))
    if body.leap_to(plan.target_x, plan.target_y, arc_extra=arc_extra, min_top=plan.min_top):
        behavior.transition("fall")
        return True
    return False


class TrioDirector:
    """Coordinates periodic taskbar trio walks and one-by-one curious distractions.

    Phases:
      - ``parade``:   All active parade members walk together along the taskbar in
                      formation (leader in front, companions trailing behind).
      - ``peel_off``: One by one, members get distracted and peel off to do their
                      own curious activities or window parkour while the others
                      keep strolling together.
      - ``roam``:     Everyone is completely independent (window parkour, cursor
                      curiosity, ball/leaf/umbrella play).
      - ``gather``:   Periodically calls everyone gently back down to the taskbar
                      into formation behind the leader, then begins ``parade``.
    """

    def __init__(self, actor_count: int, rng=None) -> None:
        self.actor_count = max(1, int(actor_count))
        self.rng = rng or random.Random()
        self.phase: str = "parade"
        self.parade_facing: str = "right"
        self.parade_members: set[int] = set(range(self.actor_count))
        self.peel_queue: list[int] = []
        self.phase_timer: float = 0.0
        self.parade_hold: float = self._rand(6.0, 9.0)
        self.next_peel_in: float = 0.0
        self.roam_duration: float = self._rand(28.0, 44.0)
        self.gather_timeout: float = 10.0

    def _rand(self, lo: float, hi: float) -> float:
        return lo + (hi - lo) * float(self.rng.random())

    def reset_to_parade(self, facing: str = "right") -> None:
        self.phase = "parade"
        self.parade_facing = facing if facing in ("left", "right") else "right"
        self.parade_members = set(range(self.actor_count))
        self.peel_queue = []
        self.phase_timer = 0.0
        self.parade_hold = self._rand(6.5, 10.5)
        self.next_peel_in = 0.0

    def is_in_parade(self, actor_idx: int) -> bool:
        return self.phase in ("parade", "peel_off") and actor_idx in self.parade_members

    def is_gathering(self) -> bool:
        return self.phase == "gather"

    def notify_user_interaction(self, actor_idx: int) -> None:
        """Immediately free an actor if the user grabs, clicks, or pets them."""
        self.parade_members.discard(actor_idx)
        if actor_idx in self.peel_queue:
            self.peel_queue.remove(actor_idx)
        if self.phase in ("parade", "peel_off") and not self.parade_members:
            self._enter_roam()

    def update(self, dt: float, all_gathered: bool = False) -> list[int]:
        """Advance timers and return any actor indices distracted on this tick."""
        distracted: list[int] = []
        self.phase_timer += max(0.0, float(dt))

        if self.phase == "parade":
            if self.phase_timer >= self.parade_hold:
                self._enter_peel_off()
        elif self.phase == "peel_off":
            if not self.peel_queue:
                self._enter_roam()
            else:
                self.next_peel_in -= max(0.0, float(dt))
                if self.next_peel_in <= 0.0:
                    idx = self.peel_queue.pop(0)
                    if idx in self.parade_members:
                        self.parade_members.discard(idx)
                        distracted.append(idx)
                    if self.peel_queue:
                        # Stagger the next distraction so they peel off visibly one by one!
                        self.next_peel_in = self._rand(3.2, 5.8)
                    else:
                        self._enter_roam()
        elif self.phase == "roam":
            if self.phase_timer >= self.roam_duration:
                self._enter_gather()
        elif self.phase == "gather":
            if all_gathered or self.phase_timer >= self.gather_timeout:
                self.reset_to_parade(self.parade_facing)

        return distracted

    def _enter_peel_off(self) -> None:
        self.phase = "peel_off"
        self.phase_timer = 0.0
        # Build one-by-one distraction order: smallest companion usually wanders off first, leader last
        companions = [i for i in range(self.actor_count - 1, 0, -1) if i in self.parade_members]
        if len(companions) >= 2 and float(self.rng.random()) < 0.30:
            companions.reverse()
        queue = list(companions)
        if 0 in self.parade_members:
            queue.append(0)
        self.peel_queue = queue
        self.next_peel_in = 0.35

    def _enter_roam(self) -> None:
        self.phase = "roam"
        self.phase_timer = 0.0
        self.parade_members.clear()
        self.peel_queue.clear()
        self.roam_duration = self._rand(28.0, 44.0)

    def _enter_gather(self) -> None:
        self.phase = "gather"
        self.phase_timer = 0.0
        self.parade_members.clear()
        self.peel_queue.clear()
        self.gather_timeout = 10.0
        if float(self.rng.random()) < 0.5:
            self.parade_facing = "left" if self.parade_facing == "right" else "right"
