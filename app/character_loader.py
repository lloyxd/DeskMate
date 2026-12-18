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
    images_right: list[Image.Image]
    images_left: list[Image.Image]
    bgra_right: list[bytes]
    bgra_left: list[bytes]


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

    def bgra_frame(self, state: str, index: int, facing: str) -> tuple[bytes, int, int]:
        anim = self.states.get(state) or self.states.get("idle")
        if anim is None:
            raise CharacterLoadError(f"{self.id} has no drawable state")
        frames = anim.bgra_left if facing == "left" else anim.bgra_right
        if not frames:
            frames = anim.bgra_right
        blob = frames[int(index) % len(frames)]
        return blob, self.pixel_size[0], self.pixel_size[1]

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
    (folder / "character.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return folder


def premultiply_bgra(image: Image.Image) -> bytes:
    """RGBA image to top-down premultiplied BGRA bytes for UpdateLayeredWindow."""
    rgba = image.convert("RGBA")
    red, green, blue, alpha = rgba.split()
    red = ImageChops.multiply(red, alpha)
    green = ImageChops.multiply(green, alpha)
    blue = ImageChops.multiply(blue, alpha)
    return Image.merge("RGBA", (blue, green, red, alpha)).tobytes()


def _build_character(folder: Path, data: dict, scale: float) -> Character:
    _require_pack(folder, data)
    frame_size = _frame_size(data)
    pixel_size = _pixel_size(frame_size, scale)
    custom, weights, triggers = _extensions(data)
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
    try:
        with Image.open(path) as opened:
            sheet = opened.convert("RGBA")
            sliced = _slice(sheet, frame_size[0], frame_size[1], count)
    except CharacterLoadError:
        raise
    except Exception as exc:
        raise CharacterLoadError(f"could not read {path.name}: {exc}") from exc
    images_right: list[Image.Image] = []
    bgra_right: list[bytes] = []
    for frame in sliced:
        if frame.size != pixel_size:
            frame = frame.resize(pixel_size, Image.Resampling.LANCZOS)
        images_right.append(frame)
        bgra_right.append(premultiply_bgra(frame))
    directional = bool(spec.get("directional", False))
    if directional:
        images_left = [frame.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for frame in images_right]
        bgra_left = [premultiply_bgra(frame) for frame in images_left]
    else:
        images_left = images_right
        bgra_left = bgra_right
    return AnimState(
        name=name,
        frames=count,
        fps=fps,
        loop=bool(spec.get("loop", True)),
        directional=directional,
        images_right=images_right,
        images_left=images_left,
        bgra_right=bgra_right,
        bgra_left=bgra_left,
    )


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


def _anchors(data: dict) -> dict:
    raw = data["anchors"]
    if not isinstance(raw, dict):
        raise CharacterLoadError("anchors must be an object")
    try:
        grab = raw["grab_point"]
        return {
            "foot_y": float(raw["foot_y"]),
            "sit_y": float(raw["sit_y"]),
            "grab_point": (float(grab[0]), float(grab[1])),
            "peek_edge_x": float(raw["peek_edge_x"]),
        }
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
