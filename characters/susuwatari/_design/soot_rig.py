"""Parametric Studio Ghibli soot-sprite SVG rig for Susuwatari.

A 96x96 golf-ball fuzzball: velvety charcoal core, oscillating organic
bristles, and huge independent white eyes. Volume-preserving squash and
stretch is applied around the ground contact so hops stay elastic.

Used by export_sprites.py and build_sheets.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

CELL = 96

CORE = "#161519"
CORE_DEEP = "#121114"
HALO = "#2C2A33"
FUZZ = "#242228"
RIM = "#2C2A32"
VELVET = "#2A2830"
SCLERA = "#FFFFFF"
PUPIL = "#111114"
CATCH = "#FFFFFF"
LID = "#161519"
ARM = "#1A191D"
ZZZ = "#C8C4D0"
KONPEITO = ("#FFB5C8", "#FFE484", "#9CE2FF")

# Resting body radius in source pixels. Bristles add ~8-11 px of fringe.
RADIUS = 21.0
BRISTLE_COUNT = 12


def _clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else hi if value > hi else value


def volume_pair(sy: float) -> tuple[float, float]:
    """Keep approximate area: squash one axis, stretch the other."""
    sy = _clamp(sy, 0.62, 1.42)
    sx = 1.0 / sy
    return sx, sy


@dataclass
class Eye:
    pupil: tuple[float, float] = (0.6, 0.2)
    blink: float = 0.0
    scale: float = 1.0
    mood: str = "open"  # open, happy, sleep, surprised, grab


@dataclass
class Puff:
    cx: float
    cy: float
    radius: float
    sx: float = 1.0
    sy: float = 1.0
    phase: float = 0.0
    pupil: tuple[float, float] = (0.4, 0.0)
    opacity: float = 1.0


@dataclass
class Pose:
    cx: float = 48.0
    cy: float = 54.0
    sx: float = 1.0
    sy: float = 1.0
    rot: float = 0.0
    radius: float = RADIUS
    bristle_phase: float = 0.0
    bristle_splay: float = 0.0
    bristle_trail: float = 0.0
    bristle_len: float = 10.4
    left: Eye = field(default_factory=Eye)
    right: Eye = field(default_factory=Eye)
    arms: bool = False
    candy: str | None = None
    candy_bob: float = 0.0
    zzz: float = 0.0
    sparkles: tuple[tuple[float, float, float, float], ...] = ()
    puffs: tuple[Puff, ...] = ()
    specks: tuple[tuple[float, float, float], ...] = ()
    peek_clip: bool = False
    peek_edge: float = 30.0
    hide_body: bool = False
    uid: str = "s"


def _star(cx: float, cy: float, outer: float, inner: float, n: int = 5) -> str:
    pts: list[str] = []
    for i in range(n * 2):
        ang = -math.pi / 2.0 + i * math.pi / n
        r = outer if i % 2 == 0 else inner
        pts.append(f"{cx + r * math.cos(ang):.2f},{cy + r * math.sin(ang):.2f}")
    return " ".join(pts)


def _tuft(
    bx: float,
    by: float,
    nx: float,
    ny: float,
    length: float,
    width: float,
    curl: float,
    fill: str,
    opacity: float,
) -> str:
    tx, ty = -ny, nx
    tip_x = bx + nx * length + tx * curl
    tip_y = by + ny * length + ty * curl
    left_x = bx + tx * width
    left_y = by + ty * width
    right_x = bx - tx * width
    right_y = by - ty * width
    c1x = bx + nx * length * 0.52 + tx * (width * 0.85 + curl * 0.55)
    c1y = by + ny * length * 0.52 + ty * (width * 0.85 + curl * 0.55)
    c2x = bx + nx * length * 0.52 - tx * (width * 0.55 - curl * 0.2)
    c2y = by + ny * length * 0.52 - ty * (width * 0.55 - curl * 0.2)
    return (
        f'<path fill="{fill}" opacity="{opacity:.2f}" d="'
        f"M {left_x:.2f} {left_y:.2f} "
        f"Q {c1x:.2f} {c1y:.2f} {tip_x:.2f} {tip_y:.2f} "
        f"Q {c2x:.2f} {c2y:.2f} {right_x:.2f} {right_y:.2f} Z\"/>"
    )


def _bristles(pose: Pose, rx: float, ry: float) -> str:
    parts: list[str] = []
    count = BRISTLE_COUNT
    splay = pose.bristle_splay
    trail = pose.bristle_trail
    for i in range(count):
        ang = (i / count) * math.tau - math.pi / 2.0
        shimmer = math.sin(pose.bristle_phase + i * 0.73)
        shimmer2 = math.cos(pose.bristle_phase * 1.17 + i * 1.11)
        # Outward normal on the squashed ellipse.
        nx = math.cos(ang) / max(rx, 0.001)
        ny = math.sin(ang) / max(ry, 0.001)
        norm = math.hypot(nx, ny) or 1.0
        nx /= norm
        ny /= norm
        # Trail: hop launch pulls bristles down; fall streams them up.
        ny = ny + trail * 0.55
        nx = nx - trail * 0.08 * (1.0 if nx >= 0 else -1.0)
        # Splay: land squash throws the fringe outward.
        nx *= 1.0 + splay * 0.42
        ny *= 1.0 + splay * 0.18
        n2 = math.hypot(nx, ny) or 1.0
        nx /= n2
        ny /= n2
        bx = pose.cx + math.cos(ang) * rx * 0.96
        by = pose.cy + math.sin(ang) * ry * 0.96
        length = pose.bristle_len * (1.0 + 0.16 * shimmer + 0.22 * splay)
        if trail < 0 and ny > 0.15:
            length *= 1.0 + 0.28 * (-trail)
        if trail > 0 and ny < -0.15:
            length *= 1.0 + 0.32 * trail
        width = 1.55 + 0.35 * shimmer2 + 0.4 * splay
        curl = 3.1 * shimmer + 1.4 * shimmer2 + splay * 1.8 * (1.0 if i % 2 == 0 else -1.0)
        fill = HALO if i % 3 == 0 else FUZZ
        opacity = 0.78 + 0.16 * (0.5 + 0.5 * shimmer)
        parts.append(_tuft(bx, by, nx, ny, length, width, curl, fill, opacity))
        # A shorter inner wisp so the fringe reads as velvet, not spikes.
        parts.append(
            _tuft(
                bx,
                by,
                nx,
                ny,
                length * 0.62,
                width * 0.7,
                curl * 0.45,
                RIM,
                0.55,
            )
        )
    return "".join(parts)


def _halo(pose: Pose, rx: float, ry: float) -> str:
    return (
        f'<ellipse cx="{pose.cx:.2f}" cy="{pose.cy:.2f}" rx="{rx + 3.4:.2f}" ry="{ry + 3.1:.2f}" '
        f'fill="{HALO}" opacity="0.38"/>'
        f'<ellipse cx="{pose.cx:.2f}" cy="{pose.cy:.2f}" rx="{rx + 1.6:.2f}" ry="{ry + 1.4:.2f}" '
        f'fill="{RIM}" opacity="0.55"/>'
    )


def _body(pose: Pose, rx: float, ry: float) -> str:
    hx = pose.cx - rx * 0.28
    hy = pose.cy - ry * 0.32
    return (
        f'<ellipse cx="{pose.cx:.2f}" cy="{pose.cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{CORE}"/>'
        f'<ellipse cx="{pose.cx:.2f}" cy="{pose.cy + ry * 0.18:.2f}" rx="{rx * 0.78:.2f}" '
        f'ry="{ry * 0.62:.2f}" fill="{CORE_DEEP}" opacity="0.45"/>'
        f'<ellipse cx="{hx:.2f}" cy="{hy:.2f}" rx="{rx * 0.34:.2f}" ry="{ry * 0.26:.2f}" '
        f'fill="{VELVET}" opacity="0.38"/>'
    )


def _lid_cover(cx: float, cy: float, rx: float, ry: float, amount: float) -> str:
    if amount <= 0.02:
        return ""
    cover = _clamp(amount, 0.0, 1.0)
    lid_h = ry * (0.15 + 1.7 * cover)
    return (
        f'<ellipse cx="{cx:.2f}" cy="{cy - ry + lid_h * 0.42:.2f}" rx="{rx + 0.6:.2f}" '
        f'ry="{lid_h:.2f}" fill="{LID}"/>'
    )


def _one_eye(cx: float, cy: float, eye: Eye, body_rx: float) -> str:
    mood = eye.mood
    scale = eye.scale
    if mood == "surprised" or mood == "grab":
        scale *= 1.18
    if mood == "sleep":
        scale *= 0.92
    rx = body_rx * 0.36 * scale
    ry = body_rx * 0.40 * scale
    if mood == "happy":
        # Crescent squint: white smile-arc with a dark pupil peek.
        return (
            f'<path fill="{SCLERA}" d="M {cx - rx:.2f} {cy + ry * 0.15:.2f} '
            f'Q {cx:.2f} {cy - ry * 1.05:.2f} {cx + rx:.2f} {cy + ry * 0.15:.2f} '
            f'Q {cx:.2f} {cy - ry * 0.18:.2f} {cx - rx:.2f} {cy + ry * 0.15:.2f} Z"/>'
            f'<circle cx="{cx + eye.pupil[0] * 0.4:.2f}" cy="{cy - ry * 0.12:.2f}" r="{rx * 0.28:.2f}" fill="{PUPIL}"/>'
            f'<circle cx="{cx + rx * 0.18:.2f}" cy="{cy - ry * 0.28:.2f}" r="{rx * 0.12:.2f}" fill="{CATCH}"/>'
        )
    if mood == "sleep":
        ry *= 0.62
        cy += body_rx * 0.06
    parts = [
        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{SCLERA}"/>'
    ]
    px = _clamp(eye.pupil[0], -rx * 0.42, rx * 0.42)
    py = _clamp(eye.pupil[1], -ry * 0.40, ry * 0.40)
    pr = rx * (0.38 if mood != "sleep" else 0.30)
    if mood == "surprised" or mood == "grab":
        pr *= 0.86
    parts.append(
        f'<circle cx="{cx + px:.2f}" cy="{cy + py:.2f}" r="{pr:.2f}" fill="{PUPIL}"/>'
    )
    # Tiny specular catchlight, offset up-left of the pupil.
    parts.append(
        f'<circle cx="{cx + px - pr * 0.38:.2f}" cy="{cy + py - pr * 0.42:.2f}" '
        f'r="{max(0.7, pr * 0.32):.2f}" fill="{CATCH}"/>'
    )
    blink = eye.blink
    if mood == "sleep":
        blink = max(blink, 0.48)
    parts.append(_lid_cover(cx, cy, rx, ry, blink))
    if blink >= 0.92:
        parts.append(
            f'<path fill="none" stroke="{HALO}" stroke-width="1.15" stroke-linecap="round" '
            f'd="M {cx - rx * 0.72:.2f} {cy:.2f} Q {cx:.2f} {cy + ry * 0.22:.2f} '
            f'{cx + rx * 0.72:.2f} {cy:.2f}"/>'
        )
    return "".join(parts)


def _eyes(pose: Pose, rx: float, ry: float) -> str:
    # Eyes ride the squash, but milder than the body so whites stay readable.
    eye_sx = 1.0 + (pose.sx - 1.0) * 0.35
    eye_sy = 1.0 + (pose.sy - 1.0) * 0.35
    gap = rx * 0.40
    ey = pose.cy - ry * 0.10
    left_x = pose.cx - gap
    right_x = pose.cx + gap
    inner = (
        f'<g transform="translate({pose.cx:.2f},{ey:.2f}) scale({eye_sx:.3f},{eye_sy:.3f}) '
        f'translate({-pose.cx:.2f},{-ey:.2f})">'
        f"{_one_eye(left_x, ey, pose.left, pose.radius)}"
        f"{_one_eye(right_x, ey, pose.right, pose.radius)}"
        f"</g>"
    )
    return inner


def _arms_and_candy(pose: Pose, rx: float, ry: float) -> str:
    if not pose.arms and not pose.candy:
        return ""
    candy_y = pose.cy - ry - 8.2 + pose.candy_bob
    candy_x = pose.cx + 1.0
    left_hand = (candy_x - 5.2, candy_y + 3.4)
    right_hand = (candy_x + 5.2, candy_y + 3.4)
    left_shoulder = (pose.cx - rx * 0.55, pose.cy - ry * 0.15)
    right_shoulder = (pose.cx + rx * 0.55, pose.cy - ry * 0.15)
    parts = [
        f'<path fill="none" stroke="{ARM}" stroke-width="1.7" stroke-linecap="round" '
        f'd="M {left_shoulder[0]:.2f} {left_shoulder[1]:.2f} '
        f'Q {left_shoulder[0] - 3.5:.2f} {candy_y + 10:.2f} {left_hand[0]:.2f} {left_hand[1]:.2f}"/>',
        f'<path fill="none" stroke="{ARM}" stroke-width="1.7" stroke-linecap="round" '
        f'd="M {right_shoulder[0]:.2f} {right_shoulder[1]:.2f} '
        f'Q {right_shoulder[0] + 3.5:.2f} {candy_y + 10:.2f} {right_hand[0]:.2f} {right_hand[1]:.2f}"/>',
        f'<circle cx="{left_hand[0]:.2f}" cy="{left_hand[1]:.2f}" r="1.5" fill="{ARM}"/>',
        f'<circle cx="{right_hand[0]:.2f}" cy="{right_hand[1]:.2f}" r="1.5" fill="{ARM}"/>',
    ]
    if pose.candy:
        color = pose.candy
        parts.append(
            f'<polygon points="{_star(candy_x, candy_y, 7.2, 3.3)}" fill="{color}" '
            f'stroke="#E8A0B4" stroke-width="0.6" stroke-linejoin="round"/>'
        )
        parts.append(
            f'<circle cx="{candy_x - 1.4:.2f}" cy="{candy_y - 1.6:.2f}" r="1.1" fill="#FFFFFF" opacity="0.85"/>'
        )
    return "".join(parts)


def _sparkles(pose: Pose) -> str:
    parts: list[str] = []
    for x, y, r, opacity in pose.sparkles:
        if opacity <= 0.04:
            continue
        parts.append(
            f'<g opacity="{opacity:.2f}">'
            f'<polygon points="{_star(x, y, r, r * 0.42, 4)}" fill="#FFF6C8"/>'
            f"</g>"
        )
    return "".join(parts)


def _zzz(pose: Pose) -> str:
    if pose.zzz <= 0.02:
        return ""
    lift = pose.zzz * 4.0
    x = pose.cx + pose.radius * 0.85
    y = pose.cy - pose.radius * 1.15 - lift
    return (
        f'<g opacity="{0.55 + 0.35 * pose.zzz:.2f}" fill="{ZZZ}">'
        f'<path d="M {x:.1f} {y:.1f} h 5.2 v 1.3 l -3.6 3.4 h 3.6 v 1.3 h -5.2 v -1.3 l 3.6 -3.4 h -3.6 z"/>'
        f'<path d="M {x + 6.4:.1f} {y - 6.2:.1f} h 3.6 v 1.0 l -2.5 2.4 h 2.5 v 1.0 h -3.6 v -1.0 l 2.5 -2.4 h -2.5 z"/>'
        f"</g>"
    )


def _specks(pose: Pose) -> str:
    parts: list[str] = []
    for x, y, r in pose.specks:
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{CORE}" opacity="0.82"/>')
        parts.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r + 1.1:.2f}" fill="{HALO}" opacity="0.28"/>'
        )
    return "".join(parts)


def _mini_puff(puff: Puff, uid: str) -> str:
    pose = Pose(
        cx=puff.cx,
        cy=puff.cy,
        sx=puff.sx,
        sy=puff.sy,
        radius=puff.radius,
        bristle_phase=puff.phase,
        bristle_len=puff.radius * 0.42,
        left=Eye(pupil=puff.pupil, scale=0.95),
        right=Eye(pupil=(puff.pupil[0] * 0.7, puff.pupil[1]), scale=0.95),
        uid=uid,
    )
    return f'<g opacity="{puff.opacity:.2f}">{soot_group(pose)}</g>'


def soot_group(pose: Pose) -> str:
    """Inner SVG for one soot body (no outer <svg> wrapper)."""
    rx = pose.radius * pose.sx
    ry = pose.radius * pose.sy
    body = ""
    if not pose.hide_body:
        body = (
            _bristles(pose, rx, ry)
            + _halo(pose, rx, ry)
            + _body(pose, rx, ry)
            + _eyes(pose, rx, ry)
            + _arms_and_candy(pose, rx, ry)
        )
    extras = "".join(_mini_puff(puff, f"{pose.uid}p{i}") for i, puff in enumerate(pose.puffs))
    drawn = body + extras + _specks(pose) + _sparkles(pose) + _zzz(pose)
    if abs(pose.rot) > 0.05:
        drawn = (
            f'<g transform="rotate({pose.rot:.2f} {pose.cx:.2f} {pose.cy:.2f})">{drawn}</g>'
        )
    if pose.peek_clip:
        clip_id = f"{pose.uid}-peek"
        drawn = (
            f'<clipPath id="{clip_id}"><rect x="{pose.peek_edge:.2f}" y="0" width="{CELL}" height="{CELL}"/></clipPath>'
            f'<g clip-path="url(#{clip_id})">{drawn}</g>'
        )
    return drawn


def cell_svg(pose: Pose) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CELL}" height="{CELL}" '
        f'viewBox="0 0 {CELL} {CELL}" shape-rendering="geometricPrecision">'
        f"{soot_group(pose)}</svg>"
    )


def sheet_svg(pose: Pose, size: float = 160.0) -> str:
    """Larger drawing of the same rig for design sheets."""
    scale = size / CELL
    return (
        f'<g transform="scale({scale:.4f})">{soot_group(pose)}</g>'
    )


def rest_pose(**overrides: object) -> Pose:
    pose = Pose()
    for key, value in overrides.items():
        setattr(pose, key, value)
    return pose
