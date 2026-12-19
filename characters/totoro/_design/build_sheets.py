"""Compose Oh-Totoro turnaround and pose sheets, then render PNGs."""
from __future__ import annotations

import subprocess
from pathlib import Path

import totoro_rig as rig

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def edge_path() -> Path:
    for candidate in EDGE_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise SystemExit("Microsoft Edge was not found; sheet render needs headless Edge.")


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
    <rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="22" fill="#2F241E" opacity="0.06"/>
    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="22" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>
    """


def swatch_row(x: int, y: int) -> str:
    parts = []
    cursor = x
    for name, color in rig.iter_palette():
        parts.append(
            f'<rect x="{cursor}" y="{y}" width="28" height="28" rx="7" fill="{color}" stroke="#2F241E" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 13}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700" fill="#2F241E">{name}</text>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 27}" font-family="Segoe UI, sans-serif" font-size="11" fill="#8A8178">{color}</text>'
        )
        cursor += 148
    return "\n".join(parts)


def proportion_mark(x: int, y: int) -> str:
    return f"""
    <text x="{x}" y="{y + 18}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.4">PROPORTIONS</text>
    <text x="{x}" y="{y + 52}" font-family="Georgia, Palatino Linotype, serif" font-size="32" fill="#2F241E">1 : 1.6</text>
    <text x="{x}" y="{y + 74}" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">head to body</text>
    <rect x="{x + 168}" y="{y + 16}" width="18" height="22" rx="3" fill="#7B6E64" stroke="#2F241E" stroke-width="1.4"/>
    <rect x="{x + 168}" y="{y + 38}" width="18" height="36" rx="3" fill="#F4EBDD" stroke="#2F241E" stroke-width="1.4"/>
    """


def place_pose(pose: rig.Pose, cx: float, foot: float, scale: float) -> str:
    return (
        f'<g transform="translate({cx:.2f},{foot:.2f}) scale({scale:.3f}) '
        f'translate({-rig.CX:.2f},{-rig.FOOT_Y:.2f})">{rig.draw(pose)}</g>'
    )


def page(width: int, height: int, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Oh-Totoro character sheet</title>
<style>
  html, body {{ margin: 0; width: {width}px; height: {height}px; overflow: hidden; background: #F7F4EE; }}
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


def collect_defs(poses: list[rig.Pose]) -> str:
    chunks = []
    for pose in poses:
        if pose.peek:
            chunks.append(
                f'<clipPath id="peek-{pose.uid}" clipPathUnits="userSpaceOnUse">'
                f'<rect x="{rig.PEEK_EDGE}" y="0" width="{rig.CELL - rig.PEEK_EDGE}" height="{rig.CELL}"/></clipPath>'
            )
    return "".join(chunks)


def build_turnaround() -> str:
    width, height = 3200, 1560
    margin, gap = 44, 22
    panel_w = (width - margin * 2 - gap * 3) // 4
    panel_y, panel_h = 248, 1268
    foot = panel_y + panel_h - 48
    scale = 3.15
    views = [
        ("front", "01", "FRONT"),
        ("side", "02", "SIDE"),
        ("three_quarter", "03", "3/4 VIEW"),
        ("back", "04", "BACK"),
    ]
    poses = [rig.turnaround_pose(view) for view, _n, _l in views]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F7F4EE"/>',
        grid(width, height),
        '<text x="56" y="78" font-family="Georgia, Palatino Linotype, serif" font-size="58" fill="#2F241E">OH-TOTORO</text>',
        '<text x="430" y="64" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#3E6B28" letter-spacing="2.4">BIG TOTORO</text>',
        '<text x="430" y="88" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.4">FULL CHARACTER DISPLAY  ·  TURNAROUND SHEET  ·  STUDIO GHIBLI STUDY</text>',
        '<rect x="48" y="118" width="3104" height="108" rx="18" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>',
        '<text x="72" y="148" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.8">COLOR PALETTE</text>',
        swatch_row(72, 168),
        proportion_mark(2488, 128),
        f"<defs>{collect_defs(poses)}</defs>",
    ]
    for index, ((view, num, label), pose) in enumerate(zip(views, poses)):
        x = margin + index * (panel_w + gap)
        cx = x + panel_w / 2
        chunks.append(panel(x, panel_y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#3E6B28" letter-spacing="1.5">{num}</text>'
        )
        chunks.append(
            f'<text x="{x + 58}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2F241E" letter-spacing="2.2">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 36}" y1="{foot}" x2="{x + panel_w - 36}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="7 7"/>'
        )
        chunks.append(place_pose(pose, cx, foot, scale))
    chunks.append(
        '<text x="56" y="1540" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">Shared foot baseline  ·  Pear volume with cream belly  ·  Outline #2F241E  ·  Vector rig in _design/totoro_rig.py</text>'
    )
    return page(width, height, "\n".join(chunks))


def build_poses() -> str:
    width, height = 3200, 1960
    margin, gap = 36, 16
    cols = 5
    panel_w = (width - margin * 2 - gap * (cols - 1)) // cols
    top = 118
    panel_h = (height - top - 36 - gap) // 2
    scale = 2.05
    cells = [
        ("idle", "IDLE", "breath"),
        ("walk", "WALK", "waddle"),
        ("sit", "SIT", "ledge"),
        ("grab", "GRAB", "scruff"),
        ("fall", "FALL / PARACHUTE", "leaf"),
        ("peek", "PEEK", "edge"),
        ("react", "REACT / GRIN", "hop"),
        ("sleep", "SLEEP", "heave"),
        ("yawn_roar", "YAWN-ROAR", "cavern"),
        ("rain_listen", "RAIN-LISTEN", "drop"),
    ]
    poses = []
    for name, _label, _kind in cells:
        pose = rig.sheet_pose(name)
        pose.uid = f"sheet-{name}"
        poses.append(pose)
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F7F4EE"/>',
        grid(width, height),
        '<text x="48" y="58" font-family="Georgia, Palatino Linotype, serif" font-size="44" fill="#2F241E">OH-TOTORO</text>',
        '<text x="340" y="46" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700" fill="#3E6B28" letter-spacing="2">CORE MOVESET</text>',
        '<text x="340" y="70" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.2">SIDE IMAGE PANEL  ·  POSE AND EXPRESSION SHEET  ·  SAME RIG AND PALETTE</text>',
        f"<defs>{collect_defs(poses)}</defs>",
    ]
    for index, ((name, label, _kind), pose) in enumerate(zip(cells, poses)):
        col, row = index % cols, index // cols
        x = margin + col * (panel_w + gap)
        y = top + row * (panel_h + gap)
        foot = y + panel_h - 36
        cx = x + panel_w / 2
        chunks.append(panel(x, y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 22}" y="{y + 34}" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#2F241E" letter-spacing="1.8">{label}</text>'
        )
        if name != "peek":
            chunks.append(
                f'<line x1="{x + 24}" y1="{foot}" x2="{x + panel_w - 24}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="6 6"/>'
            )
        else:
            edge_x = cx - rig.CX * scale + rig.PEEK_EDGE * scale
            chunks.append(
                f'<rect x="{edge_x:.1f}" y="{y + 70}" width="10" height="{panel_h - 120}" rx="3" fill="#E8E2D6" stroke="#C8BBA8" stroke-width="1.5"/>'
            )
        lift = 36 if name in ("fall", "react", "grab") else 0
        chunks.append(place_pose(pose, cx, foot - lift, scale))
    return page(width, height, "\n".join(chunks))


def render(html: Path, png: Path, width: int, height: int) -> None:
    url = "file:///" + str(html.resolve()).replace("\\", "/")
    cmd = [
        str(edge_path()),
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
    render(turn_html, ROOT / "totoro_full_display.png", 3200, 1560)
    render(pose_html, ROOT / "totoro_side_panel.png", 3200, 1960)
    print("wrote", turn_html)
    print("wrote", pose_html)
    print("wrote", ROOT / "totoro_full_display.png")
    print("wrote", ROOT / "totoro_side_panel.png")


if __name__ == "__main__":
    main()
