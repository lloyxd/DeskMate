"""Compose Chu-Totoro turnaround and pose sheets, then render PNGs."""
from __future__ import annotations

import subprocess
from pathlib import Path

import chu_rig as rig

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "_design"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
if not EDGE.is_file():
    EDGE = Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")

SWATCHES = [
    ("Fur", rig.FUR),
    ("Shadow", rig.FUR_S),
    ("Highlight", rig.FUR_H),
    ("Belly", rig.BELLY),
    ("Sack", rig.SACK),
    ("Sack shade", rig.SACK_S),
    ("Sack light", rig.SACK_H),
    ("Line", rig.LINE),
]


def grid(width: int, height: int) -> str:
    lines = ['<g stroke="#E6EAF0" stroke-width="1" opacity="0.85">']
    for x in range(0, width + 1, 40):
        lines.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{height}"/>')
    for y in range(0, height + 1, 40):
        lines.append(f'<line x1="0" y1="{y}" x2="{width}" y2="{y}"/>')
    lines.append("</g>")
    return "\n".join(lines)


def swatch_row(x: int, y: int) -> str:
    parts = []
    cursor = x
    for name, color in SWATCHES:
        parts.append(
            f'<rect x="{cursor}" y="{y}" width="28" height="28" rx="7" fill="{color}" stroke="#2B272A" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 13}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700" fill="#2B272A">{name}</text>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 27}" font-family="Segoe UI, sans-serif" font-size="11" fill="#8A8178">{color}</text>'
        )
        cursor += 168
    return "\n".join(parts)


def panel(x, y, w, h) -> str:
    return f"""
    <rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="22" fill="#2B272A" opacity="0.06"/>
    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="22" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>
    """


def place(pose: rig.Pose, cx: float, foot: float, scale: float) -> str:
    inner = rig.inner_svg(pose)
    return (
        f'<g transform="translate({cx:.2f},{foot:.2f}) scale({scale}) '
        f'translate({-pose.cx:.2f},{-pose.foot_y:.2f})">{inner}</g>'
    )


def page(width: int, height: int, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Chu-Totoro character sheet</title>
<style>
  html, body {{ margin: 0; width: {width}px; height: {height}px; overflow: hidden; background: #F8F9FB; }}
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


def build_turnaround() -> str:
    width, height = 3200, 1520
    margin, gap = 44, 22
    panel_w = (width - margin * 2 - gap * 3) // 4
    panel_y, panel_h = 236, 1244
    foot = panel_y + panel_h - 80
    scale = 4.4
    views = [
        (rig.pose(view="front"), "01", "FRONT"),
        (rig.pose(view="side"), "02", "SIDE"),
        (rig.pose(view="threeq"), "03", "3/4 VIEW"),
        (rig.pose(view="back", sack_behind=False), "04", "BACK"),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F8F9FB"/>',
        grid(width, height),
        '<text x="56" y="78" font-family="Georgia, Palatino Linotype, serif" font-size="54" fill="#2B272A">CHU-TOTORO</text>',
        '<text x="430" y="64" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#4984AD" letter-spacing="2.4">MEDIUM BLUE TOTORO</text>',
        '<text x="430" y="88" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.4">FULL CHARACTER DISPLAY  ·  TURNAROUND SHEET</text>',
        '<rect x="48" y="118" width="3104" height="96" rx="18" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>',
        '<text x="72" y="148" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.8">COLOR PALETTE</text>',
        swatch_row(72, 162),
        '<text x="2488" y="148" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.4">PROPORTIONS</text>',
        '<text x="2488" y="186" font-family="Georgia, Palatino Linotype, serif" font-size="28" fill="#2B272A">1 : 1.7</text>',
        '<text x="2488" y="208" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">head to body  ·  sack over shoulder</text>',
    ]
    for index, (pose, num, label) in enumerate(views):
        x = margin + index * (panel_w + gap)
        cx = x + panel_w / 2
        chunks.append(panel(x, panel_y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#4984AD" letter-spacing="1.5">{num}</text>'
        )
        chunks.append(
            f'<text x="{x + 58}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2B272A" letter-spacing="2.2">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 36}" y1="{foot}" x2="{x + panel_w - 36}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="7 7"/>'
        )
        chunks.append(place(pose, cx, foot, scale))
    chunks.append(
        '<text x="56" y="1504" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">Shared foot baseline  ·  Outline #2B272A  ·  Vector rig in _design/chu_rig.py  ·  Frame 192×192</text>'
    )
    return page(width, height, "\n".join(chunks))


def build_poses() -> str:
    width, height = 3200, 1920
    margin, gap = 40, 18
    panel_w = (width - margin * 2 - gap * 3) // 4
    top = 132
    panel_h = (height - top - 36 - gap) // 2
    scale = 3.15
    cells = [
        (rig.pose(view="threeq"), "IDLE", False),
        (rig.pose(view="side", lean=4, body_sy=1.04, sack_y=-2, sack_rot=-6), "WALK / TROT", False),
        (rig.pose(view="threeq", sit=True, foot_y=124, sack_x=-28, sack_y=18, sack_rot=-22, sack_behind=False, mouth="smile"), "SIT", True),
        (rig.pose(view="front", grab=True, foot_y=148, lift=-8, body_sy=1.06, sack_rot=16, sack_behind=False, eye="wide"), "GRAB", False),
        (rig.pose(view="threeq", foot_y=158, lift=-10, sack_rot=-28, sack_y=-10, eye="wide"), "FALL", False),
        (rig.pose(view="threeq", peek=True, peek_edge=58, cx=78, eye="wide", clip_id="sheet-peek"), "PEEK", False),
        (rig.pose(view="threeq", eye="happy", mouth="grin", lift=-8, sack_y=-8), "REACT", False),
        (rig.pose(sleep=True, zzz=0.8, eye="sleep"), "SLEEP", False),
        (rig.pose(view="side", glance=1.0, eye="wide", ear_l=-16, ear_r=-14, sack_rot=20, mouth="o"), "GLANCE-STARTLE", False),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F8F9FB"/>',
        grid(width, height),
        '<text x="48" y="62" font-family="Georgia, Palatino Linotype, serif" font-size="42" fill="#2B272A">CHU-TOTORO</text>',
        '<text x="360" y="50" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700" fill="#4984AD" letter-spacing="2">CORE MOVESET</text>',
        '<text x="360" y="74" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.2">SIDE IMAGE PANEL  ·  POSE SHEET  ·  SAME RIG AND PALETTE</text>',
    ]
    # 9 poses: 4 on first row, 4 on second, last centered-ish in remaining? Use 5+4 or 3 rows.
    # Spec asks Idle, Walk/Trot, Sit, Grab, Fall, Peek, React, Sleep + Glance-Startle. 9 cells.
    # Layout: row0 4, row1 4, and glance as 9th — use 3 rows of 3 for the extra, but keep 4-col for first 8 and put glance in a 9th slot.
    # Simpler: 3 columns x 3 rows.
    cols = 3
    panel_w = (width - margin * 2 - gap * 2) // 3
    panel_h = (height - top - 36 - gap * 2) // 3
    scale = 2.7
    for index, (pose, label, _sit) in enumerate(cells):
        col, row = index % cols, index // cols
        x = margin + col * (panel_w + gap)
        y = top + row * (panel_h + gap)
        foot = y + panel_h - 48
        cx = x + panel_w / 2
        chunks.append(panel(x, y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{y + 38}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2B272A" letter-spacing="2.4">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 32}" y1="{foot}" x2="{x + panel_w - 32}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="6 6"/>'
        )
        chunks.append(place(pose, cx, foot - (115 if _sit else 0), scale))
    return page(width, height, "\n".join(chunks))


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
    turn_html.write_text(build_turnaround(), encoding="utf-8")
    pose_html.write_text(build_poses(), encoding="utf-8")
    render(turn_html, ROOT / "chu_totoro_full_display.png", 3200, 1520)
    render(pose_html, ROOT / "chu_totoro_side_panel.png", 3200, 1920)
    print("wrote", turn_html)
    print("wrote", pose_html)
    print("wrote", ROOT / "chu_totoro_full_display.png")
    print("wrote", ROOT / "chu_totoro_side_panel.png")


if __name__ == "__main__":
    main()
