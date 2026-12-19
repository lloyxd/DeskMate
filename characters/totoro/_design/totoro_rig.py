"""Parametric Oh-Totoro vector rig.

Draws a Studio Ghibli-style Big Totoro as articulated SVG parts so every
sprite frame can squash, lag, and overlap independently. Coordinates are
in a 256x256 cell unless a sheet asks for a larger canvas.

Palette and silhouette follow Totoro/1.jpg.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

CELL = 256
CX = 128.0
FOOT_Y = 236.0
SIT_Y = 168.0
GRAB_Y = 92.0
PEEK_EDGE = 78.0

LINE = "#2F241E"
COAT = "#7B6E64"
COAT_D = "#4C403A"
COAT_L = "#A6978B"
BELLY = "#F4EBDD"
BELLY_D = "#DFD0BE"
CHEVRON = "#6A5348"
EAR = "#3A2C26"
EAR_IN = "#5A463C"
NOSE = "#1C1512"
SCLERA = "#F7F3EC"
PUPIL = "#2A211C"
WHISKER = "#2F241E"
CLAW = "#C9B8A8"
LEAF = "#68A844"
LEAF_D = "#3E6B28"
LEAF_L = "#8AC454"
STEM = "#4E7A34"
MOUTH = "#3A2420"
TONGUE = "#C46A62"
ZZZ = "#8A9A78"
DROP = "#D7EEF8"
SW = 2.45


def _n(value: float) -> str:
    return f"{value:.2f}"


def P(fill: str, d: str, sw: float = SW, stroke: str = LINE) -> str:
    return (
        f'<path fill="{fill}" stroke="{stroke}" stroke-width="{sw}" '
        f'stroke-linejoin="round" stroke-linecap="round" paint-order="stroke fill" d="{d}"/>'
    )


def S(fill: str, d: str, opacity: float | None = None) -> str:
    op = "" if opacity is None else f' opacity="{opacity:.2f}"'
    return f'<path fill="{fill}" stroke="none"{op} d="{d}"/>'


def L(d: str, sw: float = 1.7, color: str = WHISKER, opacity: float = 1.0) -> str:
    return (
        f'<path fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" '
        f'stroke-linejoin="round" opacity="{opacity:.2f}" d="{d}"/>'
    )


def pt(x: float, y: float) -> str:
    return f"{_n(x)} {_n(y)}"


@dataclass
class Pose:
    view: str = "front"
    facing: str = "right"
    cx: float = CX
    foot_y: float = FOOT_Y
    body_sx: float = 1.0
    body_sy: float = 1.0
    body_dx: float = 0.0
    body_dy: float = 0.0
    belly_sx: float = 1.0
    belly_sy: float = 1.0
    lean: float = 0.0
    ear_l: float = 0.0
    ear_r: float = 0.0
    ear_droop: float = 0.0
    whisker: float = 0.0
    whisker_curl: float = 0.0
    paw_l: str = "rest"
    paw_r: str = "hold"
    paw_l_ang: float = 0.0
    paw_r_ang: float = 0.0
    paw_l_dx: float = 0.0
    paw_l_dy: float = 0.0
    paw_r_dx: float = 0.0
    paw_r_dy: float = 0.0
    leaf: bool = True
    leaf_bend: float = 0.0
    leaf_cup: float = 0.0
    leaf_dx: float = 0.0
    leaf_dy: float = 0.0
    leaf_tilt: float = -10.0
    foot_l: tuple[float, float] = (0.0, 0.0)
    foot_r: tuple[float, float] = (0.0, 0.0)
    foot_splay: float = 0.0
    tail: float = 0.0
    expression: str = "calm"
    pupil_dx: float = 0.0
    pupil_dy: float = 0.0
    blink: float = 0.0
    sit: bool = False
    grab: bool = False
    peek: bool = False
    rain: bool = False
    droplets: float = 0.0
    zzz: float = 0.0
    hop_y: float = 0.0
    uid: str = "t"
    extras: dict = field(default_factory=dict)

    def copy(self, **kwargs) -> "Pose":
        return replace(self, **kwargs)


def volume(sy: float) -> tuple[float, float]:
    """Keep approximate area: squash Y, spread X."""
    sy = max(0.72, min(1.22, sy))
    sx = 1.0 / max(0.78, sy) ** 0.55
    return sx, sy


def _body_metrics(pose: Pose) -> dict[str, float]:
    cx = pose.cx + pose.body_dx
    sx, sy = pose.body_sx, pose.body_sy
    if pose.sit:
        hip = SIT_Y + pose.body_dy
        top = hip - 118.0 * sy
        return {
            "cx": cx,
            "foot": hip + 6.0 * sy,
            "top": top,
            "hip": hip,
            "sx": sx,
            "sy": sy,
            "mid": hip - 42.0 * sy,
        }
    if pose.grab:
        grab = GRAB_Y + pose.body_dy
        top = grab - 28.0 * sy
        foot = min(226.0, grab + 124.0 * sy)
        return {
            "cx": cx,
            "foot": foot,
            "top": top,
            "hip": grab + 88.0 * sy,
            "sx": sx * 0.96,
            "sy": sy * 1.04,
            "mid": grab + 58.0 * sy,
        }
    foot = pose.foot_y + pose.body_dy + pose.hop_y
    top = foot - 150.0 * sy
    return {
        "cx": cx,
        "foot": foot,
        "top": top,
        "hip": foot - 20.0 * sy,
        "sx": sx,
        "sy": sy,
        "mid": foot - 68.0 * sy,
    }


def _pear(m: dict[str, float], view: str) -> str:
    cx, top, foot, sx, sy = m["cx"], m["top"], m["foot"], m["sx"], m["sy"]
    if view == "side":
        left, right, push = 50.0 * sx, 54.0 * sx, 12.0 * sx
    elif view == "three_quarter":
        left, right, push = 62.0 * sx, 66.0 * sx, 6.0 * sx
    elif view == "back":
        left, right, push = 64.0 * sx, 64.0 * sx, 0.0
    else:
        left, right, push = 68.0 * sx, 68.0 * sx, 0.0
    mid = m["mid"]
    return (
        f"M {pt(cx, top + 10 * sy)} "
        f"C {pt(cx - left * 0.55, top + 4 * sy)} {pt(cx - left * 0.92, top + 28 * sy)} {pt(cx - left, mid - 8 * sy)} "
        f"C {pt(cx - left - 3 * sx, foot - 36 * sy)} {pt(cx - left * 0.70, foot + 1)} {pt(cx - 10 * sx, foot + 2)} "
        f"C {pt(cx + 12 * sx, foot + 3)} {pt(cx + right * 0.72 + push, foot + 1)} {pt(cx + right + push, foot - 34 * sy)} "
        f"C {pt(cx + right + 3 * sx + push, mid - 6 * sy)} {pt(cx + right * 0.90, top + 28 * sy)} {pt(cx + right * 0.52, top + 6 * sy)} "
        f"C {pt(cx + 20 * sx, top - 1 * sy)} {pt(cx - 18 * sx, top - 1 * sy)} {pt(cx, top + 10 * sy)} Z"
    )


def _belly_geom(m: dict[str, float], pose: Pose) -> tuple[float, float, float, float]:
    cx, sx, sy = m["cx"], m["sx"] * pose.belly_sx, m["sy"] * pose.belly_sy
    if pose.view == "side":
        return cx + 18.0 * m["sx"], m["mid"] + 12.0 * m["sy"], 30.0 * sx, 42.0 * sy
    if pose.view == "three_quarter":
        return cx + 8.0 * m["sx"], m["mid"] + 14.0 * m["sy"], 44.0 * sx, 46.0 * sy
    return cx, m["mid"] + 16.0 * m["sy"], 52.0 * sx, 48.0 * sy


def _belly(m: dict[str, float], pose: Pose) -> str:
    if pose.view == "back":
        return ""
    bx, by, rx, ry = _belly_geom(m, pose)
    if pose.sit:
        by += 2.0
        ry *= 0.94
    return (
        f"M {pt(bx, by - ry)} "
        f"C {pt(bx + rx, by - ry + 2)} {pt(bx + rx + 3, by + 4)} {pt(bx + rx * 0.70, by + ry * 0.82)} "
        f"C {pt(bx + rx * 0.22, by + ry + 2)} {pt(bx - rx * 0.22, by + ry + 2)} {pt(bx - rx * 0.70, by + ry * 0.82)} "
        f"C {pt(bx - rx - 3, by + 4)} {pt(bx - rx, by - ry + 2)} {pt(bx, by - ry)} Z"
    )


def _belly_shade(m: dict[str, float], pose: Pose) -> str:
    if pose.view == "back":
        return ""
    bx, by, rx, ry = _belly_geom(m, pose)
    by = by + ry * 0.42
    return (
        f"M {pt(bx - rx * 0.78, by - 2)} "
        f"C {pt(bx - rx * 0.30, by + ry * 0.42)} {pt(bx + rx * 0.30, by + ry * 0.42)} {pt(bx + rx * 0.78, by - 2)} "
        f"C {pt(bx + rx * 0.28, by + ry * 0.18)} {pt(bx - rx * 0.28, by + ry * 0.18)} {pt(bx - rx * 0.78, by - 2)} Z"
    )


def _chevrons(m: dict[str, float], pose: Pose) -> str:
    if pose.view == "back":
        return ""
    bx, by, rx, ry = _belly_geom(m, pose)
    top = by - ry * 0.62
    span = 13.5 * m["sx"] * pose.belly_sx
    if pose.view == "side":
        offsets = (-span * 0.15, span * 0.55, span * 1.15)
        span *= 0.72
    elif pose.view == "three_quarter":
        offsets = (-span * 0.85, span * 0.15, span * 1.05)
    else:
        offsets = (-span * 1.35, 0.0, span * 1.35)
    parts = []
    for i, ox in enumerate(offsets):
        x = bx + ox
        y = top + (0.0 if i == 1 else 2.2)
        h = 9.2 * m["sy"] * pose.belly_sy
        w = span * 0.62
        d = (
            f"M {pt(x - w, y + h)} "
            f"L {pt(x, y)} "
            f"L {pt(x + w, y + h)} "
            f"Q {pt(x, y + h * 0.55)} {pt(x - w, y + h)} Z"
        )
        parts.append(S(CHEVRON, d, 0.94))
    return "".join(parts)


def _fur_tufts(m: dict[str, float], pose: Pose) -> str:
    """Subtle integrated fur accents on the belly crest and ear base (never detached spikes)."""
    if pose.view == "back":
        return ""
    bx, by, rx, ry = _belly_geom(m, pose)
    crest_y = by - ry + 1.5
    tufts = []
    for ox, dy in ((-0.32, 2.0), (-0.10, 0.0), (0.14, 0.5), (0.36, 2.4)):
        x = bx + rx * ox
        y = crest_y + dy
        tufts.append(S(BELLY, f"M {pt(x - 4.0, y + 3.0)} Q {pt(x, y - 3.0)} {pt(x + 4.0, y + 3.0)} Z", 0.95))
    return "".join(tufts)


def _shadow_side(m: dict[str, float], pose: Pose) -> str:
    cx, top, foot, sx, sy = m["cx"], m["top"], m["foot"], m["sx"], m["sy"]
    left = 58.0 * sx
    return S(
        COAT_D,
        f"M {pt(cx - left * 0.50, top + 20 * sy)} "
        f"C {pt(cx - left, top + 54 * sy)} {pt(cx - left - 2, foot - 28 * sy)} {pt(cx - 20 * sx, foot)} "
        f"C {pt(cx - left * 0.52, foot - 30 * sy)} {pt(cx - left * 0.58, top + 48 * sy)} {pt(cx - left * 0.50, top + 20 * sy)} Z",
        0.32,
    )


def _highlight(m: dict[str, float], pose: Pose) -> str:
    cx, top, sx, sy = m["cx"], m["top"], m["sx"], m["sy"]
    hx = cx + (20.0 * sx if pose.view != "side" else 10.0 * sx)
    return S(
        COAT_L,
        f"M {pt(hx, top + 24 * sy)} C {pt(hx + 18 * sx, top + 44 * sy)} {pt(hx + 16 * sx, m['mid'])} {pt(hx + 4 * sx, m['mid'] + 12)} "
        f"C {pt(hx + 10 * sx, top + 52 * sy)} {pt(hx + 8 * sx, top + 30 * sy)} {pt(hx, top + 24 * sy)} Z",
        0.36,
    )


def _ear(base_x: float, base_y: float, angle: float, droop: float, side: int, scale: float = 1.0) -> str:
    rot = angle + droop * side * 10.0
    h = 46.0 * scale
    w = 13.0 * scale
    tip_x = base_x + side * 1.5
    tip_y = base_y - h
    d = (
        f"M {pt(base_x - w * 0.72, base_y + 4)} "
        f"C {pt(base_x - w * 1.12, base_y - h * 0.36)} {pt(tip_x - w * 0.42, tip_y + 11)} {pt(tip_x, tip_y)} "
        f"C {pt(tip_x + w * 0.42, tip_y + 11)} {pt(base_x + w * 1.12, base_y - h * 0.36)} {pt(base_x + w * 0.72, base_y + 4)} "
        f"C {pt(base_x + w * 0.30, base_y + 8)} {pt(base_x - w * 0.30, base_y + 8)} {pt(base_x - w * 0.72, base_y + 4)} Z"
    )
    inner = (
        f"M {pt(base_x - w * 0.34, base_y + 1)} "
        f"C {pt(base_x - w * 0.26, base_y - h * 0.42)} {pt(tip_x, tip_y + 13)} {pt(base_x + w * 0.34, base_y + 1)} Z"
    )
    return (
        f'<g transform="rotate({_n(rot)} {_n(base_x)} {_n(base_y)})">'
        + P(EAR, d, 2.1)
        + S(EAR_IN, inner, 0.48)
        + "</g>"
    )


def _ears(m: dict[str, float], pose: Pose) -> str:
    cx, top = m["cx"], m["top"]
    base_y = top + 18.0 * m["sy"]
    if pose.view == "side":
        return _ear(cx - 4.0, base_y + 2.0, pose.ear_l * 0.6, pose.ear_droop, -1, 0.88) + _ear(
            cx + 12.0, base_y, pose.ear_r, pose.ear_droop, 1, 1.02
        )
    if pose.view == "three_quarter":
        return _ear(cx - 18.0, base_y + 1.0, pose.ear_l, pose.ear_droop, -1, 0.94) + _ear(
            cx + 20.0, base_y, pose.ear_r, pose.ear_droop, 1, 1.02
        )
    return _ear(cx - 22.0, base_y, pose.ear_l, pose.ear_droop, -1, 1.0) + _ear(
        cx + 22.0, base_y, pose.ear_r, pose.ear_droop, 1, 1.0
    )


def _eye(cx: float, cy: float, pose: Pose, scale: float = 1.0) -> str:
    if pose.expression == "sleep" or pose.blink >= 0.85:
        return L(f"M {pt(cx - 7.6 * scale, cy)} Q {pt(cx, cy + 3.6 * scale)} {pt(cx + 7.6 * scale, cy)}", 2.15 * scale)
    if pose.expression == "yawn":
        return L(f"M {pt(cx - 7.8 * scale, cy + 1)} Q {pt(cx, cy - 3.8 * scale)} {pt(cx + 7.8 * scale, cy + 1)}", 2.2 * scale)
    if pose.expression == "grin":
        return L(f"M {pt(cx - 8.0 * scale, cy + 1.5)} Q {pt(cx, cy - 5.0 * scale)} {pt(cx + 8.0 * scale, cy + 1.5)}", 2.15 * scale)
    rx = 8.0 * scale * (1.14 if pose.expression == "wonder" else 1.0)
    ry = 8.8 * scale * (1.16 if pose.expression == "wonder" else 1.0)
    if pose.blink > 0.2:
        ry *= max(0.18, 1.0 - pose.blink)
    pupil_r = 3.35 * scale * (1.12 if pose.expression == "wonder" else 1.0)
    px = cx + pose.pupil_dx * scale
    py = cy + pose.pupil_dy * scale
    return (
        f'<ellipse cx="{_n(cx)}" cy="{_n(cy)}" rx="{_n(rx)}" ry="{_n(ry)}" fill="{SCLERA}" stroke="{LINE}" stroke-width="1.7"/>'
        f'<circle cx="{_n(px)}" cy="{_n(py)}" r="{_n(pupil_r)}" fill="{PUPIL}"/>'
        f'<circle cx="{_n(px - 1.2 * scale)}" cy="{_n(py - 1.3 * scale)}" r="{_n(1.2 * scale)}" fill="#F7F3EC"/>'
    )


def _nose(cx: float, cy: float, scale: float = 1.0) -> str:
    d = (
        f"M {pt(cx, cy + 5.8 * scale)} "
        f"C {pt(cx - 7.8 * scale, cy + 1.4 * scale)} {pt(cx - 6.8 * scale, cy - 4.6 * scale)} {pt(cx, cy - 5.0 * scale)} "
        f"C {pt(cx + 6.8 * scale, cy - 4.6 * scale)} {pt(cx + 7.8 * scale, cy + 1.4 * scale)} {pt(cx, cy + 5.8 * scale)} Z"
    )
    return P(NOSE, d, 1.35, NOSE)


def _mouth(cx: float, cy: float, pose: Pose, scale: float = 1.0) -> str:
    expr = pose.expression
    if expr == "yawn":
        outer = (
            f"M {pt(cx - 18 * scale, cy - 4)} "
            f"C {pt(cx - 20 * scale, cy + 14 * scale)} {pt(cx - 10 * scale, cy + 26 * scale)} {pt(cx, cy + 27 * scale)} "
            f"C {pt(cx + 10 * scale, cy + 26 * scale)} {pt(cx + 20 * scale, cy + 14 * scale)} {pt(cx + 18 * scale, cy - 4)} "
            f"C {pt(cx + 8 * scale, cy + 3)} {pt(cx - 8 * scale, cy + 3)} {pt(cx - 18 * scale, cy - 4)} Z"
        )
        inner = (
            f"M {pt(cx - 12 * scale, cy + 3)} "
            f"C {pt(cx - 11 * scale, cy + 16 * scale)} {pt(cx, cy + 21 * scale)} {pt(cx + 11 * scale, cy + 16 * scale)} "
            f"C {pt(cx + 12 * scale, cy + 3)} {pt(cx, cy + 8)} {pt(cx - 12 * scale, cy + 3)} Z"
        )
        tongue = (
            f"M {pt(cx - 7 * scale, cy + 15 * scale)} Q {pt(cx, cy + 22 * scale)} {pt(cx + 7 * scale, cy + 15 * scale)} "
            f"Q {pt(cx, cy + 17 * scale)} {pt(cx - 7 * scale, cy + 15 * scale)} Z"
        )
        return P(MOUTH, outer, 1.8) + S("#2A1814", inner) + S(TONGUE, tongue)
    if expr == "grin":
        d = (
            f"M {pt(cx - 20 * scale, cy - 1)} Q {pt(cx, cy + 17 * scale)} {pt(cx + 20 * scale, cy - 1)} "
            f"Q {pt(cx, cy + 8 * scale)} {pt(cx - 20 * scale, cy - 1)} Z"
        )
        teeth = (
            f"M {pt(cx - 13 * scale, cy + 2)} Q {pt(cx, cy + 7.5 * scale)} {pt(cx + 13 * scale, cy + 2)} "
            f"Q {pt(cx, cy + 4.6 * scale)} {pt(cx - 13 * scale, cy + 2)} Z"
        )
        return P(MOUTH, d, 1.7) + S(SCLERA, teeth)
    if expr == "sleep":
        return L(f"M {pt(cx - 5.5 * scale, cy + 2)} Q {pt(cx, cy + 4.4 * scale)} {pt(cx + 5.5 * scale, cy + 2)}", 1.6)
    if expr == "wonder":
        return (
            f'<ellipse cx="{_n(cx)}" cy="{_n(cy + 3 * scale)}" rx="{_n(3.6 * scale)}" ry="{_n(4.2 * scale)}" '
            f'fill="{MOUTH}" stroke="{LINE}" stroke-width="1.3"/>'
        )
    return L(f"M {pt(cx - 7.0 * scale, cy + 1.6)} Q {pt(cx, cy + 4.6 * scale)} {pt(cx + 7.0 * scale, cy + 1.6)}", 1.75)


def _face(m: dict[str, float], pose: Pose) -> str:
    if pose.view == "back":
        return ""
    cx, top, sy = m["cx"], m["top"], m["sy"]
    face_y = top + 30.0 * sy
    if pose.view == "side":
        return (
            _eye(cx + 18.0, face_y + 2.0, pose, 0.98)
            + _nose(cx + 32.0, face_y + 13.0, 0.95)
            + _mouth(cx + 20.0, face_y + 24.0, pose, 0.92)
        )
    if pose.view == "three_quarter":
        return (
            _eye(cx - 8.0, face_y + 1.0, pose, 0.90)
            + _eye(cx + 18.0, face_y + 2.0, pose, 1.02)
            + _nose(cx + 7.0, face_y + 13.0, 1.02)
            + _mouth(cx + 5.0, face_y + 24.0, pose, 0.98)
        )
    return (
        _eye(cx - 18.0, face_y + 1.0, pose, 1.02)
        + _eye(cx + 18.0, face_y + 1.0, pose, 1.02)
        + _nose(cx, face_y + 13.0, 1.08)
        + _mouth(cx, face_y + 24.0, pose, 1.02)
    )


def _whiskers(m: dict[str, float], pose: Pose) -> str:
    if pose.view == "back":
        return ""
    cx, top, sy = m["cx"], m["top"], m["sy"]
    face_y = top + 38.0 * sy
    quiver = pose.whisker
    curl = pose.whisker_curl
    parts = []

    def one(x0: float, y0: float, x1: float, y1: float, bend: float) -> str:
        mx = (x0 + x1) * 0.5
        my = (y0 + y1) * 0.5 + bend + quiver
        return L(f"M {pt(x0, y0)} Q {pt(mx, my)} {pt(x1, y1 + curl * 0.4)}", 1.5)

    if pose.view == "side":
        origin = cx + 24.0
        return (
            one(origin, face_y - 2, origin + 30, face_y - 11 + quiver, -3)
            + one(origin, face_y + 3, origin + 32, face_y + 2 + quiver * 0.6, 0)
            + one(origin, face_y + 8, origin + 28, face_y + 15 + quiver, 3)
        )
    left_o = cx - (20.0 if pose.view == "front" else 13.0)
    right_o = cx + (20.0 if pose.view == "front" else 22.0)
    reach = 32.0 if pose.view == "front" else 28.0
    parts += [
        one(left_o, face_y - 2, left_o - reach, face_y - 11 + quiver, -3),
        one(left_o, face_y + 3, left_o - reach - 3, face_y + 2 + quiver * 0.5, 0),
        one(left_o, face_y + 8, left_o - reach + 2, face_y + 15 + quiver, 3),
        one(right_o, face_y - 2, right_o + reach, face_y - 11 - quiver, -3),
        one(right_o, face_y + 3, right_o + reach + 3, face_y + 2 - quiver * 0.5, 0),
        one(right_o, face_y + 8, right_o + reach - 2, face_y + 15 - quiver, 3),
    ]
    return "".join(parts)


def _plush_arm(shoulder: tuple[float, float], paw: tuple[float, float], side: int, bow: float = 10.0) -> str:
    """Organic tapered plush arm using perpendicular normals so it never pinches at any angle."""
    import math

    sx, sy = shoulder
    px, py = paw
    vx, vy = px - sx, py - sy
    length = max(12.0, math.hypot(vx, vy))
    ux, uy = vx / length, vy / length
    # Perpendicular pointing outward from torso.
    nx, ny = -uy, ux
    if nx * side < 0:
        nx, ny = -nx, -ny
    r_sh = 14.5
    r_mid = 13.5
    r_tip = 9.2
    mx = (sx + px) * 0.5 + nx * bow
    my = (sy + py) * 0.5 + ny * bow
    s1 = (sx + nx * r_sh, sy + ny * r_sh)
    s2 = (sx - nx * (r_sh * 0.72), sy - ny * (r_sh * 0.72))
    m1 = (mx + nx * r_mid, my + ny * r_mid)
    m2 = (mx - nx * (r_mid * 0.65), my - ny * (r_mid * 0.65))
    p1 = (px + nx * r_tip, py + ny * r_tip)
    p2 = (px - nx * r_tip, py - ny * r_tip)
    tip = (px + ux * (r_tip * 1.15), py + uy * (r_tip * 1.15))
    d = (
        f"M {pt(*s1)} "
        f"C {pt(*m1)} {pt(p1[0] - ux * 5, p1[1] - uy * 5)} {pt(*p1)} "
        f"C {pt(p1[0] + ux * 6, p1[1] + uy * 6)} {pt(tip[0] + nx * 4, tip[1] + ny * 4)} {pt(*tip)} "
        f"C {pt(tip[0] - nx * 4, tip[1] - ny * 4)} {pt(p2[0] + ux * 6, p2[1] + uy * 6)} {pt(*p2)} "
        f"C {pt(p2[0] - ux * 5, p2[1] - uy * 5)} {pt(*m2)} {pt(*s2)} "
        f"Q {pt(sx - ux * 6, sy - uy * 6)} {pt(*s1)} Z"
    )
    claws = []
    for offset in (-4.4, 0.0, 4.4):
        cx = tip[0] + nx * offset - ux * 2.2
        cy = tip[1] + ny * offset - uy * 2.2
        tx = cx + ux * 4.8 + nx * (offset * 0.14)
        ty = cy + uy * 4.8 + ny * (offset * 0.14)
        claws.append(L(f"M {pt(cx, cy)} L {pt(tx, ty)}", 1.45, LINE, 0.85))
    return P(COAT, d, 2.15) + "".join(claws)


def _arms(m: dict[str, float], pose: Pose) -> tuple[str, tuple[float, float], tuple[float, float]]:
    cx, top, mid = m["cx"], m["top"], m["mid"]
    sx, sy = m["sx"], m["sy"]
    if pose.view == "side":
        # Back/flank plush arm curves naturally over his side; front arm holds the leaf forward.
        flank_sh = (cx - 10.0 * sx, top + 58.0 * sy)
        flank_paw = (cx - 8.0 * sx + pose.paw_l_dx, mid + 24.0 * sy + pose.paw_l_dy)
        front_sh = (cx + 24.0 * sx, top + 58.0 * sy)
        if pose.paw_r == "hold":
            front_paw = (cx + 56.0 * sx + pose.paw_r_dx, top + 46.0 * sy + pose.paw_r_dy)
        elif pose.paw_r == "wave":
            front_paw = (cx + 58.0 * sx + pose.paw_r_dx, top + 24.0 * sy + pose.paw_r_dy)
        else:
            front_paw = (cx + 38.0 * sx + pose.paw_r_dx, mid + 18.0 * sy + pose.paw_r_dy)
        front_arm = _plush_arm(front_sh, front_paw, 1, bow=5.0)
        flank_arm = _plush_arm(flank_sh, flank_paw, -1, bow=9.0)
        return front_arm + flank_arm, flank_paw, front_paw

    left_sh = (cx - 46.0 * sx, top + 54.0 * sy)
    right_sh = (cx + 46.0 * sx, top + 54.0 * sy)

    def paw_pos(kind: str, side: int, dx: float, dy: float) -> tuple[float, float]:
        if pose.sit:
            rest_y = SIT_Y + 6.0 + dy
        elif pose.grab:
            rest_y = GRAB_Y + 46.0 + dy
        else:
            rest_y = mid + 20.0 * sy + dy
        if kind == "hold":
            # Raised outward clearly to the right of head/face, matching Totoro/1.jpg.
            return (cx + side * 74.0 * sx + dx, top + 48.0 * sy + dy)
        if kind == "wave":
            return (cx + side * 70.0 * sx + dx, top + 24.0 * sy + dy)
        if kind == "dangle":
            return (cx + side * 56.0 * sx + dx, (m["foot"] - 36.0) + dy)
        if kind == "tuck":
            return (cx + side * 26.0 * sx + dx, mid + 24.0 * sy + dy)
        return (cx + side * 62.0 * sx + dx, rest_y)

    lp = paw_pos(pose.paw_l, -1, pose.paw_l_dx, pose.paw_l_dy)
    rp = paw_pos(pose.paw_r, 1, pose.paw_r_dx, pose.paw_r_dy)
    bow_l = 8.0 if pose.paw_l in ("rest", "dangle") else 5.0
    bow_r = 6.0 if pose.paw_r in ("hold", "wave") else 8.0
    left = _plush_arm(left_sh, lp, -1, bow=bow_l)
    right = _plush_arm(right_sh, rp, 1, bow=bow_r)
    return left + right, lp, rp


def _leaf(m: dict[str, float], pose: Pose, hold: tuple[float, float]) -> str:
    if not pose.leaf:
        return ""
    hx, hy = hold
    bend = pose.leaf_bend
    cup = pose.leaf_cup
    # Canopy hovers cleanly over Totoro's head while the curved stem sweeps down to the outer holding paw.
    lx = m["cx"] + (14.0 if pose.view != "side" else 22.0) + pose.leaf_dx + bend * 0.45
    ly = max(26.0, m["top"] - 30.0 * m["sy"] + pose.leaf_dy - cup * 2.0)
    if pose.sit:
        ly = max(26.0, ly + 4.0)
    tilt = pose.leaf_tilt + bend * 0.45
    stem_top_x = lx + 44.0
    stem_top_y = ly + 5.0
    stem = (
        f"M {pt(hx + 2, hy + 10)} "
        f"C {pt(hx + 6 + bend * 0.25, hy - 18)} {pt(stem_top_x + 8 + bend * 0.5, stem_top_y + 26)} {pt(stem_top_x, stem_top_y)}"
    )
    canopy_w = 56.0 + cup * 6.0
    canopy_h = 17.0 - cup * 2.8
    # Pointed lush leaf matching Totoro/1.jpg (tip pointing left, rounded base where stem joins on right).
    canopy = (
        f"M {pt(lx - canopy_w, ly + 4)} "
        f"C {pt(lx - canopy_w * 0.40, ly - canopy_h - 4)} {pt(lx + canopy_w * 0.35, ly - canopy_h - 6)} {pt(lx + canopy_w * 0.80, ly - 1)} "
        f"C {pt(lx + canopy_w * 0.92, ly + 2)} {pt(lx + canopy_w * 0.88, ly + 8)} {pt(lx + canopy_w * 0.72, ly + 10)} "
        f"C {pt(lx + canopy_w * 0.24, ly + canopy_h * 0.95 + cup * 2)} {pt(lx - canopy_w * 0.32, ly + canopy_h * 0.70)} {pt(lx - canopy_w, ly + 4)} Z"
    )
    shade = (
        f"M {pt(lx - canopy_w * 0.20, ly - 2)} "
        f"C {pt(lx + canopy_w * 0.22, ly - canopy_h * 0.85)} {pt(lx + canopy_w * 0.65, ly - 4)} {pt(lx + canopy_w * 0.78, ly + 1)} "
        f"C {pt(lx + canopy_w * 0.34, ly + 1)} {pt(lx + 4, ly + 2)} {pt(lx - canopy_w * 0.20, ly - 2)} Z"
    )
    vein = L(f"M {pt(lx - canopy_w * 0.64, ly + 3)} Q {pt(lx + 4, ly - 2)} {pt(lx + canopy_w * 0.72, ly + 4)}", 1.4, LEAF_D, 0.85)
    highlight = S(
        LEAF_L,
        f"M {pt(lx - 26, ly + 2)} Q {pt(lx - 8, ly - 6)} {pt(lx + 10, ly - 2)} Q {pt(lx - 6, ly + 2)} {pt(lx - 26, ly + 2)} Z",
        0.78,
    )
    drops = ""
    if pose.rain or pose.droplets > 0.05:
        a = max(0.45, min(1.0, pose.droplets if pose.droplets > 0 else 0.9))
        drops = (
            f'<ellipse cx="{_n(lx - 14)}" cy="{_n(ly + 14 + pose.droplets * 4)}" rx="2.3" ry="3.2" fill="{DROP}" opacity="{a:.2f}"/>'
            f'<ellipse cx="{_n(lx + 14)}" cy="{_n(ly + 16 + pose.droplets * 5)}" rx="2.0" ry="2.8" fill="{DROP}" opacity="{a:.2f}"/>'
        )
    return (
        L(stem, 2.9, STEM)
        + f'<g transform="rotate({_n(tilt)} {_n(lx)} {_n(ly)})">'
        + P(LEAF, canopy, 2.15)
        + S(LEAF_D, shade, 0.45)
        + highlight
        + vein
        + drops
        + "</g>"
    )


def _foot(x: float, y: float, splay: float, side: int, dx: float, dy: float) -> str:
    fx, fy = x + dx, y + dy
    d = (
        f"M {pt(fx - 12, fy - 11)} "
        f"C {pt(fx - 15, fy - 2)} {pt(fx - 13, fy + 5)} {pt(fx - 4, fy + 6)} "
        f"C {pt(fx + 5, fy + 7)} {pt(fx + 14, fy + 3)} {pt(fx + 13, fy - 4)} "
        f"C {pt(fx + 11, fy - 12)} {pt(fx - 6, fy - 14)} {pt(fx - 12, fy - 11)} Z"
    )
    claws = "".join(
        S(CLAW, f"M {pt(fx + ox, fy + 4)} L {pt(fx + ox + side * 0.6, fy + 9)} L {pt(fx + ox + 2.5, fy + 4.2)} Z")
        for ox in (-7.4, -2.4, 2.8)
    )
    return f'<g transform="rotate({_n(splay * side)} {_n(fx)} {_n(fy - 6)})">{P(COAT_D, d, 2.0)}{claws}</g>'


def _feet(m: dict[str, float], pose: Pose) -> str:
    cx = m["cx"]
    if pose.sit:
        y = SIT_Y + 28.0
        return _foot(cx - 16, y, 14 + pose.foot_splay, -1, pose.foot_l[0], pose.foot_l[1]) + _foot(
            cx + 16, y + 5, 14 + pose.foot_splay, 1, pose.foot_r[0], pose.foot_r[1]
        )
    if pose.grab or pose.hop_y < -8:
        y = m["foot"] - 4
        return _foot(cx - 18, y, 14, -1, pose.foot_l[0], pose.foot_l[1] + 6) + _foot(
            cx + 18, y + 2, 14, 1, pose.foot_r[0], pose.foot_r[1] + 8
        )
    y = m["foot"] - 3
    spread = 20.0 + pose.foot_splay * 5.0
    if pose.view == "side":
        return _foot(cx - 8, y, pose.foot_splay, -1, pose.foot_l[0], pose.foot_l[1]) + _foot(
            cx + 16, y, pose.foot_splay, 1, pose.foot_r[0], pose.foot_r[1]
        )
    return _foot(cx - spread, y, pose.foot_splay, -1, pose.foot_l[0], pose.foot_l[1]) + _foot(
        cx + spread, y, pose.foot_splay, 1, pose.foot_r[0], pose.foot_r[1]
    )


def _tail(m: dict[str, float], pose: Pose) -> str:
    cx, foot = m["cx"], m["foot"]
    tx = cx - (54.0 * m["sx"] if pose.view != "side" else 42.0) + pose.tail
    ty = foot - 24.0 * m["sy"]
    d = (
        f"M {pt(tx + 9, ty - 7)} "
        f"C {pt(tx - 9, ty - 9)} {pt(tx - 13, ty + 7)} {pt(tx - 2, ty + 11)} "
        f"C {pt(tx + 9, ty + 13)} {pt(tx + 15, ty + 2)} {pt(tx + 9, ty - 7)} Z"
    )
    return P(COAT_D, d, 2.0)


def _zzz(m: dict[str, float], pose: Pose) -> str:
    if pose.zzz <= 0.02:
        return ""
    x = m["cx"] + 50
    y = m["top"] + 4 - pose.zzz * 10

    def zed(zx: float, zy: float, s: float, op: float) -> str:
        return (
            f'<g opacity="{op:.2f}" transform="translate({_n(zx)},{_n(zy)}) scale({s:.2f})">'
            f'<path d="M 0 0 H 10 V 2.4 L 3.2 8 H 10 V 10.4 H 0 V 8 L 6.8 2.4 H 0 Z" fill="{ZZZ}" stroke="{LINE}" stroke-width="0.8"/>'
            f"</g>"
        )

    return zed(x, y, 0.85, 0.55 + 0.35 * pose.zzz) + zed(x + 12, y - 12, 1.15, 0.7) + zed(x + 26, y - 26, 0.7, 0.45)


def _peek_clip(pose: Pose) -> str:
    if not pose.peek:
        return ""
    return (
        f'<clipPath id="peek-{pose.uid}" clipPathUnits="userSpaceOnUse">'
        f'<rect x="{_n(PEEK_EDGE)}" y="0" width="{_n(CELL - PEEK_EDGE)}" height="{CELL}"/></clipPath>'
    )


def draw(pose: Pose) -> str:
    """Return an SVG group for one Totoro pose in cell space."""
    m = _body_metrics(pose)
    belly = _belly(m, pose)
    body = (
        _tail(m, pose)
        + P(COAT, _pear(m, pose.view), 2.5)
        + _shadow_side(m, pose)
        + _highlight(m, pose)
        + _fur_tufts(m, pose)
        + (P(BELLY, belly, 2.1) if belly else "")
        + (S(BELLY_D, _belly_shade(m, pose), 0.88) if pose.view != "back" else "")
        + _chevrons(m, pose)
    )
    arms, left_paw, right_paw = _arms(m, pose)
    hold = right_paw if pose.paw_r == "hold" else left_paw if pose.paw_l == "hold" else right_paw
    figure = (
        _ears(m, pose)
        + body
        + arms
        + _feet(m, pose)
        + _face(m, pose)
        + _whiskers(m, pose)
        + _leaf(m, pose, hold)
        + _zzz(m, pose)
    )
    wrapped = f'<g transform="rotate({_n(pose.lean)} {_n(m["cx"])} {_n(m["foot"])})">{figure}</g>'
    if pose.peek:
        # Park the leading ear/eye just past the window edge and clip the rest.
        wrapped = (
            f'<g clip-path="url(#peek-{pose.uid})">'
            f'<g transform="translate({_n(PEEK_EDGE - 118 + pose.body_dx)},{_n(4 + pose.body_dy)})">'
            f"{wrapped}</g></g>"
        )
    return wrapped


def svg_doc(inner: str, pose: Pose | None = None, width: int = CELL, height: int = CELL) -> str:
    defs = _peek_clip(pose) if pose is not None else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" shape-rendering="geometricPrecision">'
        f"<defs>{defs}</defs>{inner}</svg>"
    )


def render_pose(pose: Pose, width: int = CELL, height: int = CELL) -> str:
    return svg_doc(draw(pose), pose, width, height)


def turnaround_pose(view: str) -> Pose:
    pose = Pose(view=view, uid=f"view-{view}")
    if view == "side":
        pose.paw_l = "rest"
        pose.paw_r = "hold"
        pose.leaf_tilt = -4
    elif view == "back":
        pose.leaf = True
        pose.paw_r = "hold"
    elif view == "three_quarter":
        pose.leaf_tilt = -7
    return pose


def sheet_pose(name: str) -> Pose:
    """Hero poses for the design sheets."""
    table = {
        "idle": Pose(uid="idle"),
        "walk": Pose(view="side", uid="walk", body_dy=-2, foot_l=(-7, -3), foot_r=(9, 0), lean=3.5, tail=-4),
        "sit": Pose(sit=True, uid="sit", foot_y=SIT_Y, paw_l="rest", paw_r="hold", leaf_dy=6),
        "grab": Pose(grab=True, uid="grab", paw_l="dangle", paw_r="hold", leaf=True, ear_droop=1.0, expression="wonder", body_sy=1.06, body_sx=0.94),
        "fall": Pose(uid="fall", hop_y=-28, paw_l="dangle", paw_r="hold", leaf_cup=1.0, expression="calm", foot_l=(-2, 10), foot_r=(2, 12), body_sy=1.04, body_sx=0.96),
        "peek": Pose(peek=True, uid="peek", view="front", expression="calm", pupil_dx=1.6),
        "react": Pose(uid="react", expression="grin", hop_y=-18, paw_l="wave", paw_r="wave", ear_l=-12, ear_r=12, leaf=False),
        "sleep": Pose(uid="sleep", expression="sleep", body_sy=0.94, body_sx=1.06, zzz=1.0, paw_l="tuck", paw_r="tuck", leaf=False),
        "yawn_roar": Pose(uid="yawn", expression="yawn", body_sy=1.08, body_sx=0.96, paw_l="wave", paw_r="wave", leaf=False),
        "rain_listen": Pose(uid="rain", expression="wonder", rain=True, droplets=1.0, leaf_cup=0.6, leaf_dy=3),
        "happy_bounce": Pose(uid="bounce", expression="grin", hop_y=-22, paw_l="wave", paw_r="hold", droplets=1.0, ear_l=-10, ear_r=10),
    }
    return table[name]


def iter_palette() -> Iterable[tuple[str, str]]:
    return (
        ("Coat", COAT),
        ("Shadow", COAT_D),
        ("Highlight", COAT_L),
        ("Belly", BELLY),
        ("Belly shade", BELLY_D),
        ("Chevron", CHEVRON),
        ("Ear", EAR),
        ("Leaf", LEAF),
        ("Leaf shade", LEAF_D),
        ("Leaf light", LEAF_L),
        ("Line", LINE),
        ("Nose", NOSE),
    )
