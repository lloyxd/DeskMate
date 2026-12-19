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

    @property
    def pixel_width(self) -> float:
        return self.frame_size[0] * self.scale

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
        self.attached = None
        self.min_land_y = None
        self.anchor_mode = "grab"
        self.posture = "grab"
        self.x = float(cursor_x)
        self.y = float(cursor_y)
        self.vx = 0.0
        self.vy = 0.0

    def release_throw(self, vx: float, vy: float) -> None:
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
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.attached = None
        self.min_land_y = self.y + 2.0
        self.vx = float(vx)
        self.vy = 80.0
        self.posture = "fall"

    def detach_fall(self, vx: float = 0.0, vy: float = 40.0) -> None:
        if self.anchor_mode != "foot":
            self.retarget_anchor("foot")
        self.attached = None
        self.min_land_y = None
        self.vx = float(vx)
        self.vy = float(vy)
        self.posture = "fall"

    def attach_taskbar(self, monitor: MonitorArea, x: float) -> None:
        self._span_left = float(monitor.work[0])
        self._span_right = float(monitor.work[2])
        self.anchor_mode = "foot"
        self.surface_y = float(monitor.work[3])
        lo, hi = self._limits(self._span_left, self._span_right)
        self.x = min(max(float(x), lo), hi)
        self.y = self.surface_y
        self.attached = SurfaceRef(
            "taskbar", monitor_index=monitor.index, rel_x=self.x - self._span_left
        )
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None

    def attach_window(self, rect, hwnd: int, x: float) -> None:
        left, top, right, _bottom = rect
        self._span_left = float(left)
        self._span_right = float(right)
        self.anchor_mode = "foot"
        self.surface_y = float(top)
        lo, hi = self._limits(self._span_left, self._span_right)
        self.x = min(max(float(x), lo), hi)
        self.y = self.surface_y
        self.attached = SurfaceRef("window", hwnd=int(hwnd), rel_x=self.x - self._span_left)
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None

    def attach_peek(self, edge) -> None:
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
        if self.attached is not None:
            self._ride(dt, tracker)
            if self.attached is not None and walk_speed and not self.just_landed:
                self._slide(dt, walk_speed)
            return
        self._integrate_free(dt, tracker)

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
            self.surface_y = float(monitor.work[3])
            self.y = self.surface_y
            self.x = self._span_left + ref.rel_x
            self._clamp_span()
            return
        if ref.kind == "window":
            rect = tracker.get_window_rect(ref.hwnd)
            if rect is None:
                self._drop(dt, tracker)
                return
            self._span_left = float(rect[0])
            self._span_right = float(rect[2])
            self.surface_y = float(rect[1])
            self.y = self.surface_y
            self.x = self._span_left + ref.rel_x
            self._clamp_span()
            return
        if ref.kind == "peek":
            self._ride_peek(dt, tracker, ref)

    def _ride_peek(self, dt: float, tracker, ref: SurfaceRef) -> None:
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
            self.attached = replace(self.attached, rel_x=self.x - self._span_left)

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
        if hit is None:
            monitor = monitor_for_x(self.x, monitors)
            if monitor is not None:
                floor = float(monitor.work[3])
                allow = self.min_land_y is None or floor >= self.min_land_y
                if allow and prev_y <= floor <= self.y:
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

    def _take_landing(self, hit: Landing, impact: float) -> None:
        self.impact_speed = max(0.0, float(impact))
        self.just_landed = True
        self.vx = 0.0
        self.vy = 0.0
        self.min_land_y = None
        self.attached = hit.surface
        self.y = float(hit.y)
        self.surface_y = self.y
        self.anchor_mode = "foot"
        if hit.surface.kind == "window" and hit.surface.hwnd is not None:
            self._span_left = self.x - hit.surface.rel_x
            self._span_right = self._span_left + max(self.pixel_width, 1.0)
        elif hit.surface.kind == "taskbar":
            self._span_left = self.x - hit.surface.rel_x

    def _bounce(self, monitors: list[MonitorArea]) -> None:
        if not monitors:
            return
        half = self.pixel_width * 0.5
        raw_left = min(monitor.rect[0] for monitor in monitors)
        raw_right = max(monitor.rect[2] for monitor in monitors)
        top = min(monitor.rect[1] for monitor in monitors)
        if raw_right - raw_left <= self.pixel_width:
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
        if self.y < top:
            self.y = top
            if self.vy < 0:
                self.vy = -self.vy * BOUNCE_DAMPING

    def _limits(self, left: float, right: float) -> tuple[float, float]:
        if right - left <= self.pixel_width:
            mid = (left + right) / 2.0
            return mid, mid
        half = self.pixel_width * 0.5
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
    return {
        "foot_y": float(anchors["foot_y"]),
        "sit_y": float(anchors["sit_y"]),
        "grab_point": (float(grab[0]), float(grab[1])),
        "peek_edge_x": float(anchors["peek_edge_x"]),
    }
