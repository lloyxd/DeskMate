"""Export Link's gameplay sprite strips from the approved vector rig.

Renders each pose with headless Edge onto a transparent canvas (SVG image
drawn with drawImage, then canvas.toDataURL) so anti-aliased edges composite
against alpha 0. Cream, eye highlights, and the outline are never color-keyed.

Re-run from this folder:

    python export_sprites.py
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

import redraw_art as art

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
SPRITE_DIR = ROOT / "sprites"
CHAR_JSON = ROOT / "character.json"

CELL = 192
SCALE = 0.20
CX = 96.0
FOOT_Y = 176.0
# Source Y of the standing boot-stroke bottom. Mapped to FOOT_Y.
FRONT_Y = 905.2
WALK_X = 268.0
SLEEP_X = 280.0
# Collar/scruff the grab sway pivots around (undershirt, just under the chin).
GRAB_SRC = (246.0, 448.0)
# Hip line where the sit tunic rests on a ledge.
SIT_SRC_Y = 648.0

FRAME_COUNT = {
    "idle": 4,
    "walk": 6,
    "sit": 4,
    "grab": 4,
    "fall": 2,
    "land": 3,
    "peek": 4,
    "react": 4,
    "sleep": 4,
}

STATES = {
    "idle": {"sprite": "sprites/idle.png", "frames": 4, "fps": 5, "loop": True, "directional": False},
    "walk": {"sprite": "sprites/walk.png", "frames": 6, "fps": 10, "loop": True, "directional": True},
    "sit": {"sprite": "sprites/sit.png", "frames": 4, "fps": 4, "loop": True, "directional": False},
    "grab": {"sprite": "sprites/grab.png", "frames": 4, "fps": 8, "loop": True, "directional": False},
    "fall": {"sprite": "sprites/fall.png", "frames": 2, "fps": 8, "loop": True, "directional": False},
    "land": {"sprite": "sprites/land.png", "frames": 3, "fps": 10, "loop": False, "directional": False},
    "peek": {"sprite": "sprites/peek.png", "frames": 4, "fps": 4, "loop": True, "directional": True},
    "react": {"sprite": "sprites/react.png", "frames": 4, "fps": 9, "loop": False, "directional": False},
    "sleep": {"sprite": "sprites/sleep.png", "frames": 4, "fps": 3, "loop": True, "directional": False},
}

_EYE_G = re.compile(r'<g fill="none" stroke="none">.*?</g>', re.DOTALL)

# Walk stride shapes share a command layout so they can be blended.
# t=0 is the lifted rear leg, t=1 is the planted forward leg (approved pose-walk).
FAR_LEG = "M 188 652 C 150 710, 132 770, 158 824 L 214 812 C 196 760, 206 710, 230 654 Z"
NEAR_LEG = "M 236 648 C 290 700, 328 760, 318 836 L 258 828 C 272 760, 250 705, 226 652 Z"
FAR_BOOT = "M 126 688 C 108 724, 132 786, 176 818 C 210 840, 236 816, 214 778 L 190 730 C 172 706, 146 694, 126 688 Z"
NEAR_BOOT = "M 250 792 C 276 774, 368 778, 386 822 C 396 858, 348 888, 286 882 L 236 872 C 220 840, 232 808, 250 792 Z"
FAR_CUFF = "M 156 758 C 176 748, 196 760, 192 774 C 176 780, 158 772, 150 764 Z"
NEAR_CUFF = "M 262 796 C 300 784, 334 796, 330 812 C 306 818, 274 810, 260 800 Z"
NEAR_SOLE = "M 250 860 C 290 878, 350 876, 372 850 C 340 866, 290 868, 254 854 Z"

# bob, far (tx, ty, rot), near (tx, ty, rot), arm_phase, head_tilt.
# Legs stay the approved boot shapes and swing rigidly around the hip.
# arm_phase 0 is the approved contact pose; 1 reverses the swing.
WALK_KEYS = [
    (0, (0, 0, 0), (0, 0, 0), 0.00, 0),
    (4, (0, -2, -10), (0, -2, 4), 0.32, -2),
    (-16, (4, -8, 26), (-4, -12, -16), 0.60, 3),
    (0, (10, 6, 16), (-12, -2, -24), 1.00, -1),
    (8, (6, 4, 6), (-8, 2, -18), 0.68, 2),
    (-16, (2, -6, 12), (-2, -8, -8), 0.36, -3),
]


def edge_path() -> Path:
    for candidate in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.is_file():
            return candidate
    raise SystemExit("Microsoft Edge was not found; sprite export needs headless Edge.")


def eye_blink(cx: float, cy: float, s: float = 1.0) -> str:
    """Soft shut lid. Replaces the open eye so the blink does not stack on it."""
    return (
        f'<path fill="none" stroke="{art.LINE}" stroke-width="{5.4 * s:.2f}" stroke-linecap="round" '
        f'd="M {cx - 17 * s:.1f} {cy - 8 * s:.1f} Q {cx - 6 * s:.1f} {cy - 16 * s:.1f} '
        f'{cx + 4 * s:.1f} {cy - 14 * s:.1f} Q {cx + 14 * s:.1f} {cy - 12 * s:.1f} {cx + 18 * s:.1f} {cy - 2 * s:.1f}"/>'
        f'<path fill="none" stroke="{art.LINE}" stroke-width="{4.8 * s:.2f}" stroke-linecap="round" '
        f'd="M {cx - 14 * s:.1f} {cy + 1 * s:.1f} Q {cx:.1f} {cy + 8 * s:.1f} {cx + 15 * s:.1f} {cy:.1f}"/>'
    )


def blink_front(svg: str) -> str:
    centers = ((198.0, 336.0), (294.0, 336.0))
    index = 0

    def repl(_match: re.Match[str]) -> str:
        nonlocal index
        if index >= len(centers):
            return _match.group(0)
        cx, cy = centers[index]
        index += 1
        return eye_blink(cx, cy)

    out = _EYE_G.sub(repl, svg)
    if index != 2:
        raise SystemExit(f"blink expected 2 eyes, replaced {index}")
    return out


def place(inner: str, anchor_x: float, anchor_y: float) -> str:
    return (
        f'<g transform="translate({CX:.3f},{FOOT_Y:.3f}) scale({SCALE}) '
        f'translate({-anchor_x:.3f},{-anchor_y:.3f})">{inner}</g>'
    )


def svg_doc(inner: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="192" height="192" '
        'viewBox="0 0 192 192" shape-rendering="geometricPrecision">'
        f"<defs>{art.DEFS}</defs>{inner}</svg>"
    )


def project(sx: float, sy: float, anchor_x: float, anchor_y: float) -> tuple[int, int]:
    px = (sx - anchor_x) * SCALE + CX
    py = (sy - anchor_y) * SCALE + FOOT_Y
    return int(round(px)), int(round(py))


def idle_frame(index: int, anchors: dict[str, float]) -> str:
    # Frame 3 (1-based) is the blink. Bob only lifts, so the soles stay put on frames 1 and 4.
    bobs = (0, -22, -10, 0)
    breaths = (1.0, 1.024, 1.012, 0.992)
    body = art.link_front("soft", "rest", "stand", "down", "back", grounded=False)
    if index == 2:
        body = blink_front(body)
    y = anchors["front"]
    inner = (
        f'<g transform="translate(0,{bobs[index]}) translate(246,{y}) scale(1,{breaths[index]}) '
        f'translate(-246,{-y})">{body}</g>'
    )
    return svg_doc(place(inner, 246, y))


def lifted_leg() -> str:
    """Rear boot from the approved walk pose. Kept rigid so the stride never melts."""
    return (
        art.P(art.CREAM_D, FAR_LEG)
        + art.P(art.BOOT, FAR_BOOT)
        + art.S(art.BOOT_L, FAR_CUFF)
    )


def planted_leg() -> str:
    """Forward boot from the approved walk pose."""
    return (
        art.P(art.CREAM, NEAR_LEG)
        + art.P(art.BOOT, NEAR_BOOT)
        + art.S(art.BOOT_L, NEAR_CUFF)
        + art.S(art.CREAM, NEAR_CUFF)
        + art.S(art.BOOT_D, NEAR_SOLE)
    )


def swing(svg: str, tx: float, ty: float, rot: float, hx: float, hy: float) -> str:
    return (
        f'<g transform="translate({tx:.1f},{ty:.1f}) rotate({rot:.1f} {hx:.1f} {hy:.1f})">{svg}</g>'
    )


def walk_torso() -> str:
    torso = (
        "M 214 424 "
        "C 198 470, 196 520, 210 568 "
        "C 204 600, 196 640, 208 678 "
        "C 250 696, 312 690, 330 666 "
        "C 340 628, 334 590, 324 558 "
        "C 336 515, 338 470, 320 428 "
        "C 280 448, 240 446, 214 424 Z"
    )
    return (
        art.S(art.CREAM, "M 236 424 L 300 470 L 250 436 Z")
        + art.P(art.CAP, torso)
        + art.S(art.CAP_D, "M 300 460 C 328 510, 332 580, 318 650 C 330 580, 322 500, 296 456 Z")
        + art.S(art.CAP_L, "M 226 450 C 236 510, 228 580, 214 640 C 230 560, 234 490, 226 450 Z", 0.85)
    )


def walk_belt() -> str:
    return (
        f'<path fill="none" stroke="{art.BELT}" stroke-width="14" stroke-linecap="round" d="M 250 446 L 308 560"/>'
        f'<path fill="none" stroke="{art.BELT_L}" stroke-width="4.5" stroke-linecap="round" d="M 254 452 L 302 548"/>'
        + art.P(art.BELT, "M 222 558 L 300 558 L 298 598 L 220 598 Z", 5)
        + art.S(art.BELT_L, "M 216 558 L 318 558 L 316 568 L 218 568 Z")
        + f'<rect x="258" y="550" width="34" height="56" rx="4" fill="{art.GOLD}" stroke="{art.LINE}" stroke-width="4.5" paint-order="stroke fill"/>'
        + f'<rect x="265" y="558" width="20" height="40" rx="2" fill="{art.GOLD_D}" stroke="none"/>'
    )


def back_arm() -> str:
    return (
        art.P(art.CAP, "M 230 450 C 196 470, 168 512, 176 548 C 196 536, 214 510, 220 478 Z")
        + art.P(art.CREAM, "M 176 540 C 156 575, 164 620, 190 632 L 214 616 C 200 590, 196 560, 206 540 Z")
        + art.P(art.BELT, "M 168 610 C 160 630, 184 646, 214 634 L 208 616 C 190 622, 174 616, 168 610 Z", 5)
        + art.P(art.SKIN, "M 176 632 C 158 646, 162 678, 188 684 C 206 678, 208 652, 196 638 Z")
    )


def fore_arm() -> str:
    return (
        art.P(art.CAP, "M 286 448 C 324 436, 358 462, 348 500 C 326 488, 300 478, 286 468 Z")
        + art.P(art.CREAM, "M 342 494 C 372 520, 366 572, 338 596 L 316 578 C 334 556, 336 522, 318 500 Z")
        + art.P(art.BELT, "M 360 560 C 372 580, 348 602, 318 590 L 324 572 C 342 578, 356 570, 360 560 Z", 5)
        + art.P(art.SKIN, "M 352 590 C 374 602, 370 636, 342 644 C 322 638, 320 612, 334 598 Z")
    )


def walk_frame(index: int, anchors: dict[str, float]) -> str:
    bob, far, near, phase, tilt = WALK_KEYS[index]
    back_rot = phase * 32
    fore_rot = phase * -30
    far_svg = swing(lifted_leg(), *far, 198, 660)
    near_svg = swing(planted_leg(), *near, 250, 680)
    # The leg whose foot has swung farther forward is drawn last.
    legs = near_svg + far_svg if far[2] > 18 else far_svg + near_svg
    inner = (
        f'<g transform="translate(0,{bob})">'
        f"{legs}"
        f"{walk_torso()}"
        f'<g transform="rotate({back_rot:.2f} 208 468)">{back_arm()}</g>'
        f'<g transform="rotate({fore_rot:.2f} 306 460)">{fore_arm()}</g>'
        f"{walk_belt()}"
        f'<g transform="rotate({tilt} 320 280)">{art.profile_head("stream")}</g>'
        f"</g>"
    )
    return svg_doc(place(inner, WALK_X, anchors["walk"]))


def sit_frame(index: int, anchors: dict[str, float]) -> str:
    left_angles = (-18, -3, 16, 5)
    right_angles = (12, 20, -5, -16)
    left = (
        art.P(art.CREAM, "M 162 676 C 150 710, 158 770, 176 832 L 228 824 C 236 760, 228 710, 220 678 C 200 666, 176 664, 162 676 Z")
        + art.S(art.CREAM_D, "M 188 720 C 180 770, 186 815, 200 838 L 188 834 C 176 785, 178 735, 190 710 Z")
        + art.boot("L")
    )
    right = (
        art.P(art.CREAM, "M 264 678 C 256 710, 250 760, 258 824 L 310 832 C 328 770, 336 710, 324 676 C 304 664, 280 664, 264 678 Z")
        + art.boot("R")
    )
    tunic = (
        "M 170 422 "
        "C 156 470, 154 520, 172 575 "
        "C 180 600, 168 624, 156 640 "
        "C 200 656, 246 662, 336 640 "
        "C 324 624, 312 600, 320 575 "
        "C 338 520, 336 470, 322 422 "
        "L 286 464 L 246 512 L 206 464 Z"
    )
    lap = (
        art.P(art.SKIN, "M 188 624 C 176 636, 180 662, 204 666 C 224 662, 226 640, 210 628 Z")
        + art.P(art.SKIN, "M 286 626 C 270 638, 272 662, 296 666 C 318 660, 316 636, 300 626 Z")
    )
    belt = (
        f'<path fill="none" stroke="{art.BELT}" stroke-width="15" stroke-linecap="round" d="M 198 448 L 294 574"/>'
        f'<path fill="none" stroke="{art.BELT_L}" stroke-width="4.5" stroke-linecap="round" d="M 204 454 L 286 566"/>'
        + art.P(art.BELT, "M 196 568 L 300 568 C 304 582, 302 596, 296 604 L 198 604 C 192 594, 192 580, 196 568 Z", 5)
        + f'<rect x="224" y="558" width="44" height="52" rx="5" fill="{art.GOLD}" stroke="{art.LINE}" stroke-width="5" paint-order="stroke fill"/>'
        + f'<rect x="233" y="566" width="26" height="36" rx="3" fill="{art.GOLD_D}" stroke="none"/>'
    )
    body = (
        f'<g transform="rotate({left_angles[index]} 196 676)">{left}</g>'
        f'<g transform="rotate({right_angles[index]} 294 678)">{right}</g>'
        + art.S(art.CREAM, "M 198 430 L 246 518 L 294 430 L 270 418 L 246 446 L 222 418 Z")
        + art.P(art.CAP, tunic)
        + art.S(art.CAP_D, "M 286 470 C 318 510, 324 560, 312 620 C 322 555, 312 495, 284 468 Z")
        + lap
        + belt
        + art.front_head("soft", "back")
    )
    return svg_doc(place(body, 246, anchors["front"]))


def grab_frame(index: int, anchors: dict[str, float]) -> str:
    # Smooth-ish sway that visits both sides. Pivot is the collar.
    angles = (-6.5, 2.5, 7.0, -2.5)
    gx, gy = GRAB_SRC
    body = art.link_front("wow", "flail", "hang", "down", "droop", grounded=False)
    inner = f'<g transform="rotate({angles[index]} {gx:.1f} {gy:.1f})">{body}</g>'
    return svg_doc(place(inner, 246, anchors["front"]))


def fall_frame(index: int, anchors: dict[str, float]) -> str:
    rots = (-6, 7)
    tilts = (-6, 8)
    widths = (1.0, 1.045)
    body = art.link_front("wow", "up", "kick", "up", "up", grounded=False, cap_tilt=tilts[index])
    inner = (
        f'<g transform="rotate({rots[index]} 246 560) translate(246,560) scale({widths[index]},1) '
        f'translate(-246,-560)">{body}</g>'
    )
    return svg_doc(place(inner, 246, anchors["front"]))


def land_frame(index: int, anchors: dict[str, float]) -> str:
    # Squash on the soles, rebound, then the standing recovery.
    specs = (
        ("wow", "rest", "stand", "down", "back", 1.12, 0.80, 0),
        ("soft", "up", "hop", "down", "back", 0.96, 1.045, -18),
        ("soft", "rest", "stand", "down", "back", 1.0, 1.0, 0),
    )
    expr, arms, legs, hem, tail, sx, sy, lift = specs[index]
    body = art.link_front(expr, arms, legs, hem, tail, grounded=False)
    y = anchors["front"]
    inner = (
        f'<g transform="translate(0,{lift}) translate(246,{y}) scale({sx},{sy}) translate(-246,{-y})">{body}</g>'
    )
    return svg_doc(place(inner, 246, y))


def peek_hands() -> str:
    return (
        art.P(art.SKIN, "M 188 448 C 168 440, 160 460, 174 478 C 198 486, 222 474, 220 456 C 210 442, 198 442, 188 448 Z")
        + art.P(art.SKIN, "M 186 548 C 166 540, 158 562, 172 580 C 198 588, 224 574, 220 554 C 210 540, 196 540, 186 548 Z")
        + art.S(art.SKIN_D, "M 198 456 C 186 464, 188 474, 204 472 C 198 466, 198 460, 204 454 Z")
        + art.S(art.SKIN_D, "M 196 556 C 184 564, 186 576, 202 574 C 196 568, 196 560, 202 554 Z")
    )


def peek_frame(index: int, anchors: dict[str, float]) -> str:
    # Hands stay planted on the invisible edge, left of the cheek. The head leans and blinks on frame 3.
    leans = (0, 16, 6, 10)
    dips = (0, -8, 3, -3)
    head = art.front_head("soft", "back")
    if index == 2:
        head = blink_front(head)
    # Scale the grip around the fingertips and park it just left of the clip so both hands read.
    hands = (
        '<g transform="translate(204,500) scale(1.55) translate(-36,8) translate(-190,-510)">'
        f"{peek_hands()}</g>"
    )
    body = (
        '<clipPath id="peek-window"><rect x="214" y="80" width="520" height="920"/></clipPath>'
        f'<g clip-path="url(#peek-window)" transform="translate({-18 + leans[index]} {112 + dips[index]})">{head}</g>'
        + hands
    )
    return svg_doc(place(body, anchors["peek_x"], anchors["front"]))


def spark(cx: float, cy: float, radius: float, opacity: float) -> str:
    if opacity <= 0.05:
        return ""
    return f'<g opacity="{opacity:.2f}">{art.star(cx, cy, radius)}</g>'


def react_frame(index: int, anchors: dict[str, float]) -> str:
    # Crouch, rise, apex, squash. Joy eyes and gold stars twinkle per frame.
    lifts = (0, -14, -8, 0)
    scales = ((1.08, 0.90), (0.98, 1.04), (0.97, 1.0), (1.10, 0.84))
    tails = ("back", "back", "up", "back")
    stars = (
        ((158, 250, 16, 1.0), (352, 268, 18, 0.45), (132, 430, 12, 0.3), (372, 450, 14, 0.75)),
        ((140, 220, 20, 1.0), (368, 236, 22, 1.0), (124, 400, 13, 0.85), (390, 420, 16, 0.35), (246, 188, 12, 0.9)),
        ((148, 236, 11, 0.3), (360, 214, 14, 0.55), (116, 390, 22, 1.0), (392, 400, 10, 1.0), (188, 176, 16, 0.85), (320, 170, 13, 1.0)),
        ((164, 260, 15, 0.65), (348, 276, 16, 0.9), (150, 440, 11, 0.25), (380, 455, 13, 0.4)),
    )
    sx, sy = scales[index]
    y = anchors["front"]
    body = art.link_front("joy", "cheer", "hop", "down", tails[index], grounded=False)
    glints = "".join(spark(*item) for item in stars[index])
    inner = (
        f'<g transform="translate(0,{lifts[index]}) translate(246,{y}) scale({sx},{sy}) translate(-246,{-y})">'
        f"{glints}{body}</g>"
    )
    return svg_doc(place(inner, 246, y))


def glyph_z(x: float, y: float, w: float, h: float, fill: str, stroke: str) -> str:
    thickness = h * 0.24
    d = (
        f"M {x:.1f} {y:.1f} H {x + w:.1f} V {y + thickness:.1f} "
        f"L {x + thickness:.1f} {y + h - thickness:.1f} H {x + w:.1f} V {y + h:.1f} "
        f"H {x:.1f} V {y + h - thickness:.1f} "
        f"L {x + w - thickness:.1f} {y + thickness:.1f} H {x:.1f} Z"
    )
    return (
        f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="1.8" '
        f'stroke-linejoin="round" paint-order="stroke fill"/>'
    )


def sleep_body() -> str:
    raw = art.pose_sleep()
    raw = re.sub(r'<ellipse[^>]*opacity="0\.07"[^>]*/>', "", raw)
    raw = re.sub(r"<text\b.*?</text>", "", raw, flags=re.DOTALL)
    return raw


def sleep_frame(index: int, anchors: dict[str, float]) -> str:
    swells = (1.0, 1.036, 1.02, 1.008)
    bobs = (0, -18, -32, -12)
    y = anchors["sleep"]
    body = (
        f'<g transform="translate({SLEEP_X},{y}) scale({swells[index]}) translate({-SLEEP_X},{-y})">'
        f"{sleep_body()}</g>"
    )
    letters = (
        f'<g transform="translate(0,{bobs[index]})">'
        f'<g transform="rotate(-16 406 340)">{glyph_z(390, 326, 30, 24, "#A8B0A8", "#6E7670")}</g>'
        f'<g transform="rotate(10 452 294)">{glyph_z(426, 272, 48, 40, "#7AAA86", "#3E6A4A")}</g>'
        f"</g>"
    )
    return svg_doc(place(body + letters, SLEEP_X, y))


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
}


def build_svgs(anchors: dict[str, float]) -> dict[str, list[str]]:
    return {
        name: [builder(index, anchors) for index in range(FRAME_COUNT[name])]
        for name, builder in BUILDERS.items()
    }


def render_strips(svgs: dict[str, list[str]]) -> dict[str, bytes]:
    jobs = {name: frames for name, frames in svgs.items()}
    payload = json.dumps(jobs).replace("<", "\\u003c")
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
    tmp = Path(tempfile.mkdtemp(prefix="linkclick-export-"))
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
        "--virtual-time-budget=40000",
        "--dump-dom",
        f"--user-data-dir={user_dir}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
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


def cell_bounds(rows: list[bytearray], frame: int, threshold: int = 128) -> tuple[int, int, int, int] | None:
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


def leftmost(rows: list[bytearray], frame: int, threshold: int = 128) -> tuple[int, int] | None:
    x0 = frame * CELL
    for x in range(CELL):
        for y in range(CELL):
            if rows[y][(x0 + x) * 4 + 3] >= threshold:
                return x, y
    return None


def write_manifest(anchors: dict[str, int | list[int]]) -> None:
    manifest = {
        "schema_version": "1.0",
        "id": "link",
        "name": "Link",
        "description": "Classic Hero 2D desktop companion",
        "frame_size": [CELL, CELL],
        "default_scale": 0.75,
        "facing_default": "right",
        "anchors": anchors,
        "states": STATES,
        "extensions": {
            "custom_states": {},
            "app_triggers": [],
            "idle_weights": {},
        },
    }
    CHAR_JSON.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def default_anchors() -> dict[str, float]:
    return {"front": FRONT_Y, "walk": 891.2, "sleep": 902.2, "peek_x": 300.0}


def export_pngs(anchors: dict[str, float]) -> dict[str, bytes]:
    print("rendering sprite strips in headless Edge...", flush=True)
    pngs = render_strips(build_svgs(anchors))
    missing = [name for name in FRAME_COUNT if name not in pngs]
    if missing:
        raise SystemExit(f"missing strips: {missing}")
    return pngs


def align_ground(anchors: dict[str, float], decoded: dict[str, tuple]) -> dict[str, float]:
    """Nudge walk and sleep so their lowest sole matches idle within a pixel."""
    idle_rows = decoded["idle"][4]
    idle_low = max(lowest_opaque(idle_rows, i) or 0 for i in range(4))
    updated = dict(anchors)
    changed = False
    # Match the planted contact frame, not a passing foot that is in the air.
    for name, key, frame in (("walk", "walk", 0), ("sleep", "sleep", 0)):
        low = lowest_opaque(decoded[name][4], frame)
        if low is None:
            continue
        delta = low - idle_low
        if abs(delta) > 1:
            updated[key] = anchors[key] + delta / SCALE
            changed = True
            print(f"align {name}: contact sole y {low} vs idle {idle_low}, anchor {key} {anchors[key]:.2f} -> {updated[key]:.2f}")
    land_low = lowest_opaque(decoded["land"][4], 2)
    if land_low is not None and abs(land_low - idle_low) > 1:
        print(f"note: land recovery sole y {land_low} vs idle {idle_low}")
    return updated if changed else anchors


def verify(pngs: dict[str, bytes], manifest_anchors: dict) -> list[str]:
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
        for frame in range(count):
            x0 = frame * CELL
            border = 0
            for x in range(x0, x0 + CELL):
                border += rows[0][x * 4 + 3] + rows[CELL - 1][x * 4 + 3]
            for y in range(CELL):
                border += rows[y][x0 * 4 + 3] + rows[y][(x0 + CELL - 1) * 4 + 3]
            bounds = cell_bounds(rows, frame, 128)
            opaque = count_channel(rows, frame, lambda r, g, b, a: a >= 128)
            if opaque < 800:
                errors.append(f"{name} frame {frame}: only {opaque} opaque pixels")
            if bounds is None:
                errors.append(f"{name} frame {frame}: empty")
                continue
            min_x, min_y, max_x, max_y = bounds
            if min_x < 2 or min_y < 2 or max_x > CELL - 3 or max_y > CELL - 3 or border:
                errors.append(
                    f"{name} frame {frame}: clips the cell border "
                    f"bbox=({min_x},{min_y})-({max_x},{max_y}) border_alpha={border}"
                )
            near_white = count_channel(
                rows,
                frame,
                lambda r, g, b, a: a == 255 and r > 250 and g > 250 and b > 250,
            )
            if near_white > 500:
                errors.append(f"{name} frame {frame}: {near_white} solid white pixels (background or halo)")
        idle_cream = name == "idle" and count_channel(
            rows, 0, lambda r, g, b, a: a > 200 and abs(r - 243) < 22 and abs(g - 237) < 22 and abs(b - 224) < 22
        )
        if name == "idle" and idle_cream < 40:
            errors.append(f"idle frame 0: cream undershirt pixels {idle_cream} (white-key may have eaten it)")
        if name == "idle":
            highlights = count_channel(rows, 0, lambda r, g, b, a: a > 180 and r > 248 and g > 248 and b > 248)
            if highlights < 1:
                errors.append("idle frame 0: eye highlights missing")
            blinked = count_channel(rows, 2, lambda r, g, b, a: a > 180 and r > 248 and g > 248 and b > 248)
            print(f"    eye-highlight pixels frame0={highlights} blink-frame={blinked} cream={idle_cream}")

    idle_rows = decoded["idle"][4]
    walk_rows = decoded["walk"][4]
    foot = manifest_anchors["foot_y"]
    idle_feet = [lowest_opaque(idle_rows, i) for i in range(4)]
    walk_feet = [lowest_opaque(walk_rows, i) for i in range(6)]
    idle_low = max(v for v in idle_feet if v is not None)
    walk_low = max(v for v in walk_feet if v is not None)
    print(f"  foot rows idle={idle_feet} walk={walk_feet}")
    if abs(idle_low - foot) > 2:
        errors.append(f"idle sole y {idle_low} != foot_y {foot}")
    if abs(walk_low - foot) > 2:
        errors.append(f"walk sole y {walk_low} != foot_y {foot}")
    for label, frame in (("land", 2), ("sleep", 0)):
        low = lowest_opaque(decoded[label][4], frame)
        print(f"  {label} frame {frame} sole y={low}")
        if low is None or abs(low - foot) > 2:
            errors.append(f"{label} sole y {low} != foot_y {foot}")

    sit_y = manifest_anchors["sit_y"]
    sit_rows = decoded["sit"][4]
    sit_low = max(lowest_opaque(sit_rows, i) or 0 for i in range(4))
    sit_alpha = alpha_at(sit_rows, 96, sit_y) if 0 <= sit_y < CELL else -1
    print(f"  sit_y={sit_y} alpha_at_center={sit_alpha} lowest_boot={sit_low}")
    if sit_low <= sit_y + 8:
        errors.append(f"sit boots do not dangle below sit_y ({sit_low} vs {sit_y})")
    if sit_alpha < 128:
        errors.append(f"sit_y {sit_y} is not on the body (alpha {sit_alpha})")

    gx, gy = manifest_anchors["grab_point"]
    grab_rows = decoded["grab"][4]
    grab_alpha = alpha_at(grab_rows, gx, gy)
    print(f"  grab_point=[{gx},{gy}] alpha={grab_alpha}")
    if grab_alpha < 128:
        errors.append(f"grab_point [{gx},{gy}] alpha {grab_alpha} is not on the collar")

    peek_rows = decoded["peek"][4]
    grips = [leftmost(peek_rows, i) for i in range(4)]
    print(f"  peek grips (x,y)={grips}")
    grip_xs = [g[0] for g in grips if g]
    if not grip_xs or max(grip_xs) - min(grip_xs) > 1:
        errors.append(f"peek grip x is not stable: {grips}")
    if grip_xs and abs(min(grip_xs) - manifest_anchors["peek_edge_x"]) > 0:
        errors.append(f"peek_edge_x {manifest_anchors['peek_edge_x']} != grip {min(grip_xs)}")
    for frame, grip in enumerate(grips):
        if grip and not (70 <= grip[1] <= 140):
            errors.append(f"peek frame {frame} leftmost pixel {grip} is not the gripping hand")

    react_gold = count_channel(
        decoded["react"][4],
        1,
        lambda r, g, b, a: a > 180 and r > 200 and 140 < g < 210 and b < 90,
    )
    print(f"  react gold pixels={react_gold}")
    if react_gold < 8:
        errors.append(f"react sparkles missing ({react_gold} gold pixels)")
    return errors


def measure_manifest(anchors: dict[str, float], pngs: dict[str, bytes]) -> dict:
    _w, _h, _c, _d, idle_rows = decode_png(pngs["idle"])
    _w, _h, _c, _d, peek_rows = decode_png(pngs["peek"])
    foot = max(lowest_opaque(idle_rows, i) or 0 for i in range(4))
    grip = leftmost(peek_rows, 0)
    if grip is None:
        raise SystemExit("peek frame has no pixels")
    gx, gy = project(GRAB_SRC[0], GRAB_SRC[1], 246, anchors["front"])
    sit_y = project(246, SIT_SRC_Y, 246, anchors["front"])[1]
    return {
        "foot_y": foot,
        "sit_y": sit_y,
        "grab_point": [gx, gy],
        "peek_edge_x": grip[0],
    }


def main() -> None:
    anchors = default_anchors()
    pngs = export_pngs(anchors)
    decoded = {name: decode_png(blob) for name, blob in pngs.items()}
    tuned = align_ground(anchors, decoded)
    if tuned != anchors:
        anchors = tuned
        pngs = export_pngs(anchors)

    measured = measure_manifest(anchors, pngs)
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
