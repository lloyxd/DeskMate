"""Compose Susuwatari design sheets and render PNGs with headless Edge."""

from __future__ import annotations

import subprocess
from pathlib import Path

import soot_rig as rig

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
if not EDGE.is_file():
    EDGE = Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")

SWATCHES = [
    ("Core", rig.CORE),
    ("Deep", rig.CORE_DEEP),
    ("Halo", rig.HALO),
    ("Rim", rig.RIM),
    ("Fuzz", rig.FUZZ),
    ("Sclera", rig.SCLERA),
    ("Pupil", rig.PUPIL),
    ("Konpeito pink", rig.KONPEITO[0]),
    ("Konpeito gold", rig.KONPEITO[1]),
    ("Konpeito blue", rig.KONPEITO[2]),
]


def grid(width: int, height: int) -> str:
    lines = ['<g stroke="#E6EAF0" stroke-width="1" opacity="0.85">']
    for x in range(0, width + 1, 40):
        lines.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{height}"/>')
    for y in range(0, height + 1, 40):
        lines.append(f'<line x1="0" y1="{y}" x2="{width}" y2="{y}"/>')
    lines.append("</g>")
    return "\n".join(lines)


def panel(x: float, y: float, w: float, h: float) -> str:
    return f"""
    <rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="22" fill="#161519" opacity="0.06"/>
    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="22" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>
    """


def place(pose: rig.Pose, x: float, y: float, size: float = 168.0) -> str:
    return f'<g transform="translate({x:.1f},{y:.1f})">{rig.sheet_svg(pose, size)}</g>'


def page(width: int, height: int, body: str, title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  html, body {{ margin: 0; width: {width}px; height: {height}px; overflow: hidden; background: #F4F1EA; }}
  svg {{ display: block; }}
</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" shape-rendering="geometricPrecision">
{body}
</svg>
</body>
</html>
"""


def swatch_row(x: int, y: int) -> str:
    parts = []
    cursor = x
    for name, color in SWATCHES:
        stroke = "#2A1F18" if color != rig.SCLERA else "#8A8178"
        parts.append(
            f'<rect x="{cursor}" y="{y}" width="28" height="28" rx="7" fill="{color}" stroke="{stroke}" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 13}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700" fill="#2A1F18">{name}</text>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 27}" font-family="Segoe UI, sans-serif" font-size="11" fill="#8A8178">{color}</text>'
        )
        cursor += 168
    return "\n".join(parts)


def labeled(x: float, y: float, num: str, label: str) -> str:
    return (
        f'<text x="{x + 28}" y="{y + 40}" font-family="Segoe UI, sans-serif" font-size="14" '
        f'font-weight="700" fill="#6B5E52" letter-spacing="1.5">{num}</text>'
        f'<text x="{x + 58}" y="{y + 40}" font-family="Segoe UI, sans-serif" font-size="18" '
        f'font-weight="700" fill="#161519" letter-spacing="2.2">{label}</text>'
    )


def eye_chart_pose(kind: str, uid: str) -> rig.Pose:
    pose = rig.Pose(cx=48, cy=52, uid=uid, bristle_phase=0.4)
    if kind == "neutral":
        pose.left = rig.Eye(pupil=(0.5, 0.1))
        pose.right = rig.Eye(pupil=(0.7, 0.0))
    elif kind == "glance":
        pose.left = rig.Eye(pupil=(-1.2, 0.2))
        pose.right = rig.Eye(pupil=(1.3, -0.1))
    elif kind == "wink":
        pose.left = rig.Eye(pupil=(0.4, 0.1), blink=1.0)
        pose.right = rig.Eye(pupil=(0.8, 0.0))
    elif kind == "surprised":
        pose.left = rig.Eye(pupil=(0.2, -0.2), mood="surprised", scale=1.12)
        pose.right = rig.Eye(pupil=(0.3, -0.15), mood="surprised", scale=1.12)
    elif kind == "happy":
        pose.left = rig.Eye(mood="happy")
        pose.right = rig.Eye(mood="happy")
    elif kind == "sleep":
        pose.left = rig.Eye(mood="sleep")
        pose.right = rig.Eye(mood="sleep")
        pose.sy = 0.88
        pose.sx = 1.0 / pose.sy
    return pose


def build_full_display() -> str:
    width, height = 2800, 1680
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F4F1EA"/>',
        grid(width, height),
        '<text x="56" y="78" font-family="Georgia, Palatino Linotype, serif" font-size="54" fill="#161519">SUSUWATARI</text>',
        '<text x="430" y="62" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#6B5E52" letter-spacing="2.4">SOOT SPRITES  ·  MAKKURO KUROSUKE</text>',
        '<text x="430" y="88" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.4">FULL CHARACTER DISPLAY  ·  EXPRESSION TURNAROUND  ·  96×96 CELLS</text>',
        '<rect x="48" y="118" width="2704" height="96" rx="18" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>',
        '<text x="72" y="148" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.8">COLOR PALETTE</text>',
        swatch_row(72, 162),
    ]
    views = [
        ("01", "NEUTRAL", rig.Pose(cx=48, cy=54, uid="n", bristle_phase=0.2)),
        (
            "02",
            "SIDE-HOP STRETCH",
            rig.Pose(
                cx=48,
                cy=46,
                sx=1 / 1.28,
                sy=1.28,
                bristle_trail=-0.85,
                bristle_phase=1.1,
                left=rig.Eye(pupil=(1.2, -0.3)),
                right=rig.Eye(pupil=(1.3, -0.25)),
                uid="hop",
            ),
        ),
        (
            "03",
            "LAND SQUASH",
            rig.Pose(
                cx=48,
                cy=62,
                sx=1 / 0.68,
                sy=0.68,
                bristle_splay=0.95,
                bristle_phase=0.6,
                left=rig.Eye(pupil=(0.3, 0.8)),
                right=rig.Eye(pupil=(0.5, 0.75)),
                uid="land",
            ),
        ),
        (
            "04",
            "KONPEITO VARIANT",
            rig.Pose(
                cx=48,
                cy=58,
                arms=True,
                candy=rig.KONPEITO[0],
                left=rig.Eye(mood="happy"),
                right=rig.Eye(mood="happy"),
                sparkles=((34, 18, 2.4, 0.9), (64, 16, 2.0, 0.8)),
                uid="candy",
            ),
        ),
    ]
    margin, gap = 44, 22
    panel_w = (width - margin * 2 - gap * 3) // 4
    panel_y, panel_h = 236, 620
    for index, (num, label, pose) in enumerate(views):
        x = margin + index * (panel_w + gap)
        chunks.append(panel(x, panel_y, panel_w, panel_h))
        chunks.append(labeled(x, panel_y, num, label))
        chunks.append(place(pose, x + panel_w / 2 - 110, panel_y + 160, 220))

    # Expression & eye chart
    chart_y = 880
    chunks.append(panel(44, chart_y, 1680, 740))
    chunks.append(labeled(44, chart_y, "05", "EXPRESSION &amp; EYE CHART"))
    kinds = (
        ("neutral", "NEUTRAL"),
        ("glance", "INDEPENDENT GLANCE"),
        ("wink", "ONE-EYE BLINK"),
        ("surprised", "SURPRISED"),
        ("happy", "HAPPY SQUINT"),
        ("sleep", "SLEEP LIDS"),
    )
    for i, (kind, caption) in enumerate(kinds):
        col, row = i % 3, i // 3
        px = 90 + col * 540
        py = chart_y + 90 + row * 310
        chunks.append(place(eye_chart_pose(kind, f"eye{i}"), px, py, 180))
        chunks.append(
            f'<text x="{px + 200}" y="{py + 100}" font-family="Segoe UI, sans-serif" font-size="16" '
            f'font-weight="700" fill="#161519">{caption}</text>'
        )

    # Fuzz construction notes
    chunks.append(panel(1746, chart_y, 1010, 740))
    chunks.append(labeled(1746, chart_y, "06", "FUZZ CONSTRUCTION"))
    notes = [
        "Core #161519 with a #2C2A33 velvet halo.",
        "12 curved organic tufts, never stiff triangles.",
        "Bristles shimmer, trail on hops, splay on land.",
        "Eyes are the face: huge whites, independent pupils.",
        "Catchlights stay tiny and readable at 0.90 scale.",
        "Volume rule: circle → pancake → tall oval → rebound.",
        "Keep whites visible even on land squash frames.",
        "Anchors: foot_y ~84, sit_y ~62, grab [48,40], peek x~30.",
    ]
    for i, line in enumerate(notes):
        chunks.append(
            f'<text x="1780" y="{chart_y + 100 + i * 42}" font-family="Segoe UI, sans-serif" '
            f'font-size="18" fill="#3A342C">{line}</text>'
        )
    chunks.append(
        '<text x="56" y="1656" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">'
        "Parametric rig in _design/soot_rig.py  ·  True-alpha strips via headless Edge  ·  Preset soot_scurry</text>"
    )
    return page(width, height, "\n".join(chunks), "Susuwatari character sheet")


def pose_idle() -> rig.Pose:
    return rig.Pose(cx=48, cy=54, uid="p-idle", bristle_phase=0.3)


def pose_walk() -> rig.Pose:
    return rig.Pose(
        cx=50,
        cy=42,
        sx=1 / 1.26,
        sy=1.26,
        bristle_trail=-0.8,
        rot=3,
        left=rig.Eye(pupil=(1.2, -0.2)),
        right=rig.Eye(pupil=(1.3, -0.15)),
        uid="p-walk",
    )


def pose_sit() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=48,
        sx=1.08,
        sy=0.92,
        bristle_splay=0.14,
        left=rig.Eye(pupil=(-0.8, 0.1)),
        right=rig.Eye(pupil=(-0.5, 0.15)),
        uid="p-sit",
    )


def pose_grab() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=52,
        rot=-6,
        bristle_splay=0.95,
        left=rig.Eye(pupil=(-1.1, -0.4), mood="grab", scale=1.12),
        right=rig.Eye(pupil=(1.0, 0.3), mood="grab", scale=1.12),
        uid="p-grab",
    )


def pose_fall() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=46,
        sx=1 / 1.12,
        sy=1.12,
        bristle_trail=0.95,
        left=rig.Eye(pupil=(0.4, 0.7), mood="surprised"),
        right=rig.Eye(pupil=(0.6, 0.65), mood="surprised"),
        uid="p-fall",
    )


def pose_land() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=62,
        sx=1 / 0.68,
        sy=0.68,
        bristle_splay=1.0,
        left=rig.Eye(pupil=(0.3, 0.7)),
        right=rig.Eye(pupil=(0.5, 0.65)),
        uid="p-land",
    )


def pose_peek() -> rig.Pose:
    return rig.Pose(
        cx=46,
        cy=50,
        peek_clip=True,
        peek_edge=30,
        left=rig.Eye(pupil=(1.3, 0.0), mood="surprised", scale=1.14),
        right=rig.Eye(pupil=(1.4, 0.05), mood="surprised", scale=1.14),
        uid="p-peek",
    )


def pose_react() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=40,
        sx=1 / 1.18,
        sy=1.18,
        left=rig.Eye(mood="happy"),
        right=rig.Eye(mood="happy"),
        sparkles=((28, 24, 3.2, 1.0), (70, 20, 2.8, 0.9), (48, 14, 2.2, 0.8)),
        uid="p-react",
    )


def pose_sleep() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=60,
        sx=1.16,
        sy=0.86,
        bristle_splay=0.2,
        left=rig.Eye(mood="sleep"),
        right=rig.Eye(mood="sleep"),
        zzz=0.8,
        uid="p-sleep",
    )


def pose_hover() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=44,
        specks=((24, 62, 2.2), (74, 34, 1.8)),
        left=rig.Eye(pupil=(0.7, -0.2)),
        right=rig.Eye(pupil=(-0.2, 0.3)),
        uid="p-hover",
    )


def pose_scatter() -> rig.Pose:
    return rig.Pose(
        hide_body=True,
        puffs=(
            rig.Puff(28, 42, 8.2, phase=0.4, pupil=(-0.5, 0.2)),
            rig.Puff(68, 38, 7.4, phase=1.1, pupil=(0.6, 0.0)),
            rig.Puff(50, 64, 7.0, phase=0.7, pupil=(0.1, 0.4)),
        ),
        uid="p-scatter",
    )


def pose_candy() -> rig.Pose:
    return rig.Pose(
        cx=48,
        cy=58,
        arms=True,
        candy=rig.KONPEITO[1],
        left=rig.Eye(mood="happy"),
        right=rig.Eye(mood="happy"),
        sparkles=((34, 16, 2.4, 0.9), (64, 14, 2.0, 0.8)),
        uid="p-candy",
    )


def build_side_panel() -> str:
    width, height = 2800, 1680
    cells = [
        ("IDLE", pose_idle()),
        ("WALK HOP", pose_walk()),
        ("SIT", pose_sit()),
        ("GRAB", pose_grab()),
        ("FALL", pose_fall()),
        ("LAND", pose_land()),
        ("PEEK", pose_peek()),
        ("REACT", pose_react()),
        ("SLEEP", pose_sleep()),
        ("HOVER BOB", pose_hover()),
        ("SCATTER-REFORM", pose_scatter()),
        ("CANDY CARRY", pose_candy()),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F4F1EA"/>',
        grid(width, height),
        '<text x="48" y="62" font-family="Georgia, Palatino Linotype, serif" font-size="46" fill="#161519">SUSUWATARI</text>',
        '<text x="400" y="50" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700" fill="#6B5E52" letter-spacing="2">CORE MOVESET + CUSTOMS</text>',
        '<text x="400" y="74" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.2">SIDE IMAGE PANEL  ·  POSE &amp; MOTION SHEET  ·  SAME RIG AND PALETTE</text>',
    ]
    margin, gap = 36, 16
    top = 108
    cols, rows = 4, 3
    panel_w = (width - margin * 2 - gap * (cols - 1)) // cols
    panel_h = (height - top - 36 - gap * (rows - 1)) // rows
    for index, (label, pose) in enumerate(cells):
        col, row = index % cols, index // cols
        x = margin + col * (panel_w + gap)
        y = top + row * (panel_h + gap)
        chunks.append(panel(x, y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{y + 38}" font-family="Segoe UI, sans-serif" font-size="18" '
            f'font-weight="700" fill="#161519" letter-spacing="2.4">{label}</text>'
        )
        chunks.append(place(pose, x + panel_w / 2 - 100, y + 70, 200))
    return page(width, height, "\n".join(chunks), "Susuwatari pose sheet")


def render(html: Path, png: Path, width: int, height: int) -> None:
    url = "file:///" + str(html.resolve()).replace("\\", "/")
    cmd = [
        str(EDGE),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        f"--window-size={width},{height}",
        f"--screenshot={png}",
        url,
    ]
    subprocess.run(cmd, check=True)


def main() -> None:
    turn_html = DESIGN / "turnaround.html"
    pose_html = DESIGN / "poses.html"
    turn_html.write_text(build_full_display(), encoding="utf-8")
    pose_html.write_text(build_side_panel(), encoding="utf-8")
    render(turn_html, ROOT / "susuwatari_full_display.png", 2800, 1680)
    render(pose_html, ROOT / "susuwatari_side_panel.png", 2800, 1680)
    print("wrote", turn_html)
    print("wrote", pose_html)
    print("wrote", ROOT / "susuwatari_full_display.png")
    print("wrote", ROOT / "susuwatari_side_panel.png")


if __name__ == "__main__":
    main()
