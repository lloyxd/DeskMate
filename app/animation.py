"""Reusable fluid animation engine for 2D layered desktop companions.

Clip playback follows the same ideas as ``<model-viewer>``: a named clip,
floating-point ``current_time``, ``time_scale`` (including reverse), pause,
autoplay, play-once repetitions, and crossfades. On top of any sprite clip,
weighted procedural layers add breathing, sway, walk bounce, momentum tilt,
grab pendulum, landing squash, float drift, hop squash, and jitter.

The engine is character-agnostic. Packs may select a preset and override
layer weights through ``extensions.animation``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image

from app.character_loader import premultiply_bgra
from app.physics import anchor_mode_for, anchor_point

DEFAULT_CROSSFADE = 0.22
IDENTITY_EPS_POS = 0.18
IDENTITY_EPS_SCALE = 0.012
IDENTITY_EPS_ANGLE = 0.25
LAYER_NAMES = (
    "breathe",
    "idle_sway",
    "walk_bounce",
    "momentum_tilt",
    "grab_pendulum",
    "land_squash",
    "float_drift",
    "hop_squash",
    "jitter",
)
PRESET_NAMES = ("default", "heavy_plush", "energetic_waddle", "darting_hop", "soot_scurry", "curious_cel")


def smoothstep(t: float) -> float:
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else float(t)
    return t * t * (3.0 - 2.0 * t)


def _clamp(value: float, lo: float, hi: float) -> float:
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def _finite(value: object, default: float = 0.0) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if number != number:
        return default
    return number


@dataclass
class Transform:
    dx: float = 0.0
    dy: float = 0.0
    sx: float = 1.0
    sy: float = 1.0
    angle_deg: float = 0.0

    def is_identity(self) -> bool:
        return (
            abs(self.dx) <= IDENTITY_EPS_POS
            and abs(self.dy) <= IDENTITY_EPS_POS
            and abs(self.sx - 1.0) <= IDENTITY_EPS_SCALE
            and abs(self.sy - 1.0) <= IDENTITY_EPS_SCALE
            and abs(self.angle_deg) <= IDENTITY_EPS_ANGLE
        )

    def scaled(self, weight: float) -> Transform:
        w = float(weight)
        return Transform(
            dx=self.dx * w,
            dy=self.dy * w,
            sx=1.0 + (self.sx - 1.0) * w,
            sy=1.0 + (self.sy - 1.0) * w,
            angle_deg=self.angle_deg * w,
        )

    def compose(self, other: Transform) -> Transform:
        return Transform(
            dx=self.dx + other.dx,
            dy=self.dy + other.dy,
            sx=self.sx * other.sx,
            sy=self.sy * other.sy,
            angle_deg=self.angle_deg + other.angle_deg,
        )


@dataclass
class MotionContext:
    dt: float = 0.0
    time: float = 0.0
    state: str = "idle"
    facing: str = "right"
    vx: float = 0.0
    vy: float = 0.0
    ax: float = 0.0
    ay: float = 0.0
    grabbed: bool = False
    impact_speed: float = 0.0
    just_landed: bool = False
    walk_phase: float = 0.0
    pixel_size: tuple[int, int] = (32, 32)
    scale: float = 1.0


@dataclass
class LayerRuntime:
    name: str
    weight: float = 1.0
    target_weight: float = 1.0
    phase: float = 0.0
    value: float = 0.0
    velocity: float = 0.0
    extra: float = 0.0


@dataclass
class Preset:
    name: str
    layers: dict[str, float]
    breathe_amp: float = 0.035
    breathe_hz: float = 0.38
    sway_amp: float = 1.6
    sway_hz: float = 0.22
    walk_bob: float = 2.4
    walk_lean: float = 4.0
    tilt_gain: float = 0.018
    tilt_stiffness: float = 42.0
    tilt_damping: float = 8.5
    pendulum_gain: float = 0.045
    pendulum_damping: float = 3.4
    land_gain: float = 0.00055
    land_stiffness: float = 58.0
    land_damping: float = 9.0
    float_amp: float = 2.2
    float_hz: float = 0.55
    hop_amp: float = 0.07
    hop_hz: float = 3.4
    jitter_amp: float = 0.55
    jitter_hz: float = 18.0
    crossfade_duration: float = DEFAULT_CROSSFADE


def _preset_layers(**weights: float) -> dict[str, float]:
    layers = {name: 0.0 for name in LAYER_NAMES}
    layers.update(weights)
    return layers


PRESETS: dict[str, Preset] = {
    "default": Preset(
        name="default",
        layers=_preset_layers(
            breathe=1.0,
            idle_sway=0.85,
            walk_bounce=1.0,
            momentum_tilt=1.0,
            grab_pendulum=1.0,
            land_squash=1.0,
            float_drift=0.35,
            hop_squash=0.15,
            jitter=0.0,
        ),
    ),
    "curious_cel": Preset(
        name="curious_cel",
        layers=_preset_layers(
            breathe=0.45,
            idle_sway=0.55,
            walk_bounce=0.30,
            momentum_tilt=0.35,
            grab_pendulum=0.90,
            land_squash=0.72,
            float_drift=0.95,
            hop_squash=0.55,
            jitter=0.0,
        ),
        breathe_amp=0.024,
        breathe_hz=0.34,
        sway_amp=1.8,
        sway_hz=0.28,
        walk_bob=1.4,
        walk_lean=2.8,
        tilt_gain=0.015,
        tilt_stiffness=38.0,
        tilt_damping=8.8,
        pendulum_gain=0.038,
        pendulum_damping=3.6,
        land_gain=0.00058,
        land_stiffness=48.0,
        land_damping=8.2,
        float_amp=3.2,
        float_hz=0.50,
        hop_amp=0.06,
        hop_hz=3.0,
        crossfade_duration=0.08,
    ),
    "heavy_plush": Preset(
        name="heavy_plush",
        layers=_preset_layers(
            breathe=1.15,
            idle_sway=0.7,
            walk_bounce=0.85,
            momentum_tilt=0.75,
            grab_pendulum=0.8,
            land_squash=1.25,
            float_drift=0.9,
            hop_squash=0.2,
            jitter=0.0,
        ),
        breathe_amp=0.055,
        breathe_hz=0.26,
        sway_amp=1.3,
        sway_hz=0.16,
        walk_bob=2.0,
        walk_lean=3.2,
        tilt_gain=0.014,
        tilt_stiffness=28.0,
        tilt_damping=9.5,
        pendulum_gain=0.032,
        pendulum_damping=4.2,
        land_gain=0.00072,
        land_stiffness=36.0,
        land_damping=7.2,
        float_amp=3.0,
        float_hz=0.38,
        hop_amp=0.05,
        hop_hz=2.4,
        crossfade_duration=0.28,
    ),
    "energetic_waddle": Preset(
        name="energetic_waddle",
        layers=_preset_layers(
            breathe=0.9,
            idle_sway=1.0,
            walk_bounce=1.2,
            momentum_tilt=1.15,
            grab_pendulum=1.05,
            land_squash=1.05,
            float_drift=0.4,
            hop_squash=0.55,
            jitter=0.1,
        ),
        breathe_amp=0.04,
        breathe_hz=0.48,
        sway_amp=2.0,
        sway_hz=0.3,
        walk_bob=3.2,
        walk_lean=5.5,
        tilt_gain=0.022,
        tilt_stiffness=50.0,
        tilt_damping=7.4,
        land_gain=0.0006,
        hop_amp=0.09,
        hop_hz=3.8,
        jitter_amp=0.35,
        crossfade_duration=0.18,
    ),
    "darting_hop": Preset(
        name="darting_hop",
        layers=_preset_layers(
            breathe=0.7,
            idle_sway=1.1,
            walk_bounce=0.7,
            momentum_tilt=1.2,
            grab_pendulum=1.1,
            land_squash=0.95,
            float_drift=0.45,
            hop_squash=1.15,
            jitter=0.2,
        ),
        breathe_amp=0.028,
        breathe_hz=0.62,
        sway_amp=1.8,
        sway_hz=0.42,
        walk_bob=2.6,
        walk_lean=4.8,
        tilt_gain=0.024,
        tilt_stiffness=64.0,
        tilt_damping=7.0,
        hop_amp=0.11,
        hop_hz=4.6,
        jitter_amp=0.4,
        jitter_hz=20.0,
        crossfade_duration=0.16,
    ),
    "soot_scurry": Preset(
        name="soot_scurry",
        layers=_preset_layers(
            breathe=0.55,
            idle_sway=0.6,
            walk_bounce=0.5,
            momentum_tilt=1.25,
            grab_pendulum=1.15,
            land_squash=0.9,
            float_drift=1.0,
            hop_squash=1.25,
            jitter=1.0,
        ),
        breathe_amp=0.03,
        breathe_hz=0.8,
        sway_amp=1.4,
        sway_hz=0.5,
        walk_bob=2.2,
        walk_lean=3.6,
        tilt_gain=0.026,
        tilt_stiffness=70.0,
        tilt_damping=6.4,
        float_amp=2.8,
        float_hz=0.9,
        hop_amp=0.13,
        hop_hz=5.2,
        jitter_amp=0.85,
        jitter_hz=22.0,
        crossfade_duration=0.14,
    ),
}


def resolve_preset(name: str | None) -> Preset:
    key = str(name or "default").strip().lower() or "default"
    return PRESETS.get(key, PRESETS["default"])


def state_layer_mask(state: str) -> dict[str, float]:
    """Which base layers are meaningful in a given clip."""
    mask = {name: 0.0 for name in LAYER_NAMES}
    if state in ("idle", "sit", "sleep", "peek"):
        mask["breathe"] = 1.0
        mask["idle_sway"] = 1.0 if state != "sleep" else 0.45
        mask["float_drift"] = 0.0
    elif state == "walk":
        mask["breathe"] = 0.35
        mask["walk_bounce"] = 1.0
        mask["momentum_tilt"] = 1.0
        mask["hop_squash"] = 0.55
    elif state == "grab":
        mask["grab_pendulum"] = 1.0
        mask["breathe"] = 0.25
    elif state == "fall":
        mask["float_drift"] = 1.0
        mask["momentum_tilt"] = 0.7
        mask["breathe"] = 0.2
    elif state == "land":
        mask["land_squash"] = 1.0
        mask["breathe"] = 0.2
    elif state == "react":
        mask["jitter"] = 0.65
        mask["hop_squash"] = 0.4
        mask["breathe"] = 0.3
    else:
        mask["breathe"] = 0.8
        mask["idle_sway"] = 0.6
        mask["momentum_tilt"] = 0.5
    return mask


class AnimationController:
    """Clip player plus additive procedural motion for one companion."""

    def __init__(self, character, preset: str | None = None) -> None:
        self.character = character
        self.animation_name = "idle"
        self.current_time = 0.0
        self.paused = False
        self.autoplay = True
        self.time_scale = 1.0
        self.base_time_scale = 1.0
        self.ping_pong = False
        self.repetitions: float | None = None
        self._plays_left: float | None = None
        self._on_finished: Callable[[str], None] | None = None
        self._finished = False
        self._direction = 1.0
        self.crossfade_duration = DEFAULT_CROSSFADE
        self._active_crossfade_duration = DEFAULT_CROSSFADE
        self._crossfade_t = 1.0
        self._crossfade_from: Image.Image | None = None
        self._crossfade_from_origin: tuple[float, float] | None = None
        self._crossfade_from_facing = "right"
        self._crossfade_from_state = "idle"
        self._last_origin: tuple[float, float] | None = None
        self.facing = getattr(character, "facing_default", "right") or "right"
        self.layers: dict[str, LayerRuntime] = {}
        self.appended: dict[str, float] = {}
        self._clock = 0.0
        self._prev_vx = 0.0
        self._prev_vy = 0.0
        self._grab_angle = 0.0
        self._grab_omega = 0.0
        self._land_sy = 1.0
        self._land_vy = 0.0
        self._tilt = 0.0
        self._tilt_v = 0.0
        self._last_blob: bytes | None = None
        self._last_key: tuple | None = None
        self.preset = resolve_preset(preset or _character_preset(character))
        self.crossfade_duration = _character_crossfade(character, self.preset.crossfade_duration)
        self._layer_overrides = _character_layers(character)
        self._state_overrides = _character_state_overrides(character)
        self._install_layers()
        self.set_clip(self._default_clip(), restart=True)

    def adopt(self, character) -> None:
        self.character = character
        self.preset = resolve_preset(_character_preset(character))
        self.crossfade_duration = _character_crossfade(character, self.preset.crossfade_duration)
        self._layer_overrides = _character_layers(character)
        self._state_overrides = _character_state_overrides(character)
        self._install_layers()
        clip = self.animation_name if self.animation_name in getattr(character, "states", {}) else self._default_clip()
        self.set_clip(clip, restart=False)
        self._last_blob = None
        self._last_key = None

    def play(
        self,
        name: str,
        repetitions: float | None = 1,
        on_finished: Callable[[str], None] | None = None,
        time_scale: float | None = None,
    ) -> None:
        if time_scale is not None:
            self.time_scale = float(time_scale)
            self.base_time_scale = float(time_scale)
        self.set_clip(name, restart=True)
        if time_scale is not None:
            self.time_scale = float(time_scale)
            self.base_time_scale = float(time_scale)
            self._direction = 1.0 if self.time_scale >= 0.0 else -1.0
            duration = self.duration()
            if self.time_scale < 0.0 and duration > 0.0:
                self.current_time = duration
            elif self.time_scale >= 0.0:
                self.current_time = 0.0
        self.repetitions = None if repetitions is None else max(0.0, float(repetitions))
        self._plays_left = self.repetitions
        self._on_finished = on_finished
        self._finished = False
        self.paused = False

    def set_clip(self, name: str, restart: bool = True) -> None:
        states = getattr(self.character, "states", {}) or {}
        if name not in states:
            name = "idle" if "idle" in states else next(iter(states), name)
        spec = states.get(name)
        changed = name != self.animation_name
        self.animation_name = name
        meta = self._state_meta(name, spec)
        self.ping_pong = bool(meta.get("ping_pong", False))
        clip_scale = meta.get("time_scale", 1.0)
        self.base_time_scale = _finite(clip_scale, 1.0)
        if self.base_time_scale == 0.0:
            self.base_time_scale = 1.0
        self.time_scale = self.base_time_scale
        self._direction = 1.0 if self.time_scale >= 0.0 else -1.0
        if restart or changed:
            duration = self.duration()
            if self.time_scale < 0.0 and duration > 0.0:
                self.current_time = duration
            else:
                self.current_time = 0.0
            self._finished = False
        self._apply_state_layer_weights(name, meta)

    def append_animation(self, name: str, weight: float = 1.0) -> None:
        key = str(name)
        self.appended[key] = float(weight)
        layer = self.layers.get(key)
        if layer is None:
            layer = LayerRuntime(name=key, weight=float(weight), target_weight=float(weight))
            self.layers[key] = layer
        else:
            layer.target_weight = float(weight)

    def set_layer_weight(self, name: str, weight: float) -> None:
        key = str(name)
        layer = self.layers.get(key)
        if layer is None:
            self.append_animation(key, weight)
            return
        layer.target_weight = float(weight)
        if key in self.appended:
            self.appended[key] = float(weight)

    def duration(self) -> float:
        spec = self._spec()
        if spec is None:
            return 0.0
        frames = max(1, int(getattr(spec, "frames", 1) or 1))
        fps = float(getattr(spec, "fps", 1.0) or 1.0)
        if fps <= 0.0:
            fps = 1.0
        return frames / fps

    def frame_index(self) -> int:
        spec = self._spec()
        if spec is None:
            return 0
        frames = max(1, int(getattr(spec, "frames", 1) or 1))
        fps = float(getattr(spec, "fps", 1.0) or 1.0)
        if fps <= 0.0:
            fps = 1.0
        duration = frames / fps
        t = self.current_time
        if duration > 0.0:
            if self.ping_pong:
                cycle = duration * 2.0
                wrapped = t % cycle if cycle > 0.0 else 0.0
                if wrapped > duration:
                    wrapped = cycle - wrapped
                t = wrapped
            elif bool(getattr(spec, "loop", True)) or (self._plays_left is not None and self._plays_left > 1):
                t = t % duration if duration > 0.0 else 0.0
            else:
                t = _clamp(t, 0.0, max(0.0, duration - 1e-6))
        index = int(t * fps)
        if index < 0:
            index = 0
        if index >= frames:
            index = frames - 1
        return index

    def begin_crossfade(
        self,
        outgoing: Image.Image | None,
        origin: tuple[float, float] | None,
        facing: str,
        state: str,
        duration: float | None = None,
    ) -> None:
        fade = self.crossfade_duration if duration is None else max(0.0, float(duration))
        meta = self._state_meta(self.animation_name, self._spec())
        if meta.get("crossfade") is not None:
            fade = max(0.0, _finite(meta.get("crossfade"), fade))
        if fade <= 0.0 or outgoing is None:
            self._crossfade_t = 1.0
            self._crossfade_from = None
            self._crossfade_from_origin = None
            return
        self._active_crossfade_duration = fade
        self._crossfade_t = 0.0
        self._crossfade_from = outgoing
        self._crossfade_from_origin = origin
        self._crossfade_from_facing = facing
        self._crossfade_from_state = state

    def sync_from_behavior(self, state: str, facing: str, origin: tuple[float, float] | None = None) -> None:
        self.facing = facing if facing in ("left", "right") else self.facing
        if state == self.animation_name:
            return
        outgoing = self._sample_rgba(self.animation_name, self.frame_index(), self.facing)
        previous_origin = origin if origin is not None else self._last_origin
        previous_facing = self.facing
        previous_state = self.animation_name
        self.set_clip(state, restart=True)
        self.facing = facing if facing in ("left", "right") else self.facing
        self.begin_crossfade(outgoing, previous_origin, previous_facing, previous_state)

    def update(self, dt: float, context: MotionContext | None = None) -> bool:
        """Advance clip time and procedural layers. True when a play-once clip finished."""
        dt = max(0.0, float(dt))
        ctx = context or MotionContext(dt=dt, state=self.animation_name, facing=self.facing)
        ctx.dt = dt
        self._clock += dt
        ctx.time = self._clock
        if ctx.state and ctx.state != self.animation_name and self.autoplay:
            self.sync_from_behavior(ctx.state, ctx.facing)
        if ctx.facing in ("left", "right"):
            self.facing = ctx.facing
        self._update_velocity_scale(ctx)
        finished_now = False
        if not self.paused and self.autoplay:
            finished_now = self._advance_time(dt)
        self._advance_crossfade(dt)
        self._advance_layers(dt, ctx)
        if ctx.just_landed:
            self.impulse_land(ctx.impact_speed)
        self._prev_vx = ctx.vx
        self._prev_vy = ctx.vy
        return finished_now

    def impulse_land(self, impact_speed: float) -> None:
        speed = max(0.0, float(impact_speed))
        gain = self.preset.land_gain
        squash = _clamp(speed * gain, 0.0, 0.28)
        self._land_sy = 1.0 - squash
        self._land_vy = -squash * 8.0

    def render(
        self,
        facing: str | None = None,
        origin: tuple[float, float] | None = None,
    ) -> tuple[bytes, int, int, float, float]:
        """Return premultiplied BGRA, size, and (possibly blended) window origin."""
        facing = facing if facing in ("left", "right") else self.facing
        width, height = self.character.pixel_size
        transform = self.composed_transform()
        fading = self._crossfade_from is not None and self._crossfade_t < 1.0
        index = self.frame_index()
        blended_origin = self.blended_origin(origin)
        key = (
            self.animation_name,
            index,
            facing,
            round(transform.dx, 3),
            round(transform.dy, 3),
            round(transform.sx, 4),
            round(transform.sy, 4),
            round(transform.angle_deg, 3),
            round(self._crossfade_t, 3) if fading else 1.0,
            id(self._crossfade_from) if fading else 0,
        )
        if (
            not fading
            and transform.is_identity()
            and hasattr(self.character, "bgra_frame")
        ):
            blob, width, height = self.character.bgra_frame(self.animation_name, index, facing)
            self._last_blob = blob
            self._last_key = key
            self._last_origin = blended_origin
            return blob, width, height, blended_origin[0], blended_origin[1]
        if self._last_key == key and self._last_blob is not None:
            ox, oy = blended_origin
            return self._last_blob, width, height, ox, oy
        image = self._sample_rgba(self.animation_name, index, facing)
        if fading and self._crossfade_from is not None:
            incoming = image
            outgoing = self._crossfade_from
            if outgoing.size != incoming.size:
                outgoing = outgoing.resize(incoming.size, Image.Resampling.BILINEAR)
            image = Image.blend(outgoing, incoming, smoothstep(self._crossfade_t))
        if not transform.is_identity():
            image = apply_transform(image, transform, self._pivot_px(facing))
        blob = premultiply_bgra(image)
        self._last_blob = blob
        self._last_key = key
        self._last_origin = blended_origin
        return blob, width, height, blended_origin[0], blended_origin[1]

    def composed_transform(self) -> Transform:
        result = Transform()
        for name, layer in self.layers.items():
            weight = layer.weight
            if abs(weight) <= 1e-4:
                continue
            sample = self._sample_layer(name, layer)
            result = result.compose(sample.scaled(weight))
        if self.animation_name not in ("fall", "grab") and result.dy > 0.0:
            result = Transform(
                dx=result.dx,
                dy=0.0,
                sx=result.sx,
                sy=result.sy,
                angle_deg=result.angle_deg,
            )
        return _clamp_transform(result, self.character.pixel_size)

    def blended_origin(self, origin: tuple[float, float] | None) -> tuple[float, float]:
        if origin is None:
            origin = self._last_origin or (0.0, 0.0)
        if self._crossfade_from_origin is None or self._crossfade_t >= 1.0:
            return (float(origin[0]), float(origin[1]))
        t = smoothstep(self._crossfade_t)
        ox = self._crossfade_from_origin[0] + (origin[0] - self._crossfade_from_origin[0]) * t
        oy = self._crossfade_from_origin[1] + (origin[1] - self._crossfade_from_origin[1]) * t
        return (ox, oy)

    def snapshot_rgba(self, facing: str | None = None) -> Image.Image:
        facing = facing if facing in ("left", "right") else self.facing
        image = self._sample_rgba(self.animation_name, self.frame_index(), facing)
        transform = self.composed_transform()
        if not transform.is_identity():
            image = apply_transform(image, transform, self._pivot_px(facing))
        return image

    def _default_clip(self) -> str:
        states = getattr(self.character, "states", {}) or {}
        if "idle" in states:
            return "idle"
        return next(iter(states), "idle")

    def _spec(self):
        states = getattr(self.character, "states", {}) or {}
        return states.get(self.animation_name) or states.get("idle")

    def _state_meta(self, name: str, spec) -> dict:
        meta: dict = {}
        if spec is not None:
            for key in (
                "time_scale",
                "ping_pong",
                "crossfade",
                "chain_next",
                "hold_seconds",
                "velocity_scale",
                "layer_weights",
            ):
                if hasattr(spec, key):
                    value = getattr(spec, key)
                    if value is not None and value != {} and value is not False:
                        meta[key] = value
                    elif key in ("ping_pong",) and value:
                        meta[key] = value
        override = self._state_overrides.get(name)
        if isinstance(override, dict):
            meta.update(override)
        return meta

    def _install_layers(self) -> None:
        existing = self.layers
        self.layers = {}
        for name in LAYER_NAMES:
            previous = existing.get(name)
            weight = float(self.preset.layers.get(name, 0.0))
            if name in self._layer_overrides:
                weight = float(self._layer_overrides[name])
            runtime = previous or LayerRuntime(name=name)
            runtime.weight = weight
            runtime.target_weight = weight
            self.layers[name] = runtime
        for name, weight in self.appended.items():
            self.append_animation(name, weight)

    def _apply_state_layer_weights(self, state: str, meta: dict) -> None:
        mask = state_layer_mask(state)
        overrides = meta.get("layer_weights") if isinstance(meta.get("layer_weights"), dict) else {}
        for name in LAYER_NAMES:
            base = float(self.preset.layers.get(name, 0.0))
            if name in self._layer_overrides:
                base = float(self._layer_overrides[name])
            weight = base * float(mask.get(name, 0.0))
            if name in overrides:
                weight = _finite(overrides[name], weight)
            if name in self.appended:
                weight = float(self.appended[name])
            layer = self.layers.get(name)
            if layer is not None:
                layer.target_weight = weight

    def _advance_time(self, dt: float) -> bool:
        spec = self._spec()
        if spec is None:
            return False
        duration = self.duration()
        scale = float(self.time_scale)
        self.current_time += dt * scale
        looping = bool(getattr(spec, "loop", True)) and self._plays_left is None
        finished = False
        if duration <= 0.0:
            return False
        if self.ping_pong:
            if self.current_time >= duration:
                overflow = self.current_time - duration
                self.current_time = duration - overflow
                self.time_scale = -abs(scale) if scale != 0.0 else -abs(self.base_time_scale)
                self._direction = -1.0
            elif self.current_time <= 0.0:
                overflow = -self.current_time
                self.current_time = overflow
                self.time_scale = abs(scale) if scale != 0.0 else abs(self.base_time_scale)
                self._direction = 1.0
            if self._plays_left is not None:
                # A ping-pong cycle is a forward+back pair counted as one repetition.
                pass
            return False
        if scale >= 0.0:
            if looping:
                if duration > 0.0:
                    self.current_time %= duration
                return False
            if self.current_time >= duration:
                finished = self._complete_play(duration, forward=True)
        else:
            if looping:
                if duration > 0.0:
                    self.current_time %= duration
                return False
            if self.current_time <= 0.0:
                finished = self._complete_play(duration, forward=False)
        return finished

    def _complete_play(self, duration: float, forward: bool) -> bool:
        if self._plays_left is None:
            self.current_time = duration - 1e-6 if forward else 0.0
            if not self._finished:
                self._finished = True
                self._emit_finished()
                return True
            return False
        self._plays_left -= 1.0
        if self._plays_left > 1e-6:
            self.current_time = 0.0 if forward else duration
            return False
        self.current_time = duration - 1e-6 if forward else 0.0
        self._plays_left = 0.0
        self._finished = True
        self._emit_finished()
        return True

    def _emit_finished(self) -> None:
        callback = self._on_finished
        if callback is not None:
            callback(self.animation_name)

    def _advance_crossfade(self, dt: float) -> None:
        if self._crossfade_from is None:
            self._crossfade_t = 1.0
            return
        duration = max(1e-4, float(self._active_crossfade_duration))
        self._crossfade_t = min(1.0, self._crossfade_t + dt / duration)
        if self._crossfade_t >= 1.0:
            self._crossfade_from = None
            self._crossfade_from_origin = None

    def _advance_layers(self, dt: float, ctx: MotionContext) -> None:
        follow = 1.0 - math.exp(-dt * 10.0) if dt > 0.0 else 1.0
        for layer in self.layers.values():
            layer.weight += (layer.target_weight - layer.weight) * follow
            layer.phase += dt
        self._step_springs(dt, ctx)

    def _step_springs(self, dt: float, ctx: MotionContext) -> None:
        preset = self.preset
        # Screen +Y is down, so +angle_deg rotates clockwise (lean right) and -angle_deg leans left.
        target_tilt = _clamp(ctx.vx * preset.tilt_gain + ctx.ax * preset.tilt_gain * 0.04, -14.0, 14.0)
        acc = (target_tilt - self._tilt) * preset.tilt_stiffness - self._tilt_v * preset.tilt_damping
        self._tilt_v += acc * dt
        self._tilt += self._tilt_v * dt
        if ctx.grabbed:
            drive = _clamp(ctx.vx * preset.pendulum_gain + ctx.ax * 0.002, -28.0, 28.0)
            omega_acc = (drive - self._grab_angle) * 18.0 - self._grab_omega * preset.pendulum_damping
            self._grab_omega += omega_acc * dt
            self._grab_angle += self._grab_omega * dt
            self._grab_angle = _clamp(self._grab_angle, -32.0, 32.0)
        else:
            omega_acc = (0.0 - self._grab_angle) * 22.0 - self._grab_omega * (preset.pendulum_damping + 1.5)
            self._grab_omega += omega_acc * dt
            self._grab_angle += self._grab_omega * dt
        rest_error = 1.0 - self._land_sy
        land_acc = rest_error * preset.land_stiffness - self._land_vy * preset.land_damping
        self._land_vy += land_acc * dt
        self._land_sy += self._land_vy * dt
        self._land_sy = _clamp(self._land_sy, 0.62, 1.28)

    def _update_velocity_scale(self, ctx: MotionContext) -> None:
        spec = self._spec()
        meta = self._state_meta(self.animation_name, spec)
        velocity_scale = meta.get("velocity_scale")
        base = float(self.base_time_scale)
        sign = -1.0 if self.time_scale < 0.0 and not self.ping_pong else (1.0 if self._direction >= 0.0 else -1.0)
        if self.ping_pong:
            sign = 1.0 if self.time_scale >= 0.0 else -1.0
        coupled = abs(base)
        state = ctx.state or self.animation_name
        if velocity_scale is None:
            if state == "walk":
                velocity_scale = 1.0
            elif state == "fall":
                velocity_scale = 0.65
            elif state == "grab":
                velocity_scale = 0.85
            else:
                velocity_scale = 0.0
        amount = _finite(velocity_scale, 0.0)
        if amount > 0.0:
            if state == "walk":
                speed = abs(ctx.vx)
                coupled = abs(base) * _clamp(0.45 + amount * (speed / 58.0), 0.45, 1.85)
            elif state == "fall":
                speed = abs(ctx.vy)
                coupled = abs(base) * _clamp(0.55 + amount * (speed / 420.0), 0.55, 1.9)
            elif state == "grab":
                speed = math.hypot(ctx.vx, ctx.vy)
                coupled = abs(base) * _clamp(0.7 + amount * (speed / 380.0), 0.7, 2.2)
            else:
                speed = math.hypot(ctx.vx, ctx.vy)
                coupled = abs(base) * _clamp(1.0 + amount * (speed / 200.0) * 0.25, 0.5, 2.0)
        if not self.ping_pong:
            self.time_scale = math.copysign(coupled, base if base != 0.0 else 1.0)
        else:
            self.time_scale = math.copysign(coupled, self.time_scale if self.time_scale != 0.0 else 1.0)

    def _sample_layer(self, name: str, layer: LayerRuntime) -> Transform:
        preset = self.preset
        t = self._clock
        facing = -1.0 if self.facing == "left" else 1.0
        if name == "breathe":
            sy = 1.0 + preset.breathe_amp * math.sin(t * preset.breathe_hz * math.tau)
            sy = max(0.75, sy)
            sx = 1.0 / math.sqrt(sy)
            return Transform(sx=sx, sy=sy)
        if name == "idle_sway":
            wave = math.sin(t * preset.sway_hz * math.tau)
            wave2 = math.sin(t * preset.sway_hz * 0.53 * math.tau + 1.2)
            return Transform(dx=preset.sway_amp * 0.35 * wave2, angle_deg=preset.sway_amp * wave)
        if name == "walk_bounce":
            phase = self.current_time * math.tau * 2.0
            bob = abs(math.sin(phase)) * preset.walk_bob
            lean = math.sin(phase) * preset.walk_lean * facing
            return Transform(dy=-bob, angle_deg=lean, sy=1.0 + 0.02 * math.sin(phase * 2.0), sx=1.0 - 0.015 * math.sin(phase * 2.0))
        if name == "momentum_tilt":
            return Transform(angle_deg=self._tilt, dx=self._tilt * 0.08)
        if name == "grab_pendulum":
            return Transform(angle_deg=self._grab_angle, dx=self._grab_angle * 0.12)
        if name == "land_squash":
            sy = self._land_sy
            sx = 1.0 / math.sqrt(max(0.2, sy))
            return Transform(sx=sx, sy=sy)
        if name == "float_drift":
            wave = math.sin(t * preset.float_hz * math.tau)
            wave2 = math.sin(t * preset.float_hz * 0.7 * math.tau + 0.8)
            return Transform(dx=preset.float_amp * 0.45 * wave2, dy=preset.float_amp * wave, angle_deg=preset.sway_amp * 0.45 * wave2)
        if name == "hop_squash":
            phase = t * preset.hop_hz * math.tau
            hop = abs(math.sin(phase))
            sy = 1.0 - preset.hop_amp * (1.0 - hop) + preset.hop_amp * 0.35 * hop
            sx = 1.0 / math.sqrt(max(0.2, sy))
            return Transform(dy=-hop * preset.walk_bob * 0.85, sx=sx, sy=sy)
        if name == "jitter":
            jx = math.sin(t * preset.jitter_hz * math.tau) * preset.jitter_amp
            jy = math.cos(t * preset.jitter_hz * 1.17 * math.tau) * preset.jitter_amp * 0.6
            ja = math.sin(t * preset.jitter_hz * 0.9 * math.tau) * preset.jitter_amp * 0.8
            return Transform(dx=jx, dy=jy, angle_deg=ja)
        # Unknown appended layer: treat as a gentle extra sway so append_animation always does something.
        wave = math.sin(layer.phase * 2.2)
        return Transform(dx=wave * 0.8, angle_deg=wave * 1.4)

    def _sample_rgba(self, state: str, index: int, facing: str) -> Image.Image:
        helper = getattr(self.character, "rgba_frame", None)
        if callable(helper):
            return helper(state, index, facing)
        anim = self.character.states.get(state) or self.character.states.get("idle")
        frames = anim.images_left if facing == "left" else anim.images_right
        if not frames:
            frames = anim.images_right
        return frames[int(index) % len(frames)]

    def _pivot_px(self, facing: str) -> tuple[float, float]:
        mode = anchor_mode_for(self.animation_name)
        ax, ay = anchor_point(
            mode,
            facing,
            self.character.frame_size,
            self.character.anchors,
        )
        scale = float(getattr(self.character, "scale", 1.0) or 1.0)
        return ax * scale, ay * scale


def apply_transform(image: Image.Image, transform: Transform, pivot: tuple[float, float]) -> Image.Image:
    """Affine-transform an RGBA frame around ``pivot``, keeping the original size."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    clamped = _clamp_transform(transform, (width, height))
    if clamped.is_identity():
        return rgba
    inverse = _inverse_affine(clamped, pivot)
    return rgba.transform(
        (width, height),
        Image.Transform.AFFINE,
        inverse,
        resample=Image.Resampling.BILINEAR,
        fillcolor=(0, 0, 0, 0),
    )


def _inverse_affine(transform: Transform, pivot: tuple[float, float]) -> tuple[float, float, float, float, float, float]:
    px, py = float(pivot[0]), float(pivot[1])
    sx = transform.sx if abs(transform.sx) > 1e-4 else 1e-4
    sy = transform.sy if abs(transform.sy) > 1e-4 else 1e-4
    theta = math.radians(transform.angle_deg)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    # Forward: p' = R * S * (p - pivot) + pivot + (dx, dy)
    # Inverse: p = S^-1 * R^-1 * (p' - pivot - (dx, dy)) + pivot
    inv_sx = 1.0 / sx
    inv_sy = 1.0 / sy
    # R^-1 = [[cos, sin], [-sin, cos]]
    a = cos_t * inv_sx
    b = sin_t * inv_sx
    d = -sin_t * inv_sy
    e = cos_t * inv_sy
    # p = A * (p' - pivot - t) + pivot
    # p = A * p' + (pivot - A * (pivot + t))
    tx = px + transform.dx
    ty = py + transform.dy
    c = px - (a * tx + b * ty)
    f = py - (d * tx + e * ty)
    return (a, b, c, d, e, f)


def _clamp_transform(transform: Transform, size: tuple[int, int]) -> Transform:
    width = max(1.0, float(size[0]))
    height = max(1.0, float(size[1]))
    sx = _clamp(transform.sx, 0.70, 1.22)
    sy = _clamp(transform.sy, 0.70, 1.22)
    dx = _clamp(transform.dx, -width * 0.12, width * 0.12)
    dy = _clamp(transform.dy, -height * 0.12, height * 0.12)
    angle = _clamp(transform.angle_deg, -22.0, 22.0)
    return Transform(dx=dx, dy=dy, sx=sx, sy=sy, angle_deg=angle)


def _character_preset(character) -> str:
    animation = getattr(character, "animation", None)
    if isinstance(animation, dict):
        return str(animation.get("preset") or "default")
    preset = getattr(animation, "preset", None)
    if preset:
        return str(preset)
    return "default"


def _character_crossfade(character, fallback: float) -> float:
    animation = getattr(character, "animation", None)
    value = None
    if isinstance(animation, dict):
        value = animation.get("crossfade_duration")
    else:
        value = getattr(animation, "crossfade_duration", None)
    if value is None:
        return float(fallback)
    return max(0.0, _finite(value, fallback))


def _character_layers(character) -> dict[str, float]:
    animation = getattr(character, "animation", None)
    raw = None
    if isinstance(animation, dict):
        raw = animation.get("layers")
    else:
        raw = getattr(animation, "layers", None)
    clean: dict[str, float] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            clean[str(key)] = _finite(value, 0.0)
    return clean


def _character_state_overrides(character) -> dict[str, dict]:
    animation = getattr(character, "animation", None)
    raw = None
    if isinstance(animation, dict):
        raw = animation.get("state_overrides")
    else:
        raw = getattr(animation, "state_overrides", None)
    if not isinstance(raw, dict):
        return {}
    return {str(key): value for key, value in raw.items() if isinstance(value, dict)}
