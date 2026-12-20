//! Smart desktop window parkour planner and Trio taskbar-parade director.

use crate::behavior::Behavior;
use crate::character_loader::Character;
use crate::physics::Body;
use crate::rng::Rng;
use crate::window_tracker::{
    monitor_for_x, MonitorArea, PeekSide, SurfaceKind, TrackedWindow,
};
use std::collections::HashSet;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ParkourAction {
    Climb,
    Jump,
    Fly,
}

#[derive(Clone, Debug)]
pub struct ParkourPlan {
    pub action: ParkourAction,
    pub hwnd: isize,
    pub rect: (i32, i32, i32, i32),
    pub target_x: f64,
    pub target_y: f64,
    pub min_top: f64,
    pub side: Option<PeekSide>,
    pub climb_speed: f64,
    pub fly_duration: f64,
}

fn point_occluded(
    x: f64,
    y: f64,
    target_z: usize,
    windows: &[TrackedWindow],
    ignore_hwnd: isize,
) -> bool {
    for other in windows {
        if other.z >= target_z || other.hwnd == ignore_hwnd {
            continue;
        }
        let (l, t, r, b) = other.rect;
        if (l as f64) <= x && x <= (r as f64) && (t as f64) <= y && y <= (b as f64) {
            return true;
        }
    }
    false
}

struct ScoredCandidate<'a> {
    score: f64,
    win: &'a TrackedWindow,
    mon: MonitorArea,
    span_lo: f64,
    span_hi: f64,
    min_top: f64,
}

fn window_parkour_candidates<'a>(
    body: &Body,
    windows: &'a [TrackedWindow],
    monitors: &[MonitorArea],
) -> Vec<ScoredCandidate<'a>> {
    if windows.is_empty() || monitors.is_empty() {
        return Vec::new();
    }
    let current_hwnd = body
        .attached
        .filter(|a| a.kind == SurfaceKind::Window)
        .and_then(|a| a.hwnd);
    let on_window = current_hwnd.is_some();
    let min_width = (body.margin_x() * 2.15).max(90.0);
    let mut scored = Vec::new();

    for win in windows {
        if current_hwnd == Some(win.hwnd) {
            continue;
        }
        let (left, top, right, bottom) = win.rect;
        if right <= left || bottom <= top {
            continue;
        }
        let mid_x = (left + right) as f64 * 0.5;
        let Some(mon) = monitor_for_x(mid_x, monitors) else {
            continue;
        };
        let vis_left = (left as f64).max(mon.work.0 as f64);
        let vis_right = (right as f64).min(mon.work.2 as f64);
        let vis_width = vis_right - vis_left;
        if vis_width < min_width {
            continue;
        }

        let min_top = (mon.work.1 as f64) + body.top_clearance().max(36.0);
        let max_top = (mon.work.3 as f64) - 24.0;
        let top_f = top as f64;
        if top_f < min_top || top_f > max_top {
            continue;
        }

        let dy = body.y - top_f;
        if !on_window && dy < 32.0 {
            continue;
        }
        if on_window && dy < -240.0 {
            continue;
        }

        let pad = (body.margin_x() + 6.0).max(28.0).min(vis_width * 0.35);
        let mut span_lo = vis_left + pad;
        let mut span_hi = vis_right - pad;
        if span_hi < span_lo {
            let mid = (vis_left + vis_right) * 0.5;
            span_lo = mid;
            span_hi = mid;
        }

        let nearest_x = body.x.clamp(span_lo, span_hi);
        let probes = [nearest_x, (span_lo + span_hi) * 0.5, span_lo, span_hi];
        let Some(open_x) = probes
            .into_iter()
            .find(|&px| !point_occluded(px, top_f, win.z, windows, win.hwnd))
        else {
            continue;
        };

        let mon_w = ((mon.work.2 - mon.work.0) as f64).max(1.0);
        let mon_h = ((mon.work.3 - mon.work.1) as f64).max(1.0);
        let width_ratio = vis_width / mon_w;
        let area_ratio = (vis_width * ((bottom - top) as f64)) / (mon_w * mon_h);

        let mut score = 1.0;
        if width_ratio < 0.84 && area_ratio < 0.72 {
            score += 3.2;
            if width_ratio < 0.60 {
                score += 1.2;
            }
        } else if width_ratio < 0.94 {
            score += 1.0;
        }
        let horiz_dist = (open_x - body.x).abs();
        score += (2.2 - horiz_dist / 360.0).max(0.0);
        if (40.0..=420.0).contains(&dy) {
            score += 1.0;
        }
        score += (1.0 - (win.z as f64) * 0.12).max(0.0);

        scored.push(ScoredCandidate {
            score,
            win,
            mon,
            span_lo,
            span_hi,
            min_top,
        });
    }

    scored.sort_by(|a, b| b.score.total_cmp(&a.score));
    scored
}

pub fn has_parkour_window(
    body: &Body,
    windows: &[TrackedWindow],
    monitors: &[MonitorArea],
) -> bool {
    !window_parkour_candidates(body, windows, monitors).is_empty()
}

pub fn plan_parkour(
    body: &Body,
    windows: &[TrackedWindow],
    monitors: &[MonitorArea],
    rng: &mut Rng,
    climb_speed: f64,
) -> Option<ParkourPlan> {
    let candidates = window_parkour_candidates(body, windows, monitors);
    if candidates.is_empty() {
        return None;
    }
    let pool = &candidates[..candidates.len().min(3)];
    let total: f64 = pool.iter().map(|c| c.score.max(0.1)).sum();
    let roll = rng.next_f64() * total;
    let mut chosen = &pool[0];
    let mut acc = 0.0;
    for c in pool {
        acc += c.score.max(0.1);
        if roll <= acc {
            chosen = c;
            break;
        }
    }

    let (left, top, right, bottom) = chosen.win.rect;
    let top_f = top as f64;
    let dy = body.y - top_f;
    let nearest_x = body.x.clamp(chosen.span_lo, chosen.span_hi);
    let span = (chosen.span_hi - chosen.span_lo).max(0.0);
    let jitter = (rng.next_f64() - 0.5) * span.min(160.0);
    let mut target_x = (nearest_x + jitter).clamp(chosen.span_lo, chosen.span_hi);
    if point_occluded(target_x, top_f, chosen.win.z, windows, chosen.win.hwnd) {
        target_x = nearest_x;
    }

    // 1. Wall-climb check
    let mut climb_side = None;
    if dy >= 48.0 && body.y <= (bottom as f64) + 95.0 {
        let mid_y = (top_f + body.y.min(bottom as f64)) * 0.5;
        let left_ok = (left as f64) >= (chosen.mon.work.0 as f64) + body.margin_x() * 0.5
            && (body.x - (left as f64)).abs() <= 145.0
            && !point_occluded(left as f64, mid_y, chosen.win.z, windows, chosen.win.hwnd);
        let right_ok = (right as f64) <= (chosen.mon.work.2 as f64) - body.margin_x() * 0.5
            && (body.x - (right as f64)).abs() <= 145.0
            && !point_occluded(right as f64, mid_y, chosen.win.z, windows, chosen.win.hwnd);
        climb_side = match (left_ok, right_ok) {
            (true, true) => {
                if (body.x - left as f64).abs() <= (body.x - right as f64).abs() {
                    Some(PeekSide::Left)
                } else {
                    Some(PeekSide::Right)
                }
            }
            (true, false) => Some(PeekSide::Left),
            (false, true) => Some(PeekSide::Right),
            (false, false) => None,
        };
    }
    if let Some(side) = climb_side {
        let chance = if dy > 260.0 { 0.85 } else { 0.65 };
        if rng.next_f64() < chance {
            return Some(ParkourPlan {
                action: ParkourAction::Climb,
                hwnd: chosen.win.hwnd,
                rect: chosen.win.rect,
                target_x,
                target_y: top_f,
                min_top: chosen.min_top,
                side: Some(side),
                climb_speed,
                fly_duration: 1.0,
            });
        }
    }

    // 2. Parabolic jump vs buoyant high fly-up
    let dx = (target_x - body.x).abs();
    let can_jump = (-240.0..=265.0).contains(&dy) && dx <= 390.0;
    if !can_jump || rng.next_f64() < 0.38 {
        let dist = (dx * dx + dy * dy).sqrt();
        let fly_dur = (0.55 + dist / 480.0).clamp(0.70, 1.60);
        return Some(ParkourPlan {
            action: ParkourAction::Fly,
            hwnd: chosen.win.hwnd,
            rect: chosen.win.rect,
            target_x,
            target_y: top_f,
            min_top: chosen.min_top,
            side: None,
            climb_speed,
            fly_duration: fly_dur,
        });
    }

    Some(ParkourPlan {
        action: ParkourAction::Jump,
        hwnd: chosen.win.hwnd,
        rect: chosen.win.rect,
        target_x,
        target_y: top_f,
        min_top: chosen.min_top,
        side: None,
        climb_speed,
        fly_duration: 1.0,
    })
}

pub fn execute_parkour(
    body: &mut Body,
    behavior: &mut Behavior,
    character: &Character,
    plan: &ParkourPlan,
) -> bool {
    match plan.action {
        ParkourAction::Climb => {
            if let Some(side) = plan.side {
                if body.start_climb(plan.hwnd, plan.rect, side, plan.climb_speed) {
                    behavior.facing = body.facing.clone();
                    behavior.transition(character, "walk", true);
                    return true;
                }
            }
            false
        }
        ParkourAction::Fly => {
            if body.start_fly_to(
                Some(plan.hwnd),
                plan.target_x,
                plan.target_y,
                plan.fly_duration,
                Some(plan.min_top),
            ) {
                behavior.facing = body.facing.clone();
                behavior.transition(character, "fall", true);
                return true;
            }
            false
        }
        ParkourAction::Jump => {
            behavior.facing = if plan.target_x >= body.x {
                "right".to_string()
            } else {
                "left".to_string()
            };
            body.facing = behavior.facing.clone();
            let arc_extra = ((body.y - plan.target_y).abs() * 0.35 + 48.0).clamp(36.0, 105.0);
            if body.leap_to(plan.target_x, plan.target_y, arc_extra, Some(plan.min_top)) {
                behavior.transition(character, "fall", true);
                return true;
            }
            false
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TrioPhase {
    Parade,
    PeelOff,
    Roam,
    Gather,
}

pub struct TrioDirector {
    pub actor_count: usize,
    pub rng: Rng,
    pub phase: TrioPhase,
    pub parade_facing: String,
    pub parade_members: HashSet<usize>,
    pub peel_queue: Vec<usize>,
    pub phase_timer: f64,
    pub parade_hold: f64,
    pub next_peel_in: f64,
    pub roam_duration: f64,
    pub gather_timeout: f64,
}

impl TrioDirector {
    pub fn new(actor_count: usize, mut rng: Rng) -> Self {
        let count = actor_count.max(1);
        let parade_hold = rng.range_f64(6.0, 9.0);
        let roam_duration = rng.range_f64(28.0, 44.0);
        Self {
            actor_count: count,
            rng,
            phase: TrioPhase::Parade,
            parade_facing: "right".to_string(),
            parade_members: (0..count).collect(),
            peel_queue: Vec::new(),
            phase_timer: 0.0,
            parade_hold,
            next_peel_in: 0.0,
            roam_duration,
            gather_timeout: 10.0,
        }
    }

    pub fn reset_to_parade(&mut self, facing: &str) {
        self.phase = TrioPhase::Parade;
        self.parade_facing = if facing == "left" {
            "left".to_string()
        } else {
            "right".to_string()
        };
        self.parade_members = (0..self.actor_count).collect();
        self.peel_queue.clear();
        self.phase_timer = 0.0;
        self.parade_hold = self.rng.range_f64(6.5, 10.5);
        self.next_peel_in = 0.0;
    }

    pub fn is_in_parade(&self, actor_idx: usize) -> bool {
        matches!(self.phase, TrioPhase::Parade | TrioPhase::PeelOff)
            && self.parade_members.contains(&actor_idx)
    }

    pub fn is_gathering(&self) -> bool {
        self.phase == TrioPhase::Gather
    }

    pub fn notify_user_interaction(&mut self, actor_idx: usize) {
        self.parade_members.remove(&actor_idx);
        self.peel_queue.retain(|&i| i != actor_idx);
        if matches!(self.phase, TrioPhase::Parade | TrioPhase::PeelOff)
            && self.parade_members.is_empty()
        {
            self.enter_roam();
        }
    }

    pub fn update(&mut self, dt: f64, all_gathered: bool) -> Vec<usize> {
        let mut distracted = Vec::new();
        let dt = dt.max(0.0);
        self.phase_timer += dt;

        match self.phase {
            TrioPhase::Parade => {
                if self.phase_timer >= self.parade_hold {
                    self.enter_peel_off();
                }
            }
            TrioPhase::PeelOff => {
                if self.peel_queue.is_empty() {
                    self.enter_roam();
                } else {
                    self.next_peel_in -= dt;
                    if self.next_peel_in <= 0.0 {
                        let idx = self.peel_queue.remove(0);
                        if self.parade_members.remove(&idx) {
                            distracted.push(idx);
                        }
                        if !self.peel_queue.is_empty() {
                            self.next_peel_in = self.rng.range_f64(3.2, 5.8);
                        } else {
                            self.enter_roam();
                        }
                    }
                }
            }
            TrioPhase::Roam => {
                if self.phase_timer >= self.roam_duration {
                    self.enter_gather();
                }
            }
            TrioPhase::Gather => {
                if all_gathered || self.phase_timer >= self.gather_timeout {
                    let facing = self.parade_facing.clone();
                    self.reset_to_parade(&facing);
                }
            }
        }
        distracted
    }

    fn enter_peel_off(&mut self) {
        self.phase = TrioPhase::PeelOff;
        self.phase_timer = 0.0;
        let mut companions: Vec<usize> = (1..self.actor_count)
            .rev()
            .filter(|i| self.parade_members.contains(i))
            .collect();
        if companions.len() >= 2 && self.rng.next_f64() < 0.30 {
            companions.reverse();
        }
        let mut queue = companions;
        if self.parade_members.contains(&0) {
            queue.push(0);
        }
        self.peel_queue = queue;
        self.next_peel_in = 0.35;
    }

    pub fn enter_roam(&mut self) {
        self.phase = TrioPhase::Roam;
        self.phase_timer = 0.0;
        self.parade_members.clear();
        self.peel_queue.clear();
        self.roam_duration = self.rng.range_f64(28.0, 44.0);
    }

    fn enter_gather(&mut self) {
        self.phase = TrioPhase::Gather;
        self.phase_timer = 0.0;
        self.parade_members.clear();
        self.peel_queue.clear();
        self.gather_timeout = 10.0;
        if self.rng.next_f64() < 0.5 {
            self.parade_facing = if self.parade_facing == "right" {
                "left".to_string()
            } else {
                "right".to_string()
            };
        }
    }
}
