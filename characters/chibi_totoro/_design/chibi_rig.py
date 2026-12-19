"""Parametric Studio Ghibli SVG rig for Chibi-Totoro (small white Totoro).

Walking-head silhouette, tall expressive ears, timid eyes, and a miniature
tan bundle. Ears do half the acting.
"""

from __future__ import annotations

from dataclasses import dataclass

CELL = 160
LINE = "#2F323A"
FUR = "#FAF8F2"
FUR_S = "#DCE1E8"
FUR_H = "#FFFFFF"
EYE = "#FFFFFF"
PUPIL = "#1A1718"
NOSE = "#C47A86"
BUNDLE = "#E2C8A4"
BUNDLE_S = "#BA9A74"
BUNDLE_H = "#F0DDC0"
FOOT = "#E8E2D6"
ZZZ = "#B7C0CC"


@dataclass
class Pose:
    view: str = "threeq"
    cx: float = 80.0
    foot_y: float = 146.0
    lift: float = 0.0
    body_sx: float = 1.0
    body_sy: float = 1.0
    body_rot: float = 0.0
    lean: float = 0.0
    ear_l: float = 0.0
    ear_r: float = 0.0
    ear_len: float = 1.0
    eye: str = "open"
    pupil_x: float = 0.4
    pupil_y: float = 0.3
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
    head_dx: float = 0.0
    opacity: float = 1.0
    sit: bool = False
    sleep: bool = False
    grab: bool = False
    peek: bool = False
    peek_edge: float = 48.0
    zzz: float = 0.0
    clip_id: str = "peek-clip"


def _p(fill: str, d: str, sw: float = 1.9) -> str:
    return (
        f'<path d="{d}" fill="{fill}" stroke="{LINE}" stroke-width="{sw:.2f}" '
        f'stroke-linejoin="round" stroke-linecap="round" paint-order="stroke fill"/>'
    )


def _s(fill: str, d: str, opacity: float = 1.0) -> str:
    op = f' opacity="{opacity:.2f}"' if opacity < 0.999 else ""
    return f'<path d="{d}" fill="{fill}" stroke="none"{op}/>'


def _ellipse(fill: str, cx: float, cy: float, rx: float, ry: float, sw: float = 1.9) -> str:
    return (
        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{fill}" '
        f'stroke="{LINE}" stroke-width="{sw:.2f}" paint-order="stroke fill"/>'
    )


def _ear(base_x: float, base_y: float, tip_x: float, tip_y: float, rot: float) -> str:
    d = (
        f"M {base_x - 5.4:.1f} {base_y:.1f} "
        f"C {base_x - 6.2:.1f} {base_y - 18:.1f}, {tip_x - 4.2:.1f} {tip_y + 12:.1f}, {tip_x:.1f} {tip_y:.1f} "
        f"C {tip_x + 4.4:.1f} {tip_y + 12:.1f}, {base_x + 6.4:.1f} {base_y - 16:.1f}, {base_x + 5.2:.1f} {base_y:.1f} Z"
    )
    inner = (
        f"M {base_x - 1.6:.1f} {base_y - 3:.1f} "
        f"C {tip_x - 1.0:.1f} {tip_y + 14:.1f}, {tip_x:.1f} {tip_y + 8:.1f}, {tip_x + 1.2:.1f} {tip_y + 6:.1f} "
        f"C {tip_x + 1.6:.1f} {tip_y + 16:.1f}, {base_x + 2.4:.1f} {base_y - 4:.1f}, {base_x + 1.4:.1f} {base_y - 2:.1f} Z"
    )
    return (
        f'<g transform="rotate({rot:.2f} {base_x:.2f} {base_y:.2f})">'
        f"{_p(FUR, d)}{_s(FUR_S, inner, 0.55)}</g>"
    )


def _eye(cx: float, cy: float, kind: str, px: float, py: float, scale: float = 1.0) -> str:
    if kind in ("sleep", "blink"):
        q = 2.6 * scale if kind == "sleep" else 1.8 * scale
        return (
            f'<path d="M {cx - 6.2 * scale:.1f} {cy:.1f} Q {cx:.1f} {cy + q:.1f} {cx + 6.2 * scale:.1f} {cy:.1f}" '
            f'fill="none" stroke="{LINE}" stroke-width="1.9" stroke-linecap="round"/>'
        )
    if kind == "happy":
        return (
            f'<path d="M {cx - 5.8 * scale:.1f} {cy + 1.2:.1f} Q {cx:.1f} {cy - 4.8 * scale:.1f} {cx + 5.8 * scale:.1f} {cy + 1.2:.1f}" '
            f'fill="none" stroke="{LINE}" stroke-width="1.9" stroke-linecap="round"/>'
        )
    rx, ry = 6.4 * scale, 7.2 * scale
    if kind == "wide":
        rx, ry = 7.1 * scale, 8.0 * scale
    return (
        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{EYE}" '
        f'stroke="{LINE}" stroke-width="1.55" paint-order="stroke fill"/>'
        f'<circle cx="{cx + px:.2f}" cy="{cy + py:.2f}" r="{3.15 * scale:.2f}" fill="{PUPIL}"/>'
        f'<circle cx="{cx + px - 1.2:.2f}" cy="{cy + py - 1.3:.2f}" r="{1.15 * scale:.2f}" fill="#FFFFFF"/>'
    )


def _bundle(cx: float, cy: float, pose: Pose) -> str:
    bag = (
        f"M {cx - 11:.1f} {cy - 6:.1f} C {cx - 14:.1f} {cy + 2:.1f}, {cx - 12:.1f} {cy + 13:.1f}, {cx - 4:.1f} {cy + 15:.1f} "
        f"C {cx + 4:.1f} {cy + 17:.1f}, {cx + 12:.1f} {cy + 12:.1f}, {cx + 12:.1f} {cy + 3:.1f} "
        f"C {cx + 12:.1f} {cy - 6:.1f}, {cx + 6:.1f} {cy - 11:.1f}, {cx:.1f} {cy - 11:.1f} "
        f"C {cx - 6:.1f} {cy - 11:.1f}, {cx - 9:.1f} {cy - 8:.1f}, {cx - 11:.1f} {cy - 6:.1f} Z"
    )
    knot = (
        f"M {cx - 3.4:.1f} {cy - 11:.1f} C {cx - 5.5:.1f} {cy - 17:.1f}, {cx - 1:.1f} {cy - 18:.1f}, {cx:.1f} {cy - 13.5:.1f} "
        f"C {cx + 2:.1f} {cy - 18.5:.1f}, {cx + 6:.1f} {cy - 16:.1f}, {cx + 3.4:.1f} {cy - 11:.1f} Z"
    )
    return (
        f'<g transform="translate({pose.sack_x:.2f},{pose.sack_y:.2f}) rotate({pose.sack_rot:.2f} {cx:.2f} {cy:.2f}) '
        f'translate({cx:.2f},{cy:.2f}) scale({pose.sack_sx:.3f},{pose.sack_sy:.3f}) translate({-cx:.2f},{-cy:.2f})">'
        f"{_p(BUNDLE, bag, 1.6)}{_s(BUNDLE_S, f'M {cx + 2:.1f} {cy - 4:.1f} C {cx + 10:.1f} {cy:.1f}, {cx + 9:.1f} {cy + 10:.1f}, {cx + 3:.1f} {cy + 13:.1f} C {cx + 8:.1f} {cy + 8:.1f}, {cx + 8:.1f} {cy:.1f}, {cx + 2:.1f} {cy - 4:.1f} Z', 0.5)}"
        f"{_s(BUNDLE_H, f'M {cx - 8:.1f} {cy - 3:.1f} C {cx - 9:.1f} {cy + 4:.1f}, {cx - 6:.1f} {cy + 8:.1f}, {cx - 2:.1f} {cy + 5:.1f} C {cx - 6:.1f} {cy + 3:.1f}, {cx - 6:.1f} {cy:.1f}, {cx - 8:.1f} {cy - 3:.1f} Z', 0.7)}"
        f"{_p(BUNDLE_S, knot, 1.4)}</g>"
    )


def _zzz(x: float, y: float, t: float) -> str:
    if t <= 0:
        return ""
    return (
        f'<g opacity="{0.4 + 0.4 * t:.2f}" transform="translate(0,{-t * 5:.1f})">'
        f'<path d="M {x:.1f} {y:.1f} h 6.5 v 1.8 l -4.4 5 h 4.6 v 1.8 h -6.8 v -1.8 l 4.4 -5 h -4.6 z" fill="{ZZZ}" stroke="{LINE}" stroke-width="0.7"/>'
        f"</g>"
    )


def inner_svg(pose: Pose) -> str:
    cx, fy = pose.cx, pose.foot_y
    ear_len = pose.ear_len
    if pose.sleep:
        body = (
            f"M {cx - 28:.1f} {fy - 10:.1f} C {cx - 34:.1f} {fy - 36:.1f}, {cx - 10:.1f} {fy - 58:.1f}, {cx + 16:.1f} {fy - 50:.1f} "
            f"C {cx + 36:.1f} {fy - 44:.1f}, {cx + 40:.1f} {fy - 18:.1f}, {cx + 26:.1f} {fy - 8:.1f} "
            f"C {cx + 10:.1f} {fy - 2:.1f}, {cx - 18:.1f} {fy - 2:.1f}, {cx - 28:.1f} {fy - 10:.1f} Z"
        )
        drawing = (
            _ear(cx - 6, fy - 46, cx - 16, fy - 46 - 28 * ear_len, pose.ear_l - 24)
            + _ear(cx + 12, fy - 48, cx + 22, fy - 48 - 26 * ear_len, pose.ear_r + 18)
            + _p(FUR, body)
            + _s(FUR_S, f"M {cx - 8:.1f} {fy - 22:.1f} C {cx + 10:.1f} {fy - 28:.1f}, {cx + 18:.1f} {fy - 12:.1f}, {cx + 4:.1f} {fy - 8:.1f} C {cx + 12:.1f} {fy - 16:.1f}, {cx + 4:.1f} {fy - 24:.1f}, {cx - 8:.1f} {fy - 22:.1f} Z", 0.55)
            + _eye(cx + 14, fy - 32, "sleep", 0, 0, 0.85)
            + _bundle(cx - 18, fy - 16, pose)
            + _zzz(cx + 22, fy - 62, pose.zzz)
        )
    else:
        top = 52.0 if not pose.sit else fy - 62.0
        body_bottom = fy - 2.0 if not pose.sit else fy + 4.0
        span = max(24.0, body_bottom - top)
        mid_y = top + span * 0.58
        ctrl_top_y = top + span * 0.25
        ctrl_bot_y = top + span * 0.84
        body = (
            f"M {cx:.1f} {top:.1f} "
            f"C {cx - 22:.1f} {top + 2:.1f}, {cx - 36:.1f} {ctrl_top_y:.1f}, {cx - 35:.1f} {mid_y:.1f} "
            f"C {cx - 34:.1f} {ctrl_bot_y:.1f}, {cx - 20:.1f} {body_bottom:.1f}, {cx:.1f} {body_bottom:.1f} "
            f"C {cx + 20:.1f} {body_bottom:.1f}, {cx + 34:.1f} {ctrl_bot_y:.1f}, {cx + 35:.1f} {mid_y:.1f} "
            f"C {cx + 36:.1f} {ctrl_top_y:.1f}, {cx + 22:.1f} {top + 2:.1f}, {cx:.1f} {top:.1f} Z"
        )
        shade = (
            f"M {cx + 8:.1f} {top + span * 0.16:.1f} C {cx + 30:.1f} {top + span * 0.32:.1f}, {cx + 30:.1f} {top + span * 0.76:.1f}, {cx + 12:.1f} {body_bottom - 8:.1f} "
            f"C {cx + 26:.1f} {top + span * 0.74:.1f}, {cx + 24:.1f} {top + span * 0.34:.1f}, {cx + 8:.1f} {top + span * 0.16:.1f} Z"
        )
        ear_tip_y = top - 26 * ear_len
        ears = (
            _ear(cx - 12, top + 6, cx - 18, ear_tip_y, pose.ear_l)
            + _ear(cx + 12, top + 6, cx + 18, ear_tip_y - 1, pose.ear_r)
        )
        eye_y = top + span * 0.34
        face_dx = pose.head_dx + (8 if pose.view == "side" else 0)
        if pose.view == "side":
            face = (
                _eye(cx + 10 + pose.head_dx, eye_y, pose.eye, pose.pupil_x + 0.6, pose.pupil_y, 1.0)
                + _ellipse(NOSE, cx + 20 + pose.head_dx, eye_y + 11, 2.2, 1.8, 1.1)
            )
        elif pose.view == "back":
            face = ""
        else:
            face = (
                _eye(cx - 11 + face_dx, eye_y, pose.eye, pose.pupil_x, pose.pupil_y)
                + _eye(cx + 11 + face_dx, eye_y, pose.eye, pose.pupil_x, pose.pupil_y)
                + _ellipse(NOSE, cx + face_dx, eye_y + 12, 2.3, 1.8, 1.1)
            )
        flx, fly = pose.foot_l
        frx, fry = pose.foot_r
        foot_y = fy + (14 if pose.sit else (4 if pose.grab else -2))
        feet = (
            _ellipse(FOOT, cx - 10 + flx, foot_y + fly, 6.2, 4.2, 1.5)
            + _ellipse(FOOT, cx + 10 + frx, foot_y + fry, 6.2, 4.2, 1.5)
        )
        tail = _ellipse(FUR_S, cx - 28, fy - 18, 6.0, 4.4, 1.5)
        if pose.view == "side":
            sack_c = (cx - 32, fy - 42)
        elif pose.view == "back":
            sack_c = (cx + 16, fy - 38)
        else:
            sack_c = (cx + 28, fy - 40)
        if pose.sit:
            sack_c = (cx + 30, fy + 2)
        bundle = _bundle(sack_c[0], sack_c[1], pose)
        body_g = _p(FUR, body) + _s(FUR_S, shade, 0.5) + _s(FUR_H, f"M {cx - 20:.1f} {top + span * 0.15:.1f} C {cx - 28:.1f} {top + span * 0.30:.1f}, {cx - 26:.1f} {top + span * 0.62:.1f}, {cx - 16:.1f} {top + span * 0.72:.1f} C {cx - 24:.1f} {top + span * 0.58:.1f}, {cx - 24:.1f} {top + span * 0.28:.1f}, {cx - 20:.1f} {top + span * 0.15:.1f} Z", 0.7)
        if pose.sack_behind:
            drawing = tail + bundle + ears + body_g + face + feet
        else:
            drawing = tail + ears + body_g + face + feet + bundle

    squash = (
        f'<g transform="translate({cx:.2f},{fy:.2f}) scale({pose.body_sx:.3f},{pose.body_sy:.3f}) '
        f'translate({-cx:.2f},{-fy:.2f}) translate(0,{pose.lift:.2f}) rotate({pose.body_rot + pose.lean:.2f} {cx:.2f} {fy - 36:.2f})">'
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
