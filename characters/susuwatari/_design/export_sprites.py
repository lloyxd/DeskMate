"""Export Susuwatari gameplay sprite strips from the parametric soot rig.

Renders each pose with headless Edge onto a transparent canvas (SVG image
drawn with drawImage, then canvas.toDataURL) so anti-aliased edges composite
against alpha 0. White eyes are never color-keyed.

Re-run from this folder:

    python export_sprites.py
"""

from __future__ import annotations

import base64
import json
import math
import re
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

import soot_rig as rig

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
SPRITE_DIR = ROOT / "sprites"
CHAR_JSON = ROOT / "character.json"

CELL = rig.CELL
FOOT_Y = 84
SIT_Y = 62
GRAB_POINT = (48, 40)
PEEK_EDGE_X = 30

FRAME_COUNT = {
    "idle": 8,
    "walk": 8,
    "sit": 8,
    "grab": 6,
    "fall": 8,
    "land": 6,
    "peek": 8,
    "react": 8,
    "sleep": 8,
    "hover_bob": 8,
    "scatter_reform": 10,
    "candy_carry": 8,
}

CORE_STATES = {
    "idle": {"sprite": "sprites/idle.png", "frames": 8, "fps": 10, "loop": True, "directional": False},
    "walk": {"sprite": "sprites/walk.png", "frames": 8, "fps": 14, "loop": True, "directional": True},
    "sit": {"sprite": "sprites/sit.png", "frames": 8, "fps": 8, "loop": True, "directional": False},
    "grab": {"sprite": "sprites/grab.png", "frames": 6, "fps": 12, "loop": True, "directional": False},
    "fall": {"sprite": "sprites/fall.png", "frames": 8, "fps": 12, "loop": True, "directional": False},
    "land": {"sprite": "sprites/land.png", "frames": 6, "fps": 16, "loop": False, "directional": False},
    "peek": {"sprite": "sprites/peek.png", "frames": 8, "fps": 10, "loop": True, "directional": True},
    "react": {"sprite": "sprites/react.png", "frames": 8, "fps": 14, "loop": False, "directional": False},
    "sleep": {"sprite": "sprites/sleep.png", "frames": 8, "fps": 5, "loop": True, "directional": False},
}

CUSTOM_STATES = {
    "hover_bob": {
        "sprite": "sprites/hover_bob.png",
        "frames": 8,
        "fps": 8,
        "loop": True,
        "directional": False,
    },
    "scatter_reform": {
        "sprite": "sprites/scatter_reform.png",
        "frames": 10,
        "fps": 12,
        "loop": False,
        "directional": False,
        "chain_next": "idle",
        "crossfade": 0.06,
    },
    "candy_carry": {
        "sprite": "sprites/candy_carry.png",
        "frames": 8,
        "fps": 12,
        "loop": True,
        "directional": True,
    },
}

ANIMATION = {
    "preset": "soot_scurry",
    "crossfade_duration": 0.10,
    "walk_speed": 70,
    "gravity_scale": 0.62,
    "layers": {
        "breathe": 0.55,
        "idle_sway": 0.60,
        "walk_bounce": 0.50,
        "momentum_tilt": 1.25,
        "grab_pendulum": 1.15,
        "land_squash": 0.90,
        "float_drift": 1.00,
        "hop_squash": 1.25,
        "jitter": 1.00,
    },
    "state_overrides": {
        "walk": {"velocity_scale": 1.0},
        "fall": {"layer_weights": {"float_drift": 1.0, "jitter": 0.35}},
        "scatter_reform": {"crossfade": 0.06, "chain_next": "idle"},
    },
}

IDLE_WEIGHTS = {
    "idle": 2.8,
    "walk": 3.8,
    "sit": 1.0,
    "peek": 1.6,
    "hover_bob": 2.2,
    "candy_carry": 1.5,
    "scatter_reform": 0.9,
}


def edge_path() -> Path:
    for candidate in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.is_file():
            return candidate
    raise SystemExit("Microsoft Edge was not found; sprite export needs headless Edge.")


def _eyes(
    left_pupil: tuple[float, float],
    right_pupil: tuple[float, float],
    *,
    blink_l: float = 0.0,
    blink_r: float = 0.0,
    mood: str = "open",
    scale: float = 1.0,
) -> tuple[rig.Eye, rig.Eye]:
    return (
        rig.Eye(pupil=left_pupil, blink=blink_l, mood=mood, scale=scale),
        rig.Eye(pupil=right_pupil, blink=blink_r, mood=mood, scale=scale),
    )


def _grounded(sy: float, radius: float = rig.RADIUS, splay: float = 0.0) -> float:
    """Center Y so the fuzz fringe sits on FOOT_Y."""
    return FOOT_Y - radius * sy - (8.6 + 2.4 * splay)


def idle_frame(index: int) -> str:
    # Hover-bob ~4 px sine, bristle shimmer, independent glances, one-eye blink on frame 7.
    t = index / 8.0 * math.tau
    bob = -2.0 - 2.0 * math.sin(t)
    glances = (
        ((0.4, 0.1), (0.8, 0.0)),
        ((1.1, -0.2), (0.3, 0.2)),
        ((0.2, -0.4), (-0.4, -0.1)),
        ((-0.8, 0.0), (-1.0, 0.15)),
        ((-0.3, 0.3), (0.5, 0.2)),
        ((0.9, 0.15), (1.2, -0.1)),
        ((0.5, 0.0), (0.2, 0.1)),
        ((0.3, 0.1), (0.6, 0.0)),
    )
    left_p, right_p = glances[index]
    blink_l = 1.0 if index == 6 else 0.0
    left, right = _eyes(left_p, right_p, blink_l=blink_l, blink_r=0.0)
    sy = 1.0 + 0.03 * math.sin(t + 0.4)
    sx, sy = rig.volume_pair(sy)
    pose = rig.Pose(
        cx=48.0,
        cy=_grounded(sy) + bob,
        sx=sx,
        sy=sy,
        bristle_phase=index * 0.85,
        bristle_splay=0.04 * math.sin(t),
        left=left,
        right=right,
        uid=f"idle{index}",
    )
    return rig.cell_svg(pose)


def walk_frame(index: int) -> str:
    # Anticipation pancake -> tall stretch -> peak -> fall -> land squash -> rebound -> settle.
    keys = (
        # sy, lift, trail, splay, pupils, rot
        (0.74, 0.0, 0.15, 0.10, ((0.2, 1.1), (0.4, 1.0)), 0.0),
        (1.30, -6.0, -0.85, 0.00, ((0.6, -0.6), (0.8, -0.5)), 4.0),
        (1.24, -10.0, -0.35, 0.00, ((1.3, -0.2), (1.4, -0.15)), 2.0),
        (1.16, -6.0, 0.80, 0.00, ((1.1, 0.3), (1.2, 0.25)), -2.0),
        (0.68, 0.0, 0.10, 0.85, ((0.3, 0.9), (0.5, 0.85)), 0.0),
        (1.28, -5.0, -0.20, 0.70, ((0.7, -0.3), (0.9, -0.25)), 3.0),
        (0.88, 0.0, 0.05, 0.22, ((0.5, 0.2), (0.7, 0.15)), 0.0),
        (0.98, 0.0, 0.00, 0.06, ((0.6, 0.1), (0.8, 0.05)), 0.0),
    )
    sy, lift, trail, splay, pupils, rot = keys[index]
    sx, sy = rig.volume_pair(sy)
    left, right = _eyes(pupils[0], pupils[1], mood="open")
    pose = rig.Pose(
        cx=48.0 + (1.2 if index in (1, 2, 5) else 0.0),
        cy=_grounded(sy, splay=splay) + lift,
        sx=sx,
        sy=sy,
        rot=rot,
        bristle_phase=index * 0.95,
        bristle_splay=splay,
        bristle_trail=trail,
        left=left,
        right=right,
        uid=f"walk{index}",
    )
    return rig.cell_svg(pose)


def sit_frame(index: int) -> str:
    t = index / 8.0 * math.tau
    bob = -1.6 * math.sin(t)
    scan = (
        ((-1.1, 0.1), (-0.8, 0.15)),
        ((-0.4, 0.0), (-0.2, 0.05)),
        ((0.6, -0.1), (0.9, -0.05)),
        ((1.2, 0.05), (1.0, 0.1)),
        ((0.5, 0.2), (0.3, 0.15)),
        ((-0.3, 0.1), (-0.6, 0.05)),
        ((-1.0, 0.0), (-1.2, 0.1)),
        ((-0.7, 0.15), (-0.5, 0.1)),
    )
    sy = 0.90 + 0.03 * math.sin(t)
    sx, sy = rig.volume_pair(sy)
    left, right = _eyes(scan[index][0], scan[index][1])
    # Perched on sit_y: bottom of the puff rests near the ledge line.
    cy = SIT_Y - rig.RADIUS * sy + 2.0 + bob
    pose = rig.Pose(
        cx=48.0,
        cy=cy,
        sx=sx * 1.04,
        sy=sy,
        bristle_phase=index * 0.7,
        bristle_splay=0.12,
        left=left,
        right=right,
        uid=f"sit{index}",
    )
    return rig.cell_svg(pose)


def grab_frame(index: int) -> str:
    sway = (-7.0, -2.0, 5.0, 8.0, 1.5, -5.0)[index]
    dart = (
        ((-1.3, -0.6), (1.2, 0.4)),
        ((1.1, -0.8), (-0.9, -0.3)),
        ((0.4, 1.0), (1.3, 0.7)),
        ((-1.2, 0.5), (-0.4, 1.1)),
        ((1.0, -0.2), (0.2, -0.9)),
        ((-0.6, -0.4), (0.8, 0.3)),
    )
    sy = 1.08 + 0.04 * math.sin(index)
    sx, sy = rig.volume_pair(sy)
    left, right = _eyes(dart[index][0], dart[index][1], mood="grab", scale=1.22)
    pose = rig.Pose(
        cx=48.0,
        cy=54.0 + (index % 2) * 0.8,
        sx=sx,
        sy=sy,
        rot=sway,
        bristle_phase=index * 1.3,
        bristle_splay=0.95,
        bristle_len=10.4,
        left=left,
        right=right,
        uid=f"grab{index}",
    )
    return rig.cell_svg(pose)


def fall_frame(index: int) -> str:
    t = index / 8.0 * math.tau
    sway = 3.2 * math.sin(t)
    flutter = 2.4 * math.sin(t * 2.0)
    sy = 1.10 + 0.06 * math.sin(t)
    sx, sy = rig.volume_pair(sy)
    pupils = (
        ((0.4, 0.8), (0.6, 0.7)),
        ((0.8, 0.5), (0.3, 0.9)),
        ((0.2, 0.4), (0.7, 0.3)),
        ((-0.3, 0.6), (0.2, 0.5)),
        ((0.5, 0.9), (0.8, 0.8)),
        ((0.9, 0.4), (0.4, 0.6)),
        ((0.1, 0.5), (0.5, 0.4)),
        ((0.3, 0.7), (0.6, 0.6)),
    )
    left, right = _eyes(pupils[index][0], pupils[index][1], mood="surprised")
    pose = rig.Pose(
        cx=48.0 + sway,
        cy=46.0 + flutter,
        sx=sx,
        sy=sy,
        rot=sway * 0.8,
        bristle_phase=index * 1.05,
        bristle_trail=0.95,
        bristle_splay=0.08,
        left=left,
        right=right,
        uid=f"fall{index}",
    )
    return rig.cell_svg(pose)


def land_frame(index: int) -> str:
    keys = (
        (1.18, -3.0, 0.55, 0.10, "surprised"),
        (0.66, 0.0, 0.05, 1.00, "open"),
        (0.72, 0.0, 0.00, 0.80, "open"),
        (1.26, -4.0, -0.25, 0.55, "open"),
        (0.90, 0.0, 0.00, 0.18, "open"),
        (1.00, 0.0, 0.00, 0.04, "open"),
    )
    sy, lift, trail, splay, mood = keys[index]
    sx, sy = rig.volume_pair(sy)
    left, right = _eyes((0.4, 0.3), (0.6, 0.25), mood=mood)
    pose = rig.Pose(
        cx=48.0,
        cy=_grounded(sy, splay=splay) + lift,
        sx=sx,
        sy=sy,
        bristle_phase=index * 0.8,
        bristle_splay=splay,
        bristle_trail=trail,
        left=left,
        right=right,
        uid=f"land{index}",
    )
    return rig.cell_svg(pose)


def peek_frame(index: int) -> str:
    lean = (0.0, 3.0, 1.5, 4.0, 2.0, 3.5, 1.0, 2.5)[index]
    blink = 1.0 if index == 5 else 0.0
    glances = (
        ((1.3, 0.0), (1.4, 0.05)),
        ((1.5, -0.2), (1.2, -0.1)),
        ((1.1, 0.2), (1.3, 0.15)),
        ((1.4, 0.0), (1.5, 0.1)),
        ((1.2, -0.15), (1.0, -0.05)),
        ((1.3, 0.0), (1.4, 0.0)),
        ((1.0, 0.1), (1.2, 0.05)),
        ((1.35, 0.0), (1.45, 0.05)),
    )
    sy = 1.02
    sx, sy = rig.volume_pair(sy)
    left, right = _eyes(
        glances[index][0],
        glances[index][1],
        blink_l=blink,
        blink_r=blink,
        mood="surprised",
        scale=1.16,
    )
    pose = rig.Pose(
        cx=PEEK_EDGE_X + 16.0 + lean,
        cy=50.0 + (index % 3) * 0.6,
        sx=sx,
        sy=sy,
        bristle_phase=index * 0.9,
        bristle_splay=0.18,
        left=left,
        right=right,
        peek_clip=True,
        peek_edge=float(PEEK_EDGE_X),
        uid=f"peek{index}",
    )
    return rig.cell_svg(pose)


def react_frame(index: int) -> str:
    keys = (
        (0.78, 0.0, 0.20, "surprised"),
        (1.22, -6.0, 0.05, "surprised"),
        (1.18, -9.0, 0.00, "happy"),
        (0.74, 0.0, 0.70, "happy"),
        (1.20, -5.0, 0.40, "happy"),
        (0.82, 0.0, 0.25, "happy"),
        (1.08, -2.0, 0.10, "open"),
        (1.00, 0.0, 0.04, "open"),
    )
    sy, lift, splay, mood = keys[index]
    sx, sy = rig.volume_pair(sy)
    spark_sets = (
        (),
        ((28.0, 28.0, 3.2, 0.7), (70.0, 24.0, 2.6, 0.5)),
        ((24.0, 22.0, 3.8, 1.0), (74.0, 20.0, 3.4, 0.9), (48.0, 14.0, 2.4, 0.8)),
        ((26.0, 30.0, 2.8, 0.55), (72.0, 28.0, 3.0, 0.7)),
        ((22.0, 26.0, 3.4, 0.85), (76.0, 22.0, 2.8, 0.75), (50.0, 16.0, 2.2, 0.6)),
        ((30.0, 32.0, 2.2, 0.4), (68.0, 30.0, 2.4, 0.45)),
        ((34.0, 26.0, 1.8, 0.25),),
        (),
    )
    left, right = _eyes((0.5, -0.2), (0.7, -0.15), mood=mood, scale=1.08)
    pose = rig.Pose(
        cx=48.0,
        cy=_grounded(sy, splay=splay) + lift,
        sx=sx,
        sy=sy,
        bristle_phase=index * 1.1,
        bristle_splay=splay,
        left=left,
        right=right,
        sparkles=spark_sets[index],
        uid=f"react{index}",
    )
    return rig.cell_svg(pose)


def sleep_frame(index: int) -> str:
    t = index / 8.0 * math.tau
    breath = 0.86 + 0.06 * math.sin(t)
    sx, sy = rig.volume_pair(breath)
    zzz = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t))
    left, right = _eyes((0.1, 0.4), (0.2, 0.35), mood="sleep")
    pose = rig.Pose(
        cx=48.0,
        cy=_grounded(sy, splay=0.20) + 1.0,
        sx=sx * 1.06,
        sy=sy,
        bristle_phase=index * 0.35,
        bristle_splay=0.20,
        bristle_len=8.0,
        left=left,
        right=right,
        zzz=zzz,
        uid=f"sleep{index}",
    )
    return rig.cell_svg(pose)


def hover_bob_frame(index: int) -> str:
    t = index / 8.0 * math.tau
    bob = -5.5 * math.sin(t)
    sy = 1.04 + 0.05 * math.sin(t + 0.6)
    sx, sy = rig.volume_pair(sy)
    specks = (
        (22.0 + 2.0 * math.sin(t + 1.2), 62.0 - 4.0 * math.cos(t), 2.2),
        (74.0 - 2.4 * math.cos(t + 0.4), 34.0 + 3.5 * math.sin(t + 0.8), 1.8),
    )
    left, right = _eyes((0.7, -0.2), (-0.2, 0.3) if index % 2 == 0 else (0.9, 0.1))
    pose = rig.Pose(
        cx=48.0 + 1.4 * math.sin(t * 0.5),
        cy=48.0 + bob,
        sx=sx,
        sy=sy,
        bristle_phase=index * 0.8,
        bristle_trail=0.15 * math.sin(t),
        left=left,
        right=right,
        specks=specks,
        uid=f"hover{index}",
    )
    return rig.cell_svg(pose)


def scatter_reform_frame(index: int) -> str:
    # 1-3 burst, 4-6 hang as specks (ma), 7-10 reform with squash.
    if index <= 2:
        spread = (8.0, 16.0, 22.0)[index]
        puffs = (
            rig.Puff(48.0 - spread, 50.0 - index * 2.0, 8.5, phase=index * 0.8, pupil=(-0.6, 0.2)),
            rig.Puff(48.0 + spread * 0.85, 46.0 + index, 7.6, phase=index * 1.1, pupil=(0.7, -0.1)),
            rig.Puff(48.0 + spread * 0.15, 58.0 + index * 1.4, 7.2, phase=index * 0.6, pupil=(0.2, 0.5)),
        )
        pose = rig.Pose(hide_body=True, puffs=puffs, uid=f"sc{index}")
        return rig.cell_svg(pose)
    if index <= 5:
        hang = index - 3
        puffs = (
            rig.Puff(24.0 + hang * 0.6, 42.0 + hang, 7.4, phase=1.5 + hang, pupil=(-0.4, 0.1), opacity=0.92),
            rig.Puff(70.0 - hang * 0.4, 38.0 + hang * 0.8, 6.8, phase=2.0 + hang, pupil=(0.5, 0.0), opacity=0.92),
            rig.Puff(50.0, 64.0 - hang * 0.5, 6.4, phase=1.2 + hang, pupil=(0.1, 0.4), opacity=0.90),
        )
        pose = rig.Pose(hide_body=True, puffs=puffs, uid=f"sc{index}")
        return rig.cell_svg(pose)
    reform = (
        (0.70, 0.55, ((0.2, 0.4), (0.4, 0.3))),
        (0.82, 0.20, ((0.5, 0.1), (0.6, 0.05))),
        (1.18, 0.08, ((0.6, -0.2), (0.7, -0.15))),
        (1.00, 0.04, ((0.5, 0.1), (0.6, 0.05))),
    )[index - 6]
    sy, splay, pupils = reform
    sx, sy = rig.volume_pair(sy)
    left, right = _eyes(pupils[0], pupils[1], mood="surprised" if index < 9 else "open")
    pose = rig.Pose(
        cx=48.0,
        cy=_grounded(sy, splay=splay),
        sx=sx,
        sy=sy,
        bristle_phase=index * 0.7,
        bristle_splay=splay,
        left=left,
        right=right,
        uid=f"sc{index}",
    )
    return rig.cell_svg(pose)


def candy_carry_frame(index: int) -> str:
    keys = (
        (0.76, 0.0, 0.12),
        (1.22, -4.0, 0.00),
        (1.16, -7.0, 0.00),
        (1.10, -4.0, 0.00),
        (0.72, 0.0, 0.70),
        (1.18, -3.0, 0.36),
        (0.90, 0.0, 0.16),
        (1.00, 0.0, 0.06),
    )
    sy, lift, splay = keys[index]
    sx, sy = rig.volume_pair(sy)
    color = rig.KONPEITO[index % 3]
    spark = (
        ((36.0, 18.0, 2.2, 0.7), (62.0, 16.0, 1.8, 0.5)),
        ((34.0, 14.0, 2.6, 0.9), (64.0, 12.0, 2.2, 0.8)),
        ((32.0, 12.0, 2.4, 1.0), (66.0, 10.0, 2.6, 0.9)),
        ((38.0, 16.0, 2.0, 0.6), (60.0, 14.0, 2.0, 0.55)),
        ((36.0, 20.0, 2.2, 0.7), (62.0, 18.0, 1.8, 0.5)),
        ((34.0, 15.0, 2.4, 0.85), (64.0, 13.0, 2.2, 0.75)),
        ((38.0, 18.0, 1.8, 0.45),),
        ((40.0, 20.0, 1.6, 0.35),),
    )
    left, right = _eyes((0.4, -0.5), (0.6, -0.45), mood="happy", scale=1.06)
    pose = rig.Pose(
        cx=48.0,
        cy=_grounded(sy, splay=splay) + lift + 1.0,
        sx=sx,
        sy=sy,
        bristle_phase=index * 0.9,
        bristle_splay=splay,
        bristle_trail=-0.4 if lift < -4 else 0.1,
        left=left,
        right=right,
        arms=True,
        candy=color,
        candy_bob=-1.5 if lift < -6 else 0.4,
        sparkles=spark[index],
        uid=f"candy{index}",
    )
    return rig.cell_svg(pose)


BUILDERS = {
    "idle": idle_frame,
    "walk": walk_frame,
    "sit": sit_frame,
    "grab": grab_frame,
    "fall": fall_frame,
    "land": land_frame,
    "peek": peek_frame,
    "react": react_frame,
    "sleep": sleep_frame,
    "hover_bob": hover_bob_frame,
    "scatter_reform": scatter_reform_frame,
    "candy_carry": candy_carry_frame,
}


def build_svgs() -> dict[str, list[str]]:
    return {
        name: [builder(index) for index in range(FRAME_COUNT[name])]
        for name, builder in BUILDERS.items()
    }


def render_strips(svgs: dict[str, list[str]]) -> dict[str, bytes]:
    payload = json.dumps(svgs).replace("<", "\\u003c")
    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>html,body{{margin:0;background:transparent}}</style>
</head>
<body>
<pre id="out">PENDING</pre>
<script type="application/json" id="jobs">{payload}</script>
<script>
const jobs = JSON.parse(document.getElementById("jobs").textContent);
function loadSvg(svg) {{
  return new Promise((resolve, reject) => {{
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("svg image failed"));
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }});
}}
(async () => {{
  try {{
    const out = {{}};
    for (const name of Object.keys(jobs)) {{
      const frames = jobs[name];
      const canvas = document.createElement("canvas");
      canvas.width = frames.length * {CELL};
      canvas.height = {CELL};
      const ctx = canvas.getContext("2d", {{alpha: true}});
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (let i = 0; i < frames.length; i++) {{
        const img = await loadSvg(frames[i]);
        ctx.drawImage(img, i * {CELL}, 0, {CELL}, {CELL});
      }}
      out[name] = canvas.toDataURL("image/png");
    }}
    document.getElementById("out").textContent = "BEGIN_SPRITES\\n" + JSON.stringify(out) + "\\nEND_SPRITES";
  }} catch (err) {{
    document.getElementById("out").textContent = "SPRITE_ERROR " + (err && err.stack ? err.stack : err);
  }}
}})();
</script>
</body>
</html>
"""
    tmp = Path(tempfile.mkdtemp(prefix="linkclick-soot-"))
    html_path = tmp / "strips.html"
    user_dir = tmp / "edge-profile"
    html_path.write_text(html, encoding="utf-8")
    url = "file:///" + html_path.resolve().as_posix()
    cmd = [
        str(edge_path()),
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--hide-scrollbars",
        "--allow-file-access-from-files",
        "--virtual-time-budget=90000",
        "--dump-dom",
        f"--user-data-dir={user_dir}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=180)
        text = proc.stdout.decode("utf-8", errors="replace")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    match = re.search(r'<pre id="out">(.*?)</pre>', text, re.DOTALL)
    if not match:
        tail = text[-1500:] if text else proc.stderr.decode("utf-8", errors="replace")[-1500:]
        raise SystemExit(f"Edge did not return a sprite document.\n{tail}")
    body = match.group(1).strip()
    if body.startswith("SPRITE_ERROR") or body == "PENDING" or "BEGIN_SPRITES" not in body:
        raise SystemExit(f"Edge sprite render failed:\n{body[:2000]}")
    raw = body.split("BEGIN_SPRITES", 1)[1].split("END_SPRITES", 1)[0].strip()
    encoded = json.loads(raw)
    pngs: dict[str, bytes] = {}
    for name, data_url in encoded.items():
        b64 = data_url.split(",", 1)[1]
        pngs[name] = base64.b64decode(b64)
    return pngs


def paeth(left: int, up: int, upper_left: int) -> int:
    estimate = left + up - upper_left
    dist_left = abs(estimate - left)
    dist_up = abs(estimate - up)
    dist_upper_left = abs(estimate - upper_left)
    if dist_left <= dist_up and dist_left <= dist_upper_left:
        return left
    if dist_up <= dist_upper_left:
        return up
    return upper_left


def decode_png(data: bytes) -> tuple[int, int, int, int, list[bytearray]]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("not a PNG")
    pos = 8
    width = height = color_type = bit_depth = interlace = None
    idat = []
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        kind = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat.append(chunk)
        elif kind == b"IEND":
            break
    if interlace:
        raise SystemExit("interlaced PNG is not expected from canvas export")
    if color_type != 6 or bit_depth != 8:
        raise SystemExit(f"expected 8-bit RGBA, got color={color_type} depth={bit_depth}")
    raw = zlib.decompress(b"".join(idat))
    stride = width * 4
    rows: list[bytearray] = []
    index = 0
    prev = bytearray(stride)
    for _y in range(height):
        filter_type = raw[index]
        index += 1
        scan = bytearray(raw[index : index + stride])
        index += stride
        recon = bytearray(stride)
        for x in range(stride):
            left = recon[x - 4] if x >= 4 else 0
            up = prev[x]
            upper_left = prev[x - 4] if x >= 4 else 0
            value = scan[x]
            if filter_type == 0:
                recon[x] = value
            elif filter_type == 1:
                recon[x] = (value + left) & 255
            elif filter_type == 2:
                recon[x] = (value + up) & 255
            elif filter_type == 3:
                recon[x] = (value + ((left + up) // 2)) & 255
            elif filter_type == 4:
                recon[x] = (value + paeth(left, up, upper_left)) & 255
            else:
                raise SystemExit(f"bad png filter {filter_type}")
        rows.append(recon)
        prev = recon
    return width, height, color_type, bit_depth, rows


def alpha_at(rows: list[bytearray], x: int, y: int) -> int:
    return rows[y][x * 4 + 3]


def lowest_opaque(rows: list[bytearray], frame: int, threshold: int = 128) -> int | None:
    x0 = frame * CELL
    for y in range(CELL - 1, -1, -1):
        row = rows[y]
        for x in range(x0, x0 + CELL):
            if row[x * 4 + 3] >= threshold:
                return y
    return None


def cell_bounds(rows: list[bytearray], frame: int, threshold: int = 32) -> tuple[int, int, int, int] | None:
    x0 = frame * CELL
    min_x, min_y, max_x, max_y = CELL, CELL, -1, -1
    for y in range(CELL):
        row = rows[y]
        for x in range(CELL):
            if row[(x0 + x) * 4 + 3] >= threshold:
                if x < min_x:
                    min_x = x
                if y < min_y:
                    min_y = y
                if x > max_x:
                    max_x = x
                if y > max_y:
                    max_y = y
    if max_x < 0:
        return None
    return min_x, min_y, max_x, max_y


def count_channel(rows: list[bytearray], frame: int, predicate) -> int:
    x0 = frame * CELL
    found = 0
    for y in range(CELL):
        row = rows[y]
        for x in range(x0, x0 + CELL):
            i = x * 4
            if predicate(row[i], row[i + 1], row[i + 2], row[i + 3]):
                found += 1
    return found


def leftmost(rows: list[bytearray], frame: int, threshold: int = 64) -> tuple[int, int] | None:
    x0 = frame * CELL
    for x in range(CELL):
        for y in range(CELL):
            if rows[y][(x0 + x) * 4 + 3] >= threshold:
                return x, y
    return None


def write_manifest(anchors: dict[str, int | list[int]]) -> None:
    manifest = {
        "schema_version": "1.0",
        "id": "susuwatari",
        "name": "Susuwatari",
        "description": "Studio Ghibli soot sprite desktop companion",
        "frame_size": [CELL, CELL],
        "default_scale": 0.90,
        "facing_default": "right",
        "anchors": anchors,
        "states": CORE_STATES,
        "extensions": {
            "custom_states": CUSTOM_STATES,
            "app_triggers": [],
            "idle_weights": IDLE_WEIGHTS,
            "animation": ANIMATION,
        },
    }
    text = json.dumps(manifest, indent=2) + "\n"
    text = text.replace('"default_scale": 0.9,', '"default_scale": 0.90,')
    CHAR_JSON.write_text(text, encoding="utf-8")


def measure_manifest(pngs: dict[str, bytes]) -> dict:
    _w, _h, _c, _d, idle_rows = decode_png(pngs["idle"])
    _w, _h, _c, _d, walk_rows = decode_png(pngs["walk"])
    _w, _h, _c, _d, sit_rows = decode_png(pngs["sit"])
    _w, _h, _c, _d, peek_rows = decode_png(pngs["peek"])
    _w, _h, _c, _d, grab_rows = decode_png(pngs["grab"])
    idle_low = max(lowest_opaque(idle_rows, i) or 0 for i in range(FRAME_COUNT["idle"]))
    walk_low = max(lowest_opaque(walk_rows, i) or 0 for i in range(FRAME_COUNT["walk"]))
    foot = max(idle_low, walk_low)
    sit_low = max(lowest_opaque(sit_rows, i) or 0 for i in range(FRAME_COUNT["sit"]))
    # sit_y is the ledge line the perched puff rests on.
    sit_y = min(SIT_Y, sit_low)
    grip = leftmost(peek_rows, 0)
    peek_x = grip[0] if grip else PEEK_EDGE_X
    gx, gy = GRAB_POINT
    if alpha_at(grab_rows, gx, gy) < 64:
        # Nudge onto the pinched body if the nominal point missed.
        found = None
        for radius in range(1, 12):
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    x, y = gx + dx, gy + dy
                    if 0 <= x < CELL and 0 <= y < CELL and alpha_at(grab_rows, x, y) >= 128:
                        found = (x, y)
                        break
                if found:
                    break
            if found:
                break
        if found:
            gx, gy = found
    return {
        "foot_y": int(foot),
        "sit_y": int(sit_y),
        "grab_point": [int(gx), int(gy)],
        "peek_edge_x": int(peek_x),
    }


def verify(pngs: dict[str, bytes], anchors: dict) -> list[str]:
    errors: list[str] = []
    decoded = {}
    print("\nVerification")
    for name, count in FRAME_COUNT.items():
        width, height, color_type, bit_depth, rows = decode_png(pngs[name])
        decoded[name] = (width, height, color_type, bit_depth, rows)
        expected_w = count * CELL
        print(f"  {name}: {width}x{height} color={color_type} depth={bit_depth}")
        if (width, height) != (expected_w, CELL):
            errors.append(f"{name}: size {width}x{height}, expected {expected_w}x{CELL}")
        if color_type != 6 or bit_depth != 8:
            errors.append(f"{name}: not 8-bit RGBA")
        corners = (
            alpha_at(rows, 0, 0),
            alpha_at(rows, width - 1, 0),
            alpha_at(rows, 0, height - 1),
            alpha_at(rows, width - 1, height - 1),
        )
        if any(c != 0 for c in corners):
            errors.append(f"{name}: corner alpha {corners} (want 0)")
        min_opaque = 40 if name == "scatter_reform" else 180
        for frame in range(count):
            x0 = frame * CELL
            border = 0
            for x in range(x0, x0 + CELL):
                border += rows[0][x * 4 + 3] + rows[CELL - 1][x * 4 + 3]
            for y in range(CELL):
                border += rows[y][x0 * 4 + 3] + rows[y][(x0 + CELL - 1) * 4 + 3]
            bounds = cell_bounds(rows, frame, 32)
            opaque = count_channel(rows, frame, lambda r, g, b, a: a >= 128)
            if opaque < min_opaque:
                errors.append(f"{name} frame {frame}: only {opaque} opaque pixels")
            if bounds is None:
                errors.append(f"{name} frame {frame}: empty")
                continue
            min_x, min_y, max_x, max_y = bounds
            if min_x < 1 or min_y < 1 or max_x > CELL - 2 or max_y > CELL - 2 or border:
                errors.append(
                    f"{name} frame {frame}: clips the cell border "
                    f"bbox=({min_x},{min_y})-({max_x},{max_y}) border_alpha={border}"
                )
        if name in ("idle", "walk", "sit"):
            whites = count_channel(
                rows, 0, lambda r, g, b, a: a > 180 and r > 230 and g > 230 and b > 230
            )
            print(f"    eye-white pixels frame0={whites}")
            if whites < 20:
                errors.append(f"{name} frame 0: white eyes missing ({whites})")

    idle_rows = decoded["idle"][4]
    walk_rows = decoded["walk"][4]
    foot = anchors["foot_y"]
    idle_feet = [lowest_opaque(idle_rows, i) for i in range(FRAME_COUNT["idle"])]
    walk_feet = [lowest_opaque(walk_rows, i) for i in range(FRAME_COUNT["walk"])]
    print(f"  foot rows idle={idle_feet} walk={walk_feet}")
    idle_low = max(v for v in idle_feet if v is not None)
    walk_low = max(v for v in walk_feet if v is not None)
    if abs(idle_low - foot) > 3:
        errors.append(f"idle sole y {idle_low} far from foot_y {foot}")
    if abs(walk_low - foot) > 3:
        errors.append(f"walk sole y {walk_low} far from foot_y {foot}")

    sit_y = anchors["sit_y"]
    sit_rows = decoded["sit"][4]
    sit_low = max(lowest_opaque(sit_rows, i) or 0 for i in range(FRAME_COUNT["sit"]))
    sit_alpha = alpha_at(sit_rows, 48, sit_y) if 0 <= sit_y < CELL else -1
    print(f"  sit_y={sit_y} alpha_at_center={sit_alpha} lowest={sit_low}")
    if sit_alpha < 64 and sit_low < sit_y:
        errors.append(f"sit_y {sit_y} is not on the perched puff (alpha {sit_alpha}, low {sit_low})")

    gx, gy = anchors["grab_point"]
    grab_rows = decoded["grab"][4]
    grab_alpha = alpha_at(grab_rows, gx, gy)
    print(f"  grab_point=[{gx},{gy}] alpha={grab_alpha}")
    if grab_alpha < 64:
        errors.append(f"grab_point [{gx},{gy}] alpha {grab_alpha} is not on the soot ball")

    peek_rows = decoded["peek"][4]
    grips = [leftmost(peek_rows, i) for i in range(FRAME_COUNT["peek"])]
    print(f"  peek leftmost (x,y)={grips}")
    grip_xs = [g[0] for g in grips if g]
    if not grip_xs:
        errors.append("peek frames have no pixels")
    elif abs(min(grip_xs) - anchors["peek_edge_x"]) > 2:
        errors.append(f"peek_edge_x {anchors['peek_edge_x']} != leftmost {min(grip_xs)}")

    candy_pink = count_channel(
        decoded["candy_carry"][4],
        0,
        lambda r, g, b, a: a > 160 and r > 220 and 140 < g < 210 and 170 < b < 230,
    )
    print(f"  candy_carry pink pixels={candy_pink}")
    if candy_pink < 8:
        errors.append(f"candy_carry konpeito missing ({candy_pink} pink pixels)")
    return errors


def main() -> None:
    print("rendering sprite strips in headless Edge...", flush=True)
    pngs = render_strips(build_svgs())
    missing = [name for name in FRAME_COUNT if name not in pngs]
    if missing:
        raise SystemExit(f"missing strips: {missing}")
    measured = measure_manifest(pngs)
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)
    for name, blob in pngs.items():
        (SPRITE_DIR / f"{name}.png").write_bytes(blob)
    write_manifest(measured)
    errors = verify(pngs, measured)
    print("\nAnchors")
    print(json.dumps(measured, indent=2))
    print("\nFiles")
    print(CHAR_JSON)
    for name in FRAME_COUNT:
        path = SPRITE_DIR / f"{name}.png"
        print(f"{path}  {path.stat().st_size} bytes")
    if errors:
        print("\nFAILED")
        for err in errors:
            print(" -", err)
        raise SystemExit(1)
    print("\nPASSED all sprite checks")


if __name__ == "__main__":
    main()
