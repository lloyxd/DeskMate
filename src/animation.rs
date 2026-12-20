//! Fluid clip playback, spring procedural layers, and zero-copy BGRA fast-path renderer.

use crate::character_loader::Character;
use crate::physics::{anchor_mode_for, anchor_point};
use std::collections::HashMap;
use std::f64::consts::TAU;
use std::sync::Arc;

const IDENTITY_EPS_POS: f64 = 0.18;
const IDENTITY_EPS_SCALE: f64 = 0.012;
const IDENTITY_EPS_ANGLE: f64 = 0.25;

const LAYER_NAMES: &[&str] = &[
    "breathe",
    "idle_sway",
    "walk_bounce",
    "momentum_tilt",
    "grab_pendulum",
    "land_squash",
    "float_drift",
    "hop_squash",
    "jitter",
];

#[derive(Clone, Copy, Debug)]
pub struct Transform {
    pub dx: f64,
    pub dy: f64,
    pub sx: f64,
    pub sy: f64,
    pub angle_deg: f64,
}

impl Default for Transform {
    fn default() -> Self {
        Self {
            dx: 0.0,
            dy: 0.0,
            sx: 1.0,
            sy: 1.0,
            angle_deg: 0.0,
        }
    }
}

impl Transform {
    pub fn is_identity(&self) -> bool {
        self.dx.abs() <= IDENTITY_EPS_POS
            && self.dy.abs() <= IDENTITY_EPS_POS
            && (self.sx - 1.0).abs() <= IDENTITY_EPS_SCALE
            && (self.sy - 1.0).abs() <= IDENTITY_EPS_SCALE
            && self.angle_deg.abs() <= IDENTITY_EPS_ANGLE
    }

    pub fn scaled(&self, w: f64) -> Self {
        Self {
            dx: self.dx * w,
            dy: self.dy * w,
            sx: 1.0 + (self.sx - 1.0) * w,
            sy: 1.0 + (self.sy - 1.0) * w,
            angle_deg: self.angle_deg * w,
        }
    }

    pub fn compose(&self, other: Self) -> Self {
        Self {
            dx: self.dx + other.dx,
            dy: self.dy + other.dy,
            sx: self.sx * other.sx,
            sy: self.sy * other.sy,
            angle_deg: self.angle_deg + other.angle_deg,
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct MotionContext {
    pub dt: f64,
    pub state: String,
    pub facing: String,
    pub vx: f64,
    pub vy: f64,
    pub ax: f64,
    pub ay: f64,
    pub grabbed: bool,
    pub impact_speed: f64,
    pub just_landed: bool,
}

#[derive(Clone, Debug)]
struct LayerRuntime {
    weight: f64,
    target_weight: f64,
}

#[derive(Clone, Debug)]
struct Preset {
    layers: HashMap<&'static str, f64>,
    breathe_amp: f64,
    breathe_hz: f64,
    sway_amp: f64,
    sway_hz: f64,
    walk_bob: f64,
    walk_lean: f64,
    tilt_gain: f64,
    tilt_stiffness: f64,
    tilt_damping: f64,
    pendulum_gain: f64,
    pendulum_damping: f64,
    land_gain: f64,
    land_stiffness: f64,
    land_damping: f64,
    float_amp: f64,
    float_hz: f64,
    hop_amp: f64,
    hop_hz: f64,
    jitter_amp: f64,
    jitter_hz: f64,
}

fn resolve_preset(name: &str) -> Preset {
    let mut base = Preset {
        layers: HashMap::from([
            ("breathe", 1.0),
            ("idle_sway", 0.85),
            ("walk_bounce", 1.0),
            ("momentum_tilt", 1.0),
            ("grab_pendulum", 1.0),
            ("land_squash", 1.0),
            ("float_drift", 0.35),
            ("hop_squash", 0.15),
            ("jitter", 0.0),
        ]),
        breathe_amp: 0.035,
        breathe_hz: 0.38,
        sway_amp: 1.6,
        sway_hz: 0.22,
        walk_bob: 2.4,
        walk_lean: 4.0,
        tilt_gain: 0.018,
        tilt_stiffness: 42.0,
        tilt_damping: 8.5,
        pendulum_gain: 0.045,
        pendulum_damping: 3.4,
        land_gain: 0.00055,
        land_stiffness: 58.0,
        land_damping: 9.0,
        float_amp: 2.2,
        float_hz: 0.55,
        hop_amp: 0.07,
        hop_hz: 3.4,
        jitter_amp: 0.55,
        jitter_hz: 18.0,
    };
    match name.trim().to_lowercase().as_str() {
        "curious_cel" => {
            base.layers.insert("breathe", 0.0);
            base.layers.insert("idle_sway", 0.0);
            base.layers.insert("walk_bounce", 0.0);
            base.layers.insert("momentum_tilt", 0.0);
            base.layers.insert("grab_pendulum", 0.9);
            base.layers.insert("land_squash", 0.65);
            base.layers.insert("float_drift", 0.0);
            base.layers.insert("hop_squash", 0.0);
            base.pendulum_gain = 0.038;
            base.pendulum_damping = 3.6;
            base.land_gain = 0.00058;
            base.land_stiffness = 48.0;
            base.land_damping = 8.2;
        }
        "heavy_plush" => {
            base.breathe_amp = 0.055;
            base.breathe_hz = 0.26;
            base.land_gain = 0.00072;
            base.land_stiffness = 36.0;
            base.land_damping = 7.2;
        }
        _ => {}
    }
    base
}

fn state_layer_mask(state: &str, layer: &str) -> f64 {
    match state {
        "idle" | "sit" | "sleep" | "peek" => match layer {
            "breathe" => 1.0,
            "idle_sway" => {
                if state == "sleep" {
                    0.45
                } else {
                    1.0
                }
            }
            _ => 0.0,
        },
        "walk" => match layer {
            "breathe" => 0.35,
            "walk_bounce" | "momentum_tilt" => 1.0,
            "hop_squash" => 0.55,
            _ => 0.0,
        },
        "grab" => match layer {
            "grab_pendulum" => 1.0,
            "breathe" => 0.25,
            _ => 0.0,
        },
        "fall" => match layer {
            "float_drift" => 1.0,
            "momentum_tilt" => 0.7,
            "breathe" => 0.2,
            _ => 0.0,
        },
        "land" => match layer {
            "land_squash" => 1.0,
            "breathe" => 0.2,
            _ => 0.0,
        },
        "react" => match layer {
            "jitter" => 0.65,
            "hop_squash" => 0.4,
            "breathe" => 0.3,
            _ => 0.0,
        },
        _ => match layer {
            "breathe" => 0.8,
            "idle_sway" => 0.6,
            "momentum_tilt" => 0.5,
            _ => 0.0,
        },
    }
}

pub struct AnimationController {
    pub animation_name: String,
    pub current_time: f64,
    pub time_scale: f64,
    base_time_scale: f64,
    ping_pong: bool,
    pub facing: String,
    preset: Preset,
    layer_overrides: HashMap<String, f64>,
    layers: HashMap<&'static str, LayerRuntime>,
    clock: f64,
    grab_angle: f64,
    grab_omega: f64,
    land_sy: f64,
    land_vy: f64,
    tilt: f64,
    tilt_v: f64,
    last_blob: Option<Arc<Vec<u8>>>,
    last_key: Option<(String, usize, String, i32, i32, i32, i32, i32)>,
}

impl AnimationController {
    pub fn new(character: &Character) -> Self {
        let preset = resolve_preset(&character.animation.preset);
        let mut ctrl = Self {
            animation_name: "idle".to_string(),
            current_time: 0.0,
            time_scale: 1.0,
            base_time_scale: 1.0,
            ping_pong: false,
            facing: character.facing_default.clone(),
            preset,
            layer_overrides: character.animation.layers.clone(),
            layers: HashMap::new(),
            clock: 0.0,
            grab_angle: 0.0,
            grab_omega: 0.0,
            land_sy: 1.0,
            land_vy: 0.0,
            tilt: 0.0,
            tilt_v: 0.0,
            last_blob: None,
            last_key: None,
        };
        ctrl.install_layers();
        ctrl.set_clip(character, "idle", true);
        ctrl
    }

    pub fn adopt(&mut self, character: &Character) {
        self.preset = resolve_preset(&character.animation.preset);
        self.layer_overrides = character.animation.layers.clone();
        self.install_layers();
        let name = if character.states.contains_key(&self.animation_name) {
            self.animation_name.clone()
        } else {
            "idle".to_string()
        };
        self.set_clip(character, &name, false);
        self.last_blob = None;
        self.last_key = None;
    }

    fn install_layers(&mut self) {
        self.layers.clear();
        for &name in LAYER_NAMES {
            let w = self
                .layer_overrides
                .get(name)
                .copied()
                .unwrap_or_else(|| self.preset.layers.get(name).copied().unwrap_or(0.0));
            self.layers.insert(
                name,
                LayerRuntime {
                    weight: w,
                    target_weight: w,
                },
            );
        }
    }

    pub fn set_clip(&mut self, character: &Character, name: &str, restart: bool) {
        let target = if character.states.contains_key(name) {
            name
        } else {
            "idle"
        };
        self.animation_name = target.to_string();
        if let Some(spec) = character.states.get(target) {
            self.base_time_scale = spec.time_scale;
            self.time_scale = spec.time_scale;
            self.ping_pong = spec.ping_pong;
            for &lname in LAYER_NAMES {
                let base = self
                    .layer_overrides
                    .get(lname)
                    .copied()
                    .unwrap_or_else(|| self.preset.layers.get(lname).copied().unwrap_or(0.0));
                let mut w = base * state_layer_mask(target, lname);
                if let Some(&ov) = spec.layer_weights.get(lname) {
                    w = ov;
                }
                if let Some(rt) = self.layers.get_mut(lname) {
                    rt.target_weight = w;
                }
            }
        }
        if restart {
            self.current_time = 0.0;
        }
    }

    pub fn sync_from_behavior(&mut self, character: &Character, state: &str, facing: &str) {
        if facing == "left" || facing == "right" {
            self.facing = facing.to_string();
        }
        if state != self.animation_name {
            self.set_clip(character, state, true);
        }
    }

    pub fn update(&mut self, character: &Character, dt: f64, ctx: &MotionContext) {
        let dt = dt.max(0.0);
        self.clock += dt;
        if !ctx.state.is_empty() && ctx.state != self.animation_name {
            self.sync_from_behavior(character, &ctx.state, &ctx.facing);
        }
        if ctx.facing == "left" || ctx.facing == "right" {
            self.facing = ctx.facing.clone();
        }
        self.update_velocity_scale(character, ctx);
        self.advance_time(character, dt);
        let follow = if dt > 0.0 {
            1.0 - (-dt * 10.0).exp()
        } else {
            1.0
        };
        for rt in self.layers.values_mut() {
            rt.weight += (rt.target_weight - rt.weight) * follow;
        }
        self.step_springs(dt, ctx);
        if ctx.just_landed {
            self.impulse_land(ctx.impact_speed);
        }
    }

    fn impulse_land(&mut self, impact_speed: f64) {
        let squash = (impact_speed.max(0.0) * self.preset.land_gain).clamp(0.0, 0.28);
        self.land_sy = 1.0 - squash;
        self.land_vy = -squash * 8.0;
    }

    fn update_velocity_scale(&mut self, character: &Character, ctx: &MotionContext) {
        let spec = character.states.get(&self.animation_name);
        let vs = spec.and_then(|s| s.velocity_scale).unwrap_or_else(|| {
            match ctx.state.as_str() {
                "walk" => 1.0,
                "fall" => 0.65,
                "grab" => 0.85,
                _ => 0.0,
            }
        });
        let base = self.base_time_scale.abs();
        let coupled = if vs > 0.0 {
            match ctx.state.as_str() {
                "walk" => base * (0.45 + vs * (ctx.vx.abs() / 58.0)).clamp(0.45, 1.85),
                "fall" => base * (0.55 + vs * (ctx.vy.abs() / 420.0)).clamp(0.55, 1.9),
                "grab" => base * (0.7 + vs * (ctx.vx.hypot(ctx.vy) / 380.0)).clamp(0.7, 2.2),
                _ => base * (1.0 + vs * (ctx.vx.hypot(ctx.vy) / 200.0) * 0.25).clamp(0.5, 2.0),
            }
        } else {
            base
        };
        let sign = if self.base_time_scale < 0.0 { -1.0 } else { 1.0 };
        self.time_scale = coupled * sign;
    }

    fn advance_time(&mut self, character: &Character, dt: f64) {
        let Some(spec) = character.states.get(&self.animation_name) else {
            return;
        };
        let frames = spec.frames.max(1);
        let fps = if spec.fps > 0.0 { spec.fps } else { 1.0 };
        let duration = (frames as f64) / fps;
        if duration <= 0.0 {
            return;
        }
        self.current_time += dt * self.time_scale;
        if self.ping_pong {
            let cycle = duration * 2.0;
            self.current_time = self.current_time.rem_euclid(cycle);
            return;
        }
        if spec.loop_anim {
            self.current_time = self.current_time.rem_euclid(duration);
        } else {
            self.current_time = self.current_time.clamp(0.0, (duration - 1e-6).max(0.0));
        }
    }

    pub fn frame_index(&self, character: &Character) -> usize {
        let Some(spec) = character.states.get(&self.animation_name) else {
            return 0;
        };
        let frames = spec.frames.max(1);
        let fps = if spec.fps > 0.0 { spec.fps } else { 1.0 };
        let duration = (frames as f64) / fps;
        let sample = if self.ping_pong && duration > 0.0 {
            let wrapped = self.current_time.rem_euclid(duration * 2.0);
            if wrapped <= duration {
                wrapped
            } else {
                duration * 2.0 - wrapped
            }
        } else {
            self.current_time
        };
        let idx = (sample * fps).floor() as isize;
        idx.clamp(0, (frames - 1) as isize) as usize
    }

    fn step_springs(&mut self, dt: f64, ctx: &MotionContext) {
        let p = &self.preset;
        let target_tilt = (ctx.vx * p.tilt_gain + ctx.ax * p.tilt_gain * 0.04).clamp(-14.0, 14.0);
        let acc = (target_tilt - self.tilt) * p.tilt_stiffness - self.tilt_v * p.tilt_damping;
        self.tilt_v += acc * dt;
        self.tilt += self.tilt_v * dt;

        if ctx.grabbed {
            let drive = (ctx.vx * p.pendulum_gain + ctx.ax * 0.002).clamp(-28.0, 28.0);
            let omega_acc = (drive - self.grab_angle) * 18.0 - self.grab_omega * p.pendulum_damping;
            self.grab_omega += omega_acc * dt;
            self.grab_angle = (self.grab_angle + self.grab_omega * dt).clamp(-32.0, 32.0);
        } else {
            let omega_acc =
                (0.0 - self.grab_angle) * 22.0 - self.grab_omega * (p.pendulum_damping + 1.5);
            self.grab_omega += omega_acc * dt;
            self.grab_angle += self.grab_omega * dt;
        }

        let rest_err = 1.0 - self.land_sy;
        let land_acc = rest_err * p.land_stiffness - self.land_vy * p.land_damping;
        self.land_vy += land_acc * dt;
        self.land_sy = (self.land_sy + self.land_vy * dt).clamp(0.62, 1.28);
    }

    pub fn composed_transform(&self, pixel_size: (u32, u32)) -> Transform {
        let mut result = Transform::default();
        for (&name, rt) in &self.layers {
            if rt.weight.abs() <= 1e-4 {
                continue;
            }
            let sample = self.sample_layer(name);
            result = result.compose(sample.scaled(rt.weight));
        }
        // Grounded postures never dip below the taskbar or window line
        if self.animation_name != "fall" && self.animation_name != "grab" && result.dy > 0.0 {
            result.dy = 0.0;
        }
        clamp_transform(result, pixel_size)
    }

    fn sample_layer(&self, name: &str) -> Transform {
        let p = &self.preset;
        let t = self.clock;
        let facing = if self.facing == "left" { -1.0 } else { 1.0 };
        match name {
            "breathe" => {
                let sy = (1.0 + p.breathe_amp * (t * p.breathe_hz * TAU).sin()).max(0.75);
                let sx = 1.0 / sy.sqrt();
                Transform {
                    sx,
                    sy,
                    ..Default::default()
                }
            }
            "idle_sway" => {
                let w1 = (t * p.sway_hz * TAU).sin();
                let w2 = (t * p.sway_hz * 0.53 * TAU + 1.2).sin();
                Transform {
                    dx: p.sway_amp * 0.35 * w2,
                    angle_deg: p.sway_amp * w1,
                    ..Default::default()
                }
            }
            "walk_bounce" => {
                let phase = self.current_time * TAU * 2.0;
                Transform {
                    dy: -phase.sin().abs() * p.walk_bob,
                    angle_deg: phase.sin() * p.walk_lean * facing,
                    sx: 1.0 - 0.015 * (phase * 2.0).sin(),
                    sy: 1.0 + 0.02 * (phase * 2.0).sin(),
                    ..Default::default()
                }
            }
            "momentum_tilt" => Transform {
                dx: self.tilt * 0.08,
                angle_deg: self.tilt,
                ..Default::default()
            },
            "grab_pendulum" => Transform {
                dx: self.grab_angle * 0.12,
                angle_deg: self.grab_angle,
                ..Default::default()
            },
            "land_squash" => {
                let sy = self.land_sy;
                let sx = 1.0 / sy.max(0.2).sqrt();
                Transform {
                    sx,
                    sy,
                    ..Default::default()
                }
            }
            "float_drift" => {
                let w1 = (t * p.float_hz * TAU).sin();
                let w2 = (t * p.float_hz * 0.7 * TAU + 0.8).sin();
                Transform {
                    dx: p.float_amp * 0.45 * w2,
                    dy: p.float_amp * w1,
                    angle_deg: p.sway_amp * 0.45 * w2,
                    ..Default::default()
                }
            }
            "hop_squash" => {
                let hop = (t * p.hop_hz * TAU).sin().abs();
                let sy = 1.0 - p.hop_amp * (1.0 - hop) + p.hop_amp * 0.35 * hop;
                let sx = 1.0 / sy.max(0.2).sqrt();
                Transform {
                    dy: -hop * p.walk_bob * 0.85,
                    sx,
                    sy,
                    ..Default::default()
                }
            }
            "jitter" => Transform {
                dx: (t * p.jitter_hz * TAU).sin() * p.jitter_amp,
                dy: (t * p.jitter_hz * 1.17 * TAU).cos() * p.jitter_amp * 0.6,
                angle_deg: (t * p.jitter_hz * 0.9 * TAU).sin() * p.jitter_amp * 0.8,
                ..Default::default()
            },
            _ => Transform::default(),
        }
    }

    /// Return premultiplied BGRA bytes (zero-copy `Arc` on the common identity fast path!).
    pub fn render(&mut self, character: &mut Character, facing: &str) -> Option<Arc<Vec<u8>>> {
        let f = if facing == "left" || facing == "right" {
            facing
        } else {
            &self.facing
        };
        let index = self.frame_index(character);
        let transform = self.composed_transform(character.pixel_size);

        if transform.is_identity() {
            let blob = character.bgra_frame(&self.animation_name, index, f)?;
            self.last_blob = Some(Arc::clone(&blob));
            self.last_key = None;
            return Some(blob);
        }

        let key = (
            self.animation_name.clone(),
            index,
            f.to_string(),
            (transform.dx * 10.0).round() as i32,
            (transform.dy * 10.0).round() as i32,
            (transform.sx * 200.0).round() as i32,
            (transform.sy * 200.0).round() as i32,
            (transform.angle_deg * 10.0).round() as i32,
        );
        if self.last_key.as_ref() == Some(&key) {
            if let Some(cached) = &self.last_blob {
                return Some(Arc::clone(cached));
            }
        }
        let src = character.bgra_frame(&self.animation_name, index, f)?;
        let (pw, ph) = character.pixel_size;
        let mode = anchor_mode_for(&self.animation_name);
        let (ax, ay) = anchor_point(
            mode,
            f,
            (character.frame_size.0 as f64, character.frame_size.1 as f64),
            &character.anchors,
        );
        let pivot = (ax * character.scale, ay * character.scale);
        let warped = Arc::new(apply_affine_bgra(&src, pw, ph, transform, pivot));
        self.last_key = Some(key);
        self.last_blob = Some(Arc::clone(&warped));
        Some(warped)
    }
}

fn clamp_transform(t: Transform, size: (u32, u32)) -> Transform {
    let w = (size.0 as f64).max(1.0);
    let h = (size.1 as f64).max(1.0);
    Transform {
        dx: t.dx.clamp(-w * 0.12, w * 0.12),
        dy: t.dy.clamp(-h * 0.12, h * 0.12),
        sx: t.sx.clamp(0.70, 1.22),
        sy: t.sy.clamp(0.70, 1.22),
        angle_deg: t.angle_deg.clamp(-22.0, 22.0),
    }
}

/// Fast pure-Rust bilinear affine warp on premultiplied BGRA around `pivot`.
fn apply_affine_bgra(
    src: &[u8],
    w: u32,
    h: u32,
    t: Transform,
    pivot: (f64, f64),
) -> Vec<u8> {
    let wu = w as usize;
    let hu = h as usize;
    let mut out = vec![0u8; wu * hu * 4];
    let (px, py) = pivot;
    let inv_sx = 1.0 / if t.sx.abs() > 1e-4 { t.sx } else { 1e-4 };
    let inv_sy = 1.0 / if t.sy.abs() > 1e-4 { t.sy } else { 1e-4 };
    let rad = t.angle_deg.to_radians();
    let cos_t = rad.cos();
    let sin_t = rad.sin();

    let a = (cos_t * inv_sx) as f32;
    let b = (sin_t * inv_sx) as f32;
    let d = (-sin_t * inv_sy) as f32;
    let e = (cos_t * inv_sy) as f32;
    let tx = (px + t.dx) as f32;
    let ty = (py + t.dy) as f32;
    let c = (px as f32) - (a * tx + b * ty);
    let f = (py as f32) - (d * tx + e * ty);

    let wf = (w as f32) - 1.0;
    let hf = (h as f32) - 1.0;

    for y in 0..hu {
        let yf = y as f32;
        let by_c = b * yf + c;
        let ey_f = e * yf + f;
        let dst_row = y * wu * 4;
        for x in 0..wu {
            let xf = x as f32;
            let sx = a * xf + by_c;
            let sy = d * xf + ey_f;
            if sx < 0.0 || sy < 0.0 || sx >= wf || sy >= hf {
                continue;
            }
            let x0 = sx as usize;
            let y0 = sy as usize;
            let x1 = (x0 + 1).min(wu - 1);
            let y1 = (y0 + 1).min(hu - 1);
            let fx = sx - (x0 as f32);
            let fy = sy - (y0 as f32);
            let w00 = (1.0 - fx) * (1.0 - fy);
            let w10 = fx * (1.0 - fy);
            let w01 = (1.0 - fx) * fy;
            let w11 = fx * fy;

            let i00 = (y0 * wu + x0) * 4;
            let i10 = (y0 * wu + x1) * 4;
            let i01 = (y1 * wu + x0) * 4;
            let i11 = (y1 * wu + x1) * 4;
            let di = dst_row + x * 4;

            for ch in 0..4 {
                let v = src[i00 + ch] as f32 * w00
                    + src[i10 + ch] as f32 * w10
                    + src[i01 + ch] as f32 * w01
                    + src[i11 + ch] as f32 * w11;
                out[di + ch] = v.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    out
}
