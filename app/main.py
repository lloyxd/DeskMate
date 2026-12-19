"""30 FPS Win32 loop for the desktop companion."""

from __future__ import annotations

import argparse
import ctypes
import gc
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
        self._process = ""
        self._title = ""
        self._prev_vx = 0.0
        self._prev_vy = 0.0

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
        while self.running:
            started = time.perf_counter()
            if not pump_messages() or not self.running:
                break
            assert self.overlay is not None
            self.overlay.poll_hold()
            for companion in self.companions:
                companion.poll_hold()
            dt = min(0.1, max(0.0, started - self._last))
            self._last = started
            self._tick(dt)
            spent = time.perf_counter() - started
            hidden = not self.overlay.visible
            sleeping = self.behavior is not None and self.behavior.state == "sleep"
            budget = 0.10 if hidden or sleeping else (1.0 / 30.0)
            wait_for_input(max(0.0, budget - spent))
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
        self.tracker.begin_frame()
        self._apply_fullscreen()
        self._refresh_foreground()
        grabbing = self.body.posture == "grab" or self.behavior.state == "grab"
        if not grabbing:
            speed = self._walk_speed() if self.behavior.state == "walk" and self.behavior.mode == "active" else 0.0
            self.body.step(dt, self.tracker, speed, self.behavior.facing)
            self._consume_physics()
        intent = self.behavior.update(dt, self._signals(), self._process, self._title)
        self._apply_intent(intent)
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

    def _consume_physics(self) -> None:
        assert self.body is not None and self.behavior is not None
        if self.body.lost_surface and not self.body.just_landed:
            self.behavior.on_lost_surface()
        if self.body.just_landed:
            self.behavior.on_landed(self.body.impact_speed)

    def _apply_intent(self, intent: Intent) -> None:
        assert self.body is not None and self.behavior is not None
        if intent.hop:
            self.body.hop_down(intent.hop_vx)
            return
        if intent.drop:
            self.body.detach_fall(0.0, 50.0)
            return
        if not intent.start_peek:
            return
        edges = list(self.tracker.peek_edges)
        if not edges:
            if self.behavior.state == "peek":
                self.behavior.transition("idle")
            return
        edge = min(edges, key=lambda item: abs(item.x - self.body.x) + abs(item.y - self.body.y) * 0.25)
        if edge.hwnd is None:
            self.behavior.facing = "right" if edge.side == "left" else "left"
        else:
            self.behavior.facing = "right" if edge.side == "right" else "left"
        self.body.facing = self.behavior.facing
        self.body.attach_peek(edge)

    def _signals(self) -> SurfaceSignals:
        assert self.body is not None
        kind = self.body.attached.kind if self.body.attached is not None else None
        return SurfaceSignals(
            on_surface=kind in ("window", "taskbar"),
            surface_kind=kind,
            at_left_edge=self.body.at_left_edge,
            at_right_edge=self.body.at_right_edge,
            can_hop=kind == "window",
            peek_available=bool(self.tracker.peek_edges),
            system_idle_s=self.tracker.seconds_since_input(),
        )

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
                self.overlay.show()
                self._show_companions()
                self.auto_hidden = False
            return
        active = self.tracker.is_fullscreen_app_active()
        if active and not self.auto_hidden:
            self.overlay.hide()
            self._hide_companions()
            self.auto_hidden = True
        elif not active and self.auto_hidden:
            self.overlay.show()
            self._show_companions()
            self.auto_hidden = False

    def _refresh_foreground(self) -> None:
        now = time.perf_counter()
        if now - self._fg_at < 0.5:
            return
        self._fg_at = now
        self._process = self.tracker.get_foreground_process_name()
        self._title = self.tracker.get_foreground_title()

    def _on_grab_begin(self, x: int, y: int) -> None:
        assert self.body is not None and self.behavior is not None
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
        self.body.facing = self.behavior.facing
        self.body.release_throw(vx, vy)
        self.behavior.on_release(True)

    def _on_click(self) -> None:
        assert self.behavior is not None
        self.behavior.on_click()

    def _on_pet(self) -> None:
        assert self.behavior is not None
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
        self.behavior.transition("idle")
        self.behavior.facing = self.character.facing_default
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
        self.body.attach_window(rect, hwnd, (rect[0] + rect[2]) / 2.0)
        self.behavior.transition("idle")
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
            offset = spec.follow_distance * (index + 1)
            actor.place_near(leader_x + sign * offset)
            if self.user_hidden or self.auto_hidden:
                actor.overlay.hide()
            self.companions.append(actor)

    def _destroy_companions(self) -> None:
        for companion in self.companions:
            companion.destroy()
        self.companions = []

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
            companion.tick(dt)


class CompanionActor:
    """Lightweight follower with its own overlay, body, behavior, and animator."""

    def __init__(self, app: App, spec: CompanionSpec, character: Character, index: int) -> None:
        self.app = app
        self.spec = spec
        self.character = character
        self.index = index
        self.behavior = Behavior(character, mode=app.settings.mode)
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
        self.behavior.on_click()

    def _on_pet(self) -> None:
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
