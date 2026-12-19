"""Compose Chibi-Totoro turnaround and pose sheets, then render PNGs."""
from __future__ import annotations

import subprocess
from pathlib import Path

import chibi_rig as rig

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "_design"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
if not EDGE.is_file():
    EDGE = Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")

SWATCHES = [
    ("Fur", rig.FUR),
    ("Shadow", rig.FUR_S),
    ("Highlight", rig.FUR_H),
    ("Bundle", rig.BUNDLE),
    ("Bundle shade", rig.BUNDLE_S),
    ("Nose", rig.NOSE),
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
            f'<rect x="{cursor}" y="{y}" width="28" height="28" rx="7" fill="{color}" stroke="#2F323A" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 13}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700" fill="#2F323A">{name}</text>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 27}" font-family="Segoe UI, sans-serif" font-size="11" fill="#8A8178">{color}</text>'
        )
        cursor += 176
    return "\n".join(parts)


def panel(x, y, w, h) -> str:
    return f"""
    <rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="22" fill="#2F323A" opacity="0.06"/>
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
<title>Chibi-Totoro character sheet</title>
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
    scale = 5.0
    views = [
        (rig.pose(view="front"), "01", "FRONT"),
        (rig.pose(view="side"), "02", "SIDE"),
        (rig.pose(view="threeq"), "03", "3/4 VIEW"),
        (rig.pose(view="back", sack_behind=False), "04", "BACK"),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F8F9FB"/>',
        grid(width, height),
        '<text x="56" y="78" font-family="Georgia, Palatino Linotype, serif" font-size="54" fill="#2F323A">CHIBI-TOTORO</text>',
        '<text x="470" y="64" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#8A93A0" letter-spacing="2.4">SMALL WHITE TOTORO</text>',
        '<text x="470" y="88" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.4">FULL CHARACTER DISPLAY  ·  TURNAROUND SHEET</text>',
        '<rect x="48" y="118" width="3104" height="96" rx="18" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>',
        '<text x="72" y="148" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.8">COLOR PALETTE</text>',
        swatch_row(72, 162),
    ]
    for index, (pose, num, label) in enumerate(views):
        x = margin + index * (panel_w + gap)
        cx = x + panel_w / 2
        chunks.append(panel(x, panel_y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#8A93A0" letter-spacing="1.5">{num}</text>'
        )
        chunks.append(
            f'<text x="{x + 58}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2F323A" letter-spacing="2.2">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 36}" y1="{foot}" x2="{x + panel_w - 36}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="7 7"/>'
        )
        chunks.append(place(pose, cx, foot, scale))
    chunks.append(
        '<text x="56" y="1504" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">Shared foot baseline  ·  Outline #2F323A  ·  Vector rig in _design/chibi_rig.py  ·  Frame 160×160</text>'
    )
    return page(width, height, "\n".join(chunks))


def build_poses() -> str:
    width, height = 3200, 1920
    margin, gap = 40, 18
    top = 132
    cols = 3
    panel_w = (width - margin * 2 - gap * 2) // 3
    panel_h = (height - top - 36 - gap * 2) // 3
    scale = 3.15
    cells = [
        (rig.pose(view="threeq"), "IDLE"),
        (rig.pose(view="side", body_sy=1.22, body_sx=0.88, lift=-3, ear_len=1.18, sack_y=-10, lean=4), "3-STEP WALK STRETCH"),
        (rig.pose(view="threeq", sit=True, foot_y=108, sack_behind=False), "SIT"),
        (rig.pose(view="front", grab=True, foot_y=124, lift=-2, eye="wide", sack_behind=False), "GRAB"),
        (rig.pose(view="threeq", foot_y=132, lift=-8, ear_l=-18, ear_r=18, eye="wide"), "FALL"),
        (rig.pose(view="threeq", peek=True, peek_edge=48, cx=70, eye="wide", clip_id="sheet-peek"), "PEEK"),
        (rig.pose(view="threeq", eye="happy", lift=-8), "REACT"),
        (rig.pose(sleep=True, zzz=0.8), "SLEEP"),
        (rig.pose(view="front", ear_len=1.16, eye="wide", pupil_x=1.4), "STATUE FREEZE"),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F8F9FB"/>',
        grid(width, height),
        '<text x="48" y="62" font-family="Georgia, Palatino Linotype, serif" font-size="42" fill="#2F323A">CHIBI-TOTORO</text>',
        '<text x="400" y="50" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700" fill="#8A93A0" letter-spacing="2">CORE MOVESET</text>',
        '<text x="400" y="74" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.2">SIDE IMAGE PANEL  ·  POSE SHEET  ·  SAME RIG AND PALETTE</text>',
    ]
    for index, (pose, label) in enumerate(cells):
        col, row = index % cols, index // cols
        x = margin + col * (panel_w + gap)
        y = top + row * (panel_h + gap)
        foot = y + panel_h - 48
        cx = x + panel_w / 2
        chunks.append(panel(x, y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{y + 38}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2F323A" letter-spacing="2.4">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 32}" y1="{foot}" x2="{x + panel_w - 32}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="6 6"/>'
        )
        chunks.append(place(pose, cx, foot, scale))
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
    render(turn_html, ROOT / "chibi_totoro_full_display.png", 3200, 1520)
    render(pose_html, ROOT / "chibi_totoro_side_panel.png", 3200, 1920)
    print("wrote", turn_html)
    print("wrote", pose_html)
    print("wrote", ROOT / "chibi_totoro_full_display.png")
    print("wrote", ROOT / "chibi_totoro_side_panel.png")


if __name__ == "__main__":
    main()
