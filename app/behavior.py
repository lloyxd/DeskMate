"""Calm behavior state machine for the desktop companion."""

from __future__ import annotations

import random
from dataclasses import dataclass

POSTURES = {"idle", "sit", "walk", "peek", "sleep"}
HOLD = {
    "idle": 5.0,
    "walk": 4.5,
    "sit": 7.5,
    "peek": 5.5,
}
DEFAULT_HOLD = 6.0
WALK_SPEED = 58.0
SLEEP_AFTER_IDLE = 120.0
WAKE_GRACE = 8.0


@dataclass
class SurfaceSignals:
    on_surface: bool
    surface_kind: str | None
    at_left_edge: bool
    at_right_edge: bool
    can_hop: bool
    peek_available: bool
    system_idle_s: float


@dataclass
class Intent:
    hop: bool = False
    hop_vx: float = 0.0
    start_peek: bool = False
    drop: bool = False


class Behavior:
    """Autonomous idle / walk / sit / peek / sleep, plus grab, fall, land, and react.

    `active` wanders. `stay` remains in idle or sit. `sleep` is a forced nap.
    One-shot clips (`land`, `react`, and extension clips with loop false) return
    to the previous posture. `land` always returns to idle.
    """

    def __init__(self, character, mode: str = "active", rng=None) -> None:
        self.character = character
        self.mode = mode if mode in ("active", "stay", "sleep") else "active"
        self.state = "sleep" if self.mode == "sleep" else "idle"
        self.previous_posture = "idle"
        facing = getattr(character, "facing_default", "right") or "right"
        self.facing = facing if facing in ("left", "right") else "right"
        self.frame_index = 0
        self.anim_time = 0.0
        self.state_time = 0.0
        self._awake_for = 0.0
        self.rng = rng or random.Random()
        self._hold_for = self._resolve_hold(self.state)
        self.chain_next: str | None = None
        self.crossfade: float | None = None

    def set_mode(self, mode: str) -> None:
        if mode not in ("active", "stay", "sleep"):
            return
        self.mode = mode
        if mode == "sleep":
            self.transition("sleep")
        elif self.state in ("walk", "peek"):
            self.transition("idle")

    def transition(self, new_state: str, remember: bool = True) -> None:
        if new_state == "hop":
            new_state = "fall"
        if new_state not in self.character.states:
            new_state = "idle"
        if remember and self.state in POSTURES:
            self.previous_posture = self.state
        if self.state == new_state and new_state not in ("react", "land"):
            self.state_time = 0.0
            self.anim_time = 0.0
            self.frame_index = 0
            self._hold_for = self._resolve_hold(new_state)
            return
        self.state = new_state
        self.frame_index = 0
        self.anim_time = 0.0
        self.state_time = 0.0
        self._hold_for = self._resolve_hold(new_state)
        spec = self.character.states.get(new_state)
        self.chain_next = getattr(spec, "chain_next", None) if spec is not None else None
        self.crossfade = getattr(spec, "crossfade", None) if spec is not None else None

    def on_grab(self) -> None:
        self.transition("grab")

    def on_release(self, did_drag: bool) -> None:
        if did_drag:
            self.transition("fall")
        else:
            self.on_click()

    def on_click(self) -> None:
        if self.state in POSTURES:
            self.previous_posture = self.state
        if "react" not in self.character.states:
            return
        self.transition("react", remember=False)

    def on_pet(self) -> None:
        self.on_click()

    def on_landed(self, impact_speed: float) -> None:
        if self.mode == "sleep":
            self.transition("sleep")
            return
        if impact_speed >= 120.0 and "land" in self.character.states:
            self.transition("land")
            return
        self.transition("idle")

    def on_lost_surface(self) -> None:
        if self.state not in ("grab", "fall", "land", "react"):
            self.transition("fall")

    def update(self, dt: float, signals: SurfaceSignals, process: str = "", title: str = "") -> Intent:
        self._awake_for += dt
        finished = self._advance_anim(dt)
        if self.state in ("grab", "fall"):
            return Intent()
        if finished:
            return Intent()
        if self.mode == "sleep" and self.state not in ("sleep", "grab", "fall", "land", "react"):
            self.transition("sleep")
            return Intent()
        spec = self.character.states.get(self.state)
        if spec is not None and not spec.loop:
            return Intent()
        if self.state == "sleep":
            if self.mode == "active" and signals.system_idle_s < 3.0 and self._awake_for >= WAKE_GRACE:
                self.transition("idle")
            return Intent()
        if self.mode == "active":
            matched = self._matched_trigger(process, title)
            if matched:
                matched_spec = self.character.states.get(matched)
                if matched_spec is not None and matched_spec.loop:
                    if self.state != matched and self.state in POSTURES:
                        self.transition(matched)
                    return Intent()
        if (
            self.mode == "active"
            and self.state in ("idle", "sit")
            and self._awake_for >= WAKE_GRACE
            and signals.system_idle_s >= SLEEP_AFTER_IDLE
        ):
            self.transition("sleep")
            return Intent()
        if self.state == "walk":
            if signals.at_left_edge and signals.at_right_edge:
                self.transition("idle")
                return Intent()
            if signals.at_left_edge and self.facing == "left":
                self.facing = "right"
            elif signals.at_right_edge and self.facing == "right":
                self.facing = "left"
        hold = self._hold_for if self._hold_for is not None else HOLD.get(self.state, DEFAULT_HOLD)
        if self.state_time < hold:
            return Intent()
        if self.state == "peek":
            self.transition("fall")
            return Intent(drop=True)
        choice = self._choose(signals)
        if choice == "hop" and self.mode == "active":
            sign = -1.0 if self.facing == "left" else 1.0
            self.transition("fall")
            return Intent(hop=True, hop_vx=sign * 110.0)
        if choice == "peek" and self.mode == "active":
            self.transition("peek")
            return Intent(start_peek=True)
        self.transition(choice)
        return Intent()

    def _advance_anim(self, dt: float) -> bool:
        spec = self.character.states.get(self.state)
        if spec is None:
            return False
        scale = getattr(spec, "time_scale", 1.0)
        try:
            scale = float(scale)
        except (TypeError, ValueError):
            scale = 1.0
        if scale == 0.0:
            scale = 1.0
        self.anim_time += dt * abs(scale)
        self.state_time += dt
        frames = max(1, int(spec.frames))
        fps = float(spec.fps) if spec.fps else 1.0
        if fps <= 0:
            fps = 1.0
        ping_pong = bool(getattr(spec, "ping_pong", False))
        duration = frames / fps
        if ping_pong and duration > 0:
            cycle = duration * 2.0
            wrapped = self.anim_time % cycle
            sample = wrapped if wrapped <= duration else cycle - wrapped
            index = int(sample * fps)
            if spec.loop:
                self.frame_index = min(frames - 1, max(0, index))
                return False
        index = int(self.anim_time * fps)
        if spec.loop:
            self.frame_index = index % frames
            return False
        if index >= frames:
            self.frame_index = frames - 1
            self._finish_oneshot()
            return True
        self.frame_index = index
        return False

    def _finish_oneshot(self) -> None:
        if self.mode == "sleep":
            self.transition("sleep", remember=False)
            return
        chain = getattr(self.character.states.get(self.state), "chain_next", None) or self.chain_next
        if isinstance(chain, str) and chain in self.character.states:
            self.transition(chain, remember=False)
            return
        if self.state == "react":
            target = self.previous_posture if self.previous_posture in self.character.states else "idle"
            self.transition(target, remember=False)
            return
        self.transition("idle", remember=False)

    def _resolve_hold(self, state: str) -> float:
        spec = self.character.states.get(state)
        hold = getattr(spec, "hold_seconds", None) if spec is not None else None
        if isinstance(hold, (list, tuple)) and len(hold) >= 2:
            try:
                lo = float(hold[0])
                hi = float(hold[1])
            except (TypeError, ValueError):
                lo = hi = None  # type: ignore[assignment]
            if lo is not None and hi is not None:
                if hi < lo:
                    lo, hi = hi, lo
                if hi <= lo:
                    return max(0.0, lo)
                return lo + (hi - lo) * float(self.rng.random())
        if hold is not None:
            try:
                return max(0.0, float(hold))
            except (TypeError, ValueError):
                pass
        return float(HOLD.get(state, DEFAULT_HOLD))

    def _matched_trigger(self, process: str, title: str) -> str | None:
        matcher = getattr(self.character, "match_app_trigger", None)
        if not callable(matcher):
            return None
        try:
            state = matcher(process, title)
        except TypeError:
            return None
        if not state:
            return None
        return str(state)

    def _choose(self, signals: SurfaceSignals) -> str:
        return _weighted(self._options(signals), self.rng)

    def _options(self, signals: SurfaceSignals) -> list[tuple[str, float]]:
        if self.mode != "active":
            options = [("idle", 1.0)]
            if signals.surface_kind == "window" and "sit" in self.character.states:
                options.append(("sit", 1.0))
            return options
        extra = getattr(self.character, "idle_weights", None) or {}
        if extra:
            weights: dict[str, float] = {}
            for key, value in extra.items():
                try:
                    weights[str(key)] = float(value)
                except (TypeError, ValueError):
                    continue
        else:
            weights = {"idle": 4.0, "walk": 3.0, "sit": 2.0, "peek": 1.0}
        options: list[tuple[str, float]] = []
        for name, weight in weights.items():
            if weight <= 0 or name not in self.character.states:
                continue
            if name in ("grab", "fall", "land", "react"):
                continue
            if name == "walk" and not signals.on_surface:
                continue
            if name == "sit" and signals.surface_kind != "window":
                continue
            if name == "peek" and not signals.peek_available:
                continue
            options.append((name, weight))
        if signals.can_hop and "fall" in self.character.states:
            options.append(("hop", 0.8))
        if not options:
            options.append(("idle", 1.0))
        return options


def _weighted(options: list[tuple[str, float]], rng) -> str:
    total = sum(weight for _name, weight in options)
    if total <= 0:
        return options[0][0]
    roll = float(rng.random()) * total
    running = 0.0
    for name, weight in options:
        running += weight
        if roll < running:
            return name
    return options[-1][0]
