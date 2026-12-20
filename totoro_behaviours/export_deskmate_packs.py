"""Build 3 brand-new hand-drawn Studio Ghibli cel desktop companion packs:
- characters/totoro_cel      (Totoro — Ghibli Cel, independent trio leader)
- characters/chu_totoro_cel  (Chu-Totoro — Ghibli Cel, independent curious kid)
- characters/chibi_totoro_cel (Chibi-Totoro — Ghibli Cel, independent curious toddler)

Uses ONLY our newly generated 2D hand-drawn RGBA keyframes from:
- totoro_walk/characters_360/
- totoro_behaviours/

Does NOT reuse or modify any existing packs under characters/.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_behaviours as bb  # noqa: E402

FRAME = 256
FOOT_Y = 238
SIT_Y = 238
GRAB_POINT = [128, 132]
PEEK_EDGE_X = 96

CHARS_ROOT = Path("characters")
WALK_ROOT = Path("totoro_walk/characters_360")
BEH_ROOT = Path("totoro_behaviours")


def _place_720_rgba_on_256(placed_entry: dict, src_ground_y: float, opacity: float = 1.0) -> Image.Image:
    """Map a 720-space placed cutout onto a transparent 256x256 RGBA frame with ground at FOOT_Y."""
    s = FRAME / 720.0
    dy_shift = FOOT_Y - src_ground_y * s

    im_bgra = placed_entry["img"]
    nw = max(2, int(round(placed_entry["w"] * s)))
    nh = max(2, int(round(placed_entry["h"] * s)))
    res = cv2.resize(im_bgra, (nw, nh), interpolation=cv2.INTER_AREA)

    # Convert BGRA -> RGBA
    rgba = cv2.cvtColor(res, cv2.COLOR_BGRA2RGBA)
    if opacity < 0.999:
        rgba = rgba.copy()
        rgba[:, :, 3] = np.clip(rgba[:, :, 3].astype(np.float32) * opacity, 0, 255).astype(np.uint8)

    canvas = np.zeros((FRAME, FRAME, 4), dtype=np.uint8)
    x0 = int(round(placed_entry["x_left"] * s))
    y0 = int(round(placed_entry["y_top"] * s + dy_shift))

    # Clamp gently so nothing ever clips top/bottom/sides
    if y0 < 2:
        y0 = 2
    if y0 + nh > FRAME - 2:
        y0 = max(0, FRAME - 2 - nh)
    if x0 < 2:
        x0 = 2
    if x0 + nw > FRAME - 2:
        x0 = max(0, FRAME - 2 - nw)

    x1, y1 = min(FRAME, x0 + nw), min(FRAME, y0 + nh)
    sx0, sy0 = max(0, -x0), max(0, -y0)
    cx0, cy0 = max(0, x0), max(0, y0)
    w_cp = x1 - cx0
    h_cp = y1 - cy0
    if w_cp > 0 and h_cp > 0:
        canvas[cy0:cy0 + h_cp, cx0:cx0 + w_cp] = rgba[sy0:sy0 + h_cp, sx0:sx0 + w_cp]
    return Image.fromarray(canvas, mode="RGBA")


def _load_behaviour_frames(char_src: str, slug: str, indices: list[int] | None = None, opacities: list[float] | None = None) -> list[Image.Image]:
    adir = BEH_ROOT / char_src / slug
    quads_a = bb.extract_quadrants_rgba(str(adir / "raw" / "sheet_A.png"), char_src)
    quads_b = bb.extract_quadrants_rgba(str(adir / "raw" / "sheet_B.png"), char_src)
    placed = bb.align_and_compose_keyframes(quads_a + quads_b, char_src)
    src_ground = float(bb.CHAR_CFG[char_src]["ground_y"])
    pick = indices if indices is not None else list(range(len(placed)))
    frames: list[Image.Image] = []
    for pos, idx in enumerate(pick):
        op = opacities[pos] if opacities is not None else 1.0
        frames.append(_place_720_rgba_on_256(placed[idx], src_ground, opacity=op))
    return frames


def _load_walk_strip_frames(char_src: str, angle: str = "07_side_right") -> list[Image.Image]:
    """Load our clean 8-pose 360 walk keyframes facing right onto transparent 256x256 frames."""
    kf_dir = WALK_ROOT / char_src / angle / "keyframes"
    paths = sorted(kf_dir.glob("kf_*.png"))
    if len(paths) != 8:
        raise FileNotFoundError(f"Expected 8 walk keyframes in {kf_dir}, found {len(paths)}")

    # Match standing height to behaviour standing height on 256x256
    target_h_256 = {
        "big_totoro": 158.0,
        "chu_totoro": 136.0,
        "chibi_totoro": 132.0,
    }[char_src]
    bounce_256 = [0.0, 2.0, -1.0, -4.0, 0.0, 2.0, -1.0, -4.0]

    raw = []
    for p in paths:
        im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        if im is None:
            raise FileNotFoundError(p)
        im = bb.normalize_character_colors(im, char_src)
        raw.append(im)

    med_h = float(np.median([im.shape[0] for im in raw]))
    sc = target_h_256 / max(10.0, med_h)

    frames: list[Image.Image] = []
    for idx, im in enumerate(raw):
        nh = max(4, int(round(im.shape[0] * sc)))
        nw = max(4, int(round(im.shape[1] * sc)))
        res = cv2.resize(im, (nw, nh), interpolation=cv2.INTER_AREA)
        rgba = cv2.cvtColor(res, cv2.COLOR_BGRA2RGBA)

        alpha = rgba[:, :, 3].astype(np.float32)
        col_w = alpha.sum(axis=0)
        cx_mass = float((np.arange(nw) * col_w).sum() / col_w.sum()) if col_w.sum() > 0 else nw / 2.0

        canvas = np.zeros((FRAME, FRAME, 4), dtype=np.uint8)
        x0 = int(round(FRAME / 2.0 - cx_mass))
        y0 = int(round(FOOT_Y - nh + bounce_256[idx]))
        x0 = max(2, min(FRAME - 2 - nw, x0))
        y0 = max(2, min(FRAME - 2 - nh, y0))
        canvas[y0:y0 + nh, x0:x0 + nw] = rgba
        frames.append(Image.fromarray(canvas, mode="RGBA"))
    return frames


def _load_360_scan_frames(char_src: str) -> list[Image.Image]:
    """Build a curious 360-look-around strip from our 8-angle turnaround keyframes."""
    seq = [
        "01_front",
        "02_front_left",
        "03_side_left",
        "02_front_left",
        "01_front",
        "08_front_right",
        "07_side_right",
        "08_front_right",
    ]
    target_h_256 = {
        "big_totoro": 158.0,
        "chu_totoro": 136.0,
        "chibi_totoro": 132.0,
    }[char_src]

    frames: list[Image.Image] = []
    for ang in seq:
        kf_path = WALK_ROOT / char_src / ang / "keyframes" / "kf_01_ContactA.png"
        im = cv2.imread(str(kf_path), cv2.IMREAD_UNCHANGED)
        if im is None:
            raise FileNotFoundError(kf_path)
        im = bb.normalize_character_colors(im, char_src)
        sc = target_h_256 / max(10.0, float(im.shape[0]))
        nw = max(4, int(round(im.shape[1] * sc)))
        nh = max(4, int(round(im.shape[0] * sc)))
        res = cv2.resize(im, (nw, nh), interpolation=cv2.INTER_AREA)
        rgba = cv2.cvtColor(res, cv2.COLOR_BGRA2RGBA)
        alpha = rgba[:, :, 3].astype(np.float32)
        col_w = alpha.sum(axis=0)
        cx_mass = float((np.arange(nw) * col_w).sum() / col_w.sum()) if col_w.sum() > 0 else nw / 2.0
        canvas = np.zeros((FRAME, FRAME, 4), dtype=np.uint8)
        x0 = max(2, min(FRAME - 2 - nw, int(round(FRAME / 2.0 - cx_mass))))
        y0 = max(2, min(FRAME - 2 - nh, int(round(FOOT_Y - nh))))
        canvas[y0:y0 + nh, x0:x0 + nw] = rgba
        frames.append(Image.fromarray(canvas, mode="RGBA"))
    return frames


def _save_strip(frames: list[Image.Image], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    strip = Image.new("RGBA", (FRAME * len(frames), FRAME), (0, 0, 0, 0))
    for i, fr in enumerate(frames):
        strip.paste(fr, (i * FRAME, 0))
    strip.save(path, optimize=True)


def build_big_totoro_cel() -> None:
    pack_dir = CHARS_ROOT / "totoro_cel"
    sp_dir = pack_dir / "sprites"
    sp_dir.mkdir(parents=True, exist_ok=True)
    src = "big_totoro"

    # Core states
    core_frames = {
        "idle": _load_behaviour_frames(src, "13_curious_ear_twitch", [0, 1, 0, 2, 3, 4, 6, 7]),
        "walk": _load_walk_strip_frames(src, "07_side_right"),
        "sit": _load_behaviour_frames(src, "14_belly_pat_stretch", [0, 1, 2, 3, 2, 3]),
        "grab": _load_behaviour_frames(src, "09_umbrella_parachute_float", [2, 3, 4, 5]),
        "fall": _load_behaviour_frames(src, "09_umbrella_parachute_float", [3, 4, 5, 4]),
        "land": _load_behaviour_frames(src, "03_bus_stop_mega_jump", [5, 6, 7]),
        "peek": _load_behaviour_frames(src, "10_umbrella_peekaboo", [2, 3, 4, 5, 3, 2]),
        "react": _load_behaviour_frames(src, "12_ecstatic_roar_laugh"),
        "sleep": _load_behaviour_frames(src, "14_belly_pat_stretch", [3, 4, 5, 6, 6, 3]),
    }

    # Custom rich behaviours (all 15 behaviours + 360 curious scan!)
    custom_frames = {
        "curious_inspect": _load_behaviour_frames(src, "13_curious_ear_twitch"),
        "curious_scan": _load_360_scan_frames(src),
        "jump_leaf_delay": _load_behaviour_frames(src, "01_jump_leaf_delay"),
        "jump_leaf_grab": _load_behaviour_frames(src, "02_jump_leaf_grab"),
        "bus_stop_jump": _load_behaviour_frames(src, "03_bus_stop_mega_jump"),
        "umbrella_wonder": _load_behaviour_frames(src, "04_umbrella_open_wonder"),
        "umbrella_giggle": _load_behaviour_frames(src, "05_umbrella_bounce_giggle"),
        "umbrella_spin": _load_behaviour_frames(src, "06_umbrella_spin_twirl"),
        "umbrella_balance": _load_behaviour_frames(src, "07_umbrella_balance_wobble"),
        "umbrella_wind": _load_behaviour_frames(src, "08_umbrella_wind_flip"),
        "umbrella_peekaboo": _load_behaviour_frames(src, "10_umbrella_peekaboo"),
        "seed_dance": _load_behaviour_frames(src, "11_seed_growth_dance"),
        "roar_laugh": _load_behaviour_frames(src, "12_ecstatic_roar_laugh"),
        "belly_yawn": _load_behaviour_frames(src, "14_belly_pat_stretch"),
        "spin_hover": _load_behaviour_frames(src, "15_happy_spin_hover"),
    }

    for name, frames in {**core_frames, **custom_frames}.items():
        _save_strip(frames, sp_dir / f"{name}.png")

    manifest = {
        "schema_version": "1.0",
        "id": "totoro_cel",
        "name": "Totoro Trio (Ghibli Cel)",
        "description": "Hand-drawn 2D Studio Ghibli cel Totoro with delayed-leaf jumps, funny umbrella tricks, curious choreography, and free-roaming Chu & Chibi companions.",
        "frame_size": [FRAME, FRAME],
        "default_scale": 0.85,
        "facing_default": "right",
        "anchors": {
            "foot_y": FOOT_Y,
            "sit_y": SIT_Y,
            "grab_point": GRAB_POINT,
            "peek_edge_x": PEEK_EDGE_X,
            "body_half_width": 58,
            "body_height": 160,
        },
        "states": {
            "idle":  {"sprite": "sprites/idle.png",  "frames": len(core_frames["idle"]),  "fps": 4, "loop": True,  "directional": False},
            "walk":  {"sprite": "sprites/walk.png",  "frames": len(core_frames["walk"]),  "fps": 8, "loop": True,  "directional": True},
            "sit":   {"sprite": "sprites/sit.png",   "frames": len(core_frames["sit"]),   "fps": 4, "loop": True,  "directional": False},
            "grab":  {"sprite": "sprites/grab.png",  "frames": len(core_frames["grab"]),  "fps": 7, "loop": True,  "directional": False},
            "fall":  {"sprite": "sprites/fall.png",  "frames": len(core_frames["fall"]),  "fps": 6, "loop": True,  "directional": False},
            "land":  {"sprite": "sprites/land.png",  "frames": len(core_frames["land"]),  "fps": 8, "loop": False, "directional": False},
            "peek":  {"sprite": "sprites/peek.png",  "frames": len(core_frames["peek"]),  "fps": 4, "loop": True,  "directional": True},
            "react": {"sprite": "sprites/react.png", "frames": len(core_frames["react"]), "fps": 6, "loop": False, "directional": False},
            "sleep": {"sprite": "sprites/sleep.png", "frames": len(core_frames["sleep"]), "fps": 2.5, "loop": True, "directional": False},
        },
        "extensions": {
            "custom_states": {
                "curious_inspect":   {"sprite": "sprites/curious_inspect.png",   "frames": 8, "fps": 5, "loop": False, "directional": False, "chain_next": "idle"},
                "curious_scan":      {"sprite": "sprites/curious_scan.png",      "frames": 8, "fps": 4.5, "loop": False, "directional": False, "chain_next": "walk"},
                "jump_leaf_delay":   {"sprite": "sprites/jump_leaf_delay.png",   "frames": 8, "fps": 7, "loop": False, "directional": True,  "chain_next": "idle"},
                "jump_leaf_grab":    {"sprite": "sprites/jump_leaf_grab.png",    "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "walk"},
                "bus_stop_jump":     {"sprite": "sprites/bus_stop_jump.png",     "frames": 8, "fps": 7, "loop": False, "directional": False, "chain_next": "roar_laugh"},
                "umbrella_wonder":   {"sprite": "sprites/umbrella_wonder.png",   "frames": 8, "fps": 4.5, "loop": False, "directional": False, "chain_next": "umbrella_giggle"},
                "umbrella_giggle":   {"sprite": "sprites/umbrella_giggle.png",   "frames": 8, "fps": 6.5, "loop": False, "directional": False, "chain_next": "idle"},
                "umbrella_spin":     {"sprite": "sprites/umbrella_spin.png",     "frames": 8, "fps": 7.5, "loop": True,  "directional": False, "hold_seconds": [2.4, 4.0]},
                "umbrella_balance":  {"sprite": "sprites/umbrella_balance.png",  "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "idle"},
                "umbrella_wind":     {"sprite": "sprites/umbrella_wind.png",     "frames": 8, "fps": 5.5, "loop": False, "directional": True,  "chain_next": "roar_laugh"},
                "umbrella_peekaboo": {"sprite": "sprites/umbrella_peekaboo.png", "frames": 8, "fps": 5, "loop": False, "directional": False, "chain_next": "idle"},
                "seed_dance":        {"sprite": "sprites/seed_dance.png",        "frames": 8, "fps": 6.5, "loop": True,  "directional": False, "hold_seconds": [2.6, 4.4]},
                "roar_laugh":        {"sprite": "sprites/roar_laugh.png",        "frames": 8, "fps": 6, "loop": False, "directional": False, "chain_next": "idle"},
                "belly_yawn":        {"sprite": "sprites/belly_yawn.png",        "frames": 8, "fps": 4.5, "loop": False, "directional": False, "chain_next": "idle"},
                "spin_hover":        {"sprite": "sprites/spin_hover.png",        "frames": 8, "fps": 7.5, "loop": False, "directional": False, "chain_next": "idle"},
            },
            "app_triggers": [],
            "idle_weights": {
                "idle": 1.6,
                "walk": 3.8,
                "sit": 1.4,
                "peek": 0.0,
                "curious_inspect": 1.6,
                "curious_scan": 1.4,
                "jump_leaf_delay": 1.5,
                "jump_leaf_grab": 1.5,
                "bus_stop_jump": 1.1,
                "umbrella_wonder": 1.3,
                "umbrella_giggle": 1.2,
                "umbrella_spin": 1.2,
                "umbrella_balance": 1.4,
                "umbrella_wind": 1.3,
                "umbrella_peekaboo": 2.2,
                "seed_dance": 1.1,
                "belly_yawn": 0.9,
                "spin_hover": 1.0,
            },
            "choreography": {
                "personality": "curious_gentle",
                "curiosity_radius": 260.0,
                "curiosity_chance": 0.42,
                "approach_cursor": True,
                "shy_cursor": False,
                "window_leap_chance": 0.34,
                "peer_notice_chance": 0.28,
                "peer_state": "seed_dance",
                "curious_states": ["curious_inspect", "umbrella_wonder", "umbrella_peekaboo", "curious_scan"],
                "play_states": ["jump_leaf_delay", "jump_leaf_grab", "umbrella_balance", "umbrella_wind", "umbrella_spin", "bus_stop_jump", "spin_hover"],
            },
            "animation": {
                "preset": "curious_cel",
                "crossfade_duration": 0.08,
                "walk_speed": 48,
                "gravity_scale": 0.52,
                "layers": {
                    "breathe": 0.42,
                    "idle_sway": 0.48,
                    "walk_bounce": 0.25,
                    "momentum_tilt": 0.25,
                    "grab_pendulum": 0.85,
                    "land_squash": 0.65,
                    "float_drift": 0.95,
                    "hop_squash": 0.45,
                    "jitter": 0.0,
                },
                "state_overrides": {
                    "idle": {"hold_seconds": [2.2, 4.4]},
                    "walk": {"hold_seconds": [2.8, 5.5], "velocity_scale": 0.95},
                    "sit": {"hold_seconds": [4.0, 7.5]},
                    "peek": {"hold_seconds": [3.5, 6.0]},
                    "fall": {"layer_weights": {"float_drift": 1.1}},
                    "sleep": {"hold_seconds": [10.0, 18.0]},
                },
            },
            "companions": [
                {
                    "id": "chu_totoro_cel",
                    "scale_ratio": 0.82,
                    "follow_distance": 165,
                    "follow_speed_ratio": 1.15,
                    "y_offset": 0,
                    "behavior_mode": "independent",
                    "spawn_spread": 210,
                },
                {
                    "id": "chibi_totoro_cel",
                    "scale_ratio": 0.76,
                    "follow_distance": 265,
                    "follow_speed_ratio": 1.30,
                    "y_offset": 0,
                    "behavior_mode": "independent",
                    "spawn_spread": 360,
                },
            ],
        },
    }
    (pack_dir / "character.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Built {pack_dir} ({len(core_frames)} core + {len(custom_frames)} custom states)")


def build_chu_totoro_cel() -> None:
    pack_dir = CHARS_ROOT / "chu_totoro_cel"
    sp_dir = pack_dir / "sprites"
    sp_dir.mkdir(parents=True, exist_ok=True)
    src = "chu_totoro"

    core_frames = {
        "idle": _load_behaviour_frames(src, "14_curious_peek_giggle", [0, 1, 2, 3, 4, 7]),
        "walk": _load_walk_strip_frames(src, "07_side_right"),
        "sit": _load_behaviour_frames(src, "12_ocarina_happy_dance", [0, 1, 2, 3, 5, 7]),
        "grab": _load_behaviour_frames(src, "11_leaf_parachute_hop", [2, 3, 4, 5]),
        "fall": _load_behaviour_frames(src, "11_leaf_parachute_hop", [3, 4, 5, 4]),
        "land": _load_behaviour_frames(src, "01_jump_joy_hop", [5, 6, 7]),
        "peek": _load_behaviour_frames(src, "08_leaf_hat_wobble", [2, 3, 4, 5, 4, 2]),
        "react": _load_behaviour_frames(src, "14_curious_peek_giggle", [4, 5, 6, 7]),
        "sleep": _load_behaviour_frames(src, "14_curious_peek_giggle", [1, 4, 4, 1]),
    }

    custom_frames = {
        "curious_inspect": _load_behaviour_frames(src, "14_curious_peek_giggle"),
        "curious_scan": _load_360_scan_frames(src),
        "kid_jump": _load_behaviour_frames(src, "01_jump_joy_hop"),
        "jump_leaf_delay": _load_behaviour_frames(src, "02_jump_leaf_delay"),
        "jump_leaf_grab": _load_behaviour_frames(src, "03_jump_leaf_grab"),
        "ball_dribble": _load_behaviour_frames(src, "04_ball_bounce_dribble"),
        "ball_toss": _load_behaviour_frames(src, "05_ball_toss_catch"),
        "ball_balance": _load_behaviour_frames(src, "06_ball_nose_balance"),
        "ball_kick": _load_behaviour_frames(src, "07_ball_kick_chase"),
        "leaf_hat": _load_behaviour_frames(src, "08_leaf_hat_wobble"),
        "leaf_chase": _load_behaviour_frames(src, "09_leaf_toss_chase"),
        "leaf_fan": _load_behaviour_frames(src, "10_leaf_fan_wind"),
        "leaf_parachute": _load_behaviour_frames(src, "11_leaf_parachute_hop"),
        "ocarina_jig": _load_behaviour_frames(src, "12_ocarina_happy_dance"),
        "seed_dance": _load_behaviour_frames(src, "13_seed_growth_dance"),
        "dizzy_spin": _load_behaviour_frames(src, "15_excited_spin_tumble"),
    }

    for name, frames in {**core_frames, **custom_frames}.items():
        _save_strip(frames, sp_dir / f"{name}.png")

    manifest = {
        "schema_version": "1.0",
        "id": "chu_totoro_cel",
        "name": "Chu-Totoro (Ghibli Cel)",
        "description": "Playful curious blue Chu-Totoro with ball games, leaf play, ocarina jig, and free-roaming desktop exploration.",
        "frame_size": [FRAME, FRAME],
        "default_scale": 0.72,
        "facing_default": "right",
        "anchors": {
            "foot_y": FOOT_Y,
            "sit_y": SIT_Y,
            "grab_point": GRAB_POINT,
            "peek_edge_x": PEEK_EDGE_X,
            "body_half_width": 43,
            "body_height": 138,
        },
        "states": {
            "idle":  {"sprite": "sprites/idle.png",  "frames": len(core_frames["idle"]),  "fps": 4.5, "loop": True,  "directional": False},
            "walk":  {"sprite": "sprites/walk.png",  "frames": len(core_frames["walk"]),  "fps": 9,   "loop": True,  "directional": True},
            "sit":   {"sprite": "sprites/sit.png",   "frames": len(core_frames["sit"]),   "fps": 5,   "loop": True,  "directional": False},
            "grab":  {"sprite": "sprites/grab.png",  "frames": len(core_frames["grab"]),  "fps": 7,   "loop": True,  "directional": False},
            "fall":  {"sprite": "sprites/fall.png",  "frames": len(core_frames["fall"]),  "fps": 6.5, "loop": True,  "directional": False},
            "land":  {"sprite": "sprites/land.png",  "frames": len(core_frames["land"]),  "fps": 9,   "loop": False, "directional": False},
            "peek":  {"sprite": "sprites/peek.png",  "frames": len(core_frames["peek"]),  "fps": 4.5, "loop": True,  "directional": True},
            "react": {"sprite": "sprites/react.png", "frames": len(core_frames["react"]), "fps": 7,   "loop": False, "directional": False},
            "sleep": {"sprite": "sprites/sleep.png", "frames": len(core_frames["sleep"]), "fps": 2.5, "loop": True,  "directional": False},
        },
        "extensions": {
            "custom_states": {
                "curious_inspect": {"sprite": "sprites/curious_inspect.png", "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "idle"},
                "curious_scan":    {"sprite": "sprites/curious_scan.png",    "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "walk"},
                "kid_jump":        {"sprite": "sprites/kid_jump.png",        "frames": 8, "fps": 8,   "loop": False, "directional": True,  "chain_next": "idle"},
                "jump_leaf_delay": {"sprite": "sprites/jump_leaf_delay.png", "frames": 8, "fps": 7.5, "loop": False, "directional": True,  "chain_next": "idle"},
                "jump_leaf_grab":  {"sprite": "sprites/jump_leaf_grab.png",  "frames": 8, "fps": 6,   "loop": False, "directional": False, "chain_next": "walk"},
                "ball_dribble":    {"sprite": "sprites/ball_dribble.png",    "frames": 8, "fps": 8,   "loop": True,  "directional": True,  "hold_seconds": [2.2, 3.8], "chain_next": "ball_kick"},
                "ball_toss":       {"sprite": "sprites/ball_toss.png",       "frames": 8, "fps": 7,   "loop": False, "directional": False, "chain_next": "ball_balance"},
                "ball_balance":    {"sprite": "sprites/ball_balance.png",    "frames": 8, "fps": 6,   "loop": False, "directional": True,  "chain_next": "idle"},
                "ball_kick":       {"sprite": "sprites/ball_kick.png",       "frames": 8, "fps": 7.5, "loop": False, "directional": True,  "chain_next": "walk"},
                "leaf_hat":        {"sprite": "sprites/leaf_hat.png",        "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "idle"},
                "leaf_chase":      {"sprite": "sprites/leaf_chase.png",      "frames": 8, "fps": 7,   "loop": False, "directional": False, "chain_next": "leaf_fan"},
                "leaf_fan":        {"sprite": "sprites/leaf_fan.png",        "frames": 8, "fps": 7,   "loop": True,  "directional": True,  "hold_seconds": [2.0, 3.4]},
                "leaf_parachute":  {"sprite": "sprites/leaf_parachute.png",  "frames": 8, "fps": 6.5, "loop": False, "directional": True,  "chain_next": "idle"},
                "ocarina_jig":     {"sprite": "sprites/ocarina_jig.png",     "frames": 8, "fps": 7,   "loop": True,  "directional": False, "hold_seconds": [2.8, 5.0]},
                "seed_dance":      {"sprite": "sprites/seed_dance.png",      "frames": 8, "fps": 7,   "loop": True,  "directional": False, "hold_seconds": [2.4, 4.0]},
                "dizzy_spin":      {"sprite": "sprites/dizzy_spin.png",      "frames": 8, "fps": 7.5, "loop": False, "directional": False, "chain_next": "idle"},
            },
            "app_triggers": [],
            "idle_weights": {
                "idle": 1.2,
                "walk": 4.2,
                "sit": 1.0,
                "peek": 0.0,
                "curious_inspect": 1.5,
                "curious_scan": 1.4,
                "kid_jump": 1.4,
                "jump_leaf_delay": 1.3,
                "jump_leaf_grab": 1.3,
                "ball_dribble": 1.8,
                "ball_toss": 1.6,
                "ball_balance": 1.5,
                "ball_kick": 1.6,
                "leaf_hat": 2.2,
                "leaf_chase": 1.5,
                "leaf_fan": 1.2,
                "leaf_parachute": 1.3,
                "ocarina_jig": 1.6,
                "seed_dance": 1.0,
                "dizzy_spin": 1.2,
            },
            "choreography": {
                "personality": "curious_playful",
                "curiosity_radius": 240.0,
                "curiosity_chance": 0.48,
                "approach_cursor": True,
                "shy_cursor": False,
                "window_leap_chance": 0.42,
                "peer_notice_chance": 0.30,
                "peer_state": "ocarina_jig",
                "curious_states": ["curious_inspect", "leaf_hat", "curious_scan"],
                "play_states": ["ball_dribble", "ball_toss", "ball_kick", "ball_balance", "leaf_chase", "dizzy_spin", "kid_jump"],
            },
            "animation": {
                "preset": "curious_cel",
                "crossfade_duration": 0.07,
                "walk_speed": 64,
                "gravity_scale": 0.65,
                "layers": {
                    "breathe": 0.38,
                    "idle_sway": 0.55,
                    "walk_bounce": 0.35,
                    "momentum_tilt": 0.38,
                    "grab_pendulum": 0.95,
                    "land_squash": 0.72,
                    "float_drift": 0.95,
                    "hop_squash": 0.55,
                    "jitter": 0.0,
                },
                "state_overrides": {
                    "idle": {"hold_seconds": [1.8, 3.6]},
                    "walk": {"hold_seconds": [2.2, 4.8], "velocity_scale": 1.0},
                    "sit": {"hold_seconds": [3.0, 5.8]},
                    "peek": {"hold_seconds": [3.0, 5.2]},
                    "fall": {"layer_weights": {"float_drift": 1.05}},
                },
            },
        },
    }
    (pack_dir / "character.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Built {pack_dir} ({len(core_frames)} core + {len(custom_frames)} custom states)")


def build_chibi_totoro_cel() -> None:
    pack_dir = CHARS_ROOT / "chibi_totoro_cel"
    sp_dir = pack_dir / "sprites"
    sp_dir.mkdir(parents=True, exist_ok=True)
    src = "chibi_totoro"

    inv_ops = [1.0, 1.0, 0.72, 0.24, 0.28, 1.0, 1.0, 1.0]

    core_frames = {
        "idle": _load_behaviour_frames(src, "14_curious_tilt_blink", [0, 1, 2, 3, 4, 7]),
        "walk": _load_walk_strip_frames(src, "07_side_right"),
        "sit": _load_behaviour_frames(src, "11_leaf_slide_play", [2, 3, 4, 3, 2, 4]),
        "grab": _load_behaviour_frames(src, "09_leaf_helicopter_twirl", [2, 3, 4, 5]),
        "fall": _load_behaviour_frames(src, "09_leaf_helicopter_twirl", [2, 3, 4, 5]),
        "land": _load_behaviour_frames(src, "01_jump_boing_hop", [5, 6, 7]),
        "peek": _load_behaviour_frames(src, "08_leaf_peekaboo_hide", [2, 3, 4, 5, 3, 2]),
        "react": _load_behaviour_frames(src, "15_invisible_pop_surprise", [1, 2, 3, 4, 5, 6], [1.0, 0.72, 0.24, 0.28, 1.0, 1.0]),
        "sleep": _load_behaviour_frames(src, "14_curious_tilt_blink", [1, 1, 2, 1]),
    }

    custom_frames = {
        "curious_inspect": _load_behaviour_frames(src, "14_curious_tilt_blink"),
        "curious_scan": _load_360_scan_frames(src),
        "boing_hop": _load_behaviour_frames(src, "01_jump_boing_hop"),
        "jump_leaf_delay": _load_behaviour_frames(src, "02_jump_leaf_delay"),
        "jump_leaf_grab": _load_behaviour_frames(src, "03_jump_leaf_grab"),
        "ball_push": _load_behaviour_frames(src, "04_ball_roll_push"),
        "ball_balance": _load_behaviour_frames(src, "05_ball_sit_bounce"),
        "ball_boop": _load_behaviour_frames(src, "06_ball_toss_bonk"),
        "ball_kick": _load_behaviour_frames(src, "07_ball_kick_tumble"),
        "leaf_peekaboo": _load_behaviour_frames(src, "08_leaf_peekaboo_hide"),
        "leaf_helicopter": _load_behaviour_frames(src, "09_leaf_helicopter_twirl"),
        "leaf_chase": _load_behaviour_frames(src, "10_leaf_catch_flutter"),
        "leaf_cushion": _load_behaviour_frames(src, "11_leaf_slide_play"),
        "acorn_juggle": _load_behaviour_frames(src, "12_acorn_juggle_play"),
        "seed_dance": _load_behaviour_frames(src, "13_seed_growth_dance"),
        "invisible_pop": _load_behaviour_frames(src, "15_invisible_pop_surprise", list(range(8)), inv_ops),
    }

    for name, frames in {**core_frames, **custom_frames}.items():
        _save_strip(frames, sp_dir / f"{name}.png")

    manifest = {
        "schema_version": "1.0",
        "id": "chibi_totoro_cel",
        "name": "Chibi-Totoro (Ghibli Cel)",
        "description": "Tiny curious white Chibi-Totoro with ball tricks, acorn juggling, leaf helicopter spins, disappearing poofs, and independent toddler wandering.",
        "frame_size": [FRAME, FRAME],
        "default_scale": 0.65,
        "facing_default": "right",
        "anchors": {
            "foot_y": FOOT_Y,
            "sit_y": SIT_Y,
            "grab_point": GRAB_POINT,
            "peek_edge_x": PEEK_EDGE_X,
            "body_half_width": 33,
            "body_height": 134,
        },
        "states": {
            "idle":  {"sprite": "sprites/idle.png",  "frames": len(core_frames["idle"]),  "fps": 5,   "loop": True,  "directional": False},
            "walk":  {"sprite": "sprites/walk.png",  "frames": len(core_frames["walk"]),  "fps": 11,  "loop": True,  "directional": True},
            "sit":   {"sprite": "sprites/sit.png",   "frames": len(core_frames["sit"]),   "fps": 5,   "loop": True,  "directional": False},
            "grab":  {"sprite": "sprites/grab.png",  "frames": len(core_frames["grab"]),  "fps": 9,   "loop": True,  "directional": False},
            "fall":  {"sprite": "sprites/fall.png",  "frames": len(core_frames["fall"]),  "fps": 9,   "loop": True,  "directional": False},
            "land":  {"sprite": "sprites/land.png",  "frames": len(core_frames["land"]),  "fps": 10,  "loop": False, "directional": False},
            "peek":  {"sprite": "sprites/peek.png",  "frames": len(core_frames["peek"]),  "fps": 5,   "loop": True,  "directional": True},
            "react": {"sprite": "sprites/react.png", "frames": len(core_frames["react"]), "fps": 6,   "loop": False, "directional": False},
            "sleep": {"sprite": "sprites/sleep.png", "frames": len(core_frames["sleep"]), "fps": 2.5, "loop": True,  "directional": False},
        },
        "extensions": {
            "custom_states": {
                "curious_inspect": {"sprite": "sprites/curious_inspect.png", "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "idle"},
                "curious_scan":    {"sprite": "sprites/curious_scan.png",    "frames": 8, "fps": 6,   "loop": False, "directional": False, "chain_next": "walk"},
                "boing_hop":       {"sprite": "sprites/boing_hop.png",       "frames": 8, "fps": 8.5, "loop": False, "directional": True,  "chain_next": "idle"},
                "jump_leaf_delay": {"sprite": "sprites/jump_leaf_delay.png", "frames": 8, "fps": 7.5, "loop": False, "directional": True,  "chain_next": "idle"},
                "jump_leaf_grab":  {"sprite": "sprites/jump_leaf_grab.png",  "frames": 8, "fps": 6.5, "loop": False, "directional": False, "chain_next": "walk"},
                "ball_push":       {"sprite": "sprites/ball_push.png",       "frames": 8, "fps": 7,   "loop": False, "directional": True,  "chain_next": "ball_balance"},
                "ball_balance":    {"sprite": "sprites/ball_balance.png",    "frames": 8, "fps": 6.5, "loop": False, "directional": False, "chain_next": "idle"},
                "ball_boop":       {"sprite": "sprites/ball_boop.png",       "frames": 8, "fps": 6,   "loop": False, "directional": False, "chain_next": "idle"},
                "ball_kick":       {"sprite": "sprites/ball_kick.png",       "frames": 8, "fps": 7.5, "loop": False, "directional": True,  "chain_next": "walk"},
                "leaf_peekaboo":   {"sprite": "sprites/leaf_peekaboo.png",   "frames": 8, "fps": 5.5, "loop": False, "directional": False, "chain_next": "idle"},
                "leaf_helicopter": {"sprite": "sprites/leaf_helicopter.png", "frames": 8, "fps": 8.5, "loop": False, "directional": False, "chain_next": "idle"},
                "leaf_chase":      {"sprite": "sprites/leaf_chase.png",      "frames": 8, "fps": 7,   "loop": False, "directional": False, "chain_next": "idle"},
                "leaf_cushion":    {"sprite": "sprites/leaf_cushion.png",    "frames": 8, "fps": 6.5, "loop": False, "directional": True,  "chain_next": "idle"},
                "acorn_juggle":    {"sprite": "sprites/acorn_juggle.png",    "frames": 8, "fps": 6.5, "loop": False, "directional": True,  "chain_next": "idle"},
                "seed_dance":      {"sprite": "sprites/seed_dance.png",      "frames": 8, "fps": 7.5, "loop": True,  "directional": False, "hold_seconds": [2.2, 3.8]},
                "invisible_pop":   {"sprite": "sprites/invisible_pop.png",   "frames": 8, "fps": 5,   "loop": False, "directional": False, "chain_next": "boing_hop"},
            },
            "app_triggers": [],
            "idle_weights": {
                "idle": 1.0,
                "walk": 4.4,
                "sit": 1.1,
                "peek": 0.0,
                "curious_inspect": 1.6,
                "curious_scan": 1.4,
                "boing_hop": 1.6,
                "jump_leaf_delay": 1.3,
                "jump_leaf_grab": 1.3,
                "ball_push": 1.6,
                "ball_balance": 1.6,
                "ball_boop": 1.5,
                "ball_kick": 1.5,
                "leaf_peekaboo": 2.3,
                "leaf_helicopter": 1.7,
                "leaf_chase": 1.4,
                "leaf_cushion": 1.5,
                "acorn_juggle": 1.6,
                "seed_dance": 1.0,
                "invisible_pop": 1.7,
            },
            "choreography": {
                "personality": "curious_shy",
                "curiosity_radius": 220.0,
                "curiosity_chance": 0.52,
                "approach_cursor": False,
                "shy_cursor": True,
                "window_leap_chance": 0.46,
                "peer_notice_chance": 0.25,
                "peer_state": "seed_dance",
                "curious_states": ["curious_inspect", "leaf_peekaboo", "invisible_pop", "curious_scan"],
                "play_states": ["ball_balance", "ball_boop", "ball_push", "acorn_juggle", "leaf_helicopter", "leaf_cushion", "boing_hop"],
            },
            "animation": {
                "preset": "curious_cel",
                "crossfade_duration": 0.06,
                "walk_speed": 78,
                "gravity_scale": 0.58,
                "layers": {
                    "breathe": 0.32,
                    "idle_sway": 0.62,
                    "walk_bounce": 0.42,
                    "momentum_tilt": 0.48,
                    "grab_pendulum": 1.05,
                    "land_squash": 0.78,
                    "float_drift": 1.05,
                    "hop_squash": 0.72,
                    "jitter": 0.08,
                },
                "state_overrides": {
                    "idle": {"hold_seconds": [1.4, 3.0]},
                    "walk": {"hold_seconds": [1.8, 4.2], "velocity_scale": 1.05},
                    "sit": {"hold_seconds": [2.6, 5.2]},
                    "peek": {"hold_seconds": [2.8, 4.8]},
                    "fall": {"layer_weights": {"float_drift": 1.15}},
                },
            },
        },
    }
    (pack_dir / "character.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Built {pack_dir} ({len(core_frames)} core + {len(custom_frames)} custom states)")


def main() -> None:
    build_big_totoro_cel()
    build_chu_totoro_cel()
    build_chibi_totoro_cel()
    print("All 3 brand-new Ghibli Cel deskmate packs built cleanly!")


if __name__ == "__main__":
    main()
