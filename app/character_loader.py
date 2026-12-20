"""Discover character packs and cache scaled, premultiplied animation frames.

Sprite sheets are horizontal strips (left to right). A single-column strip is
also accepted. `directional` states keep a horizontally mirrored copy so the
companion can face left without a second file.

`extensions` is optional. When it is missing, custom states, idle weights, and
app triggers are empty and the core moveset is used as-is.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops

CORE_NAMES = ("idle", "walk", "sit", "grab", "fall", "land", "peek", "react", "sleep")
CORE_STATE_SPECS = {
    "idle": {"frames": 4, "fps": 5, "loop": True, "directional": False},
    "walk": {"frames": 6, "fps": 10, "loop": True, "directional": True},
    "sit": {"frames": 4, "fps": 4, "loop": True, "directional": False},
    "grab": {"frames": 4, "fps": 8, "loop": True, "directional": False},
    "fall": {"frames": 2, "fps": 8, "loop": True, "directional": False},
    "land": {"frames": 3, "fps": 10, "loop": False, "directional": False},
    "peek": {"frames": 4, "fps": 4, "loop": True, "directional": True},
    "react": {"frames": 4, "fps": 9, "loop": False, "directional": False},
    "sleep": {"frames": 4, "fps": 3, "loop": True, "directional": False},
}
MARKER_RED = (255, 0, 0, 255)
MARKER_BLUE = (0, 0, 255, 128)


class CharacterLoadError(Exception):
    """A character pack is missing or does not match the contract."""


@dataclass
class AnimState:
    name: str
    frames: int
    fps: float
    loop: bool
    directional: bool
    _images_right: list[Image.Image] = field(default_factory=list)
    _images_left: list[Image.Image] = field(default_factory=list)
    _bgra_right: list[bytes] = field(default_factory=list)
    _bgra_left: list[bytes] = field(default_factory=list)
    _loader: object = None
    time_scale: float = 1.0
    ping_pong: bool = False
    crossfade: float | None = None
    chain_next: str | None = None
    hold_seconds: float | tuple[float, float] | None = None
    velocity_scale: float | None = None
    layer_weights: dict[str, float] = field(default_factory=dict)

    def _ensure_loaded(self) -> None:
        if self._loader is not None:
            loader = self._loader
            self._loader = None
            ir, il, br, bl = loader()  # type: ignore[operator]
            self._images_right = ir
            self._images_left = il
            self._bgra_right = br
            self._bgra_left = bl

    @property
    def images_right(self) -> list[Image.Image]:
        self._ensure_loaded()
        return self._images_right

    @property
    def images_left(self) -> list[Image.Image]:
        self._ensure_loaded()
        return self._images_left

    @property
    def bgra_right(self) -> list[bytes]:
        self._ensure_loaded()
        return self._bgra_right

    @property
    def bgra_left(self) -> list[bytes]:
        self._ensure_loaded()
        return self._bgra_left


@dataclass
class AnimationConfig:
    preset: str = "default"
    crossfade_duration: float = 0.22
    walk_speed: float | None = None
    gravity_scale: float = 1.0
    layers: dict[str, float] = field(default_factory=dict)
    state_overrides: dict[str, dict] = field(default_factory=dict)


@dataclass
class CompanionSpec:
    id: str
    scale_ratio: float = 0.72
    follow_distance: float = 78.0
    follow_speed_ratio: float = 1.08
    y_offset: float = 0.0
    behavior_mode: str = "follow"
    spawn_spread: float = 0.0


@dataclass
class ChoreographyConfig:
    personality: str = "default"
    curiosity_radius: float = 240.0
    curiosity_chance: float = 0.0
    approach_cursor: bool = False
    shy_cursor: bool = False
    window_leap_chance: float = 0.0
    peer_notice_chance: float = 0.0
    peer_state: str | None = None
    curious_states: list[str] = field(default_factory=list)
    play_states: list[str] = field(default_factory=list)


@dataclass
class Character:
    id: str
    name: str
    description: str
    frame_size: tuple[int, int]
    pixel_size: tuple[int, int]
    scale: float
    default_scale: float
    facing_default: str
    anchors: dict
    states: dict[str, AnimState]
    idle_weights: dict[str, float] = field(default_factory=dict)
    app_triggers: list[dict] = field(default_factory=list)
    source_dir: Path | None = None
    animation: AnimationConfig = field(default_factory=AnimationConfig)
    companions: list[CompanionSpec] = field(default_factory=list)
    choreography: ChoreographyConfig = field(default_factory=ChoreographyConfig)
    walk_speed: float | None = None
    gravity_scale: float = 1.0

    def bgra_frame(self, state: str, index: int, facing: str) -> tuple[bytes, int, int]:
        anim = self.states.get(state) or self.states.get("idle")
        if anim is None:
            raise CharacterLoadError(f"{self.id} has no drawable state")
        frames = anim.bgra_left if facing == "left" else anim.bgra_right
        if not frames:
            frames = anim.bgra_right
        blob = frames[int(index) % len(frames)]
        return blob, self.pixel_size[0], self.pixel_size[1]

    def rgba_frame(self, state: str, index: int, facing: str) -> Image.Image:
        anim = self.states.get(state) or self.states.get("idle")
        if anim is None:
            raise CharacterLoadError(f"{self.id} has no drawable state")
        frames = anim.images_left if facing == "left" else anim.images_right
        if not frames:
            frames = anim.images_right
        return frames[int(index) % len(frames)]

    def icon_image(self) -> Image.Image:
        idle = self.states["idle"]
        return idle.images_right[0]

    def match_app_trigger(self, process_name: str, window_title: str) -> str | None:
        process = (process_name or "").strip()
        process_file = Path(process).name.lower()
        title = (window_title or "").lower()
        for trigger in self.app_triggers:
            state = trigger.get("state")
            if not state or str(state) not in self.states:
                continue
            wants_process = str(trigger.get("process") or "").lower()
            wants_title = str(trigger.get("title_contains") or trigger.get("title") or "").lower()
            if not wants_process and not wants_title:
                continue
            if wants_process and wants_process not in (process_file, process.lower()):
                continue
            if wants_title and wants_title not in title:
                continue
            return str(state)
        return None


class CharacterLibrary:
    """Find `characters/*/character.json` and cache scaled frames."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.issues: list[str] = []
        self._cache: OrderedDict[tuple, Character] = OrderedDict()

    def discover(self) -> list[str]:
        self.issues = []
        found: list[str] = []
        if not self.root.is_dir():
            return found
        for folder in sorted(path for path in self.root.iterdir() if path.is_dir()):
            manifest = folder / "character.json"
            if not manifest.is_file():
                continue
            try:
                data = _read_json(manifest)
                _require_pack(folder, data)
                found.append(str(data.get("id") or folder.name))
            except (OSError, UnicodeError, json.JSONDecodeError, CharacterLoadError) as exc:
                self.issues.append(f"{folder.name}: {exc}")
        return found

    def catalog(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for character_id in self.discover():
            try:
                _folder, data = self._find(character_id)
            except CharacterLoadError:
                continue
            items.append((character_id, str(data.get("name") or character_id)))
        items.sort(key=lambda item: item[1].lower())
        return items

    def load(self, character_id: str, scale: float = 1.0) -> Character:
        folder, data = self._find(character_id)
        key = (str(folder.resolve()), round(float(scale), 4))
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        character = _build_character(folder, data, float(scale))
        self._cache[key] = character
        while len(self._cache) > 8:
            self._cache.popitem(last=False)
        return character

    def _find(self, character_id: str) -> tuple[Path, dict]:
        if not self.root.is_dir():
            raise CharacterLoadError(f"no characters directory at {self.root}")
        matches: list[tuple[Path, dict]] = []
        for folder in sorted(path for path in self.root.iterdir() if path.is_dir()):
            manifest = folder / "character.json"
            if not manifest.is_file():
                continue
            try:
                data = _read_json(manifest)
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            pack_id = str(data.get("id") or folder.name)
            if pack_id == character_id or folder.name == character_id:
                matches.append((folder, data))
        if not matches:
            raise CharacterLoadError(f"character {character_id!r} not found in {self.root}")
        return matches[0]


def default_characters_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "characters"


def write_minimal_pack(
    characters_root: Path,
    character_id: str = "demo",
    *,
    frame_size: tuple[int, int] = (8, 8),
    extensions: dict | None = None,
    include_extensions: bool = True,
    facing_default: str = "right",
    default_scale: float = 0.75,
) -> Path:
    """Write a tiny valid pack. Used by the smoke fallback and the unit tests.

    Every frame paints opaque red at (0, 0), translucent blue at (1, 1), and a
    frame-index marker at (2, 0). Those pixels stay exact at scale 1.
    """
    fw, fh = int(frame_size[0]), int(frame_size[1])
    if fw < 4 or fh < 2:
        raise ValueError("frame_size must be at least 4x2")
    folder = Path(characters_root) / character_id
    sprite_dir = folder / "sprites"
    sprite_dir.mkdir(parents=True, exist_ok=True)
    specs = {name: dict(spec) for name, spec in CORE_STATE_SPECS.items()}
    custom = {}
    if extensions and isinstance(extensions.get("custom_states"), dict):
        custom = extensions["custom_states"]
        for name, spec in custom.items():
            if name not in CORE_STATE_SPECS and isinstance(spec, dict):
                specs[name] = dict(spec)
    for name, spec in list(specs.items()):
        count = int(spec["frames"])
        _marker_sheet(count, fw, fh).save(sprite_dir / f"{name}.png")
        stored = dict(spec)
        stored["sprite"] = f"sprites/{name}.png"
        specs[name] = stored
    data = {
        "schema_version": "1.0",
        "id": character_id,
        "name": character_id[:1].upper() + character_id[1:],
        "description": "Generated placeholder companion",
        "frame_size": [fw, fh],
        "default_scale": default_scale,
        "facing_default": facing_default,
        "anchors": {
            "foot_y": fh - 1,
            "sit_y": max(0, fh // 2),
            "grab_point": [fw // 2, max(0, fh // 3)],
            "peek_edge_x": max(0, fw // 4),
        },
        "states": {name: specs[name] for name in CORE_STATE_SPECS},
    }
    if include_extensions:
        custom_out = {}
        for name in specs:
            if name in CORE_STATE_SPECS:
                continue
            custom_out[name] = specs[name]
        data["extensions"] = {
            "custom_states": custom_out,
            "app_triggers": list((extensions or {}).get("app_triggers") or []),
            "idle_weights": dict((extensions or {}).get("idle_weights") or {}),
        }
        extra = extensions or {}
        if isinstance(extra.get("animation"), dict):
            data["extensions"]["animation"] = dict(extra["animation"])
        if isinstance(extra.get("companions"), list):
            data["extensions"]["companions"] = list(extra["companions"])
    (folder / "character.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return folder


def premultiply_bgra(image: Image.Image) -> bytes:
    """RGBA image to top-down premultiplied BGRA bytes for UpdateLayeredWindow."""
    return image.convert("RGBa").tobytes("raw", "BGRa")


def _build_character(folder: Path, data: dict, scale: float) -> Character:
    _require_pack(folder, data)
    frame_size = _frame_size(data)
    pixel_size = _pixel_size(frame_size, scale)
    custom, weights, triggers = _extensions(data)
    animation = _animation_config(data)
    companions = _companions(data)
    state_specs: dict[str, dict] = {}
    for name, spec in data["states"].items():
        state_specs[str(name)] = spec
    for name, spec in custom.items():
        if name in CORE_NAMES:
            continue
        state_specs[name] = spec
    missing = [name for name in CORE_NAMES if name not in state_specs]
    if missing:
        raise CharacterLoadError("missing states: " + ", ".join(missing))
    states = {
        name: _load_state(folder, name, spec, frame_size, pixel_size)
        for name, spec in state_specs.items()
    }
    _apply_state_overrides(states, animation.state_overrides)
    facing = str(data.get("facing_default") or "right")
    if facing not in ("left", "right"):
        facing = "right"
    return Character(
        id=str(data.get("id") or folder.name),
        name=str(data.get("name") or data.get("id") or folder.name),
        description=str(data.get("description") or ""),
        frame_size=frame_size,
        pixel_size=pixel_size,
        scale=float(scale),
        default_scale=float(data.get("default_scale") or 0.75),
        facing_default=facing,
        anchors=_anchors(data),
        states=states,
        idle_weights=weights,
        app_triggers=triggers,
        source_dir=folder,
        animation=animation,
        companions=companions,
        choreography=_choreography_config(data),
        walk_speed=animation.walk_speed,
        gravity_scale=animation.gravity_scale,
    )


def _load_state(folder: Path, name: str, spec: dict, frame_size: tuple[int, int], pixel_size: tuple[int, int]) -> AnimState:
    if not isinstance(spec, dict):
        raise CharacterLoadError(f"{name} is not an object")
    try:
        count = int(spec["frames"])
        fps = float(spec["fps"])
    except (KeyError, TypeError, ValueError) as exc:
        raise CharacterLoadError(f"{name} needs frames and fps") from exc
    if count < 1 or fps <= 0:
        raise CharacterLoadError(f"{name} has an invalid frame count or fps")
    path = _safe_sprite(folder, str(spec.get("sprite") or ""))
    if not path.is_file():
        raise CharacterLoadError(f"{name} is missing sprite {spec.get('sprite')}")
    # Validate sprite sheet dimensions lazily from PNG header without decoding all pixels upfront.
    try:
        with Image.open(path) as opened:
            sw, sh = opened.size
    except Exception as exc:
        raise CharacterLoadError(f"could not read {path.name}: {exc}") from exc
    fw, fh = frame_size
    if not ((sw >= fw * count and sh >= fh) or (sh >= fh * count and sw >= fw)):
        raise CharacterLoadError(
            f"sprite is {sw}x{sh}, which cannot hold {count} frames of {fw}x{fh}"
        )
    directional = bool(spec.get("directional", False))

    def _decode() -> tuple[list[Image.Image], list[Image.Image], list[bytes], list[bytes]]:
        with Image.open(path) as opened:
            sheet = opened.convert("RGBA")
            sliced = _slice(sheet, fw, fh, count)
        images_right: list[Image.Image] = []
        bgra_right: list[bytes] = []
        for frame in sliced:
            if frame.size != pixel_size:
                frame = frame.resize(pixel_size, Image.Resampling.BILINEAR)
            images_right.append(frame)
            bgra_right.append(premultiply_bgra(frame))
        if directional:
            images_left = [frame.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for frame in images_right]
            bgra_left = [premultiply_bgra(frame) for frame in images_left]
        else:
            images_left = images_right
            bgra_left = bgra_right
        return images_right, images_left, bgra_right, bgra_left

    state = AnimState(
        name=name,
        frames=count,
        fps=fps,
        loop=bool(spec.get("loop", True)),
        directional=directional,
        _loader=_decode,
        time_scale=_optional_float(spec.get("time_scale"), 1.0) or 1.0,
        ping_pong=bool(spec.get("ping_pong", False)),
        crossfade=_optional_float(spec.get("crossfade"), None),
        chain_next=_optional_state_name(spec.get("chain_next")),
        hold_seconds=_hold_seconds(spec.get("hold_seconds")),
        velocity_scale=_optional_float(spec.get("velocity_scale"), None),
        layer_weights=_float_map(spec.get("layer_weights")),
    )
    if name in ("idle", "walk"):
        state._ensure_loaded()
    return state


def _slice(sheet: Image.Image, frame_w: int, frame_h: int, count: int) -> list[Image.Image]:
    width, height = sheet.size
    horizontal = width >= frame_w * count and height >= frame_h
    vertical = height >= frame_h * count and width >= frame_w
    if not horizontal and not vertical:
        raise CharacterLoadError(
            f"sprite is {width}x{height}, which cannot hold {count} frames of {frame_w}x{frame_h}"
        )
    use_vertical = vertical and not horizontal
    frames: list[Image.Image] = []
    for index in range(count):
        if use_vertical:
            box = (0, index * frame_h, frame_w, (index + 1) * frame_h)
        else:
            box = (index * frame_w, 0, (index + 1) * frame_w, frame_h)
        frames.append(sheet.crop(box).copy())
    return frames


def _require_pack(folder: Path, data: dict) -> None:
    if not isinstance(data, dict):
        raise CharacterLoadError("character.json must be an object")
    for key in ("frame_size", "anchors", "states"):
        if key not in data:
            raise CharacterLoadError(f"missing {key}")
    states = data["states"]
    if not isinstance(states, dict) or "idle" not in states:
        raise CharacterLoadError("states.idle is required")
    _frame_size(data)
    _anchors(data)
    for name, spec in states.items():
        if not isinstance(spec, dict) or not spec.get("sprite"):
            raise CharacterLoadError(f"{name} is missing sprite")
        path = _safe_sprite(folder, str(spec["sprite"]))
        if not path.is_file():
            raise CharacterLoadError(f"missing sprite {spec['sprite']}")
    custom, _weights, _triggers = _extensions(data)
    for name, spec in custom.items():
        if name in CORE_NAMES:
            continue
        if not isinstance(spec, dict) or not spec.get("sprite"):
            raise CharacterLoadError(f"custom state {name} is missing sprite")
        path = _safe_sprite(folder, str(spec["sprite"]))
        if not path.is_file():
            raise CharacterLoadError(f"missing sprite {spec['sprite']}")


def _extensions(data: dict) -> tuple[dict, dict[str, float], list[dict]]:
    raw = data.get("extensions", None)
    if not isinstance(raw, dict):
        return {}, {}, []
    custom = raw.get("custom_states") or {}
    weights = raw.get("idle_weights") or {}
    triggers = raw.get("app_triggers") or []
    if not isinstance(custom, dict):
        custom = {}
    clean_weights: dict[str, float] = {}
    if isinstance(weights, dict):
        for key, value in weights.items():
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number == number and number > 0:
                clean_weights[str(key)] = number
    clean_triggers = [item for item in triggers if isinstance(item, dict)] if isinstance(triggers, list) else []
    return {str(key): value for key, value in custom.items()}, clean_weights, clean_triggers


def _apply_state_overrides(states: dict[str, AnimState], overrides: dict[str, dict]) -> None:
    for name, raw in overrides.items():
        spec = states.get(name)
        if spec is None or not isinstance(raw, dict):
            continue
        if "time_scale" in raw:
            spec.time_scale = _optional_float(raw.get("time_scale"), spec.time_scale) or spec.time_scale
        if "ping_pong" in raw:
            spec.ping_pong = bool(raw.get("ping_pong"))
        if "crossfade" in raw:
            spec.crossfade = _optional_float(raw.get("crossfade"), spec.crossfade)
        if "chain_next" in raw:
            spec.chain_next = _optional_state_name(raw.get("chain_next"))
        if "hold_seconds" in raw:
            spec.hold_seconds = _hold_seconds(raw.get("hold_seconds"))
        if "velocity_scale" in raw:
            spec.velocity_scale = _optional_float(raw.get("velocity_scale"), spec.velocity_scale)
        if "layer_weights" in raw:
            spec.layer_weights = _float_map(raw.get("layer_weights"))


def _animation_config(data: dict) -> AnimationConfig:
    raw = data.get("extensions", None)
    block = raw.get("animation") if isinstance(raw, dict) else None
    if not isinstance(block, dict):
        return AnimationConfig()
    preset = str(block.get("preset") or "default").strip() or "default"
    crossfade = _optional_float(block.get("crossfade_duration"), 0.22)
    if crossfade is None or crossfade < 0:
        crossfade = 0.22
    walk_speed = _optional_float(block.get("walk_speed"), None)
    if walk_speed is not None and walk_speed <= 0:
        walk_speed = None
    gravity = _optional_float(block.get("gravity_scale"), 1.0)
    if gravity is None or gravity <= 0:
        gravity = 1.0
    overrides_raw = block.get("state_overrides") or {}
    overrides: dict[str, dict] = {}
    if isinstance(overrides_raw, dict):
        for key, value in overrides_raw.items():
            if isinstance(value, dict):
                overrides[str(key)] = dict(value)
    return AnimationConfig(
        preset=preset,
        crossfade_duration=float(crossfade),
        walk_speed=walk_speed,
        gravity_scale=float(gravity),
        layers=_float_map(block.get("layers")),
        state_overrides=overrides,
    )


def _companions(data: dict) -> list[CompanionSpec]:
    raw = data.get("extensions", None)
    items = raw.get("companions") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return []
    found: list[CompanionSpec] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        companion_id = str(item.get("id") or "").strip()
        if not companion_id or companion_id in seen:
            continue
        seen.add(companion_id)
        scale_ratio = _optional_float(item.get("scale_ratio"), 0.72) or 0.72
        follow_distance = _optional_float(item.get("follow_distance"), 78.0)
        follow_speed = _optional_float(item.get("follow_speed_ratio"), 1.08) or 1.08
        y_offset = _optional_float(item.get("y_offset"), 0.0) or 0.0
        behavior_mode = str(item.get("behavior_mode") or "follow").strip().lower()
        if behavior_mode not in ("follow", "independent"):
            behavior_mode = "follow"
        spawn_spread = _optional_float(item.get("spawn_spread"), 0.0) or 0.0
        if follow_distance is None or follow_distance < 0:
            follow_distance = 78.0
        found.append(
            CompanionSpec(
                id=companion_id,
                scale_ratio=max(0.15, float(scale_ratio)),
                follow_distance=float(follow_distance),
                follow_speed_ratio=max(0.2, float(follow_speed)),
                y_offset=float(y_offset),
                behavior_mode=behavior_mode,
                spawn_spread=max(0.0, float(spawn_spread)),
            )
        )
    return found


def _choreography_config(data: dict) -> ChoreographyConfig:
    raw = data.get("extensions", None)
    block = raw.get("choreography") if isinstance(raw, dict) else None
    if not isinstance(block, dict):
        return ChoreographyConfig()
    personality = str(block.get("personality") or "default").strip() or "default"
    curiosity_radius = _optional_float(block.get("curiosity_radius"), 240.0)
    if curiosity_radius is None or curiosity_radius < 20.0:
        curiosity_radius = 240.0
    curiosity_chance = _optional_float(block.get("curiosity_chance"), 0.0)
    if curiosity_chance is None or curiosity_chance < 0.0:
        curiosity_chance = 0.0
    window_leap_chance = _optional_float(block.get("window_leap_chance"), 0.0)
    if window_leap_chance is None or window_leap_chance < 0.0:
        window_leap_chance = 0.0
    peer_notice_chance = _optional_float(block.get("peer_notice_chance"), 0.0)
    if peer_notice_chance is None or peer_notice_chance < 0.0:
        peer_notice_chance = 0.0
    curious_raw = block.get("curious_states")
    play_raw = block.get("play_states")
    curious_states = [str(s).strip() for s in curious_raw if isinstance(s, str) and s.strip()] if isinstance(curious_raw, list) else []
    play_states = [str(s).strip() for s in play_raw if isinstance(s, str) and s.strip()] if isinstance(play_raw, list) else []
    return ChoreographyConfig(
        personality=personality,
        curiosity_radius=float(curiosity_radius),
        curiosity_chance=min(1.0, float(curiosity_chance)),
        approach_cursor=bool(block.get("approach_cursor", False)),
        shy_cursor=bool(block.get("shy_cursor", False)),
        window_leap_chance=min(1.0, float(window_leap_chance)),
        peer_notice_chance=min(1.0, float(peer_notice_chance)),
        peer_state=_optional_state_name(block.get("peer_state")),
        curious_states=curious_states,
        play_states=play_states,
    )


def _optional_float(value: object, default: float | None) -> float | None:
    if value is None:
        return default
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if number != number:
        return default
    return number


def _optional_state_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    name = value.strip()
    return name or None


def _hold_seconds(value: object) -> float | tuple[float, float] | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        lo = _optional_float(value[0], None)
        hi = _optional_float(value[1], None)
        if lo is None or hi is None:
            return None
        if hi < lo:
            lo, hi = hi, lo
        return (max(0.0, lo), max(0.0, hi))
    number = _optional_float(value, None)
    if number is None:
        return None
    return max(0.0, number)


def _float_map(value: object) -> dict[str, float]:
    clean: dict[str, float] = {}
    if not isinstance(value, dict):
        return clean
    for key, item in value.items():
        number = _optional_float(item, None)
        if number is None:
            continue
        clean[str(key)] = number
    return clean


def _anchors(data: dict) -> dict:
    raw = data["anchors"]
    if not isinstance(raw, dict):
        raise CharacterLoadError("anchors must be an object")
    try:
        grab = raw["grab_point"]
        parsed = {
            "foot_y": float(raw["foot_y"]),
            "sit_y": float(raw["sit_y"]),
            "grab_point": (float(grab[0]), float(grab[1])),
            "peek_edge_x": float(raw["peek_edge_x"]),
        }
        if "body_half_width" in raw and raw["body_half_width"] is not None:
            parsed["body_half_width"] = max(4.0, float(raw["body_half_width"]))
        if "body_height" in raw and raw["body_height"] is not None:
            parsed["body_height"] = max(8.0, float(raw["body_height"]))
        return parsed
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise CharacterLoadError("anchors need foot_y, sit_y, grab_point, and peek_edge_x") from exc


def _frame_size(data: dict) -> tuple[int, int]:
    raw = data["frame_size"]
    try:
        width, height = int(raw[0]), int(raw[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise CharacterLoadError("frame_size must be [width, height]") from exc
    if width < 1 or height < 1:
        raise CharacterLoadError("frame_size must be positive")
    return width, height


def _pixel_size(frame_size: tuple[int, int], scale: float) -> tuple[int, int]:
    return (
        max(1, int(round(frame_size[0] * float(scale)))),
        max(1, int(round(frame_size[1] * float(scale)))),
    )


def _safe_sprite(folder: Path, relative: str) -> Path:
    if not relative:
        raise CharacterLoadError("sprite path is empty")
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise CharacterLoadError(f"sprite path escapes character folder: {relative}")
    path = (folder / rel).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise CharacterLoadError(f"sprite path escapes character folder: {relative}")
    return path


def _read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise CharacterLoadError(f"{path.name} must contain an object")
    return data


def _marker_sheet(count: int, fw: int, fh: int) -> Image.Image:
    sheet = Image.new("RGBA", (fw * count, fh), (0, 0, 0, 0))
    pixels = sheet.load()
    for index in range(count):
        origin = index * fw
        pixels[origin + 0, 0] = MARKER_RED
        pixels[origin + 1, 1] = MARKER_BLUE
        pixels[origin + 2, 0] = (20 * index, 180, 20, 255)
    return sheet
