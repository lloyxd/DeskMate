"""Gravity, throw velocity, monitor bounce, and drift-free surface attachment."""

from __future__ import annotations

from dataclasses import replace

from app.window_tracker import Landing, MonitorArea, SurfaceRef, monitor_for_x

GRAVITY = 1600.0
TERMINAL_VELOCITY = 1400.0
MAX_THROW_SPEED = 1800.0
BOUNCE_DAMPING = 0.45


def anchor_mode_for(state: str) -> str:
    if state == "sit":
        return "sit"
    if state == "grab":
        return "grab"
    if state == "peek":
        return "peek"
    return "foot"


def anchor_point(mode: str, facing: str, frame_size: tuple[float, float], anchors: dict) -> tuple[float, float]:
    width = float(frame_size[0])
    if mode == "sit":
        ax, ay = width / 2.0, float(anchors["sit_y"])
    elif mode == "grab":
        grab = anchors["grab_point"]
        ax, ay = float(grab[0]), float(grab[1])
    elif mode == "peek":
        ax, ay = float(anchors["peek_edge_x"]), float(anchors["foot_y"])
    else:
        ax, ay = width / 2.0, float(anchors["foot_y"])
    if facing == "left":
        ax = width - ax
    return ax, ay


def anchor_to_origin(anchor_x, anchor_y, mode, facing, scale, frame_size, anchors) -> tuple[float, float]:
    ax, ay = anchor_point(mode, facing, frame_size, anchors)
    return anchor_x - ax * scale, anchor_y - ay * scale


def origin_to_anchor(origin_x, origin_y, mode, facing, scale, frame_size, anchors) -> tuple[float, float]:
    ax, ay = anchor_point(mode, facing, frame_size, anchors)
    return origin_x + ax * scale, origin_y + ay * scale


def clamp_throw(vx: float, vy: float) -> tuple[float, float]:
    speed = (vx * vx + vy * vy) ** 0.5
    if speed > MAX_THROW_SPEED and speed > 0:
        scale = MAX_THROW_SPEED / speed
        return vx * scale, vy * scale
    return vx, vy


class Body:
    """Screen-space anchor for the feet, hips, grab point, or peek point."""

    def __init__(
        self,
        frame_size,
        anchors,
        scale: float = 1.0,
        facing: str = "right",
        x: float = 0.0,
        y: float = 0.0,
        gravity_scale: float = 1.0,
    ):
        self.frame_size = (float(frame_size[0]), float(frame_size[1]))
        self.anchors = _normalize_anchors(anchors)
        self.scale = float(scale)
        self.facing = facing if facing in ("left", "right") else "right"
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.anchor_mode = "foot"
        self.posture = "idle"
        self.attached: SurfaceRef | None = None
        self.surface_y = float(y)
        self.min_land_y: float | None = None
        self.just_landed = False
        self.lost_surface = False
        self.impact_speed = 0.0
        self.at_left_edge = False
        self.at_right_edge = False
        self.gravity_scale = _positive_scale(gravity_scale, 1.0)
        self._span_left = 0.0
        self._span_right = 0.0
        self._raw_span_left = 0.0
        # Active parkour climb / fly-up motion state
        self._climb: dict | None = None
        self._fly: dict | None = None

    @property
    def pixel_width(self) -> float:
        return self.frame_size[0] * self.scale

    @property
    def margin_x(self) -> float:
        """Exact visible half-width used for tight interior display border clamping."""
        custom = self.anchors.get("body_half_width")
        if custom is not None and custom > 0:
            return float(custom) * self.scale
        return self.pixel_width * 0.5

    @property
    def top_clearance(self) -> float:
        """Visible height above foot_y so head/ears never clip above the display top border."""
        custom = self.anchors.get("body_height")
        if custom is not None and custom > 0:
            return float(custom) * self.scale
        return 0.0

    @property
    def is_parkour_moving(self) -> bool:
        return self._climb is not None or self._fly is not None

    def cancel_parkour(self) -> None:
        self._climb = None
        self._fly = None

    def set_scale(self, scale: float) -> None:
        self.scale = float(scale)

    def adopt(self, frame_size, anchors, scale: float | None = None, gravity_scale: float | None = None) -> None:
        self.frame_size = (float(frame_size[0]), float(frame_size[1]))
        self.anchors = _normalize_anchors(anchors)
        if scale is not None:
            self.scale = float(scale)
        if gravity_scale is not None:
            self.gravity_scale = _positive_scale(gravity_scale, 1.0)

    def window_origin(self) -> tuple[float, float]:
        return anchor_to_origin(
            self.x, self.y, self.anchor_mode, self.facing, self.scale, self.frame_size, self.anchors
        )

    def grab_offset(self) -> tuple[float, float]:
        ax, ay = anchor_point("grab", self.facing, self.frame_size, self.anchors)
        return ax * self.scale, ay * self.scale

    def retarget_anchor(self, mode: str) -> None:
        if mode == self.anchor_mode:
            return
        origin_x, origin_y = self.window_origin()
        self.anchor_mode = mode
        self.x, self.y = origin_to_anchor(
            origin_x, origin_y, mode, self.facing, self.scale, self.frame_size, self.anchors
        )

    def set_posture(self, state: str) -> None:
        mode = anchor_mode_for(state)
        self.retarget_anchor(mode)
        self.posture = state
        if self.attached is not None and self.attached.kind in ("window", "taskbar") and mode in ("foot", "sit"):
            self.y = self.surface_y

    def begin_grab(self, cursor_x: float, cursor_y: float) -> None:
        self.cancel_parkour()
        self.attached = None
        self.min_land_y = None
        self.anchor_mode = "grab"
        self.posture = "grab"
        self.x = float(cursor_x)
        self.y = float(cursor_y)
        self.vx = 0.0
        self.vy = 0.0

    def release_throw(self, vx: float, vy: float) -> None:
        self.cancel_parkour()
        origin_x, origin_y = self.window_origin()
        self.anchor_mode = "foot"
        self.x, self.y = origin_to_anchor(
            origin_x, origin_y, "foot", self.facing, self.scale, self.frame_size, self.anchors
        )
        self.vx, self.vy = clamp_throw(float(vx), float(vy))
        self.attached = None
        self.min_land_y = None
        self.posture = "fall"

    def hop_down(self, vx: float) -> None:
        self.cancel_parkour()
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.attached = None
        self.min_land_y = self.y + 2.0
        self.vx = float(vx)
        self.vy = 80.0
        self.posture = "fall"

    def leap_to(self, target_x: float, target_y: float, arc_extra: float = 85.0, min_top: float | None = None) -> bool:
        """Launch in a parabolic arc to land cleanly onto a target surface (e.g. an open window)."""
        self.cancel_parkour()
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        g = GRAVITY * self.gravity_scale
        if g <= 1.0:
            return False
        start_x, start_y = self.x, self.y
        peak_y = min(start_y, float(target_y)) - max(24.0, float(arc_extra))
        if min_top is not None:
            peak_y = max(float(min_top), peak_y)
        rise = max(8.0, start_y - peak_y)
        fall = max(8.0, float(target_y) - peak_y)
        vy0 = -(2.0 * g * rise) ** 0.5
        t_up = -vy0 / g
        t_down = (2.0 * fall / g) ** 0.5
        flight_t = max(0.25, t_up + t_down)
        vx0 = (float(target_x) - start_x) / flight_t
        vx0, vy0 = clamp_throw(vx0, vy0)
        self.attached = None
        self.min_land_y = None
        self.vx = vx0
        self.vy = vy0
        self.posture = "fall"
        return True

    def start_climb(self, hwnd: int, rect: tuple[int, int, int, int], side: str, speed: float = 115.0) -> bool:
        """Climb up the left or right wall of an open application window, then vault onto its top."""
        left, top, right, bottom = rect
        edge_x = float(left) + self.margin_x * 0.45 if side == "left" else float(right) - self.margin_x * 0.45
        vault_x = float(left) + max(self.margin_x + 6.0, min(64.0, (right - left) * 0.22)) if side == "left" else float(right) - max(self.margin_x + 6.0, min(64.0, (right - left) * 0.22))
        self.cancel_parkour()
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.attached = None
        self.min_land_y = None
        self.vx = 0.0
        self.vy = -abs(float(speed))
        self.facing = "right" if side == "left" else "left"
        self.x = edge_x
        self.y = min(self.y, float(bottom))
        self.posture = "walk"
        self._climb = {
            "hwnd": int(hwnd),
            "side": side,
            "target_y": float(top),
            "vault_x": float(vault_x),
            "speed": max(45.0, float(speed)),
        }
        return True

    def start_fly_to(self, hwnd: int | None, target_x: float, target_y: float, duration: float = 1.15, min_top: float | None = None) -> bool:
        """Buoyant umbrella/leaf fly-up arc onto a high or small open application window."""
        self.cancel_parkour()
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.attached = None
        self.min_land_y = None
        dur = max(0.45, min(2.2, float(duration)))
        arc_peak = min(self.y, float(target_y)) - 58.0
        if min_top is not None:
            arc_peak = max(float(min_top), arc_peak)
        self.facing = "right" if float(target_x) >= self.x else "left"
        self.posture = "fall"
        self._fly = {
            "hwnd": int(hwnd) if hwnd else None,
            "start_x": float(self.x),
            "start_y": float(self.y),
            "target_x": float(target_x),
            "target_y": float(target_y),
            "arc_peak": float(arc_peak),
            "elapsed": 0.0,
            "duration": dur,
        }
        return True

    def detach_fall(self, vx: float = 0.0, vy: float = 40.0) -> None:
        self.cancel_parkour()
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.attached = None
        self.min_land_y = None
        self.vx = float(vx)
        self.vy = float(vy)
        self.posture = "fall"

    def attach_taskbar(self, monitor: MonitorArea, x: float) -> None:
        self.cancel_parkour()
        self._span_left = float(monitor.work[0])
        self._span_right = float(monitor.work[2])
        self._raw_span_left = self._span_left
        self.anchor_mode = "foot"
        self.surface_y = float(monitor.work[3])
        lo, hi = self._limits(self._span_left, self._span_right)
        self.x = min(max(float(x), lo), hi)
        self.y = self.surface_y
        self.attached = SurfaceRef(
            "taskbar", monitor_index=monitor.index, rel_x=self.x - self._raw_span_left
        )
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None

    def attach_window(self, rect, hwnd: int, x: float) -> None:
        self.cancel_parkour()
        left, top, right, _bottom = rect
        self._span_left = float(left)
        self._span_right = float(right)
        self._raw_span_left = float(left)
        self.anchor_mode = "foot"
        self.surface_y = float(top)
        lo, hi = self._limits(self._span_left, self._span_right)
        self.x = min(max(float(x), lo), hi)
        self.y = self.surface_y
        self.attached = SurfaceRef("window", hwnd=int(hwnd), rel_x=self.x - self._raw_span_left)
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None

    def attach_peek(self, edge) -> None:
        self.cancel_parkour()
        self.attached = SurfaceRef(
            "peek",
            monitor_index=edge.monitor_index,
            hwnd=edge.hwnd,
            rel_y=float(edge.rel_y),
            side=edge.side,
        )
        self.anchor_mode = "peek"
        self.posture = "peek"
        self.x = float(edge.x)
        self.y = float(edge.y)
        self.surface_y = self.y
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None

    def step(self, dt: float, tracker, walk_speed: float = 0.0, facing: str | None = None) -> None:
        self.just_landed = False
        self.lost_surface = False
        self.at_left_edge = False
        self.at_right_edge = False
        if facing in ("left", "right"):
            self.facing = facing
        if dt < 0:
            dt = 0.0
        if self.posture == "grab" or self.anchor_mode == "grab":
            return
        if self._climb is not None:
            self._step_climb(dt, tracker)
            return
        if self._fly is not None:
            self._step_fly(dt, tracker)
            return
        if self.attached is not None:
            self._ride(dt, tracker)
            if self.attached is not None and walk_speed and not self.just_landed:
                self._slide(dt, walk_speed)
            return
        self._integrate_free(dt, tracker)

    def _step_climb(self, dt: float, tracker) -> None:
        info = self._climb
        if info is None:
            return
        rect = tracker.get_window_rect(info["hwnd"])
        if rect is None:
            self._climb = None
            self.detach_fall(0.0, 40.0)
            return
        left, top, right, _bottom = rect
        monitors = list(tracker.monitors())
        edge_x = float(left) + self.margin_x * 0.45 if info["side"] == "left" else float(right) - self.margin_x * 0.45
        self.x = edge_x
        self.vx = 0.0
        self.vy = -float(info["speed"])
        self.y += self.vy * dt
        self._clamp_interior_position(monitors, include_bottom=False)
        if self.y <= float(top) + 2.0:
            vault_x = float(left) + max(self.margin_x + 4.0, min(64.0, (right - left) * 0.22)) if info["side"] == "left" else float(right) - max(self.margin_x + 4.0, min(64.0, (right - left) * 0.22))
            self._climb = None
            self.attach_window(rect, info["hwnd"], vault_x)
            self._clamp_attached_to_monitor(monitors)
            self.just_landed = True
            self.impact_speed = 60.0

    def _step_fly(self, dt: float, tracker) -> None:
        info = self._fly
        if info is None:
            return
        monitors = list(tracker.monitors())
        # Refresh moving window target if still open
        hwnd = info.get("hwnd")
        rect = tracker.get_window_rect(hwnd) if hwnd else None
        if hwnd and rect is None:
            self._fly = None
            self.detach_fall(self.vx * 0.4, 30.0)
            return
        if rect is not None:
            left, top, right, _bottom = rect
            tx = min(max(info["target_x"], float(left) + self.margin_x), float(right) - self.margin_x)
            info["target_x"] = tx
            info["target_y"] = float(top)
        info["elapsed"] += dt
        u = min(1.0, info["elapsed"] / max(0.05, info["duration"]))
        # Smooth ease-in-out horizontal + quadratic Bezier buoyant vertical arc
        su = u * u * (3.0 - 2.0 * u)
        prev_x, prev_y = self.x, self.y
        self.x = info["start_x"] + (info["target_x"] - info["start_x"]) * su
        ctrl_y = info["arc_peak"] * 2.0 - 0.5 * (info["start_y"] + info["target_y"])
        omt = 1.0 - u
        self.y = omt * omt * info["start_y"] + 2.0 * omt * u * ctrl_y + u * u * info["target_y"]
        if dt > 1e-6:
            self.vx = (self.x - prev_x) / dt
            self.vy = (self.y - prev_y) / dt
        self._clamp_interior_position(monitors, include_bottom=False)
        if u >= 1.0:
            self._fly = None
            if hwnd and rect is not None:
                self.attach_window(rect, hwnd, self.x)
                self._clamp_attached_to_monitor(monitors)
            else:
                mon = monitor_for_x(self.x, monitors)
                if mon is not None:
                    self.attach_taskbar(mon, self.x)
            self.just_landed = True
            self.impact_speed = 70.0

    def _ride(self, dt: float, tracker) -> None:
        ref = self.attached
        if ref is None:
            return
        if ref.kind == "taskbar":
            monitor = tracker.monitor_by_index(ref.monitor_index)
            if monitor is None:
                self._drop(dt, tracker)
                return
            self._span_left = float(monitor.work[0])
            self._span_right = float(monitor.work[2])
            self._raw_span_left = self._span_left
            self.surface_y = float(monitor.work[3])
            self.y = self.surface_y
            self.x = self._raw_span_left + ref.rel_x
            self._clamp_span()
            return
        if ref.kind == "window":
            rect = tracker.get_window_rect(ref.hwnd)
            if rect is None:
                self._drop(dt, tracker)
                return
            monitors = list(tracker.monitors())
            raw_left, win_top, raw_right = float(rect[0]), float(rect[1]), float(rect[2])
            win_left, win_right = raw_left, raw_right
            mon = monitor_for_x((win_left + win_right) * 0.5, monitors)
            if mon is not None:
                # Box window surface strictly inside the interior display work area!
                win_left = max(win_left, float(mon.work[0]))
                win_right = min(win_right, float(mon.work[2]))
                if (
                    win_right <= win_left + 12.0
                    or win_top < float(mon.work[1]) + self.top_clearance - 6.0
                    or win_top > float(mon.work[3])
                ):
                    lo, hi = self._limits(float(mon.work[0]), float(mon.work[2]))
                    self.x = min(max(self.x, lo), hi)
                    self._drop(dt, tracker)
                    return
            self._span_left = win_left
            self._span_right = win_right
            self._raw_span_left = raw_left
            self.surface_y = win_top
            self.y = self.surface_y
            self.x = raw_left + ref.rel_x
            self._clamp_span()
            return
        if ref.kind == "peek":
            self._ride_peek(dt, tracker, ref)

    def _ride_peek(self, dt: float, tracker, ref: SurfaceRef) -> None:
        monitors = list(tracker.monitors())
        if ref.hwnd:
            rect = tracker.get_window_rect(ref.hwnd)
            if rect is None:
                self._drop(dt, tracker)
                return
            top, bottom = float(rect[1]), float(rect[3])
            edge_x = float(rect[0] if ref.side == "left" else rect[2])
        else:
            monitor = tracker.monitor_by_index(ref.monitor_index)
            if monitor is None:
                self._drop(dt, tracker)
                return
            top, bottom = float(monitor.work[1]), float(monitor.work[3])
            edge_x = float(monitor.work[0] if ref.side == "left" else monitor.work[2])
        span = max(1.0, bottom - top)
        self.x = edge_x
        self.y = top + float(ref.rel_y) * span
        # Keep peek strictly inside the interior monitor work area so characters never disappear off-screen
        mon = tracker.monitor_by_index(ref.monitor_index) or monitor_for_x(self.x, monitors)
        if mon is not None:
            if ref.hwnd and (
                (ref.side == "left" and edge_x <= float(mon.work[0]) + self.margin_x)
                or (ref.side == "right" and edge_x >= float(mon.work[2]) - self.margin_x)
            ):
                lo, hi = self._limits(float(mon.work[0]), float(mon.work[2]))
                self.x = min(max(self.x, lo), hi)
                self._drop(dt, tracker)
                return
            min_y = float(mon.work[1]) + max(24.0, self.top_clearance)
            max_y = float(mon.work[3]) - 6.0
            if max_y >= min_y:
                self.y = min(max(self.y, min_y), max_y)
            self.x = min(max(self.x, float(mon.work[0])), float(mon.work[2]))
        self.surface_y = self.y

    def _drop(self, dt: float, tracker) -> None:
        self.attached = None
        self.lost_surface = True
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.posture = "fall"
        if self.vy < 30.0:
            self.vy = 30.0
        self._integrate_free(dt, tracker)
        if self.attached is not None:
            self.lost_surface = False

    def _slide(self, dt: float, speed: float) -> None:
        direction = -1.0 if self.facing == "left" else 1.0
        self.x += direction * float(speed) * dt
        self._clamp_span()

    def _clamp_span(self) -> None:
        lo, hi = self._limits(self._span_left, self._span_right)
        if self.x < lo:
            self.x = lo
        elif self.x > hi:
            self.x = hi
        self.at_left_edge = self.x <= lo + 0.75
        self.at_right_edge = self.x >= hi - 0.75
        if self.attached is not None and self.attached.kind in ("window", "taskbar"):
            self.attached = replace(self.attached, rel_x=self.x - self._raw_span_left)

    def _take_landing(self, hit: Landing, impact: float) -> None:
        self.attached = hit.surface
        self.surface_y = float(hit.y)
        self.y = self.surface_y
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None
        self.just_landed = True
        self.impact_speed = max(0.0, float(impact))
        if hit.surface.kind == "window":
            raw_left = self.x - float(hit.surface.rel_x)
            self._raw_span_left = raw_left
            self._span_left = raw_left
            self._span_right = max(raw_left + self.margin_x * 2.0, self.x + self.margin_x)
        elif hit.surface.kind == "taskbar":
            raw_left = self.x - float(hit.surface.rel_x)
            self._raw_span_left = raw_left
            self._span_left = raw_left
            self._span_right = max(raw_left + self.margin_x * 2.0, self.x + self.margin_x)

    def _integrate_free(self, dt: float, tracker) -> None:
        prev_y = self.y
        gravity = GRAVITY * self.gravity_scale
        terminal = TERMINAL_VELOCITY * max(0.18, self.gravity_scale)
        self.vy = min(terminal, self.vy + gravity * dt)
        self.x += self.vx * dt
        self.y += self.vy * dt
        monitors = list(tracker.monitors())
        self._bounce(monitors)
        hit = tracker.find_landing_surface(self.x, prev_y, self.y, self.min_land_y)
        if hit is not None and hit.surface.kind == "window":
            mon = monitor_for_x(self.x, monitors)
            if mon is not None and hit.y < float(mon.work[1]) + self.top_clearance - 6.0:
                hit = None
        if hit is None:
            monitor = monitor_for_x(self.x, monitors)
            if monitor is not None:
                floor = float(monitor.work[3])
                # Always catch the interior taskbar floor — never let a character fall off the bottom!
                if self.y >= floor:
                    hit = Landing(
                        y=floor,
                        surface=SurfaceRef(
                            "taskbar",
                            monitor_index=monitor.index,
                            rel_x=self.x - monitor.work[0],
                        ),
                    )
        if hit is not None:
            self._take_landing(hit, self.vy)
            self._clamp_attached_to_monitor(monitors)

    def _clamp_attached_to_monitor(self, monitors: list[MonitorArea]) -> None:
        if not monitors or self.attached is None:
            return
        mon = monitor_for_x(self.x, monitors)
        if mon is None:
            return
        lo, hi = self._limits(float(mon.work[0]), float(mon.work[2]))
        if self.x < lo:
            self.x = lo
        elif self.x > hi:
            self.x = hi
        if self.attached.kind == "taskbar":
            self._span_left = float(mon.work[0])
            self._span_right = float(mon.work[2])
            self._raw_span_left = self._span_left
            self.attached = replace(self.attached, monitor_index=mon.index, rel_x=self.x - self._raw_span_left)
        elif self.attached.kind == "window":
            self._span_left = max(self._span_left, float(mon.work[0]))
            self._span_right = min(self._span_right, float(mon.work[2]))
            self.attached = replace(self.attached, rel_x=self.x - self._raw_span_left)

    def _clamp_interior_position(self, monitors: list[MonitorArea], include_bottom: bool = True) -> None:
        if not monitors:
            return
        half = self.margin_x
        raw_left = min(monitor.work[0] for monitor in monitors)
        raw_right = max(monitor.work[2] for monitor in monitors)
        if raw_right - raw_left <= half * 2.0:
            self.x = (raw_left + raw_right) / 2.0
            self.vx = 0.0
        else:
            left = raw_left + half
            right = raw_right - half
            if self.x < left:
                self.x = left
                if self.vx < 0:
                    self.vx = -self.vx * BOUNCE_DAMPING
            elif self.x > right:
                self.x = right
                if self.vx > 0:
                    self.vx = -self.vx * BOUNCE_DAMPING
        mon = monitor_for_x(self.x, monitors)
        top = (float(mon.work[1]) if mon is not None else min(monitor.work[1] for monitor in monitors)) + self.top_clearance
        if self.y < top:
            self.y = top
            if self.vy < 0:
                self.vy = -self.vy * BOUNCE_DAMPING
        if include_bottom and mon is not None and self.y > float(mon.work[3]):
            self.y = float(mon.work[3])

    def _bounce(self, monitors: list[MonitorArea]) -> None:
        self._clamp_interior_position(monitors, include_bottom=False)

    def _limits(self, left: float, right: float) -> tuple[float, float]:
        half = self.margin_x
        if right - left <= half * 2.0:
            mid = (left + right) / 2.0
            return mid, mid
        return left + half, right - half


def _positive_scale(value: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number <= 0.0:
        return default
    return number


def _normalize_anchors(anchors: dict) -> dict:
    grab = anchors["grab_point"]
    result = {
        "foot_y": float(anchors["foot_y"]),
        "sit_y": float(anchors["sit_y"]),
        "grab_point": (float(grab[0]), float(grab[1])),
        "peek_edge_x": float(anchors["peek_edge_x"]),
    }
    for key in ("body_half_width", "body_height"):
        if key in anchors and anchors[key] is not None:
            try:
                val = float(anchors[key])
                if val > 0.0 and val == val:
                    result[key] = val
            except (TypeError, ValueError):
                pass
    return result
