//! Autonomous behavior state machine with cursor curiosity, peer awareness, and parkour triggers.

use crate::character_loader::{Character, HoldSeconds};
use crate::rng::Rng;
use crate::window_tracker::SurfaceKind;

pub const WALK_SPEED: f64 = 58.0;
pub const SLEEP_AFTER_IDLE: f64 = 120.0;
pub const WAKE_GRACE: f64 = 8.0;

fn default_hold(state: &str) -> f64 {
    match state {
        "idle" => 5.0,
        "walk" => 4.5,
        "sit" => 7.5,
        "peek" => 5.5,
        _ => 6.0,
    }
}

fn is_posture(state: &str) -> bool {
    matches!(state, "idle" | "sit" | "walk" | "peek" | "sleep")
}

#[derive(Clone, Copy, Debug, Default)]
pub struct SurfaceSignals {
    pub on_surface: bool,
    pub surface_kind: Option<SurfaceKind>,
    pub at_left_edge: bool,
    pub at_right_edge: bool,
    pub can_hop: bool,
    pub peek_available: bool,
    pub system_idle_s: f64,
    pub cursor_dx: Option<f64>,
    pub cursor_dy: Option<f64>,
    pub cursor_moved: bool,
    pub can_leap_window: bool,
    pub peer_dx: Option<f64>,
    pub peer_dist: Option<f64>,
    pub parkour_active: bool,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Intent {
    pub hop: bool,
    pub hop_vx: f64,
    pub start_peek: bool,
    pub drop: bool,
    pub leap_window: bool,
}

pub struct Behavior {
    pub mode: String,
    pub state: String,
    pub previous_posture: String,
    pub facing: String,
    pub frame_index: usize,
    pub anim_time: f64,
    pub state_time: f64,
    awake_for: f64,
    pub rng: Rng,
    hold_for: f64,
    chain_next: Option<String>,
    recent_states: Vec<String>,
    curiosity_cooldown: f64,
    peer_cooldown: f64,
}

impl Behavior {
    pub fn new(character: &Character, mode: &str, mut rng: Rng) -> Self {
        let mode = if matches!(mode, "active" | "stay" | "sleep") {
            mode.to_string()
        } else {
            "active".to_string()
        };
        let state = if mode == "sleep" {
            "sleep".to_string()
        } else {
            "idle".to_string()
        };
        let facing = if character.facing_default == "left" {
            "left".to_string()
        } else {
            "right".to_string()
        };
        let curiosity_cooldown = 2.0 + 3.0 * rng.next_f64();
        let peer_cooldown = 10.0 + 12.0 * rng.next_f64();
        let mut b = Self {
            mode,
            state: state.clone(),
            previous_posture: "idle".to_string(),
            facing,
            frame_index: 0,
            anim_time: 0.0,
            state_time: 0.0,
            awake_for: 0.0,
            rng,
            hold_for: 5.0,
            chain_next: None,
            recent_states: Vec::new(),
            curiosity_cooldown,
            peer_cooldown,
        };
        b.hold_for = b.resolve_hold(character, &state);
        b
    }

    pub fn set_mode(&mut self, character: &Character, mode: &str) {
        if !matches!(mode, "active" | "stay" | "sleep") {
            return;
        }
        self.mode = mode.to_string();
        if mode == "sleep" {
            self.transition(character, "sleep", true);
        } else if self.state == "walk" || self.state == "peek" {
            self.transition(character, "idle", true);
        }
    }

    pub fn transition(&mut self, character: &Character, new_state: &str, remember: bool) {
        let mut target = if new_state == "hop" { "fall" } else { new_state };
        if !character.states.contains_key(target) {
            target = "idle";
        }
        if remember && is_posture(&self.state) {
            self.previous_posture = self.state.clone();
        }
        if self.state == target && target != "react" && target != "land" {
            self.state_time = 0.0;
            self.anim_time = 0.0;
            self.frame_index = 0;
            self.hold_for = self.resolve_hold(character, target);
            return;
        }
        self.state = target.to_string();
        self.frame_index = 0;
        self.anim_time = 0.0;
        self.state_time = 0.0;
        self.hold_for = self.resolve_hold(character, target);
        self.chain_next = character
            .states
            .get(target)
            .and_then(|s| s.chain_next.clone());
        if !matches!(
            target,
            "idle" | "walk" | "grab" | "fall" | "land" | "react" | "sleep"
        ) {
            self.recent_states.push(target.to_string());
            if self.recent_states.len() > 4 {
                let drop_n = self.recent_states.len() - 4;
                self.recent_states.drain(0..drop_n);
            }
        }
    }

    pub fn on_grab(&mut self, character: &Character) {
        self.transition(character, "grab", true);
    }

    pub fn on_release(&mut self, character: &Character, did_drag: bool) {
        if did_drag {
            self.transition(character, "fall", true);
        } else {
            self.on_click(character);
        }
    }

    pub fn on_click(&mut self, character: &Character) {
        if is_posture(&self.state) {
            self.previous_posture = self.state.clone();
        }
        if character.states.contains_key("react") {
            self.transition(character, "react", false);
        }
    }

    pub fn on_pet(&mut self, character: &Character) {
        self.on_click(character);
    }

    pub fn on_landed(&mut self, character: &Character, impact_speed: f64) {
        if self.mode == "sleep" {
            self.transition(character, "sleep", true);
            return;
        }
        if impact_speed >= 120.0 && character.states.contains_key("land") {
            self.transition(character, "land", true);
            return;
        }
        self.transition(character, "idle", true);
    }

    pub fn on_lost_surface(&mut self, character: &Character) {
        if !matches!(self.state.as_str(), "grab" | "fall" | "land" | "react") {
            self.transition(character, "fall", true);
        }
    }

    pub fn advance_anim(&mut self, character: &Character, dt: f64) -> bool {
        let Some(spec) = character.states.get(&self.state) else {
            return false;
        };
        let scale = if spec.time_scale.is_finite() && spec.time_scale != 0.0 {
            spec.time_scale.abs()
        } else {
            1.0
        };
        self.anim_time += dt * scale;
        self.state_time += dt;
        let frames = spec.frames.max(1);
        let fps = if spec.fps > 0.0 { spec.fps } else { 1.0 };
        let duration = (frames as f64) / fps;
        if spec.ping_pong && duration > 0.0 {
            let cycle = duration * 2.0;
            let wrapped = self.anim_time % cycle;
            let sample = if wrapped <= duration {
                wrapped
            } else {
                cycle - wrapped
            };
            let idx = (sample * fps) as usize;
            if spec.loop_anim {
                self.frame_index = idx.min(frames - 1);
                return false;
            }
        }
        let idx = (self.anim_time * fps) as usize;
        if spec.loop_anim {
            self.frame_index = idx % frames;
            return false;
        }
        if idx >= frames {
            self.frame_index = frames - 1;
            self.finish_oneshot(character);
            return true;
        }
        self.frame_index = idx;
        false
    }

    pub fn update(
        &mut self,
        character: &Character,
        dt: f64,
        signals: SurfaceSignals,
        process: &str,
        title: &str,
    ) -> Intent {
        self.awake_for += dt;
        if self.curiosity_cooldown > 0.0 {
            self.curiosity_cooldown = (self.curiosity_cooldown - dt).max(0.0);
        }
        if self.peer_cooldown > 0.0 {
            self.peer_cooldown = (self.peer_cooldown - dt).max(0.0);
        }
        let finished = self.advance_anim(character, dt);
        if signals.parkour_active {
            return Intent::default();
        }
        if self.state == "grab" || self.state == "fall" {
            return Intent::default();
        }
        if finished {
            return Intent::default();
        }
        if self.mode == "sleep"
            && !matches!(
                self.state.as_str(),
                "sleep" | "grab" | "fall" | "land" | "react"
            )
        {
            self.transition(character, "sleep", true);
            return Intent::default();
        }
        if let Some(spec) = character.states.get(&self.state) {
            if !spec.loop_anim {
                return Intent::default();
            }
        }
        if self.state == "sleep" {
            if self.mode == "active" && signals.system_idle_s < 3.0 && self.awake_for >= WAKE_GRACE
            {
                self.transition(character, "idle", true);
            }
            return Intent::default();
        }
        if self.mode == "active" {
            if let Some(matched) = character.match_app_trigger(process, title) {
                if character
                    .states
                    .get(&matched)
                    .map_or(false, |s| s.loop_anim)
                {
                    if self.state != matched && is_posture(&self.state) {
                        self.transition(character, &matched, true);
                    }
                    return Intent::default();
                }
            }
        }
        if self.mode == "active"
            && (self.state == "idle" || self.state == "sit")
            && self.awake_for >= WAKE_GRACE
            && signals.system_idle_s >= SLEEP_AFTER_IDLE
        {
            self.transition(character, "sleep", true);
            return Intent::default();
        }
        if self.state == "sit" && signals.surface_kind == Some(SurfaceKind::Taskbar) {
            self.transition(character, "idle", false);
            return Intent::default();
        }
        if self.mode == "active"
            && signals.on_surface
            && (self.state == "idle" || self.state == "walk")
        {
            if self.maybe_react_cursor(character, signals) {
                return Intent::default();
            }
            if self.maybe_notice_peer(character, signals) {
                return Intent::default();
            }
        }
        if self.state == "walk" {
            if signals.at_left_edge && signals.at_right_edge {
                self.transition(character, "idle", true);
                return Intent::default();
            }
            if signals.at_left_edge && self.facing == "left" {
                self.facing = "right".to_string();
            } else if signals.at_right_edge && self.facing == "right" {
                self.facing = "left".to_string();
            }
        }
        if self.state_time < self.hold_for {
            return Intent::default();
        }
        if self.state == "peek" {
            self.transition(character, "fall", true);
            return Intent {
                drop: true,
                ..Default::default()
            };
        }
        let choice = self.choose(character, signals);
        if choice == "leap_window" && self.mode == "active" {
            self.transition(character, "fall", true);
            return Intent {
                leap_window: true,
                ..Default::default()
            };
        }
        if choice == "hop" && self.mode == "active" {
            let sign = if self.facing == "left" { -1.0 } else { 1.0 };
            self.transition(character, "fall", true);
            return Intent {
                hop: true,
                hop_vx: sign * 110.0,
                ..Default::default()
            };
        }
        if choice == "peek" && self.mode == "active" {
            self.transition(character, "peek", true);
            return Intent {
                start_peek: true,
                ..Default::default()
            };
        }
        if choice == "walk" {
            if signals.at_left_edge {
                self.facing = "right".to_string();
            } else if signals.at_right_edge {
                self.facing = "left".to_string();
            } else if has_choreography(character) && self.rng.next_f64() < 0.5 {
                self.facing = if self.facing == "right" {
                    "left".to_string()
                } else {
                    "right".to_string()
                };
            }
        }
        self.transition(character, &choice, true);
        Intent::default()
    }

    fn finish_oneshot(&mut self, character: &Character) {
        if self.mode == "sleep" {
            self.transition(character, "sleep", false);
            return;
        }
        let chain = character
            .states
            .get(&self.state)
            .and_then(|s| s.chain_next.clone())
            .or_else(|| self.chain_next.clone());
        if let Some(next) = chain {
            if character.states.contains_key(&next) {
                self.transition(character, &next, false);
                return;
            }
        }
        if self.state == "react" {
            let prev = self.previous_posture.clone();
            let target = if character.states.contains_key(&prev) {
                prev
            } else {
                "idle".to_string()
            };
            self.transition(character, &target, false);
            return;
        }
        self.transition(character, "idle", false);
    }

    fn resolve_hold(&mut self, character: &Character, state: &str) -> f64 {
        if let Some(spec) = character.states.get(state) {
            if let Some(h) = &spec.hold_seconds {
                return match *h {
                    HoldSeconds::Fixed(v) => v.max(0.0),
                    HoldSeconds::Range(lo, hi) => {
                        if hi <= lo {
                            lo.max(0.0)
                        } else {
                            self.rng.range_f64(lo, hi)
                        }
                    }
                };
            }
        }
        default_hold(state)
    }

    fn maybe_react_cursor(&mut self, character: &Character, signals: SurfaceSignals) -> bool {
        let choreo = &character.choreography;
        if self.curiosity_cooldown > 0.0 || choreo.curiosity_chance <= 0.0 || !signals.cursor_moved
        {
            return false;
        }
        let (Some(dx), Some(dy)) = (signals.cursor_dx, signals.cursor_dy) else {
            return false;
        };
        let dist = (dx * dx + dy * dy).sqrt();
        if dist < 42.0 || dist > choreo.curiosity_radius {
            return false;
        }
        if self.rng.next_f64() >= choreo.curiosity_chance {
            self.curiosity_cooldown = self.rng.range_f64(2.5, 5.0);
            return false;
        }
        self.curiosity_cooldown = self.rng.range_f64(7.0, 15.0);
        let cursor_dir = if dx >= 0.0 { "right" } else { "left" };
        if choreo.shy_cursor && dist < 125.0 {
            let shy_picks: Vec<&str> = ["invisible_pop", "leaf_peekaboo"]
                .into_iter()
                .filter(|s| character.states.contains_key(*s))
                .collect();
            if !shy_picks.is_empty() && self.rng.next_f64() < 0.65 {
                let pick = shy_picks[self.rng.index(shy_picks.len())];
                self.facing = cursor_dir.to_string();
                self.transition(character, pick, true);
                return true;
            }
            let away = if cursor_dir == "right" { "left" } else { "right" };
            if (away == "left" && !signals.at_left_edge)
                || (away == "right" && !signals.at_right_edge)
            {
                self.facing = away.to_string();
                self.transition(character, "walk", true);
                self.hold_for = self.rng.range_f64(1.6, 3.1);
                return true;
            }
        }
        self.facing = cursor_dir.to_string();
        if choreo.approach_cursor && dist > 110.0 && self.rng.next_f64() < 0.45 {
            if (cursor_dir == "left" && !signals.at_left_edge)
                || (cursor_dir == "right" && !signals.at_right_edge)
            {
                self.transition(character, "walk", true);
                self.hold_for = ((dist - 70.0) / 70.0).clamp(0.8, 2.4);
                return true;
            }
        }
        let pool: Vec<&String> = choreo
            .curious_states
            .iter()
            .filter(|s| character.states.contains_key(s.as_str()))
            .collect();
        if !pool.is_empty() {
            let pick = pool[self.rng.index(pool.len())].clone();
            self.transition(character, &pick, true);
            return true;
        }
        false
    }

    fn maybe_notice_peer(&mut self, character: &Character, signals: SurfaceSignals) -> bool {
        let choreo = &character.choreography;
        if self.peer_cooldown > 0.0 || choreo.peer_notice_chance <= 0.0 {
            return false;
        }
        let (Some(dx), Some(dist)) = (signals.peer_dx, signals.peer_dist) else {
            return false;
        };
        if dist > 155.0 {
            return false;
        }
        self.peer_cooldown = self.rng.range_f64(18.0, 36.0);
        if self.rng.next_f64() >= choreo.peer_notice_chance {
            return false;
        }
        self.facing = if dx >= 0.0 {
            "right".to_string()
        } else {
            "left".to_string()
        };
        if let Some(ps) = &choreo.peer_state {
            if character.states.contains_key(ps) {
                let ps_clone = ps.clone();
                self.transition(character, &ps_clone, true);
                return true;
            }
        }
        if let Some(first) = choreo
            .curious_states
            .iter()
            .find(|s| character.states.contains_key(s.as_str()))
            .cloned()
        {
            self.transition(character, &first, true);
            return true;
        }
        false
    }

    pub fn options(&self, character: &Character, signals: SurfaceSignals) -> Vec<(String, f64)> {
        if self.mode != "active" {
            let mut opts = vec![("idle".to_string(), 1.0)];
            if signals.surface_kind == Some(SurfaceKind::Window)
                && character.states.contains_key("sit")
            {
                opts.push(("sit".to_string(), 1.0));
            }
            return opts;
        }
        let use_variety = has_choreography(character);
        let mut opts = Vec::new();
        let defaults: [(&str, f64); 4] = [("idle", 4.0), ("walk", 3.0), ("sit", 2.0), ("peek", 1.0)];
        let pairs: Vec<(&str, f64)> = if !character.idle_weights.is_empty() {
            let mut v: Vec<(&str, f64)> = character
                .idle_weights
                .iter()
                .map(|(k, w)| (k.as_str(), *w))
                .collect();
            v.sort_by_key(|&(k, _)| k);
            v
        } else {
            defaults.to_vec()
        };
        for (name, weight) in pairs {
            if weight <= 0.0 || !character.states.contains_key(name) {
                continue;
            }
            if matches!(name, "grab" | "fall" | "land" | "react") {
                continue;
            }
            if name == "walk" && !signals.on_surface {
                continue;
            }
            if name == "sit" && signals.surface_kind != Some(SurfaceKind::Window) {
                continue;
            }
            if name == "peek" && !signals.peek_available {
                continue;
            }
            let adj = if use_variety && self.recent_states.iter().any(|r| r == name) {
                weight * 0.15
            } else {
                weight
            };
            opts.push((name.to_string(), adj));
        }
        if signals.can_hop && character.states.contains_key("fall") {
            opts.push(("hop".to_string(), 0.8));
        }
        let leap_chance = character.choreography.window_leap_chance;
        if signals.can_leap_window && leap_chance > 0.0 && character.states.contains_key("fall") {
            let boost = if signals.surface_kind == Some(SurfaceKind::Taskbar) {
                9.5
            } else {
                7.0
            };
            opts.push(("leap_window".to_string(), leap_chance * boost));
        }
        if opts.is_empty() {
            opts.push(("idle".to_string(), 1.0));
        }
        opts
    }

    fn choose(&mut self, character: &Character, signals: SurfaceSignals) -> String {
        let opts = self.options(character, signals);
        let total: f64 = opts.iter().map(|(_, w)| *w).sum();
        if total <= 0.0 {
            return opts[0].0.clone();
        }
        let roll = self.rng.next_f64() * total;
        let mut acc = 0.0;
        for (name, w) in &opts {
            acc += *w;
            if roll < acc {
                return name.clone();
            }
        }
        opts.last().unwrap().0.clone()
    }
}

fn has_choreography(character: &Character) -> bool {
    character.choreography.curiosity_chance > 0.0
        || character.choreography.window_leap_chance > 0.0
}
