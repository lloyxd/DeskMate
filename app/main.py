"""30 FPS Win32 loop for the desktop companion."""

from __future__ import annotations

import argparse
import ctypes
import gc
import random
import shutil
import sys
import tempfile
import time
import traceback
from ctypes import wintypes
from pathlib import Path

import win32gui

from app.animation import AnimationController, MotionContext
from app.behavior import WALK_SPEED, Behavior, Intent, SurfaceSignals
from app.character_loader import (
    Character,
    CharacterLibrary,
    CharacterLoadError,
    CompanionSpec,
    default_characters_dir,
    write_minimal_pack,
)
from app.director import TrioDirector, execute_parkour, has_parkour_window, plan_parkour
from app.physics import Body
from app.settings import Settings, run_at_startup_enabled, set_run_at_startup, windows_run_command
from app.tray import MenuState, TrayIcon, show_menu
from app.window_tracker import WindowTracker
from app.win32_overlay import Overlay, enable_per_monitor_dpi, pump_messages, wait_for_input


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.scale is not None and args.scale <= 0:
        _eprint("scale must be positive")
        return 2
    smoke = args.smoke_test
    if smoke is not None and smoke < 0:
        _eprint("smoke-test seconds must be >= 0")
        return 2
    if smoke is not None:
        settings = Settings(path=Path(tempfile.gettempdir()) / "linkclick-smoke-settings.json")
    else:
        settings = Settings.load()
    if args.character:
        settings.character = args.character
    if args.scale is not None:
        settings.scale = float(args.scale)
    app = App(
        settings=settings,
        characters_dir=Path(args.characters_dir) if args.characters_dir else None,
        smoke_seconds=smoke,
        persist=smoke is None,
    )
    return app.run()


class App:
    def __init__(self, settings: Settings, characters_dir: Path | None, smoke_seconds: float | None, persist: bool) -> None:
        self.settings = settings
        self.characters_dir = characters_dir
        self.smoke_seconds = smoke_seconds
        self.persist = persist
        self.library: CharacterLibrary | None = None
        self.character: Character | None = None
        self.body: Body | None = None
        self.behavior: Behavior | None = None
        self.tracker = WindowTracker()
        self.overlay: Overlay | None = None
        self.animator: AnimationController | None = None
        self.companions: list[CompanionActor] = []
        self.director: TrioDirector | None = None
        self.tray: TrayIcon | None = None
        self.running = True
        self.user_hidden = False
        self.auto_hidden = False
        self.character_source = "pack"
        self._fallback_reason = ""
        self._temp_dirs: list[Path] = []
        self._down = False
        self._last = 0.0
        self._fg_at = 0.0
        self._fs_at = 0.0
        self._process = ""
        self._title = ""
        self._prev_vx = 0.0
        self._prev_vy = 0.0
        self._cursor_pos: tuple[float, float] | None = None
        self._cursor_moved = False

    def run(self) -> int:
        try:
            self.start()
            if self.smoke_seconds is not None:
                return self._smoke()
            return self._loop()
        except Exception:
            traceback.print_exc()
            return 1
        finally:
            self.shutdown()

    def start(self) -> None:
        enable_per_monitor_dpi()
        self.library, self.character = self._load_character()
        assert self.character is not None
        self.behavior = Behavior(self.character, mode=self.settings.mode)
        self.body = Body(
            self.character.frame_size,
            self.character.anchors,
            scale=self.settings.scale,
            facing=self.behavior.facing,
            gravity_scale=getattr(self.character, "gravity_scale", 1.0),
        )
        self.animator = AnimationController(self.character)
        self.overlay = Overlay()
        self.overlay.on_grab_begin = self._on_grab_begin
        self.overlay.on_grab_move = self._on_grab_move
        self.overlay.on_grab_end = self._on_grab_end
        self.overlay.on_click = self._on_click
        self.overlay.on_pet = self._on_pet
        self.overlay.on_context = self._open_menu
        self.overlay.on_tray_menu = self._open_menu
        self.overlay.on_tray_click = self._toggle_hidden
        self.overlay.on_taskbar_created = self._on_taskbar_created
        width, height = self.character.pixel_size
        self.overlay.create(200, 200, width, height, always_on_top=self.settings.always_on_top)
        self.tracker.set_ignored_hwnd(self.overlay.hwnd)
        self.tracker.begin_frame()
        self._place_initial()
        self._sync_grab_offset()
        self._spawn_companions()
        self._refresh_ignored_hwnds()
        if self.persist:
            self.settings.start_with_windows = run_at_startup_enabled()
        self.user_hidden = bool(self.settings.hidden)
        # Smoke always blits once so the layered window is really exercised.
        if self.smoke_seconds is not None:
            self._present()
        if self.user_hidden:
            self.overlay.hide()
            self._hide_companions()
        elif self.settings.hide_in_fullscreen and self.tracker.is_fullscreen_app_active():
            self.auto_hidden = True
            self.overlay.hide()
            self._hide_companions()
        elif self.smoke_seconds is None:
            self._present()
        self.tray = TrayIcon(self.overlay.hwnd, self._tip(), self.character.icon_image())

    def shutdown(self) -> None:
        if self._down:
            return
        self._down = True
        if self.tray is not None:
            try:
                self.tray.remove()
            except Exception:
                pass
            self.tray = None
        self._destroy_companions()
        if self.overlay is not None:
            try:
                self.overlay.destroy()
            except Exception:
                pass
            self.overlay = None
        for folder in self._temp_dirs:
            shutil.rmtree(folder, ignore_errors=True)
        self._temp_dirs.clear()

    def _loop(self) -> int:
        self._last = time.perf_counter()
        next_tick = self._last
        while self.running:
            if not pump_messages() or not self.running:
                break
            assert self.overlay is not None
            self.overlay.poll_hold()
            for companion in self.companions:
                companion.poll_hold()
            now = time.perf_counter()
            hidden = not self.overlay.visible
            sleeping = self.behavior is not None and self.behavior.state == "sleep"
            budget = 0.125 if hidden or sleeping else (1.0 / 24.0)
            if now >= next_tick:
                dt = min(0.1, max(0.0, now - self._last))
                self._last = now
                self._tick(dt)
                next_tick = time.perf_counter() + budget
            remaining = max(0.001, next_tick - time.perf_counter())
            wait_for_input(remaining)
        return 0

    def _smoke(self) -> int:
        assert self.overlay is not None and self.behavior is not None and self.character is not None
        if not self.overlay.hwnd:
            _eprint("overlay window was not created")
            return 1
        frames = 0
        deadline = time.perf_counter() + float(self.smoke_seconds or 0.0)
        self._last = time.perf_counter()
        while True:
            started = time.perf_counter()
            if not pump_messages():
                break
            self.overlay.poll_hold()
            for companion in self.companions:
                companion.poll_hold()
            dt = min(0.1, max(0.0, started - self._last))
            self._last = started
            self._tick(dt)
            frames += 1
            if time.perf_counter() >= deadline and frames >= 1:
                break
            spent = time.perf_counter() - started
            wait_for_input(max(0.0, (1.0 / 30.0) - spent))
        self.tracker.begin_frame()
        gc.collect()
        _emit(
            "diagnostics "
            f"ram_mb={working_set_mb():.2f} "
            f"surfaces={len(self.tracker.windows())} "
            f"monitors={len(self.tracker.monitors())} "
            f"state={self.behavior.state} "
            f"character={self.character.id} "
            f"scale={self.settings.scale:.2f} "
            f"frames={frames} "
            f"source={self.character_source}"
        )
        if self._fallback_reason:
            _emit(f"fallback {self._fallback_reason}")
        _emit("SMOKE_OK")
        return 0

    def _tick(self, dt: float) -> None:
        assert self.body is not None and self.behavior is not None and self.overlay is not None
        any_window = (
            (self.body.attached is not None and self.body.attached.kind == "window")
            or self.body.is_parkour_moving
            or any(
                (c.body.attached is not None and c.body.attached.kind == "window") or c.body.is_parkour_moving
                for c in self.companions
            )
        )
        self.tracker.refresh_if_stale(0.06 if any_window else 0.14)
        self._refresh_cursor()
        self._apply_fullscreen()
        self._refresh_foreground()
        self._step_director(dt)
        grabbing = self.body.posture == "grab" or self.behavior.state == "grab"
        directed = (
            self.director is not None
            and self.behavior.mode == "active"
            and not grabbing
            and not self.body.is_parkour_moving
            and (self.director.is_in_parade(0) or self.director.is_gathering())
        )
        if directed:
            if self.director.is_in_parade(0):  # type: ignore[union-attr]
                self._step_trio_leader_parade(dt)
            else:
                self._step_trio_gather_actor(0, dt)
        else:
            if not grabbing:
                speed = self._walk_speed() if self.behavior.state == "walk" and self.behavior.mode == "active" else 0.0
                self.body.step(dt, self.tracker, speed, self.behavior.facing)
                self._consume_physics()
            intent = self.behavior.update(dt, self._signals_for(self.body), self._process, self._title)
            self._apply_actor_intent(self.body, self.behavior, intent)
            if self.behavior.state == "fall" and abs(self.body.vx) > 40:
                self.behavior.facing = "left" if self.body.vx < 0 else "right"
        self.body.facing = self.behavior.facing
        self.body.set_posture(self.behavior.state)
        self._sync_grab_offset()
        self._update_animator(dt, self.animator, self.character, self.behavior, self.body, self._prev_vx, self._prev_vy)
        self._prev_vx = self.body.vx
        self._prev_vy = self.body.vy
        self._present()
        self._tick_companions(dt)

    def _refresh_cursor(self) -> None:
        try:
            cx, cy = win32gui.GetCursorPos()
            pos = (float(cx), float(cy))
        except Exception:
            self._cursor_moved = False
            return
        if self._cursor_pos is None:
            self._cursor_moved = False
        else:
            dx = pos[0] - self._cursor_pos[0]
            dy = pos[1] - self._cursor_pos[1]
            self._cursor_moved = (dx * dx + dy * dy) >= 16.0
        self._cursor_pos = pos

    def _consume_physics(self) -> None:
        assert self.body is not None and self.behavior is not None
        if self.body.lost_surface and not self.body.just_landed:
            self.behavior.on_lost_surface()
        if self.body.just_landed:
            self.behavior.on_landed(self.body.impact_speed)

    def _apply_intent(self, intent: Intent) -> None:
        assert self.body is not None and self.behavior is not None
        self._apply_actor_intent(self.body, self.behavior, intent)

    def _apply_actor_intent(self, body: Body, behavior: Behavior, intent: Intent) -> None:
        if intent.leap_window:
            climb_speed = max(95.0, self._character_walk_speed(behavior.character) * 2.15)
            plan = plan_parkour(
                body,
                self.tracker.windows(),
                self.tracker.monitors(),
                rng=behavior.rng,
                climb_speed=climb_speed,
            )
            if plan is not None and execute_parkour(body, behavior, plan):
                return
            behavior.transition("idle")
            return
        if intent.hop:
            body.hop_down(intent.hop_vx)
            return
        if intent.drop:
            body.detach_fall(0.0, 50.0)
            return
        if not intent.start_peek:
            return
        monitors = self.tracker.monitors()
        edges = []
        for candidate in self.tracker.peek_edges:
            if candidate.hwnd:
                mon = self.tracker.monitor_by_index(candidate.monitor_index)
                if mon is not None:
                    if candidate.side == "left" and candidate.x <= float(mon.work[0]) + body.margin_x:
                        continue
                    if candidate.side == "right" and candidate.x >= float(mon.work[2]) - body.margin_x:
                        continue
            edges.append(candidate)
        if not edges:
            if behavior.state == "peek":
                behavior.transition("idle")
            return
        edge = min(edges, key=lambda item: abs(item.x - body.x) + abs(item.y - body.y) * 0.25)
        if edge.hwnd is None:
            behavior.facing = "right" if edge.side == "left" else "left"
        else:
            behavior.facing = "right" if edge.side == "right" else "left"
        body.facing = behavior.facing
        body.attach_peek(edge)

    def _character_walk_speed(self, character) -> float:
        speed = getattr(character, "walk_speed", None) if character is not None else None
        try:
            number = float(speed) if speed is not None else WALK_SPEED
        except (TypeError, ValueError):
            number = WALK_SPEED
        return number if number > 0 else WALK_SPEED

    def _trio_slot_gap(self, companion_index: int) -> float:
        base = 96.0 if companion_index == 0 else (96.0 + 70.0 * companion_index)
        return base * max(0.55, float(self.settings.scale))

    def _actor_tuple(self, actor_idx: int) -> tuple[Body, Behavior, Character] | None:
        if actor_idx == 0:
            if self.body is None or self.behavior is None or self.character is None:
                return None
            return self.body, self.behavior, self.character
        comp_idx = actor_idx - 1
        if 0 <= comp_idx < len(self.companions):
            comp = self.companions[comp_idx]
            return comp.body, comp.behavior, comp.character
        return None

    def _step_director(self, dt: float) -> None:
        if self.director is None or self.behavior is None or self.body is None:
            return
        if self.behavior.mode != "active" or self.user_hidden or self.auto_hidden:
            return
        all_gathered = self._all_trio_gathered() if self.director.is_gathering() else False
        distracted = self.director.update(dt, all_gathered=all_gathered)
        for actor_idx in distracted:
            self._on_trio_distracted(actor_idx)

    def _all_trio_gathered(self) -> bool:
        if self.body is None or self.director is None:
            return False
        if self.body.attached is None or self.body.attached.kind != "taskbar":
            return False
        behind = -1.0 if self.director.parade_facing == "right" else 1.0
        mon = self.tracker.monitor_by_index(self.body.attached.monitor_index)
        for idx, comp in enumerate(self.companions):
            if comp.spec.behavior_mode != "independent":
                continue
            if comp.body.posture == "grab" or comp.behavior.state == "grab":
                continue
            if comp.body.attached is None or comp.body.attached.kind != "taskbar":
                return False
            target_x = self.body.x + behind * self._trio_slot_gap(idx)
            if mon is not None:
                lo = float(mon.work[0]) + comp.body.margin_x
                hi = float(mon.work[2]) - comp.body.margin_x
                target_x = min(max(target_x, lo), hi)
            if abs(comp.body.x - target_x) > 85.0:
                return False
        return True

    def _on_trio_distracted(self, actor_idx: int) -> None:
        entry = self._actor_tuple(actor_idx)
        if entry is None:
            return
        body, behavior, character = entry
        if body.posture == "grab" or behavior.state == "grab" or body.is_parkour_moving:
            return
        # If a small/open app window is visible, often immediately do parkour onto it!
        climb_speed = max(95.0, self._character_walk_speed(character) * 2.15)
        plan = plan_parkour(
            body,
            self.tracker.windows(),
            self.tracker.monitors(),
            rng=behavior.rng,
            climb_speed=climb_speed,
        )
        if plan is not None and float(behavior.rng.random()) < 0.58:
            if execute_parkour(body, behavior, plan):
                return
        # Otherwise stop curiously and branch off into this character's own playful tricks!
        choreo = getattr(character, "choreography", None)
        pool: list[str] = []
        if choreo is not None:
            pool.extend(s for s in (getattr(choreo, "curious_states", None) or []) if s in character.states)
            pool.extend(s for s in (getattr(choreo, "play_states", None) or []) if s in character.states)
        if float(behavior.rng.random()) < 0.5:
            behavior.facing = "left" if behavior.facing == "right" else "right"
            body.facing = behavior.facing
        if pool:
            pick = pool[int(float(behavior.rng.random()) * len(pool)) % len(pool)]
            behavior.transition(pick)
        else:
            behavior.transition("idle")

    def _step_trio_leader_parade(self, dt: float) -> None:
        assert self.body is not None and self.behavior is not None and self.director is not None
        if self.body.attached is not None and self.body.attached.kind == "taskbar":
            if self.body.at_left_edge:
                self.director.parade_facing = "right"
            elif self.body.at_right_edge:
                self.director.parade_facing = "left"
            self.behavior.facing = self.director.parade_facing
            if self.behavior.state not in ("walk", "react", "land"):
                self.behavior.transition("walk")
            speed = self._walk_speed() if self.behavior.state == "walk" else 0.0
            self.body.step(dt, self.tracker, speed, self.behavior.facing)
            self._consume_physics()
            self.behavior._advance_anim(dt)
        else:
            if self.body.attached is not None and self.body.attached.kind in ("window", "peek"):
                self.body.hop_down(0.0)
                self.behavior.transition("fall")
            self.body.step(dt, self.tracker, 0.0, self.behavior.facing)
            self._consume_physics()
            self.behavior._advance_anim(dt)

    def _step_trio_companion_parade(self, comp: CompanionActor, dt: float) -> None:
        assert self.body is not None and self.director is not None
        if comp.body.attached is not None and comp.body.attached.kind == "taskbar":
            behind = -1.0 if self.director.parade_facing == "right" else 1.0
            target_x = self.body.x + behind * self._trio_slot_gap(comp.index)
            mon = self.tracker.monitor_by_index(comp.body.attached.monitor_index)
            if mon is not None:
                lo = float(mon.work[0]) + comp.body.margin_x
                hi = float(mon.work[2]) - comp.body.margin_x
                target_x = min(max(target_x, lo), hi)
            dx = target_x - comp.body.x
            if abs(dx) > 10.0:
                comp.behavior.facing = "right" if dx > 0 else "left"
                if comp.behavior.state not in ("walk", "react", "land"):
                    comp.behavior.transition("walk")
                pace = self._walk_speed() * (1.28 if abs(dx) > 45.0 else 1.05)
                comp.body.step(dt, self.tracker, pace, comp.behavior.facing)
                if (dx > 0 and comp.body.x > target_x) or (dx < 0 and comp.body.x < target_x):
                    comp.body.x = target_x
                    comp.body._clamp_span()
            else:
                comp.behavior.facing = self.director.parade_facing
                if comp.behavior.state not in ("walk", "react", "land"):
                    comp.behavior.transition("walk")
                comp.body.step(dt, self.tracker, self._walk_speed(), comp.behavior.facing)
                blend = min(1.0, dt * 4.5)
                comp.body.x += (target_x - comp.body.x) * blend
                comp.body._clamp_span()
            if comp.body.lost_surface and not comp.body.just_landed:
                comp.behavior.on_lost_surface()
            if comp.body.just_landed:
                comp.behavior.on_landed(comp.body.impact_speed)
            comp.behavior._advance_anim(dt)
        else:
            if comp.body.attached is not None and comp.body.attached.kind in ("window", "peek"):
                comp.body.hop_down(0.0)
                comp.behavior.transition("fall")
            comp.body.step(dt, self.tracker, 0.0, comp.behavior.facing)
            if comp.body.lost_surface and not comp.body.just_landed:
                comp.behavior.on_lost_surface()
            if comp.body.just_landed:
                comp.behavior.on_landed(comp.body.impact_speed)
            comp.behavior._advance_anim(dt)

    def _step_trio_gather_actor(self, actor_idx: int, dt: float) -> None:
        assert self.body is not None and self.director is not None
        entry = self._actor_tuple(actor_idx)
        if entry is None:
            return
        body, behavior, character = entry
        if body.attached is not None and body.attached.kind in ("window", "peek"):
            sign = 1.0 if self.body.x >= body.x else -1.0
            body.hop_down(sign * 75.0)
            behavior.transition("fall")
        if body.attached is None or body.attached.kind != "taskbar":
            body.step(dt, self.tracker, 0.0, behavior.facing)
            if body.lost_surface and not body.just_landed:
                behavior.on_lost_surface()
            if body.just_landed:
                behavior.on_landed(body.impact_speed)
            behavior._advance_anim(dt)
            return
        mon = self.tracker.monitor_by_index(body.attached.monitor_index)
        if actor_idx == 0:
            # Leader waits on taskbar (nudging slightly inward if pressed right against a border)
            target_x = body.x
            if mon is not None:
                pad = min(220.0, (mon.work[2] - mon.work[0]) * 0.25)
                target_x = min(max(body.x, float(mon.work[0]) + pad), float(mon.work[2]) - pad)
            dx = target_x - body.x
            if abs(dx) > 16.0:
                behavior.facing = "right" if dx > 0 else "left"
                if behavior.state != "walk":
                    behavior.transition("walk")
                body.step(dt, self.tracker, self._walk_speed(), behavior.facing)
            else:
                behavior.facing = self.director.parade_facing
                if behavior.state == "walk":
                    behavior.transition("idle")
                body.step(dt, self.tracker, 0.0, behavior.facing)
            behavior._advance_anim(dt)
            return
        # Companion trots smoothly into formation slot behind leader
        comp_idx = actor_idx - 1
        behind = -1.0 if self.director.parade_facing == "right" else 1.0
        target_x = self.body.x + behind * self._trio_slot_gap(comp_idx)
        if mon is not None:
            lo = float(mon.work[0]) + body.margin_x
            hi = float(mon.work[2]) - body.margin_x
            target_x = min(max(target_x, lo), hi)
        dx = target_x - body.x
        if abs(dx) > 14.0:
            behavior.facing = "right" if dx > 0 else "left"
            if behavior.state != "walk":
                behavior.transition("walk")
            speed = max(self._character_walk_speed(character), self._walk_speed() * 1.35)
            body.step(dt, self.tracker, speed, behavior.facing)
            if (dx > 0 and body.x > target_x) or (dx < 0 and body.x < target_x):
                body.x = target_x
                body._clamp_span()
        else:
            behavior.facing = self.director.parade_facing
            if behavior.state == "walk":
                behavior.transition("idle")
            body.step(dt, self.tracker, 0.0, behavior.facing)
        behavior._advance_anim(dt)

    def _nearest_peer(self, self_body: Body) -> tuple[float | None, float | None]:
        best_dist: float | None = None
        best_dx: float | None = None
        peers: list[Body] = []
        if self.body is not None and self.body is not self_body:
            peers.append(self.body)
        for comp in self.companions:
            if comp.body is not self_body:
                peers.append(comp.body)
        for other in peers:
            dx = other.x - self_body.x
            dy = other.y - self_body.y
            dist = (dx * dx + dy * dy) ** 0.5
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_dx = dx
        return best_dx, best_dist

    def _signals(self) -> SurfaceSignals:
        assert self.body is not None
        return self._signals_for(self.body)

    def _signals_for(self, body: Body) -> SurfaceSignals:
        kind = body.attached.kind if body.attached is not None else None
        cursor_dx = (self._cursor_pos[0] - body.x) if self._cursor_pos is not None else None
        cursor_dy = (self._cursor_pos[1] - body.y) if self._cursor_pos is not None else None
        peer_dx, peer_dist = self._nearest_peer(body)
        can_leap = (
            not body.is_parkour_moving
            and kind in ("window", "taskbar")
            and self._has_reachable_window(body)
        )
        return SurfaceSignals(
            on_surface=kind in ("window", "taskbar"),
            surface_kind=kind,
            at_left_edge=body.at_left_edge,
            at_right_edge=body.at_right_edge,
            can_hop=kind == "window",
            peek_available=bool(self.tracker.peek_edges),
            system_idle_s=self.tracker.seconds_since_input(),
            cursor_dx=cursor_dx,
            cursor_dy=cursor_dy,
            cursor_moved=self._cursor_moved,
            can_leap_window=can_leap,
            peer_dx=peer_dx,
            peer_dist=peer_dist,
            parkour_active=body.is_parkour_moving,
        )

    def _has_reachable_window(self, body: Body) -> bool:
        return has_parkour_window(body, self.tracker.windows(), self.tracker.monitors())

    def _present(self) -> None:
        assert self.character is not None and self.behavior is not None and self.body is not None and self.overlay is not None
        origin_x, origin_y = self.body.window_origin()
        if self.animator is not None:
            blob, width, height, origin_x, origin_y = self.animator.render(self.behavior.facing, (origin_x, origin_y))
        else:
            blob, width, height = self.character.bgra_frame(
                self.behavior.state, self.behavior.frame_index, self.behavior.facing
            )
        self.overlay.present(blob, width, height, int(round(origin_x)), int(round(origin_y)))

    def _sync_grab_offset(self) -> None:
        assert self.body is not None and self.overlay is not None
        self.overlay.grab_ox, self.overlay.grab_oy = self.body.grab_offset()

    def _place_initial(self) -> None:
        assert self.body is not None and self.behavior is not None
        monitors = self.tracker.monitors()
        monitor = next((item for item in monitors if item.primary), monitors[0])
        x = (monitor.work[0] + monitor.work[2]) / 2.0
        self.body.attach_taskbar(monitor, x)
        self.body.facing = self.behavior.facing
        self.body.set_posture(self.behavior.state)

    def _apply_fullscreen(self) -> None:
        assert self.overlay is not None
        if self.user_hidden or not self.settings.hide_in_fullscreen:
            if self.auto_hidden and not self.user_hidden:
                self.auto_hidden = False
                self.overlay.show()
                self._show_companions()
            return
        now = time.perf_counter()
        if (now - self._fs_at) < 0.35:
            return
        self._fs_at = now
        active = self.tracker.is_fullscreen_app_active()
        if active and not self.auto_hidden:
            self.overlay.hide()
            self._hide_companions()
            self.auto_hidden = True
        elif not active and self.auto_hidden:
            self.auto_hidden = False
            self.overlay.show()
            self._show_companions()

    def _refresh_foreground(self) -> None:
        has_triggers = bool(getattr(self.character, "app_triggers", None)) or any(
            bool(getattr(c.character, "app_triggers", None)) for c in self.companions
        )
        if not has_triggers:
            return
        now = time.perf_counter()
        if now - self._fg_at < 0.75:
            return
        self._fg_at = now
        self._process = self.tracker.get_foreground_process_name()
        self._title = self.tracker.get_foreground_title()

    def _on_grab_begin(self, x: int, y: int) -> None:
        assert self.body is not None and self.behavior is not None
        if self.director is not None:
            self.director.notify_user_interaction(0)
        self.behavior.on_grab()
        self.body.facing = self.behavior.facing
        self._sync_grab_offset()
        self.body.begin_grab(x, y)

    def _on_grab_move(self, x: int, y: int, vx: float, vy: float) -> None:
        assert self.body is not None
        self.body.x = float(x)
        self.body.y = float(y)
        self.body.vx = float(vx)
        self.body.vy = float(vy)
        self.body.attached = None

    def _on_grab_end(self, vx: float, vy: float) -> None:
        assert self.body is not None and self.behavior is not None
        self.tracker.begin_frame()
        self.body.facing = self.behavior.facing
        self.body.release_throw(vx, vy)
        self.behavior.on_release(True)

    def _on_click(self) -> None:
        assert self.behavior is not None
        if self.director is not None:
            self.director.notify_user_interaction(0)
        self.behavior.on_click()

    def _on_pet(self) -> None:
        assert self.behavior is not None
        if self.director is not None:
            self.director.notify_user_interaction(0)
        self.behavior.on_pet()

    def _on_taskbar_created(self) -> None:
        if self.tray is not None:
            self.tray.register()

    def _open_menu(self, x: int, y: int) -> None:
        if self.overlay is None or self.smoke_seconds is not None:
            return
        self.overlay.suspend_input = True
        try:
            token = show_menu(self.overlay.hwnd, x, y, self._menu_state())
        finally:
            self.overlay.suspend_input = False
        if token and token != "nop":
            self._handle_command(token)

    def _menu_state(self) -> MenuState:
        assert self.character is not None and self.behavior is not None and self.overlay is not None and self.library is not None
        return MenuState(
            characters=self.library.catalog(),
            active_character=self.character.id,
            mode=self.behavior.mode,
            hidden=self.user_hidden or not self.overlay.visible,
            scale=self.settings.scale,
            always_on_top=self.settings.always_on_top,
            hide_in_fullscreen=self.settings.hide_in_fullscreen,
            start_with_windows=self.settings.start_with_windows,
            show_companions=self.settings.show_companions,
        )

    def _handle_command(self, token: str) -> None:
        if token == "quit":
            self.running = False
            try:
                win32gui.PostQuitMessage(0)
            except win32gui.error:
                pass
            return
        if token == "summon":
            self._summon()
        elif token == "hop":
            self._hop_active()
        elif token == "toggle-hidden":
            self._toggle_hidden()
        elif token == "toggle-top":
            self._toggle_top()
        elif token == "toggle-fullscreen":
            self._toggle_fullscreen()
        elif token == "toggle-companions":
            self._toggle_companions()
        elif token == "toggle-startup":
            self._toggle_startup()
        elif token.startswith("mode:"):
            self._set_mode(token.split(":", 1)[1])
        elif token.startswith("scale:"):
            self._set_scale(float(token.split(":", 1)[1]))
        elif token.startswith("character:"):
            self._set_character(token.split(":", 1)[1])

    def _summon(self) -> None:
        assert self.body is not None and self.behavior is not None and self.character is not None
        x, y = win32gui.GetCursorPos()
        monitor = self._monitor_for_point(x, y)
        anchor_x = (monitor.work[0] + monitor.work[2]) / 2.0
        self.body.attach_taskbar(monitor, anchor_x)
        self.behavior.facing = self.character.facing_default
        sign = -1.0 if self.behavior.facing == "right" else 1.0
        if self.director is not None and self.behavior.mode == "active":
            self.director.reset_to_parade(self.behavior.facing)
            self.behavior.transition("walk")
        else:
            self.behavior.transition("idle")
        for idx, comp in enumerate(self.companions):
            if self.director is not None and comp.spec.behavior_mode == "independent":
                comp.body.attach_taskbar(monitor, anchor_x + sign * self._trio_slot_gap(idx))
                comp.behavior.facing = self.behavior.facing
                comp.behavior.transition("walk" if self.behavior.mode == "active" else "idle")
            else:
                spread = comp.spec.spawn_spread or comp.spec.follow_distance * (idx + 1)
                side = -1.0 if idx % 2 == 0 else 1.0
                comp.body.attach_taskbar(monitor, anchor_x + side * spread)
                comp.behavior.transition("idle")
            comp.present()
        self._reveal()

    def _hop_active(self) -> None:
        assert self.body is not None and self.behavior is not None and self.overlay is not None
        try:
            hwnd = int(win32gui.GetForegroundWindow() or 0)
        except win32gui.error:
            return
        if not hwnd or hwnd == self.overlay.hwnd:
            return
        rect = self.tracker.get_window_rect(hwnd)
        if rect is None:
            return
        if self.director is not None:
            self.director._enter_roam()
        mid = (rect[0] + rect[2]) / 2.0
        self.body.attach_window(rect, hwnd, mid)
        self.behavior.transition("idle")
        for idx, comp in enumerate(self.companions):
            side = -1.0 if idx % 2 == 0 else 1.0
            comp.body.attach_window(rect, hwnd, mid + side * min(140.0, (rect[2] - rect[0]) * 0.28) * (1 + idx * 0.25))
            comp.behavior.transition("idle")
            comp.present()
        self._reveal()

    def _toggle_hidden(self) -> None:
        if self.user_hidden or (self.overlay is not None and not self.overlay.visible):
            self._reveal()
            self.user_hidden = False
            self.settings.hidden = False
        else:
            self.user_hidden = True
            self.settings.hidden = True
            self.auto_hidden = False
            if self.overlay is not None:
                self.overlay.hide()
            self._hide_companions()
        self._save()

    def _toggle_top(self) -> None:
        assert self.overlay is not None
        self.settings.always_on_top = not self.settings.always_on_top
        self.overlay.set_always_on_top(self.settings.always_on_top)
        for companion in self.companions:
            companion.overlay.set_always_on_top(self.settings.always_on_top)
        self._save()

    def _toggle_fullscreen(self) -> None:
        self.settings.hide_in_fullscreen = not self.settings.hide_in_fullscreen
        if not self.settings.hide_in_fullscreen and self.auto_hidden:
            self.auto_hidden = False
            if self.overlay is not None and not self.user_hidden:
                self.overlay.show()
                self._show_companions()
        self._save()

    def _toggle_startup(self) -> None:
        enabled = not self.settings.start_with_windows
        set_run_at_startup(enabled, windows_run_command())
        self.settings.start_with_windows = enabled
        self._save()

    def _set_mode(self, mode: str) -> None:
        assert self.behavior is not None and self.body is not None
        was_peek = self.body.attached is not None and self.body.attached.kind == "peek"
        self.behavior.set_mode(mode)
        if was_peek and self.behavior.state != "peek":
            self.body.detach_fall(0.0, 50.0)
            self.behavior.transition("fall")
        self.settings.mode = self.behavior.mode
        for companion in self.companions:
            companion.behavior.set_mode(mode)
        self._save()

    def _set_scale(self, scale: float) -> None:
        assert self.character is not None and self.library is not None and self.body is not None
        self.settings.scale = float(scale)
        self.character = self.library.load(self.character.id, self.settings.scale)
        self.body.adopt(
            self.character.frame_size,
            self.character.anchors,
            self.settings.scale,
            gravity_scale=getattr(self.character, "gravity_scale", 1.0),
        )
        if self.animator is not None:
            self.animator.adopt(self.character)
        self._spawn_companions()
        self._refresh_ignored_hwnds()
        self._save()
        self._present()

    def _set_character(self, character_id: str) -> None:
        assert self.library is not None and self.body is not None and self.behavior is not None and self.tray is not None
        try:
            character = self.library.load(character_id, self.settings.scale)
        except CharacterLoadError as exc:
            _eprint(str(exc))
            return
        self.character = character
        self.settings.character = character.id
        self.body.adopt(
            character.frame_size,
            character.anchors,
            self.settings.scale,
            gravity_scale=getattr(character, "gravity_scale", 1.0),
        )
        self.behavior.character = character
        if self.behavior.state not in character.states:
            self.behavior.transition("idle")
        if self.animator is not None:
            self.animator.adopt(character)
        self.tray.update(character.icon_image(), self._tip())
        self._spawn_companions()
        self._refresh_ignored_hwnds()
        self._save()
        self._present()

    def _reveal(self) -> None:
        assert self.overlay is not None
        self.user_hidden = False
        self.auto_hidden = False
        self.settings.hidden = False
        self.overlay.show()
        self._show_companions()
        self._present()

    def _save(self) -> None:
        if self.persist:
            self.settings.save()

    def _tip(self) -> str:
        assert self.character is not None
        return f"{self.character.name} - LinkClick"

    def _monitor_for_point(self, x: int, y: int):
        monitors = self.tracker.monitors()
        for monitor in monitors:
            left, top, right, bottom = monitor.rect
            if left <= x < right and top <= y < bottom:
                return monitor
        return next((monitor for monitor in monitors if monitor.primary), monitors[0])

    def _load_character(self) -> tuple[CharacterLibrary, Character]:
        root = self.characters_dir or default_characters_dir()
        library = CharacterLibrary(root)
        character_id = self.settings.character or "link"
        try:
            character = library.load(character_id, self.settings.scale)
            self.character_source = "pack"
            return library, character
        except CharacterLoadError as exc:
            if self.smoke_seconds is None:
                raise
            temporary = Path(tempfile.mkdtemp(prefix="linkclick-smoke-"))
            self._temp_dirs.append(temporary)
            write_minimal_pack(temporary, character_id)
            fallback = CharacterLibrary(temporary)
            character = fallback.load(character_id, self.settings.scale)
            self.character_source = "temporary"
            self._fallback_reason = str(exc)
            return fallback, character

    def _walk_speed(self) -> float:
        if self.character is None:
            return WALK_SPEED
        speed = getattr(self.character, "walk_speed", None)
        try:
            number = float(speed) if speed is not None else WALK_SPEED
        except (TypeError, ValueError):
            number = WALK_SPEED
        return number if number > 0 else WALK_SPEED

    def _update_animator(self, dt, animator, character, behavior, body, prev_vx, prev_vy) -> None:
        if animator is None or character is None or behavior is None or body is None:
            return
        origin = body.window_origin()
        animator.sync_from_behavior(behavior.state, behavior.facing, origin)
        ax = (body.vx - prev_vx) / dt if dt > 1e-6 else 0.0
        ay = (body.vy - prev_vy) / dt if dt > 1e-6 else 0.0
        animator.update(
            dt,
            MotionContext(
                dt=dt,
                state=behavior.state,
                facing=behavior.facing,
                vx=body.vx,
                vy=body.vy,
                ax=ax,
                ay=ay,
                grabbed=body.posture == "grab" or behavior.state == "grab",
                impact_speed=body.impact_speed if body.just_landed else 0.0,
                just_landed=body.just_landed,
                walk_phase=animator.current_time,
                pixel_size=character.pixel_size,
                scale=character.scale,
            ),
        )

    def _spawn_companions(self) -> None:
        self._destroy_companions()
        if not self.settings.show_companions:
            return
        if self.character is None or self.library is None or self.body is None:
            return
        specs = list(getattr(self.character, "companions", None) or [])
        if not specs:
            return
        leader_x = self.body.x
        facing = self.behavior.facing if self.behavior is not None else "right"
        sign = -1.0 if facing == "right" else 1.0
        has_independent = any(isinstance(s, CompanionSpec) and s.behavior_mode == "independent" for s in specs)
        for index, spec in enumerate(specs):
            if not isinstance(spec, CompanionSpec):
                continue
            if spec.id == self.character.id:
                continue
            try:
                scale = max(0.2, float(self.settings.scale) * float(spec.scale_ratio))
                character = self.library.load(spec.id, scale)
            except (CharacterLoadError, OSError, ValueError):
                continue
            actor = CompanionActor(self, spec, character, index)
            if spec.behavior_mode == "independent":
                # Start lined up behind Big Totoro on the taskbar for the iconic trio walk!
                gap = self._trio_slot_gap(index)
                actor.place_near(leader_x + sign * gap)
                actor.behavior.facing = facing
                actor.body.facing = facing
                if self.behavior is not None and self.behavior.mode == "active":
                    actor.behavior.transition("walk")
            else:
                offset = spec.follow_distance * (index + 1)
                actor.place_near(leader_x + sign * offset)
            if self.user_hidden or self.auto_hidden:
                actor.overlay.hide()
            self.companions.append(actor)
        if has_independent and self.companions:
            self.director = TrioDirector(1 + len(self.companions))
            self.director.reset_to_parade(facing)
            if self.behavior is not None and self.behavior.mode == "active":
                self.behavior.transition("walk")
        else:
            self.director = None

    def _destroy_companions(self) -> None:
        for companion in self.companions:
            companion.destroy()
        self.companions = []
        self.director = None

    def _refresh_ignored_hwnds(self) -> None:
        hwnds = []
        if self.overlay is not None and self.overlay.hwnd:
            hwnds.append(self.overlay.hwnd)
        for companion in self.companions:
            if companion.overlay.hwnd:
                hwnds.append(companion.overlay.hwnd)
        self.tracker.set_ignored_hwnds(hwnds)

    def _hide_companions(self) -> None:
        for companion in self.companions:
            companion.overlay.hide()

    def _show_companions(self) -> None:
        if self.user_hidden or self.auto_hidden or not self.settings.show_companions:
            return
        for companion in self.companions:
            companion.overlay.show()
            companion.present()

    def _toggle_companions(self) -> None:
        self.settings.show_companions = not self.settings.show_companions
        if self.settings.show_companions:
            self._spawn_companions()
            self._refresh_ignored_hwnds()
            if not self.user_hidden and not self.auto_hidden:
                self._show_companions()
        else:
            self._destroy_companions()
            self._refresh_ignored_hwnds()
        self._save()

    def _tick_companions(self, dt: float) -> None:
        if not self.companions or self.body is None or self.behavior is None:
            return
        if self.user_hidden or self.auto_hidden:
            return
        for companion in self.companions:
            if self.settings.show_companions and not companion.overlay.visible:
                companion.overlay.show()
            companion.tick(dt)


class CompanionActor:
    """Companion with its own overlay, body, behavior, and animator.

    Supports both legacy ``follow`` parade mode and ``independent`` free-roaming
    autonomous mode where each character explores windows, reacts curiously to
    the cursor/peers, and plays its own choreography independently.
    """

    def __init__(self, app: App, spec: CompanionSpec, character: Character, index: int) -> None:
        self.app = app
        self.spec = spec
        self.character = character
        self.index = index
        seed = int(time.perf_counter_ns() ^ ((index + 1) * 0x9E3779B1))
        self.behavior = Behavior(character, mode=app.settings.mode, rng=random.Random(seed))
        scale = float(character.scale)
        self.body = Body(
            character.frame_size,
            character.anchors,
            scale=scale,
            facing=self.behavior.facing,
            gravity_scale=getattr(character, "gravity_scale", 1.0),
        )
        self.animator = AnimationController(character)
        self.overlay = Overlay()
        self.overlay.on_grab_begin = self._on_grab_begin
        self.overlay.on_grab_move = self._on_grab_move
        self.overlay.on_grab_end = self._on_grab_end
        self.overlay.on_click = self._on_click
        self.overlay.on_pet = self._on_pet
        self.overlay.on_context = self._on_context
        width, height = character.pixel_size
        self.overlay.create(200, 200, width, height, always_on_top=app.settings.always_on_top)
        self._prev_vx = 0.0
        self._prev_vy = 0.0
        self._follow_delay = 0.0

    def _own_walk_speed(self) -> float:
        speed = getattr(self.character, "walk_speed", None)
        try:
            number = float(speed) if speed is not None else 0.0
        except (TypeError, ValueError):
            number = 0.0
        if number > 0.0:
            return number
        return self.app._walk_speed() * float(self.spec.follow_speed_ratio)

    def poll_hold(self) -> None:
        self.overlay.poll_hold()

    def place_near(self, x: float) -> None:
        leader = self.app.body
        if leader is None:
            return
        if leader.attached is not None and leader.attached.kind == "taskbar":
            monitor = self.app.tracker.monitor_by_index(leader.attached.monitor_index)
            if monitor is not None:
                self.body.attach_taskbar(monitor, x)
        elif leader.attached is not None and leader.attached.kind == "window" and leader.attached.hwnd:
            rect = self.app.tracker.get_window_rect(leader.attached.hwnd)
            if rect is not None:
                self.body.attach_window(rect, leader.attached.hwnd, x)
        else:
            monitors = self.app.tracker.monitors()
            monitor = next((item for item in monitors if item.primary), monitors[0])
            self.body.attach_taskbar(monitor, x)
        self.body.y += float(self.spec.y_offset)
        self.body.facing = self.behavior.facing
        self.body.set_posture(self.behavior.state)
        self.overlay.grab_ox, self.overlay.grab_oy = self.body.grab_offset()
        self.present()

    def tick(self, dt: float) -> None:
        leader_body = self.app.body
        leader_behavior = self.app.behavior
        if leader_body is None or leader_behavior is None:
            return
        if self.spec.behavior_mode == "independent":
            self._tick_independent(dt)
            return
        grabbing = self.body.posture == "grab" or self.behavior.state == "grab"
        if not grabbing:
            self._follow(dt, leader_body, leader_behavior)
            if self.body.lost_surface and not self.body.just_landed:
                self.behavior.on_lost_surface()
            if self.body.just_landed:
                self.behavior.on_landed(self.body.impact_speed)
        signals = SurfaceSignals(
            on_surface=self.body.attached is not None and self.body.attached.kind in ("window", "taskbar"),
            surface_kind=self.body.attached.kind if self.body.attached is not None else None,
            at_left_edge=self.body.at_left_edge,
            at_right_edge=self.body.at_right_edge,
            can_hop=False,
            peek_available=False,
            system_idle_s=self.app.tracker.seconds_since_input(),
        )
        self.behavior.update(dt, signals)
        if self.behavior.state == "peek":
            self.behavior.transition("idle")
        self.body.facing = self.behavior.facing
        self.body.set_posture(self.behavior.state)
        self.overlay.grab_ox, self.overlay.grab_oy = self.body.grab_offset()
        self.app._update_animator(
            dt, self.animator, self.character, self.behavior, self.body, self._prev_vx, self._prev_vy
        )
        self._prev_vx = self.body.vx
        self._prev_vy = self.body.vy
        self.present()

    def _tick_independent(self, dt: float) -> None:
        grabbing = self.body.posture == "grab" or self.behavior.state == "grab"
        actor_idx = self.index + 1
        director = self.app.director
        directed = (
            director is not None
            and self.behavior.mode == "active"
            and not grabbing
            and not self.body.is_parkour_moving
            and (director.is_in_parade(actor_idx) or director.is_gathering())
        )
        if directed:
            if director.is_in_parade(actor_idx):  # type: ignore[union-attr]
                self.app._step_trio_companion_parade(self, dt)
            else:
                self.app._step_trio_gather_actor(actor_idx, dt)
        else:
            if not grabbing:
                speed = self._own_walk_speed() if self.behavior.state == "walk" and self.behavior.mode == "active" else 0.0
                self.body.step(dt, self.app.tracker, speed, self.behavior.facing)
                if self.body.lost_surface and not self.body.just_landed:
                    self.behavior.on_lost_surface()
                if self.body.just_landed:
                    self.behavior.on_landed(self.body.impact_speed)
            signals = self.app._signals_for(self.body)
            intent = self.behavior.update(dt, signals, self.app._process, self.app._title)
            self.app._apply_actor_intent(self.body, self.behavior, intent)
            if self.behavior.state == "fall" and abs(self.body.vx) > 40:
                self.behavior.facing = "left" if self.body.vx < 0 else "right"
        self.body.facing = self.behavior.facing
        self.body.set_posture(self.behavior.state)
        self.overlay.grab_ox, self.overlay.grab_oy = self.body.grab_offset()
        self.app._update_animator(
            dt, self.animator, self.character, self.behavior, self.body, self._prev_vx, self._prev_vy
        )
        self._prev_vx = self.body.vx
        self._prev_vy = self.body.vy
        self.present()

    def present(self) -> None:
        origin_x, origin_y = self.body.window_origin()
        blob, width, height, origin_x, origin_y = self.animator.render(self.behavior.facing, (origin_x, origin_y))
        self.overlay.present(blob, width, height, int(round(origin_x)), int(round(origin_y)))

    def destroy(self) -> None:
        try:
            self.overlay.destroy()
        except Exception:
            pass

    def _follow(self, dt: float, leader: Body, leader_behavior: Behavior) -> None:
        walk = self.app._walk_speed() * float(self.spec.follow_speed_ratio)
        gap = float(self.spec.follow_distance) * (self.index + 1)
        facing = leader_behavior.facing
        behind = -1.0 if facing == "right" else 1.0
        target_x = leader.x + behind * gap
        leader_grabbed = leader.posture == "grab" or leader_behavior.state == "grab"
        if leader_grabbed:
            self.behavior.facing = facing
            if self.body.attached is not None:
                self.body.step(dt, self.app.tracker, 0.0, self.behavior.facing)
            else:
                self.body.step(dt, self.app.tracker, 0.0, self.behavior.facing)
            if self.behavior.state not in ("idle", "sit", "sleep", "react"):
                self.behavior.transition("idle")
            return
        if leader.attached is None or leader_behavior.state in ("fall", "grab"):
            self._follow_delay += dt
            if self.body.attached is not None and self._follow_delay > 0.12 + 0.06 * self.index:
                hop_vx = (leader.x - self.body.x) * 0.8
                self.body.detach_fall(hop_vx, 40.0)
                self.behavior.transition("fall")
            self.body.step(dt, self.app.tracker, 0.0, self.behavior.facing)
            return
        self._follow_delay = 0.0
        same_surface = (
            self.body.attached is not None
            and leader.attached is not None
            and self.body.attached.kind == leader.attached.kind
            and self.body.attached.hwnd == leader.attached.hwnd
            and self.body.attached.monitor_index == leader.attached.monitor_index
        )
        if not same_surface:
            if leader.attached.kind == "taskbar":
                monitor = self.app.tracker.monitor_by_index(leader.attached.monitor_index)
                if monitor is not None and abs(self.body.y - leader.y) < 18:
                    self.body.attach_taskbar(monitor, self.body.x)
            elif leader.attached.kind == "window" and leader.attached.hwnd:
                rect = self.app.tracker.get_window_rect(leader.attached.hwnd)
                if rect is not None and abs(self.body.y - float(rect[1])) < 24:
                    self.body.attach_window(rect, leader.attached.hwnd, self.body.x)
            if self.body.attached is None:
                self.body.step(dt, self.app.tracker, 0.0, self.behavior.facing)
                return
        dx = target_x - self.body.x
        if abs(dx) > 10.0:
            self.behavior.facing = "right" if dx > 0 else "left"
            if self.behavior.state not in ("walk", "react", "land"):
                self.behavior.transition("walk")
            self.body.step(dt, self.app.tracker, walk, self.behavior.facing)
            if (dx > 0 and self.body.x > target_x) or (dx < 0 and self.body.x < target_x):
                self.body.x = target_x
        else:
            if self.behavior.state == "walk":
                self.behavior.transition("idle")
            self.behavior.facing = facing
            self.body.step(dt, self.app.tracker, 0.0, self.behavior.facing)
            # Ease the last few pixels so the parade keeps a soft lag.
            blend = min(1.0, dt * 4.5)
            self.body.x += (target_x - self.body.x) * blend
            if self.body.attached is not None and self.body.attached.kind in ("window", "taskbar"):
                self.body.y = self.body.surface_y + float(self.spec.y_offset)

    def _on_grab_begin(self, x: int, y: int) -> None:
        if self.app.director is not None:
            self.app.director.notify_user_interaction(self.index + 1)
        self.behavior.on_grab()
        self.body.facing = self.behavior.facing
        self.overlay.grab_ox, self.overlay.grab_oy = self.body.grab_offset()
        self.body.begin_grab(x, y)

    def _on_grab_move(self, x: int, y: int, vx: float, vy: float) -> None:
        self.body.x = float(x)
        self.body.y = float(y)
        self.body.vx = float(vx)
        self.body.vy = float(vy)
        self.body.attached = None

    def _on_grab_end(self, vx: float, vy: float) -> None:
        self.body.facing = self.behavior.facing
        self.body.release_throw(vx, vy)
        self.behavior.on_release(True)

    def _on_click(self) -> None:
        if self.app.director is not None:
            self.app.director.notify_user_interaction(self.index + 1)
        self.behavior.on_click()

    def _on_pet(self) -> None:
        if self.app.director is not None:
            self.app.director.notify_user_interaction(self.index + 1)
        self.behavior.on_pet()

    def _on_context(self, x: int, y: int) -> None:
        self.app._open_menu(x, y)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="linkclick", description="LinkClick desktop companion")
    parser.add_argument("--character", default=None, help="Character id (folder name or json id)")
    parser.add_argument("--scale", type=float, default=None, help="Sprite scale, for example 0.75")
    parser.add_argument(
        "--smoke-test",
        type=float,
        default=None,
        metavar="SECONDS",
        help="Run the real overlay, tray, tracker, and animator for N seconds, then exit 0",
    )
    parser.add_argument("--characters-dir", default=None, help="Override the characters directory")
    return parser.parse_args(argv)


def working_set_mb() -> float:
    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    get_info = psapi.GetProcessMemoryInfo
    get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    get_info.restype = wintypes.BOOL
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    if not get_info(handle, ctypes.byref(counters), counters.cb):
        return 0.0
    return counters.WorkingSetSize / (1024 * 1024)


def _emit(text: str) -> None:
    if sys.stdout is not None:
        print(text, file=sys.stdout, flush=True)


def _eprint(text: str) -> None:
    if sys.stderr is not None:
        print(text, file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
