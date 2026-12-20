//! Gravity, throw velocity, exact interior display bounds, surface riding, and parkour physics.

use crate::character_loader::Anchors;
use crate::window_tracker::{
    monitor_for_x, Landing, MonitorArea, PeekEdge, PeekSide, SurfaceKind, SurfaceProvider,
    SurfaceRef,
};

pub const GRAVITY: f64 = 1600.0;
pub const TERMINAL_VELOCITY: f64 = 1400.0;
pub const MAX_THROW_SPEED: f64 = 1800.0;
pub const BOUNCE_DAMPING: f64 = 0.45;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AnchorMode {
    Foot,
    Sit,
    Grab,
    Peek,
}

pub fn anchor_mode_for(state: &str) -> AnchorMode {
    match state {
        "sit" => AnchorMode::Sit,
        "grab" => AnchorMode::Grab,
        "peek" => AnchorMode::Peek,
        _ => AnchorMode::Foot,
    }
}

pub fn anchor_point(
    mode: AnchorMode,
    facing: &str,
    frame_size: (f64, f64),
    anchors: &Anchors,
) -> (f64, f64) {
    let width = frame_size.0;
    let (mut ax, ay) = match mode {
        AnchorMode::Sit => (width * 0.5, anchors.sit_y),
        AnchorMode::Grab => anchors.grab_point,
        AnchorMode::Peek => (anchors.peek_edge_x, anchors.foot_y),
        AnchorMode::Foot => (width * 0.5, anchors.foot_y),
    };
    if facing == "left" {
        ax = width - ax;
    }
    (ax, ay)
}

pub fn anchor_to_origin(
    anchor_x: f64,
    anchor_y: f64,
    mode: AnchorMode,
    facing: &str,
    scale: f64,
    frame_size: (f64, f64),
    anchors: &Anchors,
) -> (f64, f64) {
    let (ax, ay) = anchor_point(mode, facing, frame_size, anchors);
    (anchor_x - ax * scale, anchor_y - ay * scale)
}

pub fn origin_to_anchor(
    origin_x: f64,
    origin_y: f64,
    mode: AnchorMode,
    facing: &str,
    scale: f64,
    frame_size: (f64, f64),
    anchors: &Anchors,
) -> (f64, f64) {
    let (ax, ay) = anchor_point(mode, facing, frame_size, anchors);
    (origin_x + ax * scale, origin_y + ay * scale)
}

pub fn clamp_throw(vx: f64, vy: f64) -> (f64, f64) {
    let speed = (vx * vx + vy * vy).sqrt();
    if speed > MAX_THROW_SPEED && speed > 0.0 {
        let s = MAX_THROW_SPEED / speed;
        (vx * s, vy * s)
    } else {
        (vx, vy)
    }
}

#[derive(Clone, Debug)]
struct ClimbState {
    hwnd: isize,
    side: PeekSide,
    speed: f64,
}

#[derive(Clone, Debug)]
struct FlyState {
    hwnd: Option<isize>,
    start_x: f64,
    start_y: f64,
    target_x: f64,
    target_y: f64,
    arc_peak: f64,
    elapsed: f64,
    duration: f64,
}

#[derive(Clone, Debug)]
pub struct Body {
    pub frame_size: (f64, f64),
    pub anchors: Anchors,
    pub scale: f64,
    pub facing: String,
    pub x: f64,
    pub y: f64,
    pub vx: f64,
    pub vy: f64,
    pub anchor_mode: AnchorMode,
    pub posture: String,
    pub attached: Option<SurfaceRef>,
    pub surface_y: f64,
    pub min_land_y: Option<f64>,
    pub just_landed: bool,
    pub lost_surface: bool,
    pub impact_speed: f64,
    pub at_left_edge: bool,
    pub at_right_edge: bool,
    pub gravity_scale: f64,
    span_left: f64,
    span_right: f64,
    raw_span_left: f64,
    climb: Option<ClimbState>,
    fly: Option<FlyState>,
}

impl Body {
    pub fn new(
        frame_size: (u32, u32),
        anchors: Anchors,
        scale: f64,
        facing: &str,
        gravity_scale: f64,
    ) -> Self {
        Self {
            frame_size: (frame_size.0 as f64, frame_size.1 as f64),
            anchors,
            scale,
            facing: if facing == "left" {
                "left".to_string()
            } else {
                "right".to_string()
            },
            x: 0.0,
            y: 0.0,
            vx: 0.0,
            vy: 0.0,
            anchor_mode: AnchorMode::Foot,
            posture: "idle".to_string(),
            attached: None,
            surface_y: 0.0,
            min_land_y: None,
            just_landed: false,
            lost_surface: false,
            impact_speed: 0.0,
            at_left_edge: false,
            at_right_edge: false,
            gravity_scale: if gravity_scale.is_finite() && gravity_scale > 0.0 {
                gravity_scale
            } else {
                1.0
            },
            span_left: 0.0,
            span_right: 0.0,
            raw_span_left: 0.0,
            climb: None,
            fly: None,
        }
    }

    pub fn pixel_width(&self) -> f64 {
        self.frame_size.0 * self.scale
    }

    pub fn margin_x(&self) -> f64 {
        if let Some(hw) = self.anchors.body_half_width {
            if hw > 0.0 {
                return hw * self.scale;
            }
        }
        self.pixel_width() * 0.5
    }

    pub fn top_clearance(&self) -> f64 {
        if let Some(bh) = self.anchors.body_height {
            if bh > 0.0 {
                return bh * self.scale;
            }
        }
        0.0
    }

    pub fn is_parkour_moving(&self) -> bool {
        self.climb.is_some() || self.fly.is_some()
    }

    pub fn cancel_parkour(&mut self) {
        self.climb = None;
        self.fly = None;
    }

    pub fn adopt(
        &mut self,
        frame_size: (u32, u32),
        anchors: Anchors,
        scale: f64,
        gravity_scale: f64,
    ) {
        self.frame_size = (frame_size.0 as f64, frame_size.1 as f64);
        self.anchors = anchors;
        self.scale = scale;
        if gravity_scale.is_finite() && gravity_scale > 0.0 {
            self.gravity_scale = gravity_scale;
        }
    }

    pub fn window_origin(&self) -> (f64, f64) {
        anchor_to_origin(
            self.x,
            self.y,
            self.anchor_mode,
            &self.facing,
            self.scale,
            self.frame_size,
            &self.anchors,
        )
    }

    pub fn grab_offset(&self) -> (f64, f64) {
        let (ax, ay) = anchor_point(AnchorMode::Grab, &self.facing, self.frame_size, &self.anchors);
        (ax * self.scale, ay * self.scale)
    }

    pub fn retarget_anchor(&mut self, mode: AnchorMode) {
        if mode == self.anchor_mode {
            return;
        }
        let (ox, oy) = self.window_origin();
        self.anchor_mode = mode;
        let (nx, ny) = origin_to_anchor(
            ox,
            oy,
            mode,
            &self.facing,
            self.scale,
            self.frame_size,
            &self.anchors,
        );
        self.x = nx;
        self.y = ny;
    }

    pub fn set_posture(&mut self, state: &str) {
        let mode = anchor_mode_for(state);
        self.retarget_anchor(mode);
        self.posture = state.to_string();
        if let Some(att) = self.attached {
            if matches!(att.kind, SurfaceKind::Window | SurfaceKind::Taskbar)
                && matches!(mode, AnchorMode::Foot | AnchorMode::Sit)
            {
                self.y = self.surface_y;
            }
        }
    }

    pub fn begin_grab(&mut self, cursor_x: f64, cursor_y: f64) {
        self.cancel_parkour();
        self.attached = None;
        self.min_land_y = None;
        self.anchor_mode = AnchorMode::Grab;
        self.posture = "grab".to_string();
        self.x = cursor_x;
        self.y = cursor_y;
        self.vx = 0.0;
        self.vy = 0.0;
    }

    pub fn release_throw(&mut self, vx: f64, vy: f64) {
        self.cancel_parkour();
        let (ox, oy) = self.window_origin();
        self.anchor_mode = AnchorMode::Foot;
        let (nx, ny) = origin_to_anchor(
            ox,
            oy,
            AnchorMode::Foot,
            &self.facing,
            self.scale,
            self.frame_size,
            &self.anchors,
        );
        self.x = nx;
        self.y = ny;
        let (cvx, cvy) = clamp_throw(vx, vy);
        self.vx = cvx;
        self.vy = cvy;
        self.attached = None;
        self.min_land_y = None;
        self.posture = "fall".to_string();
    }

    pub fn hop_down(&mut self, vx: f64) {
        self.cancel_parkour();
        if self.anchor_mode != AnchorMode::Foot {
            self.retarget_anchor(AnchorMode::Foot);
        }
        self.attached = None;
        self.min_land_y = Some(self.y + 2.0);
        self.vx = vx;
        self.vy = 80.0;
        self.posture = "fall".to_string();
    }

    pub fn detach_fall(&mut self, vx: f64, vy: f64) {
        self.cancel_parkour();
        if self.anchor_mode != AnchorMode::Foot {
            self.retarget_anchor(AnchorMode::Foot);
        }
        self.attached = None;
        self.min_land_y = None;
        self.vx = vx;
        self.vy = vy;
        self.posture = "fall".to_string();
    }

    pub fn leap_to(
        &mut self,
        target_x: f64,
        target_y: f64,
        arc_extra: f64,
        min_top: Option<f64>,
    ) -> bool {
        self.cancel_parkour();
        if self.anchor_mode != AnchorMode::Foot {
            self.retarget_anchor(AnchorMode::Foot);
        }
        let g = GRAVITY * self.gravity_scale;
        if g <= 1.0 {
            return false;
        }
        let start_x = self.x;
        let start_y = self.y;
        let mut peak_y = start_y.min(target_y) - arc_extra.max(24.0);
        if let Some(mt) = min_top {
            peak_y = peak_y.max(mt);
        }
        let rise = (start_y - peak_y).max(8.0);
        let fall = (target_y - peak_y).max(8.0);
        let vy0 = -(2.0 * g * rise).sqrt();
        let t_up = -vy0 / g;
        let t_down = (2.0 * fall / g).sqrt();
        let flight_t = (t_up + t_down).max(0.25);
        let vx0 = (target_x - start_x) / flight_t;
        let (cvx, cvy) = clamp_throw(vx0, vy0);
        self.attached = None;
        self.min_land_y = None;
        self.vx = cvx;
        self.vy = cvy;
        self.posture = "fall".to_string();
        true
    }

    pub fn start_climb(
        &mut self,
        hwnd: isize,
        rect: (i32, i32, i32, i32),
        side: PeekSide,
        speed: f64,
    ) -> bool {
        let (left, _top, right, bottom) = rect;
        let edge_x = match side {
            PeekSide::Left => (left as f64) + self.margin_x() * 0.45,
            PeekSide::Right => (right as f64) - self.margin_x() * 0.45,
        };
        self.cancel_parkour();
        if self.anchor_mode != AnchorMode::Foot {
            self.retarget_anchor(AnchorMode::Foot);
        }
        self.attached = None;
        self.min_land_y = None;
        self.vx = 0.0;
        self.vy = -speed.abs().max(45.0);
        self.facing = match side {
            PeekSide::Left => "right".to_string(),
            PeekSide::Right => "left".to_string(),
        };
        self.x = edge_x;
        self.y = self.y.min(bottom as f64);
        self.posture = "walk".to_string();
        self.climb = Some(ClimbState {
            hwnd,
            side,
            speed: speed.abs().max(45.0),
        });
        true
    }

    pub fn start_fly_to(
        &mut self,
        hwnd: Option<isize>,
        target_x: f64,
        target_y: f64,
        duration: f64,
        min_top: Option<f64>,
    ) -> bool {
        self.cancel_parkour();
        if self.anchor_mode != AnchorMode::Foot {
            self.retarget_anchor(AnchorMode::Foot);
        }
        self.attached = None;
        self.min_land_y = None;
        let dur = duration.clamp(0.45, 2.2);
        let mut arc_peak = self.y.min(target_y) - 58.0;
        if let Some(mt) = min_top {
            arc_peak = arc_peak.max(mt);
        }
        self.facing = if target_x >= self.x {
            "right".to_string()
        } else {
            "left".to_string()
        };
        self.posture = "fall".to_string();
        self.fly = Some(FlyState {
            hwnd,
            start_x: self.x,
            start_y: self.y,
            target_x,
            target_y,
            arc_peak,
            elapsed: 0.0,
            duration: dur,
        });
        true
    }

    pub fn attach_taskbar(&mut self, monitor: MonitorArea, x: f64) {
        self.cancel_parkour();
        self.span_left = monitor.work.0 as f64;
        self.span_right = monitor.work.2 as f64;
        self.raw_span_left = self.span_left;
        self.anchor_mode = AnchorMode::Foot;
        self.surface_y = monitor.work.3 as f64;
        let (lo, hi) = self.limits(self.span_left, self.span_right);
        self.x = x.clamp(lo, hi);
        self.y = self.surface_y;
        self.attached = Some(SurfaceRef {
            kind: SurfaceKind::Taskbar,
            monitor_index: Some(monitor.index),
            hwnd: None,
            rel_x: self.x - self.raw_span_left,
            rel_y: 0.0,
            side: None,
        });
        self.vx = 0.0;
        self.vy = 0.0;
        self.min_land_y = None;
    }

    pub fn attach_window(&mut self, rect: (i32, i32, i32, i32), hwnd: isize, x: f64) {
        self.cancel_parkour();
        let (left, top, right, _bottom) = rect;
        self.span_left = left as f64;
        self.span_right = right as f64;
        self.raw_span_left = left as f64;
        self.anchor_mode = AnchorMode::Foot;
        self.surface_y = top as f64;
        let (lo, hi) = self.limits(self.span_left, self.span_right);
        self.x = x.clamp(lo, hi);
        self.y = self.surface_y;
        self.attached = Some(SurfaceRef {
            kind: SurfaceKind::Window,
            monitor_index: None,
            hwnd: Some(hwnd),
            rel_x: self.x - self.raw_span_left,
            rel_y: 0.0,
            side: None,
        });
        self.vx = 0.0;
        self.vy = 0.0;
        self.min_land_y = None;
    }

    pub fn attach_peek(&mut self, edge: PeekEdge) {
        self.cancel_parkour();
        self.attached = Some(SurfaceRef {
            kind: SurfaceKind::Peek,
            monitor_index: Some(edge.monitor_index),
            hwnd: edge.hwnd,
            rel_x: 0.0,
            rel_y: edge.rel_y,
            side: Some(edge.side),
        });
        self.anchor_mode = AnchorMode::Peek;
        self.posture = "peek".to_string();
        self.x = edge.x;
        self.y = edge.y;
        self.surface_y = self.y;
        self.vx = 0.0;
        self.vy = 0.0;
        self.min_land_y = None;
    }

    pub fn step<T: SurfaceProvider>(
        &mut self,
        dt: f64,
        tracker: &T,
        walk_speed: f64,
        facing: Option<&str>,
    ) {
        self.just_landed = false;
        self.lost_surface = false;
        self.at_left_edge = false;
        self.at_right_edge = false;
        if let Some(f) = facing {
            if f == "left" || f == "right" {
                self.facing = f.to_string();
            }
        }
        let dt = dt.max(0.0);
        if self.posture == "grab" || self.anchor_mode == AnchorMode::Grab {
            return;
        }
        if self.climb.is_some() {
            self.step_climb(dt, tracker);
            return;
        }
        if self.fly.is_some() {
            self.step_fly(dt, tracker);
            return;
        }
        if self.attached.is_some() {
            self.ride(dt, tracker);
            if self.attached.is_some() && walk_speed != 0.0 && !self.just_landed {
                self.slide(dt, walk_speed);
            }
            return;
        }
        self.integrate_free(dt, tracker);
    }

    pub fn clamp_span(&mut self) {
        let (lo, hi) = self.limits(self.span_left, self.span_right);
        if self.x < lo {
            self.x = lo;
        } else if self.x > hi {
            self.x = hi;
        }
        self.at_left_edge = self.x <= lo + 0.75;
        self.at_right_edge = self.x >= hi - 0.75;
        if let Some(mut att) = self.attached {
            if matches!(att.kind, SurfaceKind::Window | SurfaceKind::Taskbar) {
                att.rel_x = self.x - self.raw_span_left;
                self.attached = Some(att);
            }
        }
    }

    fn step_climb<T: SurfaceProvider>(&mut self, dt: f64, tracker: &T) {
        let Some(info) = self.climb.clone() else {
            return;
        };
        let Some(rect) = tracker.get_window_rect(info.hwnd) else {
            self.climb = None;
            self.detach_fall(0.0, 40.0);
            return;
        };
        let (left, top, right, _bottom) = rect;
        let edge_x = match info.side {
            PeekSide::Left => (left as f64) + self.margin_x() * 0.45,
            PeekSide::Right => (right as f64) - self.margin_x() * 0.45,
        };
        self.x = edge_x;
        self.vx = 0.0;
        self.vy = -info.speed;
        self.y += self.vy * dt;
        let monitors = tracker.monitors();
        self.clamp_interior_position(monitors, false);
        if self.y <= (top as f64) + 2.0 {
            let inset = (self.margin_x() + 4.0).max(((right - left) as f64 * 0.22).min(64.0));
            let vault_x = match info.side {
                PeekSide::Left => (left as f64) + inset,
                PeekSide::Right => (right as f64) - inset,
            };
            self.climb = None;
            self.attach_window(rect, info.hwnd, vault_x);
            self.clamp_attached_to_monitor(monitors);
            self.just_landed = true;
            self.impact_speed = 60.0;
        }
    }

    fn step_fly<T: SurfaceProvider>(&mut self, dt: f64, tracker: &T) {
        let Some(mut info) = self.fly.take() else {
            return;
        };
        let monitors = tracker.monitors();
        let rect = info.hwnd.and_then(|h| tracker.get_window_rect(h));
        if info.hwnd.is_some() && rect.is_none() {
            self.detach_fall(self.vx * 0.4, 30.0);
            return;
        }
        if let Some((l, t, r, _b)) = rect {
            let lo = (l as f64) + self.margin_x();
            let hi = (r as f64) - self.margin_x();
            if hi >= lo {
                info.target_x = info.target_x.clamp(lo, hi);
            } else {
                info.target_x = (l + r) as f64 * 0.5;
            }
            info.target_y = t as f64;
        }
        info.elapsed += dt;
        let u = (info.elapsed / info.duration.max(0.05)).min(1.0);
        let su = u * u * (3.0 - 2.0 * u);
        let prev_x = self.x;
        let prev_y = self.y;
        self.x = info.start_x + (info.target_x - info.start_x) * su;
        let ctrl_y = info.arc_peak * 2.0 - 0.5 * (info.start_y + info.target_y);
        let omt = 1.0 - u;
        self.y = omt * omt * info.start_y + 2.0 * omt * u * ctrl_y + u * u * info.target_y;
        if dt > 1e-6 {
            self.vx = (self.x - prev_x) / dt;
            self.vy = (self.y - prev_y) / dt;
        }
        self.clamp_interior_position(monitors, false);
        if u >= 1.0 {
            if let (Some(hwnd), Some(r)) = (info.hwnd, rect) {
                self.attach_window(r, hwnd, self.x);
                self.clamp_attached_to_monitor(monitors);
            } else if let Some(mon) = monitor_for_x(self.x, monitors) {
                self.attach_taskbar(mon, self.x);
            }
            self.just_landed = true;
            self.impact_speed = 70.0;
        } else {
            self.fly = Some(info);
        }
    }

    fn ride<T: SurfaceProvider>(&mut self, dt: f64, tracker: &T) {
        let Some(att) = self.attached else {
            return;
        };
        match att.kind {
            SurfaceKind::Taskbar => {
                let Some(mon) = att.monitor_index.and_then(|i| tracker.monitor_by_index(i)) else {
                    self.drop_off(dt, tracker);
                    return;
                };
                self.span_left = mon.work.0 as f64;
                self.span_right = mon.work.2 as f64;
                self.raw_span_left = self.span_left;
                self.surface_y = mon.work.3 as f64;
                self.y = self.surface_y;
                self.x = self.raw_span_left + att.rel_x;
                self.clamp_span();
            }
            SurfaceKind::Window => {
                let Some(rect) = att.hwnd.and_then(|h| tracker.get_window_rect(h)) else {
                    self.drop_off(dt, tracker);
                    return;
                };
                let monitors = tracker.monitors();
                let raw_left = rect.0 as f64;
                let win_top = rect.1 as f64;
                let raw_right = rect.2 as f64;
                let mut win_left = raw_left;
                let mut win_right = raw_right;
                if let Some(mon) = monitor_for_x((win_left + win_right) * 0.5, monitors) {
                    win_left = win_left.max(mon.work.0 as f64);
                    win_right = win_right.min(mon.work.2 as f64);
                    if win_right <= win_left + 12.0
                        || win_top < (mon.work.1 as f64) + self.top_clearance() - 6.0
                        || win_top > (mon.work.3 as f64)
                    {
                        let (lo, hi) = self.limits(mon.work.0 as f64, mon.work.2 as f64);
                        self.x = self.x.clamp(lo, hi);
                        self.drop_off(dt, tracker);
                        return;
                    }
                }
                self.span_left = win_left;
                self.span_right = win_right;
                self.raw_span_left = raw_left;
                self.surface_y = win_top;
                self.y = self.surface_y;
                self.x = raw_left + att.rel_x;
                self.clamp_span();
            }
            SurfaceKind::Peek => {
                self.ride_peek(dt, tracker, att);
            }
        }
    }

    fn ride_peek<T: SurfaceProvider>(&mut self, dt: f64, tracker: &T, att: SurfaceRef) {
        let monitors = tracker.monitors();
        let (top, bottom, edge_x) = if let Some(hwnd) = att.hwnd {
            let Some(rect) = tracker.get_window_rect(hwnd) else {
                self.drop_off(dt, tracker);
                return;
            };
            let ex = if att.side == Some(PeekSide::Left) {
                rect.0 as f64
            } else {
                rect.2 as f64
            };
            (rect.1 as f64, rect.3 as f64, ex)
        } else {
            let Some(mon) = att.monitor_index.and_then(|i| tracker.monitor_by_index(i)) else {
                self.drop_off(dt, tracker);
                return;
            };
            let ex = if att.side == Some(PeekSide::Left) {
                mon.work.0 as f64
            } else {
                mon.work.2 as f64
            };
            (mon.work.1 as f64, mon.work.3 as f64, ex)
        };
        let span = (bottom - top).max(1.0);
        self.x = edge_x;
        self.y = top + att.rel_y * span;
        let mon = att
            .monitor_index
            .and_then(|i| tracker.monitor_by_index(i))
            .or_else(|| monitor_for_x(self.x, monitors));
        if let Some(m) = mon {
            if att.hwnd.is_some()
                && ((att.side == Some(PeekSide::Left) && edge_x <= (m.work.0 as f64) + self.margin_x())
                    || (att.side == Some(PeekSide::Right)
                        && edge_x >= (m.work.2 as f64) - self.margin_x()))
            {
                let (lo, hi) = self.limits(m.work.0 as f64, m.work.2 as f64);
                self.x = self.x.clamp(lo, hi);
                self.drop_off(dt, tracker);
                return;
            }
            let min_y = (m.work.1 as f64) + self.top_clearance().max(24.0);
            let max_y = (m.work.3 as f64) - 6.0;
            if max_y >= min_y {
                self.y = self.y.clamp(min_y, max_y);
            }
            self.x = self.x.clamp(m.work.0 as f64, m.work.2 as f64);
        }
        self.surface_y = self.y;
    }

    fn drop_off<T: SurfaceProvider>(&mut self, dt: f64, tracker: &T) {
        self.attached = None;
        self.lost_surface = true;
        if self.anchor_mode != AnchorMode::Foot {
            self.retarget_anchor(AnchorMode::Foot);
        }
        self.posture = "fall".to_string();
        if self.vy < 30.0 {
            self.vy = 30.0;
        }
        self.integrate_free(dt, tracker);
        if self.attached.is_some() {
            self.lost_surface = false;
        }
    }

    fn slide(&mut self, dt: f64, speed: f64) {
        let dir = if self.facing == "left" { -1.0 } else { 1.0 };
        self.x += dir * speed * dt;
        self.clamp_span();
    }

    fn integrate_free<T: SurfaceProvider>(&mut self, dt: f64, tracker: &T) {
        let prev_y = self.y;
        let gravity = GRAVITY * self.gravity_scale;
        let terminal = TERMINAL_VELOCITY * self.gravity_scale.max(0.18);
        self.vy = (self.vy + gravity * dt).min(terminal);
        self.x += self.vx * dt;
        self.y += self.vy * dt;
        let monitors = tracker.monitors();
        self.clamp_interior_position(monitors, false);
        let mut hit = tracker.find_landing_surface(self.x, prev_y, self.y, self.min_land_y);
        if let Some(h) = hit {
            if h.surface.kind == SurfaceKind::Window {
                if let Some(mon) = monitor_for_x(self.x, monitors) {
                    if h.y < (mon.work.1 as f64) + self.top_clearance() - 6.0 {
                        hit = None;
                    }
                }
            }
        }
        if hit.is_none() {
            if let Some(mon) = monitor_for_x(self.x, monitors) {
                let floor = mon.work.3 as f64;
                if self.y >= floor {
                    hit = Some(Landing {
                        y: floor,
                        surface: SurfaceRef {
                            kind: SurfaceKind::Taskbar,
                            monitor_index: Some(mon.index),
                            hwnd: None,
                            rel_x: self.x - (mon.work.0 as f64),
                            rel_y: 0.0,
                            side: None,
                        },
                    });
                }
            }
        }
        if let Some(h) = hit {
            let impact = self.vy;
            self.take_landing(h, impact);
            self.clamp_attached_to_monitor(monitors);
        }
    }

    fn take_landing(&mut self, hit: Landing, impact: f64) {
        self.attached = Some(hit.surface);
        self.surface_y = hit.y;
        self.y = self.surface_y;
        self.vx = 0.0;
        self.vy = 0.0;
        self.min_land_y = None;
        self.just_landed = true;
        self.impact_speed = impact.max(0.0);
        if matches!(hit.surface.kind, SurfaceKind::Window | SurfaceKind::Taskbar) {
            let raw_left = self.x - hit.surface.rel_x;
            self.raw_span_left = raw_left;
            self.span_left = raw_left;
            self.span_right = (raw_left + self.margin_x() * 2.0).max(self.x + self.margin_x());
        }
    }

    fn clamp_attached_to_monitor(&mut self, monitors: &[MonitorArea]) {
        let Some(mut att) = self.attached else {
            return;
        };
        let Some(mon) = monitor_for_x(self.x, monitors) else {
            return;
        };
        let (lo, hi) = self.limits(mon.work.0 as f64, mon.work.2 as f64);
        self.x = self.x.clamp(lo, hi);
        match att.kind {
            SurfaceKind::Taskbar => {
                self.span_left = mon.work.0 as f64;
                self.span_right = mon.work.2 as f64;
                self.raw_span_left = self.span_left;
                att.monitor_index = Some(mon.index);
                att.rel_x = self.x - self.raw_span_left;
                self.attached = Some(att);
            }
            SurfaceKind::Window => {
                self.span_left = self.span_left.max(mon.work.0 as f64);
                self.span_right = self.span_right.min(mon.work.2 as f64);
                att.rel_x = self.x - self.raw_span_left;
                self.attached = Some(att);
            }
            SurfaceKind::Peek => {}
        }
    }

    fn clamp_interior_position(&mut self, monitors: &[MonitorArea], include_bottom: bool) {
        if monitors.is_empty() {
            return;
        }
        let half = self.margin_x();
        let raw_left = monitors.iter().map(|m| m.work.0).min().unwrap_or(0) as f64;
        let raw_right = monitors.iter().map(|m| m.work.2).max().unwrap_or(1920) as f64;
        if raw_right - raw_left <= half * 2.0 {
            self.x = (raw_left + raw_right) * 0.5;
            self.vx = 0.0;
        } else {
            let left = raw_left + half;
            let right = raw_right - half;
            if self.x < left {
                self.x = left;
                if self.vx < 0.0 {
                    self.vx = -self.vx * BOUNCE_DAMPING;
                }
            } else if self.x > right {
                self.x = right;
                if self.vx > 0.0 {
                    self.vx = -self.vx * BOUNCE_DAMPING;
                }
            }
        }
        let mon = monitor_for_x(self.x, monitors);
        let top_base = mon
            .map(|m| m.work.1 as f64)
            .unwrap_or_else(|| monitors.iter().map(|m| m.work.1).min().unwrap_or(0) as f64);
        let top = top_base + self.top_clearance();
        if self.y < top {
            self.y = top;
            if self.vy < 0.0 {
                self.vy = -self.vy * BOUNCE_DAMPING;
            }
        }
        if include_bottom {
            if let Some(m) = mon {
                if self.y > m.work.3 as f64 {
                    self.y = m.work.3 as f64;
                }
            }
        }
    }

    fn limits(&self, left: f64, right: f64) -> (f64, f64) {
        let half = self.margin_x();
        if right - left <= half * 2.0 {
            let mid = (left + right) * 0.5;
            (mid, mid)
        } else {
            (left + half, right - half)
        }
    }
}
