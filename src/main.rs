#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod animation;
mod behavior;
mod character_loader;
mod director;
mod physics;
mod rng;
mod settings;
mod tray;
mod win32_overlay;
mod window_tracker;

use std::path::PathBuf;
use std::process::ExitCode;
use std::time::Instant;

use animation::{AnimationController, MotionContext};
use behavior::{Behavior, Intent, SurfaceSignals, WALK_SPEED};
use character_loader::{Character, CharacterLibrary, CompanionSpec};
use director::{execute_parkour, has_parkour_window, plan_parkour, TrioDirector};
use physics::Body;
use rng::Rng;
use settings::{
    default_characters_dir, run_at_startup_enabled, set_run_at_startup, windows_run_command,
    Settings,
};
use tray::{show_menu, MenuState, TrayIcon};
use win32_overlay::{
    cursor_pos, drain_events, enable_per_monitor_dpi, pump_messages, wait_for_input, Overlay,
    OverlayEvent,
};
use window_tracker::{MonitorArea, PeekSide, SurfaceKind, SurfaceProvider, WindowTracker};

struct CliArgs {
    character: Option<String>,
    scale: Option<f64>,
    smoke_test: Option<f64>,
    characters_dir: Option<PathBuf>,
}

fn parse_args() -> Result<CliArgs, String> {
    let mut out = CliArgs {
        character: None,
        scale: None,
        smoke_test: None,
        characters_dir: None,
    };
    let mut it = std::env::args().skip(1);
    while let Some(arg) = it.next() {
        match arg.as_str() {
            "--character" => {
                out.character = Some(it.next().ok_or("--character requires a value")?);
            }
            "--scale" => {
                let s: f64 = it
                    .next()
                    .ok_or("--scale requires a value")?
                    .parse()
                    .map_err(|_| "invalid --scale value")?;
                if !s.is_finite() || s <= 0.0 {
                    return Err("scale must be positive".into());
                }
                out.scale = Some(s);
            }
            "--smoke-test" => {
                let s: f64 = it
                    .next()
                    .ok_or("--smoke-test requires seconds")?
                    .parse()
                    .map_err(|_| "invalid --smoke-test value")?;
                if !s.is_finite() || s < 0.0 {
                    return Err("smoke-test seconds must be >= 0".into());
                }
                out.smoke_test = Some(s);
            }
            "--characters-dir" => {
                out.characters_dir = Some(PathBuf::from(
                    it.next().ok_or("--characters-dir requires a path")?,
                ));
            }
            "-h" | "--help" => {
                println!(
                    "LinkClick native desktop companion\n\
                     Usage: linkclick [--character ID] [--scale FLOAT] [--smoke-test SECS] [--characters-dir DIR]"
                );
                std::process::exit(0);
            }
            other => return Err(format!("unknown argument: {other}")),
        }
    }
    Ok(out)
}

fn attach_parent_console_if_present() {
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::System::Console::{AttachConsole, ATTACH_PARENT_PROCESS};
        let _ = AttachConsole(ATTACH_PARENT_PROCESS);
    }
}

fn working_set_mb() -> f64 {
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::System::ProcessStatus::{
            GetProcessMemoryInfo, PROCESS_MEMORY_COUNTERS,
        };
        use windows_sys::Win32::System::Threading::GetCurrentProcess;
        let mut counters: PROCESS_MEMORY_COUNTERS = std::mem::zeroed();
        counters.cb = std::mem::size_of::<PROCESS_MEMORY_COUNTERS>() as u32;
        if GetProcessMemoryInfo(GetCurrentProcess(), &mut counters, counters.cb) != 0 {
            return (counters.WorkingSetSize as f64) / (1024.0 * 1024.0);
        }
    }
    0.0
}

fn main() -> ExitCode {
    attach_parent_console_if_present();
    let args = match parse_args() {
        Ok(a) => a,
        Err(msg) => {
            eprintln!("{msg}");
            return ExitCode::from(2);
        }
    };
    let persist = args.smoke_test.is_none();
    let mut settings = if persist {
        Settings::load(None)
    } else {
        Settings::new(std::env::temp_dir().join("linkclick-rust-smoke-settings.json"))
    };
    if let Some(ch) = args.character {
        settings.character = ch;
    }
    if let Some(sc) = args.scale {
        settings.scale = sc;
    }
    let chars_dir = args.characters_dir.unwrap_or_else(default_characters_dir);
    let mut app = match App::start(settings, chars_dir, args.smoke_test, persist) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("startup error: {e}");
            return ExitCode::from(1);
        }
    };
    let rc = if let Some(secs) = args.smoke_test {
        app.run_smoke(secs)
    } else {
        app.run_loop()
    };
    app.shutdown();
    ExitCode::from(rc)
}

struct Actor {
    id: usize,
    spec: Option<CompanionSpec>,
    character: Character,
    body: Body,
    behavior: Behavior,
    animator: AnimationController,
    overlay: Overlay,
    prev_vx: f64,
    prev_vy: f64,
    follow_delay: f64,
}

impl Actor {
    fn own_walk_speed(&self, leader_walk: f64) -> f64 {
        if let Some(ws) = self.character.walk_speed {
            if ws > 0.0 {
                return ws;
            }
        }
        if let Some(sp) = &self.spec {
            return leader_walk * sp.follow_speed_ratio;
        }
        WALK_SPEED
    }

    fn sync_grab_offset(&self) {
        let (ox, oy) = self.body.grab_offset();
        self.overlay.set_grab_offset(ox, oy);
    }

    fn update_animator(&mut self, dt: f64) {
        self.animator
            .sync_from_behavior(&self.character, &self.behavior.state, &self.behavior.facing);
        let ax = if dt > 1e-6 {
            (self.body.vx - self.prev_vx) / dt
        } else {
            0.0
        };
        let ay = if dt > 1e-6 {
            (self.body.vy - self.prev_vy) / dt
        } else {
            0.0
        };
        let ctx = MotionContext {
            dt,
            state: self.behavior.state.clone(),
            facing: self.behavior.facing.clone(),
            vx: self.body.vx,
            vy: self.body.vy,
            ax,
            ay,
            grabbed: self.body.posture == "grab" || self.behavior.state == "grab",
            impact_speed: if self.body.just_landed {
                self.body.impact_speed
            } else {
                0.0
            },
            just_landed: self.body.just_landed,
        };
        self.animator.update(&self.character, dt, &ctx);
        self.prev_vx = self.body.vx;
        self.prev_vy = self.body.vy;
    }

    fn present(&mut self) {
        let (ox, oy) = self.body.window_origin();
        let (pw, ph) = self.character.pixel_size;
        if let Some(blob) = self.animator.render(&mut self.character, &self.behavior.facing) {
            self.overlay
                .present(&blob, pw, ph, ox.round() as i32, oy.round() as i32);
        }
    }
}

struct App {
    settings: Settings,
    library: CharacterLibrary,
    smoke_seconds: Option<f64>,
    persist: bool,
    actors: Vec<Actor>, // actors[0] = leader, actors[1..] = companions
    director: Option<TrioDirector>,
    tracker: WindowTracker,
    tray: Option<TrayIcon>,
    running: bool,
    user_hidden: bool,
    auto_hidden: bool,
    cursor_pos: Option<(f64, f64)>,
    cursor_moved: bool,
    last_fg: Instant,
    last_fs: Instant,
    process: String,
    title: String,
}

impl App {
    fn start(
        mut settings: Settings,
        chars_dir: PathBuf,
        smoke_seconds: Option<f64>,
        persist: bool,
    ) -> Result<Self, String> {
        enable_per_monitor_dpi();
        let library = CharacterLibrary::new(chars_dir);
        let character = library.load(&settings.character, settings.scale)?;
        let behavior = Behavior::new(&character, &settings.mode, Rng::from_time(1));
        let body = Body::new(
            character.frame_size,
            character.anchors.clone(),
            settings.scale,
            &behavior.facing,
            character.gravity_scale,
        );
        let animator = AnimationController::new(&character);
        let (pw, ph) = character.pixel_size;
        let overlay = Overlay::create(0, 200, 200, pw as i32, ph as i32, settings.always_on_top)?;
        let leader = Actor {
            id: 0,
            spec: None,
            character,
            body,
            behavior,
            animator,
            overlay,
            prev_vx: 0.0,
            prev_vy: 0.0,
            follow_delay: 0.0,
        };

        if persist {
            settings.start_with_windows = run_at_startup_enabled();
        }
        let user_hidden = settings.hidden;

        let mut tracker = WindowTracker::new();
        tracker.set_ignored_hwnds(&[leader.overlay.hwnd]);
        tracker.begin_frame();

        let mut app = Self {
            settings,
            library,
            smoke_seconds,
            persist,
            actors: vec![leader],
            director: None,
            tracker,
            tray: None,
            running: true,
            user_hidden,
            auto_hidden: false,
            cursor_pos: None,
            cursor_moved: false,
            last_fg: Instant::now(),
            last_fs: Instant::now(),
            process: String::new(),
            title: String::new(),
        };

        app.place_leader_initial();
        app.actors[0].sync_grab_offset();
        app.spawn_companions();
        app.refresh_ignored_hwnds();

        if smoke_seconds.is_some() {
            for a in &mut app.actors {
                a.present();
            }
        }
        if app.user_hidden {
            app.hide_all();
        } else if app.settings.hide_in_fullscreen && app.tracker.is_fullscreen_app_active() {
            app.auto_hidden = true;
            app.hide_all();
        } else if smoke_seconds.is_none() {
            for a in &mut app.actors {
                a.present();
            }
        }

        let tip = app.tooltip();
        let leader_hwnd = app.actors[0].overlay.hwnd;
        let icon = app.actors[0].character.icon_bgra_32();
        app.tray = Some(TrayIcon::new(leader_hwnd, &tip, &icon));

        Ok(app)
    }

    fn shutdown(&mut self) {
        if let Some(mut tray) = self.tray.take() {
            tray.remove();
        }
        for a in &mut self.actors {
            a.overlay.destroy();
        }
        self.actors.clear();
    }

    fn run_loop(&mut self) -> u8 {
        let mut last = Instant::now();
        let mut next_tick = last;
        while self.running {
            if !pump_messages() || !self.running {
                break;
            }
            for a in &self.actors {
                a.overlay.poll_hold();
            }
            self.process_events();
            if !self.running {
                break;
            }
            let now = Instant::now();
            let hidden = self.user_hidden || self.auto_hidden || !self.actors[0].overlay.visible;
            let sleeping = self.actors[0].behavior.state == "sleep";
            let budget = if hidden || sleeping { 0.125 } else { 1.0 / 24.0 };
            if now >= next_tick {
                let dt = now.duration_since(last).as_secs_f64().min(0.1);
                last = now;
                self.tick(dt);
                next_tick = Instant::now() + std::time::Duration::from_secs_f64(budget);
            }
            let rem = next_tick
                .saturating_duration_since(Instant::now())
                .as_secs_f64()
                .max(0.001);
            wait_for_input(rem);
        }
        0
    }

    fn run_smoke(&mut self, seconds: f64) -> u8 {
        if self.actors.is_empty() || self.actors[0].overlay.hwnd == 0 {
            eprintln!("overlay window was not created");
            return 1;
        }
        let mut frames: usize = 0;
        let start = Instant::now();
        let mut last = start;
        let mut next_tick = start;
        loop {
            if !pump_messages() || !self.running {
                break;
            }
            for a in &self.actors {
                a.overlay.poll_hold();
            }
            self.process_events();
            let now = Instant::now();
            if now >= next_tick {
                let dt = now.duration_since(last).as_secs_f64().min(0.1);
                last = now;
                self.tick(dt);
                frames += 1;
                next_tick = Instant::now() + std::time::Duration::from_secs_f64(1.0 / 24.0);
            }
            if start.elapsed().as_secs_f64() >= seconds && frames >= 1 {
                break;
            }
            let rem = next_tick
                .saturating_duration_since(Instant::now())
                .as_secs_f64()
                .max(0.001);
            wait_for_input(rem);
        }
        self.tracker.begin_frame();
        println!(
            "diagnostics ram_mb={:.2} surfaces={} monitors={} state={} character={} scale={:.2} frames={} source=rust",
            working_set_mb(),
            self.tracker.windows().len(),
            self.tracker.monitors().len(),
            self.actors[0].behavior.state,
            self.actors[0].character.id,
            self.settings.scale,
            frames,
        );
        println!("SMOKE_OK");
        0
    }

    fn process_events(&mut self) {
        for ev in drain_events() {
            match ev {
                OverlayEvent::GrabBegin { actor_id, x, y } => {
                    if let Some(dir) = &mut self.director {
                        dir.notify_user_interaction(actor_id);
                    }
                    if let Some(a) = self.actors.get_mut(actor_id) {
                        a.behavior.on_grab(&a.character);
                        a.body.facing = a.behavior.facing.clone();
                        a.sync_grab_offset();
                        a.body.begin_grab(x as f64, y as f64);
                    }
                }
                OverlayEvent::GrabMove {
                    actor_id,
                    x,
                    y,
                    vx,
                    vy,
                } => {
                    if let Some(a) = self.actors.get_mut(actor_id) {
                        a.body.x = x as f64;
                        a.body.y = y as f64;
                        a.body.vx = vx;
                        a.body.vy = vy;
                        a.body.attached = None;
                    }
                }
                OverlayEvent::GrabEnd { actor_id, vx, vy } => {
                    self.tracker.begin_frame();
                    if let Some(a) = self.actors.get_mut(actor_id) {
                        a.body.facing = a.behavior.facing.clone();
                        a.body.release_throw(vx, vy);
                        a.behavior.on_release(&a.character, true);
                    }
                }
                OverlayEvent::Click { actor_id } => {
                    if let Some(dir) = &mut self.director {
                        dir.notify_user_interaction(actor_id);
                    }
                    if let Some(a) = self.actors.get_mut(actor_id) {
                        a.behavior.on_click(&a.character);
                    }
                }
                OverlayEvent::Pet { actor_id } => {
                    if let Some(dir) = &mut self.director {
                        dir.notify_user_interaction(actor_id);
                    }
                    if let Some(a) = self.actors.get_mut(actor_id) {
                        a.behavior.on_pet(&a.character);
                    }
                }
                OverlayEvent::ContextMenu { x, y } | OverlayEvent::TrayMenu { x, y } => {
                    self.open_menu(x, y);
                }
                OverlayEvent::TrayClick => {
                    self.toggle_hidden();
                }
                OverlayEvent::TaskbarCreated => {
                    if let Some(tray) = &mut self.tray {
                        tray.register();
                    }
                }
            }
        }
    }

    fn tick(&mut self, dt: f64) {
        let any_window = self.actors.iter().any(|a| {
            a.body
                .attached
                .map_or(false, |att| att.kind == SurfaceKind::Window)
                || a.body.is_parkour_moving()
        });
        self.tracker
            .refresh_if_stale(if any_window { 0.06 } else { 0.14 });
        self.refresh_cursor();
        self.apply_fullscreen();
        self.refresh_foreground();
        self.step_director(dt);

        // Tick leader (index 0)
        self.tick_actor(0, dt);

        // Tick companions (indices 1..N)
        if !self.user_hidden && !self.auto_hidden && self.actors.len() > 1 {
            for idx in 1..self.actors.len() {
                if self.settings.show_companions && !self.actors[idx].overlay.visible {
                    self.actors[idx].overlay.show();
                }
                let is_indep = self.actors[idx]
                    .spec
                    .as_ref()
                    .map_or(false, |s| s.behavior_mode == "independent");
                if is_indep {
                    self.tick_actor(idx, dt);
                } else {
                    self.tick_follow_companion(idx, dt);
                }
            }
        }
    }

    fn tick_actor(&mut self, idx: usize, dt: f64) {
        let leader_walk = self.leader_walk_speed();
        let grabbing =
            self.actors[idx].body.posture == "grab" || self.actors[idx].behavior.state == "grab";
        let parkour_moving = self.actors[idx].body.is_parkour_moving();
        let active_mode = self.actors[idx].behavior.mode == "active";
        let in_parade = self
            .director
            .as_ref()
            .map_or(false, |d| d.is_in_parade(idx));
        let gathering = self.director.as_ref().map_or(false, |d| d.is_gathering());

        if active_mode && !grabbing && !parkour_moving && (in_parade || gathering) {
            if in_parade {
                if idx == 0 {
                    self.step_trio_leader_parade(dt);
                } else {
                    self.step_trio_companion_parade(idx, dt);
                }
            } else {
                self.step_trio_gather_actor(idx, dt);
            }
        } else {
            if !grabbing {
                let speed = if self.actors[idx].behavior.state == "walk" && active_mode {
                    self.actors[idx].own_walk_speed(leader_walk)
                } else {
                    0.0
                };
                let facing = self.actors[idx].behavior.facing.clone();
                self.actors[idx]
                    .body
                    .step(dt, &self.tracker, speed, Some(&facing));
                let lost = self.actors[idx].body.lost_surface;
                let landed = self.actors[idx].body.just_landed;
                let impact = self.actors[idx].body.impact_speed;
                if lost && !landed {
                    let a = &mut self.actors[idx];
                    a.behavior.on_lost_surface(&a.character);
                }
                if landed {
                    let a = &mut self.actors[idx];
                    a.behavior.on_landed(&a.character, impact);
                }
            }
            let signals = self.signals_for(idx);
            let proc_name = self.process.clone();
            let title = self.title.clone();
            let intent = {
                let a = &mut self.actors[idx];
                a.behavior
                    .update(&a.character, dt, signals, &proc_name, &title)
            };
            self.apply_actor_intent(idx, intent);
            let a = &mut self.actors[idx];
            if a.behavior.state == "fall" && a.body.vx.abs() > 40.0 {
                a.behavior.facing = if a.body.vx < 0.0 {
                    "left".to_string()
                } else {
                    "right".to_string()
                };
            }
        }

        let a = &mut self.actors[idx];
        a.body.facing = a.behavior.facing.clone();
        a.body.set_posture(&a.behavior.state);
        a.sync_grab_offset();
        a.update_animator(dt);
        a.present();
    }

    fn tick_follow_companion(&mut self, idx: usize, dt: f64) {
        let leader_walk = self.leader_walk_speed();
        let leader_x = self.actors[0].body.x;
        let leader_y = self.actors[0].body.y;
        let leader_attached = self.actors[0].body.attached;
        let leader_facing = self.actors[0].behavior.facing.clone();
        let leader_grabbed =
            self.actors[0].body.posture == "grab" || self.actors[0].behavior.state == "grab";
        let leader_falling = self.actors[0].behavior.state == "fall";

        let grabbing =
            self.actors[idx].body.posture == "grab" || self.actors[idx].behavior.state == "grab";
        if !grabbing {
            let spec = self.actors[idx].spec.clone().unwrap();
            let walk = leader_walk * spec.follow_speed_ratio;
            let gap = spec.follow_distance * (idx as f64);
            let behind = if leader_facing == "right" { -1.0 } else { 1.0 };
            let target_x = leader_x + behind * gap;
            let a = &mut self.actors[idx];

            if leader_grabbed {
                a.behavior.facing = leader_facing.clone();
                a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
                if !matches!(
                    a.behavior.state.as_str(),
                    "idle" | "sit" | "sleep" | "react"
                ) {
                    a.behavior.transition(&a.character, "idle", true);
                }
            } else if leader_attached.is_none() || leader_falling {
                a.follow_delay += dt;
                if a.body.attached.is_some() && a.follow_delay > 0.12 + 0.06 * ((idx - 1) as f64) {
                    let hop_vx = (leader_x - a.body.x) * 0.8;
                    a.body.detach_fall(hop_vx, 40.0);
                    a.behavior.transition(&a.character, "fall", true);
                }
                a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
            } else {
                a.follow_delay = 0.0;
                let latt = leader_attached.unwrap();
                let same_surface = a.body.attached.map_or(false, |att| {
                    att.kind == latt.kind
                        && att.hwnd == latt.hwnd
                        && att.monitor_index == latt.monitor_index
                });
                if !same_surface {
                    if latt.kind == SurfaceKind::Taskbar {
                        if let Some(mon) =
                            latt.monitor_index.and_then(|i| self.tracker.monitor_by_index(i))
                        {
                            if (a.body.y - leader_y).abs() < 18.0 {
                                a.body.attach_taskbar(mon, a.body.x);
                            }
                        }
                    } else if latt.kind == SurfaceKind::Window {
                        if let Some(hwnd) = latt.hwnd {
                            if let Some(rect) = self.tracker.get_window_rect(hwnd) {
                                if (a.body.y - rect.1 as f64).abs() < 24.0 {
                                    a.body.attach_window(rect, hwnd, a.body.x);
                                }
                            }
                        }
                    }
                }
                if a.body.attached.is_none() {
                    a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
                } else {
                    let dx = target_x - a.body.x;
                    if dx.abs() > 10.0 {
                        a.behavior.facing = if dx > 0.0 {
                            "right".to_string()
                        } else {
                            "left".to_string()
                        };
                        if !matches!(a.behavior.state.as_str(), "walk" | "react" | "land") {
                            a.behavior.transition(&a.character, "walk", true);
                        }
                        a.body
                            .step(dt, &self.tracker, walk, Some(&a.behavior.facing));
                        if (dx > 0.0 && a.body.x > target_x) || (dx < 0.0 && a.body.x < target_x) {
                            a.body.x = target_x;
                            a.body.clamp_span();
                        }
                    } else {
                        if a.behavior.state == "walk" {
                            a.behavior.transition(&a.character, "idle", true);
                        }
                        a.behavior.facing = leader_facing.clone();
                        a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
                        let blend = (dt * 4.5).min(1.0);
                        a.body.x += (target_x - a.body.x) * blend;
                        a.body.clamp_span();
                    }
                }
            }
            if a.body.lost_surface && !a.body.just_landed {
                a.behavior.on_lost_surface(&a.character);
            }
            if a.body.just_landed {
                a.behavior.on_landed(&a.character, a.body.impact_speed);
            }
        }

        let idle_s = self.tracker.seconds_since_input();
        let a = &mut self.actors[idx];
        let kind = a.body.attached.map(|att| att.kind);
        let signals = SurfaceSignals {
            on_surface: matches!(kind, Some(SurfaceKind::Window | SurfaceKind::Taskbar)),
            surface_kind: kind,
            at_left_edge: a.body.at_left_edge,
            at_right_edge: a.body.at_right_edge,
            can_hop: false,
            peek_available: false,
            system_idle_s: idle_s,
            ..Default::default()
        };
        a.behavior.update(&a.character, dt, signals, "", "");
        if a.behavior.state == "peek" {
            a.behavior.transition(&a.character, "idle", true);
        }
        a.body.facing = a.behavior.facing.clone();
        a.body.set_posture(&a.behavior.state);
        a.sync_grab_offset();
        a.update_animator(dt);
        a.present();
    }

    fn apply_actor_intent(&mut self, idx: usize, intent: Intent) {
        let leader_walk = self.leader_walk_speed();
        if intent.leap_window {
            let climb_speed = (self.actors[idx].own_walk_speed(leader_walk) * 2.15).max(95.0);
            let a = &mut self.actors[idx];
            if let Some(plan) = plan_parkour(
                &a.body,
                self.tracker.windows(),
                self.tracker.monitors(),
                &mut a.behavior.rng,
                climb_speed,
            ) {
                if execute_parkour(&mut a.body, &mut a.behavior, &a.character, &plan) {
                    return;
                }
            }
            a.behavior.transition(&a.character, "idle", true);
            return;
        }
        if intent.hop {
            self.actors[idx].body.hop_down(intent.hop_vx);
            return;
        }
        if intent.drop {
            self.actors[idx].body.detach_fall(0.0, 50.0);
            return;
        }
        if !intent.start_peek {
            return;
        }
        let body_x = self.actors[idx].body.x;
        let body_y = self.actors[idx].body.y;
        let margin_x = self.actors[idx].body.margin_x();
        let best_edge = self
            .tracker
            .peek_edges()
            .iter()
            .copied()
            .filter(|e| {
                if e.hwnd.is_some() {
                    if let Some(mon) = self.tracker.monitor_by_index(e.monitor_index) {
                        if e.side == PeekSide::Left && e.x <= (mon.work.0 as f64) + margin_x {
                            return false;
                        }
                        if e.side == PeekSide::Right && e.x >= (mon.work.2 as f64) - margin_x {
                            return false;
                        }
                    }
                }
                true
            })
            .min_by(|a, b| {
                let da = (a.x - body_x).abs() + (a.y - body_y).abs() * 0.25;
                let db = (b.x - body_x).abs() + (b.y - body_y).abs() * 0.25;
                da.total_cmp(&db)
            });

        let a = &mut self.actors[idx];
        let Some(edge) = best_edge else {
            if a.behavior.state == "peek" {
                a.behavior.transition(&a.character, "idle", true);
            }
            return;
        };
        a.behavior.facing = if edge.hwnd.is_none() {
            if edge.side == PeekSide::Left {
                "right".to_string()
            } else {
                "left".to_string()
            }
        } else if edge.side == PeekSide::Right {
            "right".to_string()
        } else {
            "left".to_string()
        };
        a.body.facing = a.behavior.facing.clone();
        a.body.attach_peek(edge);
    }

    fn signals_for(&self, idx: usize) -> SurfaceSignals {
        let body = &self.actors[idx].body;
        let kind = body.attached.map(|a| a.kind);
        let (cursor_dx, cursor_dy) = match self.cursor_pos {
            Some((cx, cy)) => (Some(cx - body.x), Some(cy - body.y)),
            None => (None, None),
        };
        let (peer_dx, peer_dist) = self.nearest_peer(idx);
        let can_leap = !body.is_parkour_moving()
            && matches!(kind, Some(SurfaceKind::Window | SurfaceKind::Taskbar))
            && has_parkour_window(body, self.tracker.windows(), self.tracker.monitors());
        SurfaceSignals {
            on_surface: matches!(kind, Some(SurfaceKind::Window | SurfaceKind::Taskbar)),
            surface_kind: kind,
            at_left_edge: body.at_left_edge,
            at_right_edge: body.at_right_edge,
            can_hop: kind == Some(SurfaceKind::Window),
            peek_available: !self.tracker.peek_edges().is_empty(),
            system_idle_s: self.tracker.seconds_since_input(),
            cursor_dx,
            cursor_dy,
            cursor_moved: self.cursor_moved,
            can_leap_window: can_leap,
            peer_dx,
            peer_dist,
            parkour_active: body.is_parkour_moving(),
        }
    }

    fn nearest_peer(&self, self_idx: usize) -> (Option<f64>, Option<f64>) {
        let bx = self.actors[self_idx].body.x;
        let by = self.actors[self_idx].body.y;
        let mut best_dist: Option<f64> = None;
        let mut best_dx: Option<f64> = None;
        for (i, other) in self.actors.iter().enumerate() {
            if i == self_idx {
                continue;
            }
            let dx = other.body.x - bx;
            let dy = other.body.y - by;
            let dist = dx.hypot(dy);
            if best_dist.map_or(true, |b| dist < b) {
                best_dist = Some(dist);
                best_dx = Some(dx);
            }
        }
        (best_dx, best_dist)
    }

    fn trio_slot_gap(&self, comp_idx: usize) -> f64 {
        let base = if comp_idx == 0 {
            96.0
        } else {
            96.0 + 70.0 * (comp_idx as f64)
        };
        base * self.settings.scale.max(0.55)
    }

    fn step_director(&mut self, dt: f64) {
        if self.director.is_none() || self.actors.is_empty() {
            return;
        }
        if self.actors[0].behavior.mode != "active" || self.user_hidden || self.auto_hidden {
            return;
        }
        let gathering = self.director.as_ref().unwrap().is_gathering();
        let all_gathered = if gathering {
            self.all_trio_gathered()
        } else {
            false
        };
        let distracted = self.director.as_mut().unwrap().update(dt, all_gathered);
        for actor_idx in distracted {
            self.on_trio_distracted(actor_idx);
        }
    }

    fn all_trio_gathered(&self) -> bool {
        let Some(dir) = &self.director else {
            return false;
        };
        let leader = &self.actors[0];
        let Some(latt) = leader.body.attached else {
            return false;
        };
        if latt.kind != SurfaceKind::Taskbar {
            return false;
        }
        let behind = if dir.parade_facing == "right" {
            -1.0
        } else {
            1.0
        };
        let mon = latt
            .monitor_index
            .and_then(|i| self.tracker.monitor_by_index(i));
        for (i, comp) in self.actors.iter().enumerate().skip(1) {
            if comp
                .spec
                .as_ref()
                .map_or(true, |s| s.behavior_mode != "independent")
            {
                continue;
            }
            if comp.body.posture == "grab" || comp.behavior.state == "grab" {
                continue;
            }
            if comp
                .body
                .attached
                .map_or(true, |att| att.kind != SurfaceKind::Taskbar)
            {
                return false;
            }
            let mut target_x = leader.body.x + behind * self.trio_slot_gap(i - 1);
            if let Some(m) = mon {
                let lo = (m.work.0 as f64) + comp.body.margin_x();
                let hi = (m.work.2 as f64) - comp.body.margin_x();
                target_x = target_x.clamp(lo, hi);
            }
            if (comp.body.x - target_x).abs() > 85.0 {
                return false;
            }
        }
        true
    }

    fn on_trio_distracted(&mut self, actor_idx: usize) {
        if actor_idx >= self.actors.len() {
            return;
        }
        let leader_walk = self.leader_walk_speed();
        let climb_speed = (self.actors[actor_idx].own_walk_speed(leader_walk) * 2.15).max(95.0);
        let a = &mut self.actors[actor_idx];
        if a.body.posture == "grab" || a.behavior.state == "grab" || a.body.is_parkour_moving() {
            return;
        }
        if let Some(plan) = plan_parkour(
            &a.body,
            self.tracker.windows(),
            self.tracker.monitors(),
            &mut a.behavior.rng,
            climb_speed,
        ) {
            if a.behavior.rng.next_f64() < 0.58
                && execute_parkour(&mut a.body, &mut a.behavior, &a.character, &plan)
            {
                return;
            }
        }
        let mut pool: Vec<String> = Vec::new();
        for s in &a.character.choreography.curious_states {
            if a.character.states.contains_key(s) {
                pool.push(s.clone());
            }
        }
        for s in &a.character.choreography.play_states {
            if a.character.states.contains_key(s) {
                pool.push(s.clone());
            }
        }
        if a.behavior.rng.next_f64() < 0.5 {
            a.behavior.facing = if a.behavior.facing == "right" {
                "left".to_string()
            } else {
                "right".to_string()
            };
            a.body.facing = a.behavior.facing.clone();
        }
        if !pool.is_empty() {
            let pick = pool[a.behavior.rng.index(pool.len())].clone();
            a.behavior.transition(&a.character, &pick, true);
        } else {
            a.behavior.transition(&a.character, "idle", true);
        }
    }

    fn step_trio_leader_parade(&mut self, dt: f64) {
        let walk = self.leader_walk_speed();
        let on_taskbar = self.actors[0]
            .body
            .attached
            .map_or(false, |att| att.kind == SurfaceKind::Taskbar);
        if on_taskbar {
            if self.actors[0].body.at_left_edge {
                if let Some(d) = &mut self.director {
                    d.parade_facing = "right".to_string();
                }
            } else if self.actors[0].body.at_right_edge {
                if let Some(d) = &mut self.director {
                    d.parade_facing = "left".to_string();
                }
            }
            let pf = self.director.as_ref().unwrap().parade_facing.clone();
            let a = &mut self.actors[0];
            a.behavior.facing = pf;
            if !matches!(a.behavior.state.as_str(), "walk" | "react" | "land") {
                a.behavior.transition(&a.character, "walk", true);
            }
            let speed = if a.behavior.state == "walk" { walk } else { 0.0 };
            a.body
                .step(dt, &self.tracker, speed, Some(&a.behavior.facing));
            if a.body.lost_surface && !a.body.just_landed {
                a.behavior.on_lost_surface(&a.character);
            }
            if a.body.just_landed {
                a.behavior.on_landed(&a.character, a.body.impact_speed);
            }
            a.behavior.advance_anim(&a.character, dt);
        } else {
            let a = &mut self.actors[0];
            if a.body
                .attached
                .map_or(false, |att| matches!(att.kind, SurfaceKind::Window | SurfaceKind::Peek))
            {
                a.body.hop_down(0.0);
                a.behavior.transition(&a.character, "fall", true);
            }
            a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
            if a.body.lost_surface && !a.body.just_landed {
                a.behavior.on_lost_surface(&a.character);
            }
            if a.body.just_landed {
                a.behavior.on_landed(&a.character, a.body.impact_speed);
            }
            a.behavior.advance_anim(&a.character, dt);
        }
    }

    fn step_trio_companion_parade(&mut self, idx: usize, dt: f64) {
        let walk = self.leader_walk_speed();
        let pf = self.director.as_ref().unwrap().parade_facing.clone();
        let leader_x = self.actors[0].body.x;
        let gap = self.trio_slot_gap(idx - 1);
        let a = &mut self.actors[idx];
        if let Some(att) = a.body.attached {
            if att.kind == SurfaceKind::Taskbar {
                let behind = if pf == "right" { -1.0 } else { 1.0 };
                let mut target_x = leader_x + behind * gap;
                if let Some(mon) = att.monitor_index.and_then(|i| self.tracker.monitor_by_index(i))
                {
                    let lo = (mon.work.0 as f64) + a.body.margin_x();
                    let hi = (mon.work.2 as f64) - a.body.margin_x();
                    target_x = target_x.clamp(lo, hi);
                }
                let dx = target_x - a.body.x;
                if dx.abs() > 10.0 {
                    a.behavior.facing = if dx > 0.0 {
                        "right".to_string()
                    } else {
                        "left".to_string()
                    };
                    if !matches!(a.behavior.state.as_str(), "walk" | "react" | "land") {
                        a.behavior.transition(&a.character, "walk", true);
                    }
                    let pace = walk * if dx.abs() > 45.0 { 1.28 } else { 1.05 };
                    a.body
                        .step(dt, &self.tracker, pace, Some(&a.behavior.facing));
                    if (dx > 0.0 && a.body.x > target_x) || (dx < 0.0 && a.body.x < target_x) {
                        a.body.x = target_x;
                        a.body.clamp_span();
                    }
                } else {
                    a.behavior.facing = pf;
                    if !matches!(a.behavior.state.as_str(), "walk" | "react" | "land") {
                        a.behavior.transition(&a.character, "walk", true);
                    }
                    a.body
                        .step(dt, &self.tracker, walk, Some(&a.behavior.facing));
                    let blend = (dt * 4.5).min(1.0);
                    a.body.x += (target_x - a.body.x) * blend;
                    a.body.clamp_span();
                }
                if a.body.lost_surface && !a.body.just_landed {
                    a.behavior.on_lost_surface(&a.character);
                }
                if a.body.just_landed {
                    a.behavior.on_landed(&a.character, a.body.impact_speed);
                }
                a.behavior.advance_anim(&a.character, dt);
                return;
            }
        }
        if a.body
            .attached
            .map_or(false, |att| matches!(att.kind, SurfaceKind::Window | SurfaceKind::Peek))
        {
            a.body.hop_down(0.0);
            a.behavior.transition(&a.character, "fall", true);
        }
        a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
        if a.body.lost_surface && !a.body.just_landed {
            a.behavior.on_lost_surface(&a.character);
        }
        if a.body.just_landed {
            a.behavior.on_landed(&a.character, a.body.impact_speed);
        }
        a.behavior.advance_anim(&a.character, dt);
    }

    fn step_trio_gather_actor(&mut self, idx: usize, dt: f64) {
        let walk = self.leader_walk_speed();
        let pf = self.director.as_ref().unwrap().parade_facing.clone();
        let leader_x = self.actors[0].body.x;
        let gap = if idx > 0 {
            self.trio_slot_gap(idx - 1)
        } else {
            0.0
        };
        let own_walk = self.actors[idx].own_walk_speed(walk);
        let a = &mut self.actors[idx];
        if a.body
            .attached
            .map_or(false, |att| matches!(att.kind, SurfaceKind::Window | SurfaceKind::Peek))
        {
            let sign = if leader_x >= a.body.x { 1.0 } else { -1.0 };
            a.body.hop_down(sign * 75.0);
            a.behavior.transition(&a.character, "fall", true);
        }
        if a.body
            .attached
            .map_or(true, |att| att.kind != SurfaceKind::Taskbar)
        {
            a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
            if a.body.lost_surface && !a.body.just_landed {
                a.behavior.on_lost_surface(&a.character);
            }
            if a.body.just_landed {
                a.behavior.on_landed(&a.character, a.body.impact_speed);
            }
            a.behavior.advance_anim(&a.character, dt);
            return;
        }
        let mon = a
            .body
            .attached
            .and_then(|att| att.monitor_index)
            .and_then(|i| self.tracker.monitor_by_index(i));

        if idx == 0 {
            let mut target_x = a.body.x;
            if let Some(m) = mon {
                let pad = ((m.work.2 - m.work.0) as f64 * 0.25).min(220.0);
                target_x = a
                    .body
                    .x
                    .clamp((m.work.0 as f64) + pad, (m.work.2 as f64) - pad);
            }
            let dx = target_x - a.body.x;
            if dx.abs() > 16.0 {
                a.behavior.facing = if dx > 0.0 {
                    "right".to_string()
                } else {
                    "left".to_string()
                };
                if a.behavior.state != "walk" {
                    a.behavior.transition(&a.character, "walk", true);
                }
                a.body
                    .step(dt, &self.tracker, walk, Some(&a.behavior.facing));
            } else {
                a.behavior.facing = pf;
                if a.behavior.state == "walk" {
                    a.behavior.transition(&a.character, "idle", true);
                }
                a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
            }
            a.behavior.advance_anim(&a.character, dt);
            return;
        }

        let behind = if pf == "right" { -1.0 } else { 1.0 };
        let mut target_x = leader_x + behind * gap;
        if let Some(m) = mon {
            let lo = (m.work.0 as f64) + a.body.margin_x();
            let hi = (m.work.2 as f64) - a.body.margin_x();
            target_x = target_x.clamp(lo, hi);
        }
        let dx = target_x - a.body.x;
        if dx.abs() > 14.0 {
            a.behavior.facing = if dx > 0.0 {
                "right".to_string()
            } else {
                "left".to_string()
            };
            if a.behavior.state != "walk" {
                a.behavior.transition(&a.character, "walk", true);
            }
            let speed = own_walk.max(walk * 1.35);
            a.body
                .step(dt, &self.tracker, speed, Some(&a.behavior.facing));
            if (dx > 0.0 && a.body.x > target_x) || (dx < 0.0 && a.body.x < target_x) {
                a.body.x = target_x;
                a.body.clamp_span();
            }
        } else {
            a.behavior.facing = pf;
            if a.behavior.state == "walk" {
                a.behavior.transition(&a.character, "idle", true);
            }
            a.body.step(dt, &self.tracker, 0.0, Some(&a.behavior.facing));
        }
        a.behavior.advance_anim(&a.character, dt);
    }

    fn refresh_cursor(&mut self) {
        let Some((cx, cy)) = cursor_pos() else {
            self.cursor_moved = false;
            return;
        };
        let pos = (cx as f64, cy as f64);
        self.cursor_moved = match self.cursor_pos {
            Some((px, py)) => {
                let dx = pos.0 - px;
                let dy = pos.1 - py;
                dx * dx + dy * dy >= 16.0
            }
            None => false,
        };
        self.cursor_pos = Some(pos);
    }

    fn apply_fullscreen(&mut self) {
        if self.user_hidden || !self.settings.hide_in_fullscreen {
            if self.auto_hidden && !self.user_hidden {
                self.auto_hidden = false;
                self.show_all();
            }
            return;
        }
        if self.last_fs.elapsed().as_secs_f64() < 0.35 {
            return;
        }
        self.last_fs = Instant::now();
        let active = self.tracker.is_fullscreen_app_active();
        if active && !self.auto_hidden {
            self.auto_hidden = true;
            self.hide_all();
        } else if !active && self.auto_hidden {
            self.auto_hidden = false;
            self.show_all();
        }
    }

    fn refresh_foreground(&mut self) {
        let has_triggers = self
            .actors
            .iter()
            .any(|a| !a.character.app_triggers.is_empty());
        if !has_triggers || self.last_fg.elapsed().as_secs_f64() < 0.75 {
            return;
        }
        self.last_fg = Instant::now();
        self.process = self.tracker.get_foreground_process_name();
        self.title = self.tracker.get_foreground_title();
    }

    fn leader_walk_speed(&self) -> f64 {
        self.actors
            .first()
            .and_then(|a| a.character.walk_speed)
            .filter(|&w| w > 0.0)
            .unwrap_or(WALK_SPEED)
    }

    fn place_leader_initial(&mut self) {
        let monitors = self.tracker.monitors();
        let mon = monitors
            .iter()
            .copied()
            .find(|m| m.primary)
            .unwrap_or(monitors[0]);
        let x = (mon.work.0 + mon.work.2) as f64 * 0.5;
        let a = &mut self.actors[0];
        a.body.attach_taskbar(mon, x);
        a.body.facing = a.behavior.facing.clone();
        a.body.set_posture(&a.behavior.state);
    }

    fn spawn_companions(&mut self) {
        self.destroy_companions();
        if !self.settings.show_companions || self.actors.is_empty() {
            return;
        }
        let specs = self.actors[0].character.companions.clone();
        if specs.is_empty() {
            return;
        }
        let leader_id = self.actors[0].character.id.clone();
        let leader_x = self.actors[0].body.x;
        let leader_attached = self.actors[0].body.attached;
        let facing = self.actors[0].behavior.facing.clone();
        let mode = self.actors[0].behavior.mode.clone();
        let sign = if facing == "right" { -1.0 } else { 1.0 };
        let has_independent = specs.iter().any(|s| s.behavior_mode == "independent");

        for (index, spec) in specs.into_iter().enumerate() {
            if spec.id == leader_id {
                continue;
            }
            let scale = (self.settings.scale * spec.scale_ratio).max(0.2);
            let Ok(character) = self.library.load(&spec.id, scale) else {
                continue;
            };
            let actor_id = self.actors.len();
            let mut behavior = Behavior::new(
                &character,
                &self.settings.mode,
                Rng::from_time((index as u64) + 17),
            );
            let mut body = Body::new(
                character.frame_size,
                character.anchors.clone(),
                scale,
                &behavior.facing,
                character.gravity_scale,
            );
            let animator = AnimationController::new(&character);
            let (pw, ph) = character.pixel_size;
            let Ok(mut overlay) = Overlay::create(
                actor_id,
                200,
                200,
                pw as i32,
                ph as i32,
                self.settings.always_on_top,
            ) else {
                continue;
            };

            let target_x = if spec.behavior_mode == "independent" {
                leader_x + sign * self.trio_slot_gap(index)
            } else {
                leader_x + sign * spec.follow_distance * ((index + 1) as f64)
            };

            let placed = if let Some(latt) = leader_attached {
                if latt.kind == SurfaceKind::Taskbar {
                    if let Some(m) = latt.monitor_index.and_then(|i| self.tracker.monitor_by_index(i))
                    {
                        body.attach_taskbar(m, target_x);
                        true
                    } else {
                        false
                    }
                } else if latt.kind == SurfaceKind::Window {
                    if let Some(h) = latt.hwnd {
                        if let Some(r) = self.tracker.get_window_rect(h) {
                            body.attach_window(r, h, target_x);
                            true
                        } else {
                            false
                        }
                    } else {
                        false
                    }
                } else {
                    false
                }
            } else {
                false
            };
            if !placed {
                let monitors = self.tracker.monitors();
                let mon = monitors
                    .iter()
                    .copied()
                    .find(|m| m.primary)
                    .unwrap_or(monitors[0]);
                body.attach_taskbar(mon, target_x);
            }
            body.y += spec.y_offset;

            if spec.behavior_mode == "independent" {
                behavior.facing = facing.clone();
                body.facing = facing.clone();
                if mode == "active" {
                    behavior.transition(&character, "walk", true);
                }
            }
            body.set_posture(&behavior.state);

            if self.user_hidden || self.auto_hidden {
                overlay.hide();
            }

            let mut actor = Actor {
                id: actor_id,
                spec: Some(spec),
                character,
                body,
                behavior,
                animator,
                overlay,
                prev_vx: 0.0,
                prev_vy: 0.0,
                follow_delay: 0.0,
            };
            actor.sync_grab_offset();
            if !self.user_hidden && !self.auto_hidden {
                actor.present();
            }
            self.actors.push(actor);
        }

        if has_independent && self.actors.len() > 1 {
            let mut dir = TrioDirector::new(self.actors.len(), Rng::from_time(99));
            dir.reset_to_parade(&facing);
            self.director = Some(dir);
            if self.actors[0].behavior.mode == "active" {
                let a = &mut self.actors[0];
                a.behavior.transition(&a.character, "walk", true);
            }
        } else {
            self.director = None;
        }
    }

    fn destroy_companions(&mut self) {
        while self.actors.len() > 1 {
            if let Some(mut comp) = self.actors.pop() {
                comp.overlay.destroy();
            }
        }
        self.director = None;
    }

    fn refresh_ignored_hwnds(&mut self) {
        let hwnds: Vec<isize> = self.actors.iter().map(|a| a.overlay.hwnd).collect();
        self.tracker.set_ignored_hwnds(&hwnds);
    }

    fn hide_all(&mut self) {
        for a in &mut self.actors {
            a.overlay.hide();
        }
    }

    fn show_all(&mut self) {
        if self.user_hidden || self.auto_hidden {
            return;
        }
        for (i, a) in self.actors.iter_mut().enumerate() {
            if i == 0 || self.settings.show_companions {
                a.overlay.show();
                a.present();
            }
        }
    }

    fn open_menu(&mut self, x: i32, y: i32) {
        if self.smoke_seconds.is_some() || self.actors.is_empty() {
            return;
        }
        let owner = self.actors[0].overlay.hwnd;
        let state = MenuState {
            characters: self.library.catalog(),
            active_character: self.actors[0].character.id.clone(),
            mode: self.actors[0].behavior.mode.clone(),
            hidden: self.user_hidden || !self.actors[0].overlay.visible,
            scale: self.settings.scale,
            always_on_top: self.settings.always_on_top,
            hide_in_fullscreen: self.settings.hide_in_fullscreen,
            start_with_windows: self.settings.start_with_windows,
            show_companions: self.settings.show_companions,
        };
        for a in &self.actors {
            a.overlay.set_suspend_input(true);
        }
        let token = show_menu(owner, x, y, &state);
        for a in &self.actors {
            a.overlay.set_suspend_input(false);
        }
        if let Some(tok) = token {
            if tok != "nop" {
                self.handle_command(&tok);
            }
        }
    }

    fn handle_command(&mut self, token: &str) {
        match token {
            "quit" => {
                self.running = false;
                #[cfg(windows)]
                unsafe {
                    windows_sys::Win32::UI::WindowsAndMessaging::PostQuitMessage(0);
                }
            }
            "summon" => self.summon(),
            "hop" => self.hop_active(),
            "toggle-hidden" => self.toggle_hidden(),
            "toggle-top" => self.toggle_top(),
            "toggle-fullscreen" => self.toggle_fullscreen(),
            "toggle-companions" => self.toggle_companions(),
            "toggle-startup" => self.toggle_startup(),
            _ if token.starts_with("mode:") => self.set_mode(&token[5..]),
            _ if token.starts_with("scale:") => {
                if let Ok(s) = token[6..].parse::<f64>() {
                    self.set_scale(s);
                }
            }
            _ if token.starts_with("character:") => self.set_character(&token[10..]),
            _ => {}
        }
    }

    fn monitor_for_point(&self, x: i32, y: i32) -> MonitorArea {
        let monitors = self.tracker.monitors();
        for &m in monitors {
            if m.rect.0 <= x && x < m.rect.2 && m.rect.1 <= y && y < m.rect.3 {
                return m;
            }
        }
        monitors
            .iter()
            .copied()
            .find(|m| m.primary)
            .unwrap_or(monitors[0])
    }

    fn summon(&mut self) {
        self.tracker.begin_frame();
        let (cx, cy) = cursor_pos().unwrap_or((960, 540));
        let mon = self.monitor_for_point(cx, cy);
        let anchor_x = (mon.work.0 + mon.work.2) as f64 * 0.5;
        let facing = self.actors[0].character.facing_default.clone();
        let mode = self.actors[0].behavior.mode.clone();
        let sign = if facing == "right" { -1.0 } else { 1.0 };

        {
            let leader = &mut self.actors[0];
            leader.body.attach_taskbar(mon, anchor_x);
            leader.behavior.facing = facing.clone();
            if self.director.is_some() && mode == "active" {
                leader.behavior.transition(&leader.character, "walk", true);
            } else {
                leader.behavior.transition(&leader.character, "idle", true);
            }
        }
        if let Some(dir) = &mut self.director {
            if mode == "active" {
                dir.reset_to_parade(&facing);
            }
        }
        for i in 1..self.actors.len() {
            let gap = self.trio_slot_gap(i - 1);
            let has_dir = self.director.is_some();
            let comp = &mut self.actors[i];
            let is_indep = comp
                .spec
                .as_ref()
                .map_or(false, |s| s.behavior_mode == "independent");
            if has_dir && is_indep {
                comp.body.attach_taskbar(mon, anchor_x + sign * gap);
                comp.behavior.facing = facing.clone();
                comp.behavior.transition(
                    &comp.character,
                    if mode == "active" { "walk" } else { "idle" },
                    true,
                );
            } else {
                let sp = comp.spec.as_ref().unwrap();
                let spread = if sp.spawn_spread > 0.0 {
                    sp.spawn_spread
                } else {
                    sp.follow_distance * (i as f64)
                };
                let side = if (i - 1) % 2 == 0 { -1.0 } else { 1.0 };
                comp.body.attach_taskbar(mon, anchor_x + side * spread);
                comp.behavior.transition(&comp.character, "idle", true);
            }
        }
        self.reveal();
    }

    fn hop_active(&mut self) {
        self.tracker.begin_frame();
        #[cfg(windows)]
        let hwnd = unsafe {
            windows_sys::Win32::UI::WindowsAndMessaging::GetForegroundWindow() as isize
        };
        #[cfg(not(windows))]
        let hwnd = 0isize;
        if hwnd == 0 || self.actors.iter().any(|a| a.overlay.hwnd == hwnd) {
            return;
        }
        let Some(rect) = self.tracker.get_window_rect(hwnd) else {
            return;
        };
        if let Some(dir) = &mut self.director {
            dir.enter_roam();
        }
        let mid = (rect.0 + rect.2) as f64 * 0.5;
        let width = (rect.2 - rect.0) as f64;
        self.actors[0].body.attach_window(rect, hwnd, mid);
        {
            let a = &mut self.actors[0];
            a.behavior.transition(&a.character, "idle", true);
        }
        for i in 1..self.actors.len() {
            let side = if (i - 1) % 2 == 0 { -1.0 } else { 1.0 };
            let offset = (width * 0.28).min(140.0) * (1.0 + ((i - 1) as f64) * 0.25);
            let a = &mut self.actors[i];
            a.body.attach_window(rect, hwnd, mid + side * offset);
            a.behavior.transition(&a.character, "idle", true);
        }
        self.reveal();
    }

    fn reveal(&mut self) {
        self.user_hidden = false;
        self.auto_hidden = false;
        self.settings.hidden = false;
        self.show_all();
    }

    fn toggle_hidden(&mut self) {
        if self.user_hidden || !self.actors[0].overlay.visible {
            self.reveal();
        } else {
            self.user_hidden = true;
            self.auto_hidden = false;
            self.settings.hidden = true;
            self.hide_all();
        }
        self.save();
    }

    fn toggle_top(&mut self) {
        self.settings.always_on_top = !self.settings.always_on_top;
        let top = self.settings.always_on_top;
        for a in &mut self.actors {
            a.overlay.set_always_on_top(top);
        }
        self.save();
    }

    fn toggle_fullscreen(&mut self) {
        self.settings.hide_in_fullscreen = !self.settings.hide_in_fullscreen;
        if !self.settings.hide_in_fullscreen && self.auto_hidden {
            self.auto_hidden = false;
            if !self.user_hidden {
                self.show_all();
            }
        }
        self.save();
    }

    fn toggle_companions(&mut self) {
        self.settings.show_companions = !self.settings.show_companions;
        if self.settings.show_companions {
            self.spawn_companions();
            self.refresh_ignored_hwnds();
            if !self.user_hidden && !self.auto_hidden {
                self.show_all();
            }
        } else {
            self.destroy_companions();
            self.refresh_ignored_hwnds();
        }
        self.save();
    }

    fn toggle_startup(&mut self) {
        let enabled = !self.settings.start_with_windows;
        let cmd = windows_run_command(None);
        set_run_at_startup(enabled, Some(&cmd));
        self.settings.start_with_windows = enabled;
        self.save();
    }

    fn set_mode(&mut self, mode: &str) {
        let was_peek = self.actors[0]
            .body
            .attached
            .map_or(false, |att| att.kind == SurfaceKind::Peek);
        for a in &mut self.actors {
            a.behavior.set_mode(&a.character, mode);
        }
        if was_peek && self.actors[0].behavior.state != "peek" {
            self.actors[0].body.detach_fall(0.0, 50.0);
            let a = &mut self.actors[0];
            a.behavior.transition(&a.character, "fall", true);
        }
        self.settings.mode = self.actors[0].behavior.mode.clone();
        self.save();
    }

    fn set_scale(&mut self, scale: f64) {
        let cid = self.actors[0].character.id.clone();
        let Ok(ch) = self.library.load(&cid, scale) else {
            return;
        };
        self.settings.scale = scale;
        {
            let a = &mut self.actors[0];
            a.body
                .adopt(ch.frame_size, ch.anchors.clone(), scale, ch.gravity_scale);
            a.animator.adopt(&ch);
            a.character = ch;
            a.present();
        }
        self.spawn_companions();
        self.refresh_ignored_hwnds();
        self.save();
    }

    fn set_character(&mut self, character_id: &str) {
        let Ok(ch) = self.library.load(character_id, self.settings.scale) else {
            return;
        };
        self.settings.character = ch.id.clone();
        {
            let a = &mut self.actors[0];
            a.body.adopt(
                ch.frame_size,
                ch.anchors.clone(),
                self.settings.scale,
                ch.gravity_scale,
            );
            if !ch.states.contains_key(&a.behavior.state) {
                a.behavior.transition(&ch, "idle", true);
            }
            a.animator.adopt(&ch);
            a.character = ch;
            a.present();
        }
        let tip = self.tooltip();
        let icon = self.actors[0].character.icon_bgra_32();
        if let Some(tray) = &mut self.tray {
            tray.update(&icon, Some(&tip));
        }
        self.spawn_companions();
        self.refresh_ignored_hwnds();
        self.save();
    }

    fn tooltip(&self) -> String {
        format!("{} - LinkClick", self.actors[0].character.name)
    }

    fn save(&self) {
        if self.persist {
            let _ = self.settings.save();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use character_loader::{crop_rgba_to_premul_bgra, Anchors};
    use director::{ParkourAction, TrioPhase};
    use window_tracker::TrackedWindow;

    struct FakeTracker {
        monitors: Vec<MonitorArea>,
        windows: Vec<TrackedWindow>,
    }

    impl SurfaceProvider for FakeTracker {
        fn monitors(&self) -> &[MonitorArea] {
            &self.monitors
        }
        fn windows(&self) -> &[TrackedWindow] {
            &self.windows
        }
    }

    fn tight_anchors() -> Anchors {
        Anchors {
            foot_y: 238.0,
            sit_y: 238.0,
            grab_point: (128.0, 132.0),
            peek_edge_x: 96.0,
            body_half_width: Some(50.0),
            body_height: Some(150.0),
        }
    }

    #[test]
    fn test_premultiplied_bgra_exact() {
        let rgba = [255, 0, 0, 255, 0, 0, 255, 128, 0, 0, 0, 0];
        let bgra = crop_rgba_to_premul_bgra(&rgba, 3, 0, 0, 3, 1);
        assert_eq!(&bgra[0..4], &[0, 0, 255, 255]);
        assert_eq!(&bgra[4..8], &[128, 0, 0, 128]);
        assert_eq!(&bgra[8..12], &[0, 0, 0, 0]);
    }

    #[test]
    fn test_tight_border_reachability_and_zero_falloff() {
        let mon = MonitorArea {
            index: 0,
            rect: (0, 0, 1920, 1080),
            work: (0, 0, 1920, 1040),
            primary: true,
        };
        let tracker = FakeTracker {
            monitors: vec![mon],
            windows: vec![TrackedWindow {
                hwnd: 9,
                rect: (0, 0, 1920, 1080),
                z: 0,
                class_name: "Chrome".into(),
            }],
        };
        let mut body = Body::new((256, 256), tight_anchors(), 1.0, "left", 1.0);
        body.attach_taskbar(mon, 200.0);
        for _ in 0..30 {
            body.step(0.1, &tracker, 120.0, Some("left"));
        }
        assert!((body.x - 50.0).abs() < 1e-6);
        assert!(body.at_left_edge);

        // Fall under maximized window MUST still land on taskbar floor
        body.detach_fall(0.0, 600.0);
        body.y = 980.0;
        for _ in 0..20 {
            body.step(0.05, &tracker, 0.0, Some("right"));
        }
        assert_eq!(body.attached.unwrap().kind, SurfaceKind::Taskbar);
        assert!((body.y - 1040.0).abs() < 1e-6);

        // Upward throw clamps strictly below top_clearance
        body.detach_fall(0.0, -1600.0);
        body.y = 200.0;
        body.step(0.2, &tracker, 0.0, Some("right"));
        assert!(body.y >= 150.0);
    }

    #[test]
    fn test_maximize_window_while_perched_drops_cleanly_to_taskbar() {
        let mon = MonitorArea {
            index: 0,
            rect: (0, 0, 2560, 1600),
            work: (0, 0, 2560, 1528),
            primary: true,
        };
        let small = (300, 260, 1600, 1100);
        let mut tracker = FakeTracker {
            monitors: vec![mon],
            windows: vec![TrackedWindow {
                hwnd: 20,
                rect: small,
                z: 0,
                class_name: "App".into(),
            }],
        };
        let mut body = Body::new((256, 256), tight_anchors(), 0.85, "right", 1.0);
        body.attach_window(small, 20, 1450.0);
        body.set_posture("sit");
        let sit_oy = body.window_origin().1;
        body.set_posture("idle");
        let idle_oy = body.window_origin().1;
        assert!((sit_oy - idle_oy).abs() < 1e-6);

        // Maximize window
        tracker.windows[0].rect = (0, 0, 2560, 1528);
        for _ in 0..120 {
            body.step(0.033, &tracker, 0.0, Some("right"));
            assert!(body.x >= body.margin_x() - 1e-6);
            assert!(body.x <= 2560.0 - body.margin_x() + 1e-6);
            assert!(body.y <= 1528.0 + 1e-6);
        }
        assert_eq!(body.attached.unwrap().kind, SurfaceKind::Taskbar);
        assert!((body.y - 1528.0).abs() < 1e-6);
    }

    #[test]
    fn test_parkour_climb_fly_and_planner() {
        let mon = MonitorArea {
            index: 0,
            rect: (0, 0, 1920, 1080),
            work: (0, 0, 1920, 1040),
            primary: true,
        };
        let small = (600, 420, 1100, 990);
        let tracker = FakeTracker {
            monitors: vec![mon],
            windows: vec![
                TrackedWindow {
                    hwnd: 1,
                    rect: (0, 0, 1920, 1040),
                    z: 1,
                    class_name: "Max".into(),
                },
                TrackedWindow {
                    hwnd: 11,
                    rect: small,
                    z: 0,
                    class_name: "Small".into(),
                },
            ],
        };
        let mut climber = Body::new((256, 256), tight_anchors(), 1.0, "right", 1.0);
        climber.attach_taskbar(mon, 565.0);
        let mut saw_climb = false;
        for seed in 1..30u64 {
            let mut r = Rng::from_seed(seed);
            let plan = plan_parkour(&climber, &tracker.windows, &tracker.monitors, &mut r, 160.0)
                .expect("should pick small window over maximized");
            assert_eq!(plan.hwnd, 11);
            if plan.action == ParkourAction::Climb {
                saw_climb = true;
            }
        }
        assert!(saw_climb);

        climber.start_climb(11, small, PeekSide::Left, 180.0);
        let mut landed = false;
        for _ in 0..100 {
            climber.step(0.05, &tracker, 0.0, None);
            if climber.just_landed {
                landed = true;
                break;
            }
        }
        assert!(landed);
        assert_eq!(climber.attached.unwrap().hwnd, Some(11));

        // High floating window picks Fly
        let high_wins = vec![TrackedWindow {
            hwnd: 12,
            rect: (900, 220, 1450, 620),
            z: 0,
            class_name: "Float".into(),
        }];
        let mut flier = Body::new((256, 256), tight_anchors(), 1.0, "right", 1.0);
        flier.attach_taskbar(mon, 250.0);
        let mut r = Rng::from_seed(3);
        let plan = plan_parkour(&flier, &high_wins, &tracker.monitors, &mut r, 140.0).unwrap();
        assert_eq!(plan.action, ParkourAction::Fly);
    }

    #[test]
    fn test_trio_director_one_by_one_distraction() {
        let mut dir = TrioDirector::new(3, Rng::from_seed(42));
        assert_eq!(dir.phase, TrioPhase::Parade);
        let mut events = Vec::new();
        let mut t = 0.0;
        while dir.phase != TrioPhase::Roam && t < 40.0 {
            let d = dir.update(0.25, false);
            t += 0.25;
            if !d.is_empty() {
                events.push((t, d));
            }
        }
        assert_eq!(dir.phase, TrioPhase::Roam);
        assert_eq!(events.len(), 3);
        assert_eq!(events[0].1.len(), 1);
        assert_eq!(events[1].1.len(), 1);
        assert_eq!(events[2].1.len(), 1);
        assert!(events[1].0 - events[0].0 > 2.5);
        assert!(events[2].0 - events[1].0 > 2.5);

        while dir.phase == TrioPhase::Roam && t < 120.0 {
            dir.update(0.5, false);
            t += 0.5;
        }
        assert_eq!(dir.phase, TrioPhase::Gather);
        dir.update(0.1, true);
        assert_eq!(dir.phase, TrioPhase::Parade);
    }

    #[test]
    fn test_load_real_cel_packs() {
        let chars = default_characters_dir();
        if !chars.is_dir() {
            return;
        }
        let lib = CharacterLibrary::new(chars);
        for cid in ["totoro_cel", "chu_totoro_cel", "chibi_totoro_cel"] {
            let mut ch = lib.load(cid, 0.75).expect("cel pack loads cleanly");
            assert!(ch.anchors.body_half_width.is_some());
            assert_eq!(ch.anchors.foot_y, ch.anchors.sit_y);
            assert!(ch.bgra_frame("idle", 0, "right").is_some());
            assert!(ch.bgra_frame("walk", 0, "left").is_some());
            let beh = Behavior::new(&ch, "active", Rng::from_seed(1));
            let sig = SurfaceSignals {
                on_surface: true,
                surface_kind: Some(SurfaceKind::Taskbar),
                peek_available: true,
                ..Default::default()
            };
            let opts = beh.options(&ch, sig);
            assert!(!opts.iter().any(|(name, _)| name == "peek"));
        }
    }

    #[test]
    fn test_click_capture_reentrancy_no_panic() {
        use windows_sys::Win32::Foundation::HWND;
        use windows_sys::Win32::UI::WindowsAndMessaging::{
            SendMessageW, WM_LBUTTONDOWN, WM_LBUTTONUP,
        };
        let mut ov = Overlay::create(0, 100, 100, 64, 64, false).expect("create overlay");
        let _ = drain_events();
        unsafe {
            SendMessageW(ov.hwnd as HWND, WM_LBUTTONDOWN, 0, 0);
            SendMessageW(ov.hwnd as HWND, WM_LBUTTONUP, 0, 0);
        }
        let events = drain_events();
        assert!(
            events.iter().any(|e| matches!(e, OverlayEvent::Click { actor_id: 0 })),
            "expected Click event without re-entrancy panic, got {:?}",
            events
        );
        ov.destroy();
    }
}
