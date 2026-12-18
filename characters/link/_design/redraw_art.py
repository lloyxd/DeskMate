"""Redraw Link as a cel-shaded chibi hero.

Writes the vector sources build_sheets.py composes:
  preview_front.html, preview_views.html, poses_art.html

Then run build_sheets.py to refresh the rig and both PNGs.
"""
from __future__ import annotations

from pathlib import Path

DESIGN = Path(__file__).resolve().parent

LINE = "#2A1F18"
CAP = "#2E8B47"
CAP_D = "#1E6633"
CAP_L = "#52B86B"
HAIR = "#F4C84A"
HAIR_D = "#D69F2A"
HAIR_L = "#FFE68A"
CREAM = "#F3EDE0"
CREAM_D = "#E4D8C4"
BELT = "#6B4226"
BELT_L = "#8A5A38"
GOLD = "#E8B931"
GOLD_D = "#C49620"
BOOT = "#5A341D"
BOOT_L = "#7A4E30"
BOOT_D = "#3E2414"
SKIN = "#F6C9A0"
SKIN_D = "#E8A87C"
EAR_IN = "#F0B090"
ROSE = "#D47870"
ROSE_D = "#C46058"
BLUE = "#2C6EC4"
SILVER = "#D7DCE3"
SW = 6.4

DEFS = """
<radialGradient id="iris" cx="34%" cy="32%" r="68%">
  <stop offset="0%" stop-color="#EAF7FF"/>
  <stop offset="22%" stop-color="#7EC4F8"/>
  <stop offset="58%" stop-color="#2B6FCB"/>
  <stop offset="100%" stop-color="#14357A"/>
</radialGradient>
<radialGradient id="blush" cx="50%" cy="50%" r="50%">
  <stop offset="0%" stop-color="#F4A090" stop-opacity="0.72"/>
  <stop offset="70%" stop-color="#F4A090" stop-opacity="0.28"/>
  <stop offset="100%" stop-color="#F4A090" stop-opacity="0"/>
</radialGradient>
"""


def P(fill: str, d: str, sw: float = SW) -> str:
    return (
        f'<path fill="{fill}" stroke="{LINE}" stroke-width="{sw}" '
        f'stroke-linejoin="round" stroke-linecap="round" paint-order="stroke fill" d="{d}"/>'
    )


def S(fill: str, d: str, opacity: float | None = None) -> str:
    op = "" if opacity is None else f' opacity="{opacity}"'
    return f'<path fill="{fill}" stroke="none"{op} d="{d}"/>'


def eye(cx: float, cy: float, s: float = 1.0, gaze: float = 0.0) -> str:
    """Tall anime eye. Thick upper lash, no black lower outline. Iris ~75% of the height."""

    def xy(x: float, y: float) -> str:
        return f"{cx + x * s:.1f} {cy + y * s:.1f}"

    g = gaze
    sclera = (
        f"M {xy(-15, -1)} C {xy(-22, -22)} {xy(-8, -35)} {xy(1, -35)} "
        f"C {xy(14, -35)} {xy(22, -18)} {xy(19, 2)} "
        f"C {xy(16, 18)} {xy(8, 31)} {xy(0, 31)} "
        f"C {xy(-12, 31)} {xy(-16, 16)} {xy(-15, -1)} Z"
    )
    lash = (
        f"M {xy(-20, 6)} C {xy(-25, -20)} {xy(-10, -40)} {xy(2, -40)} "
        f"C {xy(16, -40)} {xy(26, -16)} {xy(21, 8)}"
    )
    lower = f"M {xy(-12, 22)} C {xy(-2, 30)} {xy(12, 28)} {xy(17, 16)}"
    # Iris height 48 vs eye height 66 ≈ 73%, plus the lash overlap reads as ~75%.
    iris = f'<ellipse cx="{cx + g * s:.1f}" cy="{cy + 1 * s:.1f}" rx="{14.5 * s:.1f}" ry="{24 * s:.1f}" fill="url(#iris)"/>'
    ring = (
        f'<ellipse cx="{cx + g * s:.1f}" cy="{cy + 1 * s:.1f}" rx="{14.5 * s:.1f}" ry="{24 * s:.1f}" '
        f'fill="none" stroke="#14357A" stroke-width="{1.6 * s:.1f}"/>'
    )
    shade = S(
        "#12356E",
        f"M {xy(-12 + g, -4)} C {xy(-8 + g, -20)} {xy(10 + g, -21)} {xy(13 + g, -5)} "
        f"C {xy(8 + g, -12)} {xy(-6 + g, -12)} {xy(-12 + g, -4)} Z",
        0.42,
    )
    pupil = (
        f'<ellipse cx="{cx + (g + 0.6) * s:.1f}" cy="{cy + 4 * s:.1f}" rx="{6.4 * s:.1f}" ry="{11.2 * s:.1f}" '
        f'fill="#140E0C"/>'
    )
    hi = (
        f'<ellipse cx="{cx + (g - 8) * s:.1f}" cy="{cy - 14 * s:.1f}" rx="{5.2 * s:.1f}" ry="{4.2 * s:.1f}" fill="#FFFFFF"/>'
    )
    spark = (
        f'<ellipse cx="{cx + (g + 8) * s:.1f}" cy="{cy + 12 * s:.1f}" rx="{2.3 * s:.1f}" ry="{2.0 * s:.1f}" fill="#FFFFFF"/>'
    )
    return (
        f'<g fill="none" stroke="none">'
        f'<path fill="#FFFEFB" d="{sclera}"/>'
        f"{iris}{shade}{ring}{pupil}{hi}{spark}"
        f'<path fill="none" stroke="{LINE}" stroke-width="{7.2 * s:.1f}" stroke-linecap="round" d="{lash}"/>'
        f'<path fill="none" stroke="#E7B898" stroke-width="{2.1 * s:.1f}" stroke-linecap="round" d="{lower}"/>'
        f"</g>"
    )


def brows(lift: float = 0.0, s: float = 1.0, y: float = 292.0) -> str:
    y -= lift
    sw = 4.3 * s
    left = f"M {198 - 18 * s:.1f} {y + 2:.1f} Q {198:.1f} {y - 14 * s:.1f} {198 + 18 * s:.1f} {y + 1:.1f}"
    right = f"M {294 - 18 * s:.1f} {y + 1:.1f} Q {294:.1f} {y - 14 * s:.1f} {294 + 18 * s:.1f} {y + 2:.1f}"
    return (
        f'<path fill="none" stroke="#C4922A" stroke-width="{sw:.1f}" stroke-linecap="round" d="{left}"/>'
        f'<path fill="none" stroke="#C4922A" stroke-width="{sw:.1f}" stroke-linecap="round" d="{right}"/>'
    )


def smile(cx: float = 246, cy: float = 400, s: float = 1.0) -> str:
    return (
        f'<path fill="none" stroke="{ROSE}" stroke-width="{3.6 * s:.1f}" stroke-linecap="round" '
        f'd="M {cx - 13 * s:.1f} {cy:.1f} Q {cx:.1f} {cy + 11 * s:.1f} {cx + 13 * s:.1f} {cy:.1f}"/>'
    )


def dsmile(cx: float = 246, cy: float = 402, s: float = 1.0) -> str:
    return (
        f'<path fill="#E78980" stroke="{ROSE_D}" stroke-width="2.4" stroke-linejoin="round" '
        f'd="M {cx - 15 * s:.1f} {cy:.1f} Q {cx:.1f} {cy + 16 * s:.1f} {cx + 15 * s:.1f} {cy:.1f} '
        f'Q {cx:.1f} {cy + 7 * s:.1f} {cx - 15 * s:.1f} {cy:.1f} Z"/>'
    )


def omouth(cx: float = 246, cy: float = 404, s: float = 1.0) -> str:
    return (
        f'<ellipse cx="{cx}" cy="{cy + 2 * s:.1f}" rx="{6.5 * s:.1f}" ry="{7.4 * s:.1f}" '
        f'fill="#5C3038" stroke="{LINE}" stroke-width="2.4"/>'
        f'<ellipse cx="{cx - 1.8 * s:.1f}" cy="{cy - 0.5 * s:.1f}" rx="{2.1 * s:.1f}" ry="{1.8 * s:.1f}" '
        f'fill="#F6C9A0" opacity="0.35" stroke="none"/>'
    )


def eye_joy(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f'<path fill="none" stroke="{LINE}" stroke-width="{5.6 * s:.1f}" stroke-linecap="round" '
        f'd="M {cx - 16 * s:.1f} {cy + 5 * s:.1f} Q {cx:.1f} {cy - 14 * s:.1f} {cx + 16 * s:.1f} {cy + 5 * s:.1f}"/>'
    )


def eye_sleep(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f'<path fill="none" stroke="{LINE}" stroke-width="{5.0 * s:.1f}" stroke-linecap="round" '
        f'd="M {cx - 14 * s:.1f} {cy - 3 * s:.1f} Q {cx:.1f} {cy + 11 * s:.1f} {cx + 14 * s:.1f} {cy - 3 * s:.1f}"/>'
    )


def blush(cx: float, cy: float, rx: float = 18, ry: float = 10) -> str:
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#blush)" stroke="none"/>'


def nose(cx: float = 246, cy: float = 378) -> str:
    return f'<ellipse cx="{cx}" cy="{cy}" rx="3.4" ry="2.5" fill="#E4A888" stroke="none"/>'


def ear(base_x: float, base_y: float, tip_x: float, tip_y: float) -> str:
    mx = (base_x + tip_x) / 2
    my = (base_y + tip_y) / 2
    d = (
        f"M {base_x:.1f} {base_y - 30:.1f} "
        f"C {mx - (tip_x - base_x) * 0.08:.1f} {base_y - 46:.1f}, {tip_x + (tip_x - base_x) * 0.02:.1f} {tip_y - 8:.1f}, {tip_x:.1f} {tip_y:.1f} "
        f"C {tip_x - (tip_x - base_x) * 0.12:.1f} {tip_y + 16:.1f}, {mx:.1f} {base_y + 36:.1f}, {base_x:.1f} {base_y + 28:.1f} "
        f"C {base_x + (tip_x - base_x) * 0.08:.1f} {base_y + 4:.1f}, {base_x + 4:.1f} {base_y - 12:.1f}, {base_x:.1f} {base_y - 30:.1f} Z"
    )
    inner = (
        f"M {base_x + (tip_x - base_x) * 0.22:.1f} {base_y - 8:.1f} "
        f"C {mx:.1f} {my - 8:.1f}, {tip_x - (tip_x - base_x) * 0.28:.1f} {tip_y + 6:.1f}, {base_x + (tip_x - base_x) * 0.35:.1f} {base_y + 12:.1f} "
        f"C {base_x + (tip_x - base_x) * 0.16:.1f} {base_y + 4:.1f}, {base_x + (tip_x - base_x) * 0.14:.1f} {base_y - 2:.1f}, "
        f"{base_x + (tip_x - base_x) * 0.22:.1f} {base_y - 8:.1f} Z"
    )
    return P(SKIN, d, 5.4) + S(EAR_IN, inner)


def star(cx: float, cy: float, r: float = 13) -> str:
    a = r * 0.22
    return (
        f'<path fill="{GOLD}" stroke="{GOLD_D}" stroke-width="1.6" stroke-linejoin="round" '
        f'd="M {cx:.1f} {cy - r:.1f} L {cx + a:.1f} {cy - a:.1f} L {cx + r:.1f} {cy:.1f} L {cx + a:.1f} {cy + a:.1f} '
        f'L {cx:.1f} {cy + r:.1f} L {cx - a:.1f} {cy + a:.1f} L {cx - r:.1f} {cy:.1f} L {cx - a:.1f} {cy - a:.1f} Z"/>'
    )


def shadow_feet(cx: float = 246, y: float = 894) -> str:
    return f'<ellipse cx="{cx}" cy="{y}" rx="78" ry="8" fill="{LINE}" opacity="0.07" stroke="none"/>'


def hilt(x: float, y: float, rot: float) -> str:
    return f'''<g transform="rotate({rot} {x} {y})">
      <rect x="{x - 7}" y="{y}" width="14" height="54" rx="4" fill="{BOOT}" stroke="{LINE}" stroke-width="4" paint-order="stroke fill"/>
      <rect x="{x - 20}" y="{y - 8}" width="40" height="12" rx="3" fill="{GOLD}" stroke="{LINE}" stroke-width="4" paint-order="stroke fill"/>
      <circle cx="{x}" cy="{y - 16}" r="7.5" fill="{GOLD_D}" stroke="{LINE}" stroke-width="4"/>
    </g>'''


def face_shape() -> str:
    return (
        "M 246 250 "
        "C 320 254, 362 300, 360 348 "
        "C 358 392, 322 424, 246 434 "
        "C 170 424, 130 392, 132 348 "
        "C 130 300, 172 254, 246 250 Z"
    )


def bangs() -> str:
    """One continuous fringe from temple to temple, plus tapered sideburns."""
    return (
        "M 148 392 "
        "C 132 350, 118 308, 132 262 "
        "C 148 228, 190 214, 246 212 "
        "C 308 214, 352 230, 366 262 "
        "C 380 304, 372 352, 354 394 "
        "C 336 366, 338 318, 326 292 "
        "C 300 308, 270 302, 246 294 "
        "C 214 284, 188 296, 172 324 "
        "C 160 352, 156 374, 148 392 Z"
    )


def cap_dome() -> str:
    return (
        "M 154 268 "
        "C 150 198, 186 140, 246 132 "
        "C 306 140, 342 198, 338 268 "
        "C 304 236, 270 222, 246 224 "
        "C 214 222, 184 238, 154 268 Z"
    )


def cap_rim() -> str:
    return (
        "M 146 258 "
        "C 178 286, 214 298, 246 298 "
        "C 282 298, 320 284, 348 256 "
        "C 316 274, 278 284, 246 282 "
        "C 208 284, 174 274, 146 258 Z"
    )


def tail_back() -> str:
    return (
        "M 292 176 "
        "C 360 132, 424 176, 398 252 "
        "C 382 304, 342 332, 322 304 "
        "C 356 286, 372 236, 348 190 "
        "C 328 164, 306 168, 292 176 Z"
    )


def tail_up() -> str:
    return (
        "M 300 168 "
        "C 348 70, 430 88, 392 176 "
        "C 370 230, 328 214, 314 176 "
        "C 308 150, 304 156, 300 168 Z"
    )


def tail_droop() -> str:
    return (
        "M 304 188 "
        "C 360 170, 392 210, 370 268 "
        "C 356 304, 328 312, 318 286 "
        "C 340 268, 352 230, 332 202 "
        "C 318 188, 308 186, 304 188 Z"
    )


def crown_hair() -> str:
    return (
        "M 138 292 "
        "C 142 214, 180 164, 246 156 "
        "C 312 164, 354 214, 356 292 "
        "C 328 262, 280 246, 246 248 "
        "C 204 246, 166 264, 138 292 Z"
    )


def features(expr: str) -> str:
    if expr == "joy":
        eyes = eye_joy(198, 338) + eye_joy(294, 338)
        mouth = dsmile(246, 402)
        extra_blush = blush(168, 368, 20, 11) + blush(324, 368, 20, 11)
        return (
            f'<g id="eyes-happy">{brows(lift=2)}{eyes}</g>'
            f"{extra_blush}{nose()}<g id=\"mouth-smile\">{mouth}</g>"
        )
    if expr == "sleep":
        eyes = eye_sleep(198, 344) + eye_sleep(294, 344)
        return (
            f'<g id="eyes-happy">{eyes}</g>'
            f"{blush(170, 372)}{blush(322, 372)}{nose(246, 380)}"
            f'<g id="mouth-smile">{smile(246, 404, 0.85)}</g>'
        )
    if expr == "wow":
        eyes = eye(198, 334, 1.1, 0) + eye(294, 334, 1.1, 0)
        return (
            f'<g id="eyes-happy">{brows(lift=14, s=1.05)}{eyes}</g>'
            f"{blush(166, 372)}{blush(326, 372)}{nose(246, 384)}"
            f'<g id="mouth-smile">{omouth(246, 406, 1)}</g>'
        )
    eyes = eye(198, 336) + eye(294, 336)
    return (
        f'<g id="eyes-happy">{brows()}{eyes}</g>'
        f"{blush(168, 370)}{blush(324, 370)}{nose()}"
        f'<g id="mouth-smile">{smile()}</g>'
    )


def front_head(expr: str = "soft", tail: str = "back", cap_tilt: float = 0) -> str:
    tails = {"back": tail_back, "up": tail_up, "droop": tail_droop}
    cap = P(CAP, cap_dome()) + S(CAP_L, "M 176 210 C 210 176, 250 168, 286 184 C 248 178, 210 190, 184 220 Z") + P(CAP_D, cap_rim(), 5.2) + S(CAP_L, "M 168 252 C 200 270, 236 276, 268 270 C 230 274, 196 268, 172 256 Z")
    if cap_tilt:
        cap = f'<g transform="rotate({cap_tilt} 246 230)">{cap}</g>'
    return f'''
    {P(CAP, tails[tail]())}
    {S(CAP_D, "M 330 190 C 370 210, 378 260, 346 286 C 368 250, 360 210, 330 190 Z")}
    {ear(156, 324, 102, 336)}
    {ear(336, 324, 390, 336)}
    {P(HAIR, crown_hair())}
    {cap}
    {P(SKIN, face_shape())}
    {S("#E8B090", "M 214 418 C 230 428, 262 428, 278 418 C 262 424, 230 424, 214 418 Z", 0.9)}
    {P(HAIR, bangs())}
    {S(HAIR_L, "M 196 246 C 230 232, 286 238, 318 258 C 280 246, 230 244, 200 258 Z")}
    {S(HAIR_D, "M 154 330 C 142 360, 148 388, 162 392 C 156 366, 158 342, 168 318 Z", 0.9)}
    {S(HAIR_D, "M 338 328 C 350 358, 346 390, 332 394 C 340 366, 338 342, 326 316 Z", 0.9)}
    {features(expr)}
    '''


def tunic_front(hem: str = "down") -> str:
    if hem == "up":
        outline = (
            "M 170 422 "
            "C 156 455, 152 490, 164 530 "
            "C 176 555, 186 568, 184 582 "
            "C 168 600, 150 612, 142 606 "
            "C 175 632, 246 648, 350 606 "
            "C 342 612, 324 600, 308 582 "
            "C 306 568, 316 555, 328 530 "
            "C 340 490, 336 455, 322 422 "
            "L 286 464 L 246 512 L 206 464 Z"
        )
    else:
        outline = (
            "M 170 422 "
            "C 156 455, 152 490, 164 530 "
            "C 176 560, 186 575, 184 592 "
            "C 170 628, 148 652, 138 674 "
            "C 190 696, 246 704, 354 674 "
            "C 344 652, 322 628, 308 592 "
            "C 306 575, 316 560, 328 530 "
            "C 340 490, 336 455, 322 422 "
            "L 286 464 L 246 512 L 206 464 Z"
        )
    return (
        S(CREAM, "M 198 430 L 246 518 L 294 430 L 270 418 L 246 446 L 222 418 Z")
        + S(CREAM_D, "M 214 436 L 246 500 L 236 470 L 220 442 Z", 0.7)
        + P(CAP, outline)
        + S(CAP_D, "M 286 470 C 324 510, 334 570, 318 630 C 334 575, 322 500, 286 470 Z")
        + S(CAP_L, "M 186 456 C 206 500, 198 560, 184 612 C 198 548, 204 490, 186 456 Z", 0.9)
        + S(CAP_D, "M 214 560 C 210 600, 204 640, 192 674", None).replace(
            'fill="#1E6633" stroke="none"',
            'fill="none" stroke="#1E6633" stroke-width="3" opacity="0.55"',
        )
    )


def belt_front() -> str:
    strap = (
        "M 192 556 "
        "L 300 556 "
        "C 306 572, 304 592, 298 604 "
        "L 194 604 "
        "C 186 592, 186 572, 192 556 Z"
    )
    return (
        f'<path fill="none" stroke="{BELT}" stroke-width="16" stroke-linecap="round" d="M 198 448 L 292 568"/>'
        f'<path fill="none" stroke="{BELT_L}" stroke-width="5" stroke-linecap="round" d="M 204 454 L 286 562"/>'
        + P(BELT, strap, 5.2)
        + S(BELT_L, "M 198 562 L 294 562 L 292 572 L 200 572 Z")
        + f'<rect x="224" y="548" width="44" height="66" rx="5" fill="{GOLD}" stroke="{LINE}" stroke-width="5" paint-order="stroke fill"/>'
        + f'<rect x="233" y="558" width="26" height="46" rx="3" fill="{GOLD_D}" stroke="none"/>'
    )


def arm(side: str, kind: str) -> str:
    """side: 'L' or 'R'. kind: rest, flail, up, cheer."""
    flip = 1 if side == "R" else -1

    def x(v: float) -> float:
        return 246 + flip * v

    if kind == "flail":
        sleeve = (
            f"M {x(76):.0f} 418 C {x(140):.0f} 388, {x(168):.0f} 410, {x(150):.0f} 458 "
            f"C {x(124):.0f} 442, {x(98):.0f} 436, {x(76):.0f} 448 Z"
        )
        cream = (
            f"M {x(146):.0f} 448 C {x(188):.0f} 430, {x(196):.0f} 478, {x(168):.0f} 520 "
            f"L {x(138):.0f} 508 C {x(156):.0f} 478, {x(150):.0f} 450, {x(118):.0f} 456 Z"
        )
        cuff = (
            f"M {x(184):.0f} 496 C {x(198):.0f} 516, {x(172):.0f} 538, {x(142):.0f} 524 "
            f"L {x(148):.0f} 506 C {x(164):.0f} 514, {x(180):.0f} 506, {x(184):.0f} 496 Z"
        )
        hand = (
            f"M {x(176):.0f} 512 C {x(206):.0f} 518, {x(210):.0f} 556, {x(180):.0f} 574 "
            f"C {x(154):.0f} 588, {x(128):.0f} 566, {x(138):.0f} 536 "
            f"C {x(146):.0f} 520, {x(160):.0f} 512, {x(176):.0f} 512 Z"
        )
    elif kind == "up":
        sleeve = (
            f"M {x(76):.0f} 424 C {x(118):.0f} 392, {x(142):.0f} 408, {x(132):.0f} 448 "
            f"C {x(112):.0f} 436, {x(92):.0f} 440, {x(76):.0f} 448 Z"
        )
        cream = (
            f"M {x(128):.0f} 430 C {x(156):.0f} 400, {x(178):.0f} 412, {x(170):.0f} 456 "
            f"L {x(142):.0f} 468 C {x(148):.0f} 440, {x(136):.0f} 424, {x(112):.0f} 438 Z"
        )
        cuff = (
            f"M {x(168):.0f} 430 C {x(184):.0f} 418, {x(176):.0f} 448, {x(150):.0f} 460 "
            f"L {x(142):.0f} 446 C {x(158):.0f} 440, {x(166):.0f} 436, {x(168):.0f} 430 Z"
        )
        hand = (
            f"M {x(176):.0f} 424 C {x(198):.0f} 410, {x(206):.0f} 436, {x(188):.0f} 458 "
            f"C {x(170):.0f} 472, {x(148):.0f} 456, {x(156):.0f} 434 Z"
        )
    elif kind == "cheer":
        sleeve = (
            f"M {x(74):.0f} 418 C {x(108):.0f} 372, {x(132):.0f} 386, {x(124):.0f} 430 "
            f"C {x(104):.0f} 418, {x(86):.0f} 424, {x(74):.0f} 440 Z"
        )
        cream = (
            f"M {x(120):.0f} 400 C {x(148):.0f} 352, {x(170):.0f} 360, {x(158):.0f} 412 "
            f"L {x(132):.0f} 428 C {x(140):.0f} 392, {x(126):.0f} 376, {x(104):.0f} 404 Z"
        )
        cuff = (
            f"M {x(162):.0f} 366 C {x(178):.0f} 352, {x(170):.0f} 384, {x(144):.0f} 398 "
            f"L {x(136):.0f} 384 C {x(152):.0f} 376, {x(160):.0f} 372, {x(162):.0f} 366 Z"
        )
        hand = (
            f"M {x(174):.0f} 352 C {x(196):.0f} 338, {x(204):.0f} 364, {x(186):.0f} 386 "
            f"C {x(168):.0f} 400, {x(146):.0f} 384, {x(154):.0f} 362 Z"
        )
    else:
        sleeve = (
            f"M {x(78):.0f} 436 C {x(118):.0f} 448, {x(136):.0f} 486, {x(124):.0f} 522 "
            f"C {x(104):.0f} 508, {x(84):.0f} 494, {x(74):.0f} 466 Z"
        )
        cream = (
            f"M {x(122):.0f} 514 C {x(146):.0f} 548, {x(142):.0f} 598, {x(118):.0f} 624 "
            f"L {x(92):.0f} 610 C {x(108):.0f} 575, {x(104):.0f} 538, {x(90):.0f} 518 Z"
        )
        cuff = (
            f"M {x(140):.0f} 596 C {x(148):.0f} 618, {x(124):.0f} 636, {x(96):.0f} 624 "
            f"L {x(100):.0f} 606 C {x(118):.0f} 612, {x(132):.0f} 604, {x(140):.0f} 596 Z"
        )
        hand = (
            f"M {x(132):.0f} 620 C {x(156):.0f} 632, {x(158):.0f} 666, {x(134):.0f} 684 "
            f"C {x(112):.0f} 698, {x(86):.0f} 680, {x(92):.0f} 654 "
            f"C {x(98):.0f} 636, {x(114):.0f} 624, {x(132):.0f} 620 Z"
        )
    thumb = ""
    return P(CAP, sleeve) + P(CREAM, cream) + S(CREAM_D, cream, 0.0) + P(BELT, cuff, 5) + S(BELT_L, cuff, 0) + P(SKIN, hand) + thumb


def legs(kind: str) -> str:
    if kind == "hang":
        left = "M 196 660 C 184 710, 188 770, 200 820 L 236 816 C 230 760, 228 710, 226 662 Z"
        right = "M 256 662 C 254 710, 252 760, 256 816 L 292 820 C 304 770, 308 710, 296 660 Z"
        return P(CREAM, left) + S(CREAM_D, "M 214 700 C 208 750, 210 800, 218 830 L 208 828 C 200 780, 204 730, 214 690 Z") + P(CREAM, right)
    if kind == "kick":
        # Bent, kicked legs — same thickness as the standing pair, never noodles.
        left = "M 168 636 C 118 690, 96 760, 124 824 L 196 812 C 176 755, 190 700, 220 648 Z"
        right = "M 268 632 C 324 676, 368 736, 348 808 L 286 820 C 304 756, 286 700, 252 648 Z"
        return (
            P(CREAM, left)
            + S(CREAM_D, "M 140 740 C 124 780, 132 820, 160 824 C 146 790, 142 760, 156 730 Z")
            + P(CREAM, right)
            + S(CREAM_D, "M 330 720 C 352 760, 346 800, 318 816 C 336 780, 332 745, 314 716 Z")
        )
    if kind == "hop":
        left = "M 176 650 C 164 705, 170 765, 184 824 L 230 818 C 226 755, 220 700, 216 652 Z"
        # raised thigh + shin
        right = "M 262 648 C 300 630, 336 648, 328 692 C 318 734, 300 770, 286 792 L 258 776 C 276 748, 286 710, 270 688 C 258 676, 250 660, 262 648 Z"
        return P(CREAM, left) + S(CREAM_D, "M 196 700 C 190 760, 194 810, 208 834 L 198 830 C 188 780, 190 730, 198 692 Z") + P(CREAM, right)
    left = "M 174 652 C 160 705, 166 760, 180 812 L 230 806 C 234 750, 226 695, 220 654 Z"
    right = "M 272 654 C 266 695, 258 750, 262 806 L 312 812 C 326 760, 332 705, 318 652 Z"
    return (
        P(CREAM, left)
        + S(CREAM_D, "M 196 690 C 188 740, 192 790, 204 820 L 192 818 C 184 770, 186 720, 196 680 Z")
        + P(CREAM, right)
        + S(CREAM_D, "M 292 690 C 300 740, 296 790, 284 820 L 296 818 C 304 770, 302 720, 292 680 Z")
    )


def boot(side: str, kind: str = "stand") -> str:
    if kind == "kick" and side == "L":
        body = "M 96 790 C 78 822, 96 868, 140 886 C 184 902, 228 884, 232 856 C 236 832, 200 812, 176 800 L 168 778 C 140 762, 112 766, 96 790 Z"
        cuff = "M 150 776 C 176 764, 210 778, 214 798 C 188 806, 160 800, 146 786 Z"
        sole = "M 92 858 C 130 886, 200 890, 232 858 C 190 876, 130 876, 96 852 Z"
    elif kind == "kick" and side == "R":
        body = "M 300 748 C 336 732, 392 752, 398 792 C 404 832, 360 868, 312 864 C 276 860, 268 824, 286 800 L 294 770 C 290 754, 292 750, 300 748 Z"
        cuff = "M 304 752 C 336 738, 366 754, 362 774 C 338 782, 312 774, 300 762 Z"
        sole = "M 286 848 C 324 868, 384 860, 398 832 C 360 852, 316 852, 286 836 Z"
    elif kind == "hop" and side == "R":
        body = "M 300 742 C 328 734, 362 752, 358 786 C 354 812, 326 824, 300 812 C 286 804, 284 782, 296 764 Z"
        cuff = "M 304 746 C 326 738, 346 750, 344 764 C 326 768, 310 762, 304 754 Z"
        sole = "M 308 804 C 330 816, 354 810, 358 794 C 340 804, 318 804, 308 796 Z"
    elif side == "L":
        body = "M 156 786 C 140 808, 146 852, 168 878 C 190 898, 224 902, 238 882 C 246 868, 232 842, 216 824 L 204 794 C 188 772, 168 772, 156 786 Z"
        cuff = "M 176 778 C 198 766, 224 778, 230 796 C 210 804, 188 800, 174 788 Z"
        sole = "M 148 868 C 176 890, 220 892, 240 872 C 214 884, 172 884, 150 864 Z"
    else:
        body = "M 336 786 C 352 808, 346 852, 324 878 C 302 898, 268 902, 254 882 C 246 868, 260 842, 276 824 L 288 794 C 304 772, 324 772, 336 786 Z"
        cuff = "M 316 778 C 294 766, 268 778, 262 796 C 282 804, 304 800, 318 788 Z"
        sole = "M 344 868 C 316 890, 272 892, 252 872 C 278 884, 320 884, 342 864 Z"
    lining = S(CREAM, cuff)
    return P(BOOT, body) + S(BOOT_L, cuff) + lining + S(BOOT_D, sole)


def front_body(arms: str = "rest", legs_k: str = "stand", hem: str = "down", grounded: bool = True) -> str:
    boot_kind = {"stand": "stand", "hang": "stand", "kick": "kick", "hop": "hop"}[legs_k]
    ground = shadow_feet() if grounded and legs_k == "stand" else ""
    return f'''
    <g id="body-front">
      {ground}
      {legs(legs_k)}
      {boot("L", boot_kind)}
      {boot("R", "hop" if legs_k == "hop" else boot_kind)}
      {tunic_front(hem)}
      {arm("L", arms)}
      {arm("R", arms)}
      {belt_front()}
    </g>
    '''


def link_front(expr: str = "soft", arms: str = "rest", legs_k: str = "stand", hem: str = "down", tail: str = "back", grounded: bool = True, cap_tilt: float = 0) -> str:
    return f'''
    {front_body(arms, legs_k, hem, grounded)}
    <g id="head-front">
      {front_head(expr, tail, cap_tilt)}
    </g>
    '''


# ---------------------------------------------------------------------------
# Side / walk share one profile construction.
# Facing screen-right. Back is to the left.
# ---------------------------------------------------------------------------

def profile_head(tail: str = "back") -> str:
    if tail == "stream":
        # Solid point streaming backward. One lobe, no loop hole.
        tail_d = (
            "M 200 192 "
            "C 140 168, 60 176, 22 208 "
            "C 4 228, 16 250, 58 252 "
            "C 112 254, 168 232, 204 206 "
            "C 200 198, 200 194, 200 192 Z"
        )
    else:
        tail_d = (
            "M 202 190 "
            "C 146 166, 72 174, 40 204 "
            "C 22 222, 32 246, 72 250 "
            "C 120 254, 172 232, 206 206 "
            "C 202 198, 202 192, 202 190 Z"
        )
    skin = (
        "M 186 292 "
        "C 176 220, 214 156, 286 148 "
        "C 338 142, 378 176, 386 230 "
        "C 392 252, 382 264, 370 270 "
        "C 388 284, 380 300, 360 306 "
        "C 372 342, 352 392, 304 416 "
        "C 256 432, 208 412, 186 360 "
        "C 172 328, 176 308, 186 292 Z"
    )
    cap = (
        "M 196 250 "
        "C 188 190, 240 142, 312 150 "
        "C 358 156, 390 196, 378 242 "
        "C 340 214, 286 204, 236 214 "
        "C 214 220, 200 234, 196 250 Z"
    )
    rim = (
        "M 214 198 "
        "C 262 220, 318 224, 370 206 "
        "C 328 216, 268 218, 222 202 Z"
    )
    hair_back = (
        "M 176 240 "
        "C 162 190, 210 152, 270 156 "
        "C 230 188, 214 240, 220 320 "
        "C 200 360, 178 392, 198 408 "
        "C 214 376, 224 320, 214 260 Z"
    )
    fringe = (
        "M 236 160 "
        "C 310 142, 378 168, 404 214 "
        "C 414 248, 392 274, 348 270 "
        "C 300 284, 258 266, 236 248 "
        "C 214 228, 210 188, 236 160 Z"
    )
    sideburn = (
        "M 214 236 "
        "C 188 258, 176 310, 188 366 "
        "C 204 388, 224 370, 218 328 "
        "C 214 286, 230 256, 214 236 Z"
    )
    return (
        P(CAP, tail_d)
        + ear(198, 300, 142, 292)
        + P(HAIR, hair_back)
        + P(SKIN, skin)
        + P(CAP, cap)
        + S(CAP_L, "M 230 176 C 270 156, 320 160, 348 184 C 310 166, 260 168, 236 188 Z")
        + P(CAP_D, rim, 5)
        + P(HAIR, fringe)
        + P(HAIR, sideburn)
        + S(HAIR_L, "M 300 176 C 334 168, 362 184, 370 206 C 340 190, 314 186, 300 198 Z")
        + eye(318, 292, 0.92, 1.5)
        + f'<path fill="none" stroke="#C4922A" stroke-width="4" stroke-linecap="round" d="M 292 258 Q 318 246, 346 262"/>'
        + blush(300, 336, 16, 9)
        + nose(356, 318)
        + smile(338, 360, 0.9)
        + S("#E8B090", "M 286 404 C 310 414, 336 410, 348 398 C 326 408, 304 408, 286 400 Z", 0.85)
    )


def profile_body(walking: bool) -> str:
    torso = (
        "M 214 424 "
        "C 198 470, 196 520, 210 568 "
        "C 204 600, 196 640, 208 678 "
        "C 250 696, 312 690, 330 666 "
        "C 340 628, 334 590, 324 558 "
        "C 336 515, 338 470, 320 428 "
        "C 280 448, 240 446, 214 424 Z"
    )
    # Belt stays inside the torso profile. The buckle sits on the belt, not past the belly.
    belt = "M 222 558 L 300 558 L 298 598 L 220 598 Z"
    buckle = f'<rect x="258" y="550" width="34" height="56" rx="4" fill="{GOLD}" stroke="{LINE}" stroke-width="4.5" paint-order="stroke fill"/>'
    buckle_in = f'<rect x="265" y="558" width="20" height="40" rx="2" fill="{GOLD_D}" stroke="none"/>'
    baldric = (
        f'<path fill="none" stroke="{BELT}" stroke-width="14" stroke-linecap="round" d="M 250 446 L 308 560"/>'
        f'<path fill="none" stroke="{BELT_L}" stroke-width="4.5" stroke-linecap="round" d="M 254 452 L 302 548"/>'
    )
    if walking:
        far_leg = "M 188 652 C 150 710, 132 770, 158 824 L 214 812 C 196 760, 206 710, 230 654 Z"
        near_leg = "M 236 648 C 290 700, 328 760, 318 836 L 258 828 C 272 760, 250 705, 226 652 Z"
        far_boot = "M 126 688 C 108 724, 132 786, 176 818 C 210 840, 236 816, 214 778 L 190 730 C 172 706, 146 694, 126 688 Z"
        near_boot = "M 250 792 C 276 774, 368 778, 386 822 C 396 858, 348 888, 286 882 L 236 872 C 220 840, 232 808, 250 792 Z"
        far_cuff = "M 156 758 C 176 748, 196 760, 192 774 C 176 780, 158 772, 150 764 Z"
        near_cuff = "M 262 796 C 300 784, 334 796, 330 812 C 306 818, 274 810, 260 800 Z"
        back_arm = (
            P(CAP, "M 230 450 C 196 470, 168 512, 176 548 C 196 536, 214 510, 220 478 Z")
            + P(CREAM, "M 176 540 C 156 575, 164 620, 190 632 L 214 616 C 200 590, 196 560, 206 540 Z")
            + P(BELT, "M 168 610 C 160 630, 184 646, 214 634 L 208 616 C 190 622, 174 616, 168 610 Z", 5)
            + P(SKIN, "M 176 632 C 158 646, 162 678, 188 684 C 206 678, 208 652, 196 638 Z")
        )
        fore_arm = (
            P(CAP, "M 286 448 C 324 436, 358 462, 348 500 C 326 488, 300 478, 286 468 Z")
            + P(CREAM, "M 342 494 C 372 520, 366 572, 338 596 L 316 578 C 334 556, 336 522, 318 500 Z")
            + P(BELT, "M 360 560 C 372 580, 348 602, 318 590 L 324 572 C 342 578, 356 570, 360 560 Z", 5)
            + P(SKIN, "M 352 590 C 374 602, 370 636, 342 644 C 322 638, 320 612, 334 598 Z")
        )
        ground = shadow_feet(300, 894)
        legs_svg = P(CREAM_D, far_leg) + P(BOOT, far_boot) + S(BOOT_L, far_cuff) + P(CREAM, near_leg) + P(BOOT, near_boot) + S(BOOT_L, near_cuff) + S(BOOT_D, "M 250 860 C 290 878, 350 876, 372 850 C 340 866, 290 868, 254 854 Z")
        arms = back_arm + fore_arm
    else:
        far_leg = "M 200 656 C 176 720, 180 785, 204 832 L 248 824 C 236 770, 232 715, 236 658 Z"
        near_leg = "M 228 652 C 252 720, 248 790, 236 836 L 286 828 C 300 770, 286 715, 264 654 Z"
        far_boot = "M 188 800 C 176 830, 190 868, 230 876 C 256 880, 262 850, 242 830 L 236 808 C 214 792, 196 792, 188 800 Z"
        near_boot = "M 228 796 C 246 778, 330 784, 342 820 C 350 852, 308 878, 258 872 L 220 864 C 210 834, 214 808, 228 796 Z"
        ground = shadow_feet(270, 894)
        legs_svg = (
            P(CREAM_D, far_leg)
            + P(BOOT, far_boot)
            + P(CREAM, near_leg)
            + S(CREAM_D, "M 250 700 C 258 750, 254 800, 246 834 L 258 830 C 264 780, 262 730, 254 692 Z")
            + P(BOOT, near_boot)
            + S(BOOT_L, "M 236 792 C 270 778, 312 790, 316 808 C 292 814, 258 808, 236 798 Z")
            + S(CREAM, "M 248 796 C 276 786, 304 796, 302 806 C 280 810, 256 804, 246 798 Z")
            + S(BOOT_D, "M 224 858 C 260 876, 320 874, 342 852 C 310 866, 260 868, 226 854 Z")
        )
        arms = (
            P(CAP, "M 268 440 C 300 454, 318 498, 304 534 C 284 520, 270 492, 262 460 Z")
            + P(CREAM, "M 300 528 C 312 570, 300 618, 270 634 L 250 616 C 272 598, 280 560, 272 534 Z")
            + P(BELT, "M 292 600 C 304 622, 280 642, 248 630 L 256 612 C 274 618, 290 610, 292 600 Z", 5)
            + P(SKIN, "M 262 628 C 248 642, 252 678, 280 686 C 302 680, 304 652, 288 636 Z")
        )
    return (
        ground
        + legs_svg
        + S(CREAM, "M 236 424 L 300 470 L 250 436 Z")
        + P(CAP, torso)
        + S(CAP_D, "M 300 460 C 328 510, 332 580, 318 650 C 330 580, 322 500, 296 456 Z")
        + S(CAP_L, "M 226 450 C 236 510, 228 580, 214 640 C 230 560, 234 490, 226 450 Z", 0.85)
        + arms
        + baldric
        + P(BELT, belt, 5)
        + S(BELT_L, "M 216 558 L 318 558 L 316 568 L 218 568 Z")
        + buckle
        + buckle_in
    )


def view_side() -> str:
    return profile_body(False) + profile_head("back")


def pose_walk() -> str:
    return profile_body(True) + profile_head("stream")


# ---------------------------------------------------------------------------
# Three-quarter, turned toward screen-right.
# ---------------------------------------------------------------------------

def view_threeq() -> str:
    skin = (
        "M 262 248 "
        "C 328 250, 370 292, 374 342 "
        "C 378 390, 342 424, 268 434 "
        "C 198 426, 156 392, 158 342 "
        "C 160 292, 196 252, 262 248 Z"
    )
    bang = (
        "M 168 386 "
        "C 150 340, 142 292, 164 252 "
        "C 196 224, 250 214, 304 220 "
        "C 348 226, 378 258, 384 300 "
        "C 372 356, 352 392, 334 386 "
        "C 340 348, 336 308, 318 286 "
        "C 286 302, 250 294, 220 312 "
        "C 198 334, 184 362, 168 386 Z"
    )
    cap = (
        "M 168 262 "
        "C 164 196, 206 138, 268 132 "
        "C 326 138, 366 196, 360 260 "
        "C 324 230, 286 218, 250 222 "
        "C 214 218, 186 236, 168 262 Z"
    )
    torso = (
        "M 176 422 "
        "C 160 468, 158 515, 176 568 "
        "C 184 600, 178 640, 164 674 "
        "C 214 696, 300 702, 360 670 "
        "C 348 632, 336 592, 328 558 "
        "C 340 515, 336 468, 322 424 "
        "L 300 462 L 268 508 L 214 458 Z"
    )
    left_leg = "M 184 656 C 170 710, 176 768, 190 816 L 236 808 C 240 752, 230 700, 224 656 Z"
    right_leg = "M 268 652 C 286 710, 280 770, 270 820 L 318 812 C 334 760, 332 705, 314 652 Z"
    return f'''
    {P(CAP, "M 150 180 C 96 150, 70 210, 108 268 C 132 304, 176 286, 186 246 C 150 262, 124 230, 140 190 Z")}
    {ear(168, 328, 112, 334)}
    {ear(348, 318, 392, 308)}
    {shadow_feet(262)}
    {P(CREAM, left_leg)}
    {S(CREAM_D, "M 204 700 C 196 750, 200 800, 212 824 L 200 820 C 192 770, 196 720, 204 690 Z")}
    {P(CREAM, right_leg)}
    {boot("L")}
    {boot("R")}
    {S(CREAM, "M 214 428 L 268 516 L 308 430 L 286 418 L 262 444 L 230 418 Z")}
    {P(CAP, torso)}
    {S(CAP_D, "M 300 470 C 334 520, 342 580, 326 650 C 340 575, 328 505, 296 468 Z")}
    {S(CAP_L, "M 190 455 C 208 510, 200 575, 186 640 C 204 555, 210 490, 190 455 Z", 0.9)}
    {arm("L", "rest")}
    {arm("R", "rest")}
    {P(HAIR, "M 150 286 C 156 210, 200 160, 268 154 C 330 160, 368 214, 362 286 C 334 256, 292 244, 250 248 C 210 244, 174 262, 150 286 Z")}
    {P(CAP, cap)}
    {S(CAP_L, "M 190 200 C 230 164, 280 160, 318 184 C 276 168, 226 176, 196 210 Z")}
    {P(CAP_D, "M 160 252 C 196 282, 240 294, 292 286 C 248 294, 196 284, 164 258 Z", 5)}
    {P(SKIN, skin)}
    {S("#E8B090", "M 236 416 C 256 426, 292 424, 308 414 C 286 422, 258 422, 236 414 Z", 0.9)}
    {P(HAIR, bang)}
    {S(HAIR_L, "M 210 242 C 250 226, 310 234, 340 256 C 300 240, 248 238, 214 254 Z")}
    {brows(y=294)}
    {eye(214, 334, 0.84, -1)}
    {eye(308, 338, 1.02, 1)}
    {blush(176, 372, 16, 9)}
    {blush(336, 374, 18, 10)}
    {nose(292, 378)}
    {smile(286, 402, 0.95)}
    <path fill="none" stroke="{BELT}" stroke-width="15" stroke-linecap="round" d="M 196 450 L 300 572"/>
    <path fill="none" stroke="{BELT_L}" stroke-width="4.5" stroke-linecap="round" d="M 202 456 L 292 564"/>
    {P(BELT, "M 196 556 L 312 556 C 316 574, 314 594, 308 604 L 198 604 C 190 592, 190 572, 196 556 Z", 5)}
    <rect x="250" y="548" width="42" height="64" rx="5" fill="{GOLD}" stroke="{LINE}" stroke-width="5" paint-order="stroke fill"/>
    <rect x="258" y="558" width="26" height="44" rx="3" fill="{GOLD_D}" stroke="none"/>
    '''


def shield(cx: float = 246, top: float = 478) -> str:
    w = 76
    bot = top + 176
    outer = (
        f"M {cx - w} {top} L {cx + w} {top} L {cx + w} {top + 48} "
        f"C {cx + w} {top + 112}, {cx + 34} {top + 150}, {cx} {bot} "
        f"C {cx - 34} {top + 150}, {cx - w} {top + 112}, {cx - w} {top + 48} Z"
    )
    inner = (
        f"M {cx - w + 12} {top + 12} L {cx + w - 12} {top + 12} L {cx + w - 12} {top + 52} "
        f"C {cx + w - 14} {top + 108}, {cx + 28} {top + 140}, {cx} {bot - 14} "
        f"C {cx - 28} {top + 140}, {cx - w + 14} {top + 108}, {cx - w + 12} {top + 52} Z"
    )

    def tri(x: float, y: float, r: float) -> str:
        return f"M {x:.1f} {y - r:.1f} L {x + r * 0.92:.1f} {y + r * 0.62:.1f} L {x - r * 0.92:.1f} {y + r * 0.62:.1f} Z"

    crest = S(GOLD, tri(cx, top + 78, 16) + tri(cx - 16, top + 104, 16) + tri(cx + 16, top + 104, 16))
    return P(SILVER, outer) + S(BLUE, inner) + crest


def view_back() -> str:
    hair = (
        "M 246 176 "
        "C 332 176, 372 236, 368 310 "
        "C 364 378, 332 428, 286 448 "
        "C 246 460, 206 448, 166 428 "
        "C 120 378, 120 300, 128 236 "
        "C 136 196, 180 176, 246 176 Z"
    )
    cap = (
        "M 170 268 "
        "C 166 198, 198 140, 246 132 "
        "C 294 140, 326 198, 322 268 "
        "C 290 236, 246 226, 170 268 Z"
    )
    # Long center tail, slim enough that the shield crest still reads beside it.
    tail = (
        "M 226 210 "
        "C 220 280, 224 390, 236 470 "
        "C 242 500, 250 500, 256 470 "
        "C 268 390, 272 280, 266 210 "
        "C 256 226, 236 226, 226 210 Z"
    )
    torso = (
        "M 172 430 "
        "C 154 478, 156 530, 174 582 "
        "C 166 624, 146 652, 140 674 "
        "C 196 696, 246 704, 352 674 "
        "C 346 652, 326 624, 318 582 "
        "C 336 530, 338 478, 320 430 "
        "C 286 456, 246 464, 172 430 Z"
    )
    return f'''
    {hilt(332, 378, -55)}
    {S(BOOT, "M 318 430 L 352 392 L 360 404 L 326 444 Z")}
    {ear(150, 318, 104, 328)}
    {ear(342, 318, 388, 328)}
    {shadow_feet()}
    {legs("stand")}
    {boot("L")}
    {boot("R")}
    {P(CAP, torso)}
    {S(CAP_D, "M 286 470 C 324 520, 334 590, 320 660 C 332 580, 318 500, 280 468 Z")}
    {S(CAP_L, "M 184 455 C 204 520, 196 590, 178 650 C 198 560, 206 490, 184 455 Z", 0.8)}
    {arm("L", "rest")}
    {arm("R", "rest")}
    {P(BELT, "M 190 556 L 302 556 C 308 574, 306 594, 300 604 L 192 604 C 184 592, 184 572, 190 556 Z", 5)}
    {S(BELT_L, "M 196 562 L 296 562 L 294 572 L 198 572 Z")}
    {shield()}
    {P(HAIR, hair)}
    {S(HAIR_D, "M 150 280 C 140 340, 150 400, 176 436 C 156 390, 154 320, 170 270 Z", 0.55)}
    {S(HAIR_D, "M 342 280 C 352 340, 342 400, 316 436 C 336 390, 338 320, 322 270 Z", 0.55)}
    {S(HAIR_L, "M 220 240 C 246 220, 286 228, 300 260 C 270 236, 240 234, 220 252 Z")}
    {S(HAIR, "M 200 300 C 214 360, 230 420, 246 446 C 236 400, 220 340, 210 292 Z")}
    {P(CAP, cap)}
    {S(CAP_L, "M 196 190 C 230 160, 280 162, 304 190 C 270 168, 224 170, 200 198 Z")}
    {P(CAP_D, "M 160 258 C 196 290, 230 300, 246 300 C 270 300, 308 288, 332 256 C 300 276, 260 286, 246 284 C 214 286, 184 276, 160 258 Z", 5)}
    {P(CAP, tail)}
    {S(CAP_D, "M 250 230 C 262 320, 260 420, 252 480 C 258 400, 260 300, 250 230 Z", 0.7)}
    '''


def pose_sit() -> str:
    sill = '''
    <rect x="28" y="612" width="436" height="46" rx="10" fill="#ECEFF3" stroke="#D3DAE2" stroke-width="2.5"/>
    <circle cx="58" cy="635" r="5.5" fill="#2E8B47"/>
    <circle cx="392" cy="635" r="3.6" fill="#C5CCD4"/>
    <circle cx="408" cy="635" r="3.6" fill="#C5CCD4"/>
    <circle cx="424" cy="635" r="3.6" fill="#E09890"/>
    '''
    # Knees forward, shins and cuffed boots dangling under the sill.
    # Continuous dangling legs. The knee is the wide top of the shin, not a separate blob.
    shins = (
        P(CREAM, "M 162 676 C 150 710, 158 770, 176 832 L 228 824 C 236 760, 228 710, 220 678 C 200 666, 176 664, 162 676 Z")
        + P(CREAM, "M 264 678 C 256 710, 250 760, 258 824 L 310 832 C 328 770, 336 710, 324 676 C 304 664, 280 664, 264 678 Z")
        + S(CREAM_D, "M 188 720 C 180 770, 186 815, 200 838 L 188 834 C 176 785, 178 735, 190 710 Z")
    )
    knees = ""
    tunic = (
        "M 170 422 "
        "C 156 470, 154 520, 172 575 "
        "C 180 600, 168 624, 156 640 "
        "C 200 656, 246 662, 336 640 "
        "C 324 624, 312 600, 320 575 "
        "C 338 520, 336 470, 322 422 "
        "L 286 464 L 246 512 L 206 464 Z"
    )
    lap_hands = P(SKIN, "M 188 624 C 176 636, 180 662, 204 666 C 224 662, 226 640, 210 628 Z") + P(
        SKIN, "M 286 626 C 270 638, 272 662, 296 666 C 318 660, 316 636, 300 626 Z"
    )
    return f'''
    {sill}
    {shins}
    {boot("L")}
    {boot("R")}
    {knees}
    {S(CREAM, "M 198 430 L 246 518 L 294 430 L 270 418 L 246 446 L 222 418 Z")}
    {P(CAP, tunic)}
    {S(CAP_D, "M 286 470 C 318 510, 324 560, 312 620 C 322 555, 312 495, 284 468 Z")}
    {lap_hands}
    <path fill="none" stroke="{BELT}" stroke-width="15" stroke-linecap="round" d="M 198 448 L 294 574"/>
    <path fill="none" stroke="{BELT_L}" stroke-width="4.5" stroke-linecap="round" d="M 204 454 L 286 566"/>
    {P(BELT, "M 196 568 L 300 568 C 304 582, 302 596, 296 604 L 198 604 C 192 594, 192 580, 196 568 Z", 5)}
    <rect x="224" y="558" width="44" height="52" rx="5" fill="{GOLD}" stroke="{LINE}" stroke-width="5" paint-order="stroke fill"/>
    <rect x="233" y="566" width="26" height="36" rx="3" fill="{GOLD_D}" stroke="none"/>
    <ellipse cx="246" cy="636" rx="70" ry="7" fill="{LINE}" opacity="0.06" stroke="none"/>
    {front_head("soft", "back")}
    '''


def cursor() -> str:
    # Classic Windows arrow, flipped so the tip pinches the scruff and the tail sits above the cap.
    return '''
    <g transform="translate(324 436) scale(2.05 -2.05)">
      <path fill="#FFFFFF" stroke="#161616" stroke-width="2.3" stroke-linejoin="round" paint-order="stroke fill"
        d="M 0 0 L 0 46 L 10.4 35.4 L 18 58 L 25.6 54.4 L 17.4 33.6 L 33 33.2 Z"/>
    </g>
    '''


def pose_grab() -> str:
    return f'''
    <g transform="rotate(-9 246 560)">
      {link_front("wow", "flail", "hang", "down", "droop", grounded=False)}
    </g>
    {cursor()}
    '''


def pose_fall() -> str:
    return link_front("wow", "up", "kick", "up", "up", grounded=False)


def pose_react() -> str:
    return (
        star(132, 250, 12)
        + star(378, 268, 15)
        + star(118, 430, 9)
        + star(400, 470, 11)
        + link_front("joy", "cheer", "hop", "down", "up", grounded=False)
    )


def pose_peek() -> str:
    # The stile hides the far side of the head. Only the cap, near cheek,
    # one eye, one ear, and two gripping hands come out from behind it.
    frame = '''
    <rect x="176" y="150" width="40" height="750" rx="7" fill="#F4F6F8" stroke="#D5DBE3" stroke-width="3"/>
    <rect x="180" y="156" width="9" height="738" rx="3" fill="#FFFFFF"/>
    <rect x="206" y="156" width="5" height="738" fill="#E1E6EC"/>
    '''
    hands = (
        P(SKIN, "M 188 448 C 168 440, 160 460, 174 478 C 198 486, 222 474, 220 456 C 210 442, 198 442, 188 448 Z")
        + P(SKIN, "M 186 548 C 166 540, 158 562, 172 580 C 198 588, 224 574, 220 554 C 210 540, 196 540, 186 548 Z")
        + S(SKIN_D, "M 198 456 C 186 464, 188 474, 204 472 C 198 466, 198 460, 204 454 Z")
        + S(SKIN_D, "M 196 556 C 184 564, 186 576, 202 574 C 196 568, 196 560, 202 554 Z")
    )
    return f'''
    <clipPath id="peek-window"><rect x="208" y="0" width="460" height="980"/></clipPath>
    <g clip-path="url(#peek-window)" transform="translate(-36 128)">
      {front_head("soft", "back")}
    </g>
    {frame}
    {hands}
    '''


def pose_sleep() -> str:
    # Curled on the baseline: tunic ball, one solid boot below it, head resting on the tunic.
    body = (
        "M 168 690 "
        "C 118 710, 108 790, 168 824 "
        "C 220 852, 300 828, 318 760 "
        "C 330 700, 300 648, 246 656 "
        "C 196 640, 176 660, 168 690 Z"
    )
    boot = (
        "M 124 800 "
        "C 104 828, 118 878, 186 892 "
        "C 240 904, 278 876, 260 842 "
        "L 210 812 C 176 794, 142 790, 124 800 Z"
    )
    return f'''
    <ellipse cx="210" cy="900" rx="120" ry="11" fill="{LINE}" opacity="0.07" stroke="none"/>
    {P(CAP, body)}
    {S(CAP_D, "M 200 730 C 240 770, 270 810, 236 834 C 268 800, 246 750, 198 722 Z")}
    {P(CREAM, "M 156 800 C 176 786, 214 792, 220 812 L 196 824 C 176 816, 160 812, 156 800 Z")}
    {P(BOOT, boot)}
    {S(BOOT_L, "M 150 808 C 180 794, 214 804, 218 820 C 192 826, 164 820, 148 812 Z")}
    {S(CREAM, "M 164 814 C 186 804, 208 812, 206 820 C 188 824, 170 820, 162 816 Z")}
    {S(BOOT_D, "M 118 868 C 160 894, 230 896, 268 866 C 224 882, 160 882, 122 860 Z")}
    {P(SKIN, "M 236 688 C 258 680, 274 702, 260 722 C 244 732, 226 714, 230 696 Z")}
    <g transform="translate(36 228) rotate(-4 246 340)">
      {front_head("sleep", "droop", cap_tilt=22)}
    </g>
    <text x="400" y="360" font-family="Georgia, Palatino Linotype, serif" font-size="26" fill="#A8B0A8" transform="rotate(-16 400 360)">z</text>
    <text x="436" y="314" font-family="Georgia, Palatino Linotype, serif" font-size="40" fill="#7AAA86" transform="rotate(10 436 314)">Z</text>
    '''


def wrap(title: str, body: str, w: int, h: int) -> str:
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>html,body{{margin:0;background:#F8F9FB}}svg{{display:block}}</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" shape-rendering="geometricPrecision">
  <defs>
    {DEFS}
    <g id="eye-open">{eye(36, 42)}</g>
    <g id="bangs-front">{P(HAIR, bangs())}{S(HAIR_L, "M 196 246 C 230 232, 286 238, 318 258 C 280 246, 230 244, 200 258 Z")}</g>
  </defs>
  <rect width="{w}" height="{h}" fill="#F8F9FB"/>
  {body}
</svg>
</body>
</html>
'''


def main() -> None:
    front = wrap(
        "Link front",
        '<g id="link-front">' + link_front() + "</g>",
        560,
        980,
    )
    views = wrap(
        "Link views",
        "\n".join(
            [
                '<g transform="translate(30,20)"><g id="view-side">' + view_side() + "</g></g>",
                '<g transform="translate(620,20)"><g id="view-threeq">' + view_threeq() + "</g></g>",
                '<g transform="translate(1140,20)"><g id="view-back">' + view_back() + "</g></g>",
            ]
        ),
        1700,
        980,
    )
    poses = wrap(
        "Link poses",
        "\n".join(
            [
                '<g id="pose-walk">' + pose_walk() + "</g>",
                '<g id="pose-sit">' + pose_sit() + "</g>",
                '<g id="pose-grab">' + pose_grab() + "</g>",
                '<g id="pose-fall">' + pose_fall() + "</g>",
                '<g id="pose-peek">' + pose_peek() + "</g>",
                '<g id="pose-react">' + pose_react() + "</g>",
                '<g id="pose-sleep">' + pose_sleep() + "</g>",
            ]
        ),
        800,
        980,
    )
    (DESIGN / "preview_front.html").write_text(front, encoding="utf-8")
    (DESIGN / "preview_views.html").write_text(views, encoding="utf-8")
    (DESIGN / "poses_art.html").write_text(poses, encoding="utf-8")
    print("wrote sources")


if __name__ == "__main__":
    main()
