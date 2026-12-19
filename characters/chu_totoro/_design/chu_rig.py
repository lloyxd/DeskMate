"""Parametric Studio Ghibli SVG rig for Chu-Totoro (medium blue Totoro).

Articulated channels: body squash/stretch, independent ear springs, stubby
feet, tail nub, pupils/blinks, and a separately animated tan acorn sack.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

CELL = 192
LINE = "#2B272A"
FUR = "#6FAFD8"
FUR_S = "#4984AD"
FUR_H = "#98CBEB"
BELLY = "#F7F3E8"
BELLY_S = "#E6DCC8"
MARK = "#7A9BB4"
EYE = "#FFFdf8"
PUPIL = "#1A1718"
NOSE = "#1C191B"
SACK = "#DEC39C"
SACK_S = "#B6966E"
SACK_H = "#EFE0C6"
KNOT = "#C9A87A"
FOOT = "#5A9BC4"
ZZZ = "#8AA8BE"


@dataclass
class Pose:
    view: str = "threeq"
    cx: float = 96.0
    foot_y: float = 176.0
    lift: float = 0.0
    body_sx: float = 1.0
    body_sy: float = 1.0
    body_rot: float = 0.0
    lean: float = 0.0
    ear_l: float = 0.0
    ear_r: float = 0.0
    ear_spread: float = 0.0
    eye: str = "open"
    pupil_x: float = 0.6
    pupil_y: float = 0.2
    mouth: str = "none"
    foot_l: tuple[float, float] = (0.0, 0.0)
    foot_r: tuple[float, float] = (0.0, 0.0)
    tail: float = 0.0
    sack_x: float = 0.0
    sack_y: float = 0.0
    sack_rot: float = 0.0
    sack_sx: float = 1.0
    sack_sy: float = 1.0
    sack_behind: bool = True
    acorn: bool = False
    head_dx: float = 0.0
    head_dy: float = 0.0
    opacity: float = 1.0
    sit: bool = False
    sleep: bool = False
    grab: bool = False
    peek: bool = False
    peek_edge: float = 58.0
    glance: float = 0.0
    zzz: float = 0.0
    clip_id: str = "peek-clip"


def _p(fill: str, d: str, sw: float = 2.15) -> str:
    return (
        f'<path d="{d}" fill="{fill}" stroke="{LINE}" stroke-width="{sw:.2f}" '
        f'stroke-linejoin="round" stroke-linecap="round" paint-order="stroke fill"/>'
    )


def _s(fill: str, d: str, opacity: float = 1.0) -> str:
    op = f' opacity="{opacity:.2f}"' if opacity < 0.999 else ""
    return f'<path d="{d}" fill="{fill}" stroke="none"{op}/>'


def _ellipse(fill: str, cx: float, cy: float, rx: float, ry: float, sw: float = 2.15) -> str:
    return (
        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{fill}" '
        f'stroke="{LINE}" stroke-width="{sw:.2f}" paint-order="stroke fill"/>'
    )


def _ear(base_x: float, base_y: float, tip_x: float, tip_y: float, rot: float, shade: bool) -> str:
    inner = FUR_S if shade else FUR
    d = (
        f"M {base_x - 7.2:.1f} {base_y:.1f} "
        f"C {base_x - 8.4:.1f} {base_y - 16:.1f}, {tip_x - 5.5:.1f} {tip_y + 10:.1f}, {tip_x:.1f} {tip_y:.1f} "
        f"C {tip_x + 5.8:.1f} {tip_y + 11:.1f}, {base_x + 8.6:.1f} {base_y - 14:.1f}, {base_x + 7.0:.1f} {base_y:.1f} Z"
    )
    highlight = (
        f"M {base_x - 2.2:.1f} {base_y - 4:.1f} "
        f"C {tip_x - 1.4:.1f} {tip_y + 14:.1f}, {tip_x + 0.4:.1f} {tip_y + 8:.1f}, {tip_x + 1.6:.1f} {tip_y + 6:.1f} "
        f"C {tip_x + 2.4:.1f} {tip_y + 16:.1f}, {base_x + 3.4:.1f} {base_y - 6:.1f}, {base_x + 2.0:.1f} {base_y - 3:.1f} Z"
    )
    return (
        f'<g transform="rotate({rot:.2f} {base_x:.2f} {base_y:.2f})">'
        f"{_p(inner, d)}"
        f"{_s(FUR_H, highlight, 0.55)}"
        f"</g>"
    )


def _eye(cx: float, cy: float, kind: str, px: float, py: float, scale: float = 1.0) -> str:
    if kind == "sleep":
        return (
            f'<path d="M {cx - 6.4 * scale:.1f} {cy:.1f} Q {cx:.1f} {cy + 3.4 * scale:.1f} {cx + 6.4 * scale:.1f} {cy:.1f}" '
            f'fill="none" stroke="{LINE}" stroke-width="2.0" stroke-linecap="round"/>'
        )
    if kind == "blink":
        return (
            f'<path d="M {cx - 6.6 * scale:.1f} {cy:.1f} Q {cx:.1f} {cy + 2.2 * scale:.1f} {cx + 6.6 * scale:.1f} {cy:.1f}" '
            f'fill="none" stroke="{LINE}" stroke-width="2.15" stroke-linecap="round"/>'
        )
    rx, ry = 6.5 * scale, 7.4 * scale
    if kind == "wide":
        rx, ry = 7.3 * scale, 8.2 * scale
    if kind == "happy":
        return (
            f'<path d="M {cx - 6.2 * scale:.1f} {cy + 1.4:.1f} Q {cx:.1f} {cy - 5.4 * scale:.1f} {cx + 6.2 * scale:.1f} {cy + 1.4:.1f}" '
            f'fill="none" stroke="{LINE}" stroke-width="2.2" stroke-linecap="round"/>'
        )
    pupil_r = 2.7 * scale if kind != "wide" else 3.1 * scale
    return (
        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{EYE}" '
        f'stroke="{LINE}" stroke-width="1.7" paint-order="stroke fill"/>'
        f'<circle cx="{cx + px:.2f}" cy="{cy + py:.2f}" r="{pupil_r:.2f}" fill="{PUPIL}"/>'
        f'<circle cx="{cx + px - 1.1:.2f}" cy="{cy + py - 1.3:.2f}" r="{1.05 * scale:.2f}" fill="#FFFFFF"/>'
    )


def _sack(cx: float, cy: float, pose: Pose) -> str:
    sx, sy = pose.sack_sx, pose.sack_sy
    knot = (
        f"M {cx - 6:.1f} {cy - 20:.1f} C {cx - 10:.1f} {cy - 30:.1f}, {cx - 2:.1f} {cy - 32:.1f}, {cx:.1f} {cy - 24:.1f} "
        f"C {cx + 4:.1f} {cy - 33:.1f}, {cx + 11:.1f} {cy - 28:.1f}, {cx + 6:.1f} {cy - 20:.1f} Z"
    )
    bag = (
        f"M {cx - 20:.1f} {cy - 12:.1f} "
        f"C {cx - 25:.1f} {cy + 2:.1f}, {cx - 22:.1f} {cy + 22:.1f}, {cx - 10:.1f} {cy + 27:.1f} "
        f"C {cx:.1f} {cy + 32:.1f}, {cx + 18:.1f} {cy + 27:.1f}, {cx + 21:.1f} {cy + 12:.1f} "
        f"C {cx + 25:.1f} {cy - 2:.1f}, {cx + 17:.1f} {cy - 18:.1f}, {cx:.1f} {cy - 18:.1f} "
        f"C {cx - 12:.1f} {cy - 18:.1f}, {cx - 17:.1f} {cy - 15:.1f}, {cx - 20:.1f} {cy - 12:.1f} Z"
    )
    shade = (
        f"M {cx + 3:.1f} {cy - 10:.1f} C {cx + 18:.1f} {cy - 2:.1f}, {cx + 18:.1f} {cy + 20:.1f}, {cx + 5:.1f} {cy + 25:.1f} "
        f"C {cx + 15:.1f} {cy + 14:.1f}, {cx + 15:.1f} {cy:.1f}, {cx + 3:.1f} {cy - 10:.1f} Z"
    )
    light = (
        f"M {cx - 15:.1f} {cy - 8:.1f} C {cx - 18:.1f} {cy + 5:.1f}, {cx - 12:.1f} {cy + 15:.1f}, {cx - 5:.1f} {cy + 10:.1f} "
        f"C {cx - 12:.1f} {cy + 5:.1f}, {cx - 12:.1f} {cy - 3:.1f}, {cx - 15:.1f} {cy - 8:.1f} Z"
    )
    acorn = ""
    if pose.acorn:
        acorn = (
            f'<ellipse cx="{cx + 2:.1f}" cy="{cy - 12:.1f}" rx="4.2" ry="5.0" fill="#C48A4A" stroke="{LINE}" stroke-width="1.4"/>'
            f'<path d="M {cx - 2.4:.1f} {cy - 14.6:.1f} Q {cx + 2:.1f} {cy - 18.4:.1f} {cx + 6.4:.1f} {cy - 14.4:.1f}" '
            f'fill="#8A5A32" stroke="{LINE}" stroke-width="1.2"/>'
        )
    strap = (
        f'<path d="M {cx - 8:.1f} {cy - 16:.1f} C {cx - 18:.1f} {cy - 28:.1f}, {cx - 6:.1f} {cy - 38:.1f}, {cx + 8:.1f} {cy - 32:.1f}" '
        f'fill="none" stroke="{SACK_S}" stroke-width="3.6" stroke-linecap="round"/>'
        f'<path d="M {cx - 8:.1f} {cy - 16:.1f} C {cx - 18:.1f} {cy - 28:.1f}, {cx - 6:.1f} {cy - 38:.1f}, {cx + 8:.1f} {cy - 32:.1f}" '
        f'fill="none" stroke="{LINE}" stroke-width="1.2" stroke-linecap="round" opacity="0.45"/>'
    )
    return (
        f'<g transform="translate({pose.sack_x:.2f},{pose.sack_y:.2f}) rotate({pose.sack_rot:.2f} {cx:.2f} {cy:.2f}) '
        f'translate({cx:.2f},{cy:.2f}) scale({sx:.3f},{sy:.3f}) translate({-cx:.2f},{-cy:.2f})">'
        f"{strap}{_p(SACK, bag)}{_s(SACK_S, shade, 0.55)}{_s(SACK_H, light, 0.7)}{_p(KNOT, knot, 1.7)}{acorn}"
        f"</g>"
    )


def _feet(pose: Pose, left: tuple[float, float], right: tuple[float, float]) -> str:
    lx, ly = left
    rx, ry = right
    flx, fly = pose.foot_l
    frx, fry = pose.foot_r
    return (
        _ellipse(FOOT, lx + flx, ly + fly, 9.2, 6.0, 1.9)
        + _ellipse(FOOT, rx + frx, ry + fry, 9.4, 6.1, 1.9)
        + _s(FUR_H, f"M {lx + flx - 4:.1f} {ly + fly - 2:.1f} Q {lx + flx:.1f} {ly + fly - 4.4:.1f} {lx + flx + 3:.1f} {ly + fly - 1.6:.1f} Q {lx + flx:.1f} {ly + fly - 1.2:.1f} {lx + flx - 4:.1f} {ly + fly - 2:.1f} Z", 0.45)
    )


def _tail(cx: float, cy: float, rot: float) -> str:
    d = (
        f"M {cx - 8:.1f} {cy:.1f} C {cx - 16:.1f} {cy - 2:.1f}, {cx - 18:.1f} {cy + 10:.1f}, {cx - 8:.1f} {cy + 12:.1f} "
        f"C {cx - 2:.1f} {cy + 13:.1f}, {cx + 2:.1f} {cy + 6:.1f}, {cx - 2:.1f} {cy + 1:.1f} Z"
    )
    return f'<g transform="rotate({rot:.2f} {cx:.2f} {cy:.2f})">{_p(FUR_S, d, 1.9)}</g>'


def _belly_marks(cx: float, cy: float) -> str:
    return (
        f'<path d="M {cx - 10:.1f} {cy - 8:.1f} Q {cx - 4:.1f} {cy - 4:.1f} {cx + 2:.1f} {cy - 8:.1f}" fill="none" stroke="{MARK}" stroke-width="1.7" stroke-linecap="round" opacity="0.7"/>'
        f'<path d="M {cx - 8:.1f} {cy:.1f} Q {cx:.1f} {cy + 4.2:.1f} {cx + 8:.1f} {cy:.1f}" fill="none" stroke="{MARK}" stroke-width="1.7" stroke-linecap="round" opacity="0.65"/>'
        f'<path d="M {cx - 6:.1f} {cy + 8:.1f} Q {cx + 1:.1f} {cy + 11.4:.1f} {cx + 7:.1f} {cy + 8:.1f}" fill="none" stroke="{MARK}" stroke-width="1.6" stroke-linecap="round" opacity="0.55"/>'
    )


def _mouth(cx: float, cy: float, kind: str) -> str:
    if kind == "smile":
        return f'<path d="M {cx - 4:.1f} {cy:.1f} Q {cx:.1f} {cy + 3.2:.1f} {cx + 4.2:.1f} {cy:.1f}" fill="none" stroke="{LINE}" stroke-width="1.6" stroke-linecap="round"/>'
    if kind == "grin":
        return (
            f'<path d="M {cx - 6:.1f} {cy - 0.4:.1f} Q {cx:.1f} {cy + 6.4:.1f} {cx + 6.2:.1f} {cy - 0.4:.1f}" fill="#F4D2C8" stroke="{LINE}" stroke-width="1.6" stroke-linejoin="round"/>'
        )
    if kind == "o":
        return f'<ellipse cx="{cx:.1f}" cy="{cy + 1.2:.1f}" rx="2.4" ry="2.8" fill="#3A2A2C" stroke="{LINE}" stroke-width="1.2"/>'
    return ""


def _zzz(x: float, y: float, t: float) -> str:
    if t <= 0:
        return ""
    rise = t * 6.0
    return (
        f'<g opacity="{0.35 + 0.45 * t:.2f}" transform="translate(0,{-rise:.1f})">'
        f'<path d="M {x:.1f} {y:.1f} h 8 v 2.2 l -5.4 6.2 h 5.6 v 2.2 h -8.4 v -2.2 l 5.4 -6.2 h -5.6 z" fill="{ZZZ}" stroke="{LINE}" stroke-width="0.8"/>'
        f'<path d="M {x + 12:.1f} {y - 10:.1f} h 6 v 1.7 l -4 4.6 h 4.2 v 1.7 h -6.4 v -1.7 l 4 -4.6 h -4.2 z" fill="{ZZZ}" stroke="{LINE}" stroke-width="0.7"/>'
        f"</g>"
    )


def _body_front(pose: Pose) -> str:
    cx = pose.cx + pose.head_dx * 0.15
    fy = pose.foot_y
    top = 58 + pose.head_dy
    belly_y = 128
    body = (
        f"M {cx:.1f} {top:.1f} "
        f"C {cx - 28:.1f} {top + 4:.1f}, {cx - 46:.1f} {top + 32:.1f}, {cx - 46:.1f} {fy - 42:.1f} "
        f"C {cx - 46:.1f} {fy - 16:.1f}, {cx - 28:.1f} {fy - 4:.1f}, {cx:.1f} {fy - 2:.1f} "
        f"C {cx + 28:.1f} {fy - 4:.1f}, {cx + 46:.1f} {fy - 16:.1f}, {cx + 46:.1f} {fy - 42:.1f} "
        f"C {cx + 46:.1f} {top + 32:.1f}, {cx + 28:.1f} {top + 4:.1f}, {cx:.1f} {top:.1f} Z"
    )
    shade = (
        f"M {cx + 10:.1f} {top + 18:.1f} C {cx + 40:.1f} {top + 36:.1f}, {cx + 42:.1f} {fy - 28:.1f}, {cx + 18:.1f} {fy - 10:.1f} "
        f"C {cx + 36:.1f} {fy - 30:.1f}, {cx + 34:.1f} {top + 40:.1f}, {cx + 10:.1f} {top + 18:.1f} Z"
    )
    light = (
        f"M {cx - 28:.1f} {top + 22:.1f} C {cx - 38:.1f} {top + 40:.1f}, {cx - 36:.1f} {fy - 50:.1f}, {cx - 22:.1f} {fy - 36:.1f} "
        f"C {cx - 34:.1f} {fy - 56:.1f}, {cx - 34:.1f} {top + 36:.1f}, {cx - 28:.1f} {top + 22:.1f} Z"
    )
    belly = (
        f"M {cx:.1f} {belly_y - 28:.1f} "
        f"C {cx - 24:.1f} {belly_y - 26:.1f}, {cx - 30:.1f} {belly_y - 4:.1f}, {cx - 28:.1f} {belly_y + 18:.1f} "
        f"C {cx - 26:.1f} {fy - 10:.1f}, {cx - 12:.1f} {fy - 6:.1f}, {cx:.1f} {fy - 6:.1f} "
        f"C {cx + 12:.1f} {fy - 6:.1f}, {cx + 26:.1f} {fy - 10:.1f}, {cx + 28:.1f} {belly_y + 18:.1f} "
        f"C {cx + 30:.1f} {belly_y - 4:.1f}, {cx + 24:.1f} {belly_y - 26:.1f}, {cx:.1f} {belly_y - 28:.1f} Z"
    )
    return _p(FUR, body) + _s(FUR_S, shade, 0.42) + _s(FUR_H, light, 0.5) + _p(BELLY, belly, 1.8) + _s(BELLY_S, f"M {cx + 8:.1f} {belly_y:.1f} C {cx + 24:.1f} {belly_y + 6:.1f}, {cx + 22:.1f} {fy - 12:.1f}, {cx + 8:.1f} {fy - 10:.1f} C {cx + 18:.1f} {fy - 16:.1f}, {cx + 18:.1f} {belly_y + 8:.1f}, {cx + 8:.1f} {belly_y:.1f} Z", 0.35) + _belly_marks(cx, belly_y)


def _face_front(pose: Pose) -> str:
    cx = pose.cx + pose.head_dx + pose.glance * 4.0
    eye_y = 86 + pose.head_dy
    nose_y = 98 + pose.head_dy
    left = _eye(cx - 13.5, eye_y, pose.eye, pose.pupil_x, pose.pupil_y)
    right = _eye(cx + 13.5, eye_y, pose.eye, pose.pupil_x, pose.pupil_y)
    nose = _ellipse(NOSE, cx, nose_y, 3.3, 2.5, 1.3)
    return left + right + nose + _mouth(cx, nose_y + 8, pose.mouth)


def _body_side(pose: Pose) -> str:
    cx = pose.cx
    fy = pose.foot_y
    top = 60 + pose.head_dy
    body = (
        f"M {cx - 8:.1f} {top:.1f} "
        f"C {cx - 34:.1f} {top + 8:.1f}, {cx - 42:.1f} {top + 40:.1f}, {cx - 38:.1f} {fy - 28:.1f} "
        f"C {cx - 36:.1f} {fy - 8:.1f}, {cx - 16:.1f} {fy - 2:.1f}, {cx + 6:.1f} {fy - 2:.1f} "
        f"C {cx + 28:.1f} {fy - 4:.1f}, {cx + 40:.1f} {fy - 18:.1f}, {cx + 38:.1f} {fy - 44:.1f} "
        f"C {cx + 36:.1f} {top + 28:.1f}, {cx + 18:.1f} {top + 2:.1f}, {cx - 8:.1f} {top:.1f} Z"
    )
    belly = (
        f"M {cx + 4:.1f} {fy - 62:.1f} C {cx + 22:.1f} {fy - 58:.1f}, {cx + 28:.1f} {fy - 28:.1f}, {cx + 18:.1f} {fy - 10:.1f} "
        f"C {cx + 8:.1f} {fy - 6:.1f}, {cx - 6:.1f} {fy - 10:.1f}, {cx - 8:.1f} {fy - 28:.1f} "
        f"C {cx - 10:.1f} {fy - 50:.1f}, {cx - 6:.1f} {fy - 62:.1f}, {cx + 4:.1f} {fy - 62:.1f} Z"
    )
    shade = (
        f"M {cx - 18:.1f} {top + 20:.1f} C {cx - 36:.1f} {top + 40:.1f}, {cx - 34:.1f} {fy - 24:.1f}, {cx - 16:.1f} {fy - 12:.1f} "
        f"C {cx - 30:.1f} {fy - 28:.1f}, {cx - 30:.1f} {top + 36:.1f}, {cx - 18:.1f} {top + 20:.1f} Z"
    )
    return _p(FUR, body) + _s(FUR_S, shade, 0.45) + _p(BELLY, belly, 1.8) + _belly_marks(cx + 8, fy - 42)


def _face_side(pose: Pose) -> str:
    cx = pose.cx + 16 + pose.head_dx + pose.glance * 3
    eye_y = 88 + pose.head_dy
    return (
        _eye(cx, eye_y, pose.eye, pose.pupil_x + 0.8, pose.pupil_y, 1.02)
        + _ellipse(NOSE, cx + 10, eye_y + 12, 3.0, 2.3, 1.2)
        + _mouth(cx + 6, eye_y + 20, pose.mouth)
    )


def _body_back(pose: Pose) -> str:
    cx = pose.cx
    fy = pose.foot_y
    top = 58 + pose.head_dy
    body = (
        f"M {cx:.1f} {top:.1f} "
        f"C {cx - 28:.1f} {top + 4:.1f}, {cx - 46:.1f} {top + 32:.1f}, {cx - 46:.1f} {fy - 42:.1f} "
        f"C {cx - 46:.1f} {fy - 16:.1f}, {cx - 28:.1f} {fy - 4:.1f}, {cx:.1f} {fy - 2:.1f} "
        f"C {cx + 28:.1f} {fy - 4:.1f}, {cx + 46:.1f} {fy - 16:.1f}, {cx + 46:.1f} {fy - 42:.1f} "
        f"C {cx + 46:.1f} {top + 32:.1f}, {cx + 28:.1f} {top + 4:.1f}, {cx:.1f} {top:.1f} Z"
    )
    shade = (
        f"M {cx - 8:.1f} {top + 24:.1f} C {cx + 8:.1f} {top + 40:.1f}, {cx + 10:.1f} {fy - 30:.1f}, {cx - 4:.1f} {fy - 14:.1f} "
        f"C {cx + 4:.1f} {fy - 36:.1f}, {cx + 2:.1f} {top + 40:.1f}, {cx - 8:.1f} {top + 24:.1f} Z"
    )
    return _p(FUR, body) + _s(FUR_S, shade, 0.4) + _s(FUR_H, f"M {cx - 30:.1f} {top + 20:.1f} C {cx - 38:.1f} {top + 40:.1f}, {cx - 34:.1f} {fy - 48:.1f}, {cx - 22:.1f} {fy - 34:.1f} C {cx - 32:.1f} {fy - 52:.1f}, {cx - 34:.1f} {top + 34:.1f}, {cx - 30:.1f} {top + 20:.1f} Z", 0.45)


def _sleep_body(pose: Pose) -> str:
    cx, fy = pose.cx, pose.foot_y
    body = (
        f"M {cx - 46:.1f} {fy - 18:.1f} "
        f"C {cx - 50:.1f} {fy - 48:.1f}, {cx - 28:.1f} {fy - 78:.1f}, {cx + 4:.1f} {fy - 74:.1f} "
        f"C {cx + 36:.1f} {fy - 70:.1f}, {cx + 52:.1f} {fy - 42:.1f}, {cx + 44:.1f} {fy - 16:.1f} "
        f"C {cx + 36:.1f} {fy - 4:.1f}, {cx - 30:.1f} {fy - 4:.1f}, {cx - 46:.1f} {fy - 18:.1f} Z"
    )
    belly = (
        f"M {cx - 18:.1f} {fy - 28:.1f} C {cx - 8:.1f} {fy - 46:.1f}, {cx + 22:.1f} {fy - 44:.1f}, {cx + 26:.1f} {fy - 24:.1f} "
        f"C {cx + 20:.1f} {fy - 12:.1f}, {cx - 10:.1f} {fy - 12:.1f}, {cx - 18:.1f} {fy - 28:.1f} Z"
    )
    return _p(FUR, body) + _p(BELLY, belly, 1.7) + _belly_marks(cx + 4, fy - 30)


def inner_svg(pose: Pose) -> str:
    """Drawable groups in cell space, no outer <svg> wrapper."""
    cx, fy = pose.cx, pose.foot_y
    sit_drop = 18.0 if pose.sit else 0.0
    body_fy = fy + sit_drop
    work = replace(pose, foot_y=body_fy)

    if pose.sleep:
        ears = (
            _ear(cx - 18, fy - 62, cx - 28, fy - 92, pose.ear_l - 18, True)
            + _ear(cx + 10, fy - 64, cx + 22, fy - 90, pose.ear_r + 12, False)
        )
        face = _eye(cx + 16, fy - 48, "sleep", 0, 0, 0.9)
        sack = _sack(cx - 22, fy - 28, replace(pose, sack_x=pose.sack_x, sack_y=pose.sack_y + 8, sack_rot=pose.sack_rot - 18))
        feet = _ellipse(FOOT, cx + 28, fy - 8, 8.0, 5.2, 1.7) + _ellipse(FOOT, cx + 40, fy - 10, 7.4, 5.0, 1.7)
        drawing = ears + _sleep_body(work) + face + sack + feet + _zzz(cx + 28, fy - 86, pose.zzz)
    else:
        view = pose.view
        if view == "side":
            ears = (
                _ear(cx - 10, 64 + pose.head_dy, cx - 18, 28 + pose.head_dy, pose.ear_l - 6, True)
                + _ear(cx + 8, 62 + pose.head_dy, cx + 16, 24 + pose.head_dy, pose.ear_r + 4, False)
            )
            body = _body_side(work)
            face = _face_side(pose)
            feet = _feet(pose, (cx - 10, fy - 4), (cx + 16, fy - 3))
            tail = _tail(cx - 34, fy - 28, pose.tail)
            sack_c = (cx - 32, 112)
        elif view == "back":
            ears = (
                _ear(cx - 18, 62 + pose.head_dy, cx - 26, 26 + pose.head_dy, pose.ear_l, True)
                + _ear(cx + 18, 62 + pose.head_dy, cx + 26, 26 + pose.head_dy, pose.ear_r, False)
            )
            body = _body_back(work)
            face = ""
            feet = _feet(pose, (cx - 16, fy - 3), (cx + 16, fy - 3))
            tail = _tail(cx - 4, fy - 22, pose.tail)
            sack_c = (cx + 18, 118)
        elif view == "front":
            ears = (
                _ear(cx - 18, 64 + pose.head_dy, cx - 26 - pose.ear_spread, 24 + pose.head_dy, pose.ear_l, True)
                + _ear(cx + 18, 64 + pose.head_dy, cx + 26 + pose.ear_spread, 24 + pose.head_dy, pose.ear_r, False)
            )
            body = _body_front(work)
            face = _face_front(pose)
            feet = _feet(pose, (cx - 16, fy - 3), (cx + 16, fy - 3))
            tail = _tail(cx - 40, fy - 26, pose.tail)
            sack_c = (cx + 38, 118)
        else:
            ears = (
                _ear(cx - 16, 63 + pose.head_dy, cx - 24 - pose.ear_spread, 24 + pose.head_dy, pose.ear_l - 2, True)
                + _ear(cx + 14, 62 + pose.head_dy, cx + 24 + pose.ear_spread, 23 + pose.head_dy, pose.ear_r + 3, False)
            )
            body = _body_front(work)
            face = _face_front(pose)
            feet = _feet(pose, (cx - 14, fy - 3), (cx + 18, fy - 3))
            tail = _tail(cx - 38, fy - 26, pose.tail)
            sack_c = (cx + 36, 116)

        sack = _sack(sack_c[0], sack_c[1], pose)
        if pose.sit:
            feet = _feet(pose, (cx - 16, fy + 22), (cx + 18, fy + 24))
            sack_c = (cx + 40, fy + 8)
            sack = _sack(sack_c[0], sack_c[1], pose)
        if pose.grab:
            feet = _feet(pose, (cx - 16, fy + 6), (cx + 16, fy + 8))

        if pose.sack_behind:
            drawing = tail + sack + ears + body + face + feet
        else:
            drawing = tail + ears + body + face + feet + sack

    squash = (
        f'<g transform="translate({cx:.2f},{fy:.2f}) scale({pose.body_sx:.3f},{pose.body_sy:.3f}) '
        f'translate({-cx:.2f},{-fy:.2f}) translate(0,{pose.lift:.2f}) rotate({pose.body_rot + pose.lean:.2f} {cx:.2f} {fy - 40:.2f})">'
        f"{drawing}</g>"
    )
    if pose.peek:
        edge = pose.peek_edge
        squash = (
            f'<clipPath id="{pose.clip_id}"><rect x="{edge:.1f}" y="0" width="{CELL - edge:.1f}" height="{CELL}"/></clipPath>'
            f'<g clip-path="url(#{pose.clip_id})">{squash}</g>'
        )
    if pose.opacity < 0.999:
        squash = f'<g opacity="{pose.opacity:.2f}">{squash}</g>'
    return squash


def svg_doc(pose: Pose, cell: int = CELL) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{cell}" height="{cell}" '
        f'viewBox="0 0 {cell} {cell}" shape-rendering="geometricPrecision">{inner_svg(pose)}</svg>'
    )


def pose(**kwargs) -> Pose:
    return Pose(**kwargs)
