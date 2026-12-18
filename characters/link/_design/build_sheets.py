"""Compose Link's turnaround sheet, pose sheet, and reusable rig, then render PNGs."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(r"C:\Users\const\Documents\GitProjects\LinkClick\characters\link")
DESIGN = ROOT / "_design"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

STROKE = (
    'stroke="#2A1F18" stroke-width="6.5" stroke-linejoin="round" '
    'stroke-linecap="round" paint-order="stroke fill"'
)


def extract_group(text: str, gid: str) -> str:
    match = re.search(rf'<g\b[^>]*\bid="{gid}"[^>]*>', text)
    if not match:
        raise SystemExit(f"missing group #{gid}")
    start = match.start()
    index = match.end()
    depth = 1
    while depth:
        token = re.search(r"<g\b|</g>", text[index:])
        if not token:
            raise SystemExit(f"unclosed group #{gid}")
        index += token.end()
        depth += -1 if token.group(0).startswith("</") else 1
    group = text[start:index]
    # Drop a positioning transform on the opening tag only. Nested pose
    # transforms (a hanging tilt, a tilted cap) must survive.
    open_end = group.find(">") + 1
    opening = re.sub(r'\s+transform="[^"]*"', "", group[:open_end], count=1)
    return opening + group[open_end:]


def load() -> dict[str, str]:
    front = (DESIGN / "preview_front.html").read_text(encoding="utf-8")
    views = (DESIGN / "preview_views.html").read_text(encoding="utf-8")
    poses = (DESIGN / "poses_art.html").read_text(encoding="utf-8")
    parts = {
        "link-front": extract_group(front, "link-front"),
        "view-side": extract_group(views, "view-side"),
        "view-threeq": extract_group(views, "view-threeq"),
        "view-back": extract_group(views, "view-back"),
        "eye-open": extract_group(views, "eye-open"),
        "bangs-front": extract_group(poses, "bangs-front"),
    }
    for gid in (
        "pose-walk",
        "pose-sit",
        "pose-grab",
        "pose-fall",
        "pose-peek",
        "pose-react",
        "pose-sleep",
    ):
        parts[gid] = extract_group(poses, gid)
    return parts


DEFS = """
<radialGradient id="iris" cx="36%" cy="30%" r="70%">
  <stop offset="0%" stop-color="#D7F1FF"/>
  <stop offset="28%" stop-color="#6AADF0"/>
  <stop offset="62%" stop-color="#2B6FCB"/>
  <stop offset="100%" stop-color="#14357A"/>
</radialGradient>
<radialGradient id="blush" cx="50%" cy="50%" r="50%">
  <stop offset="0%" stop-color="#F4A090" stop-opacity="0.85"/>
  <stop offset="100%" stop-color="#F4A090" stop-opacity="0"/>
</radialGradient>
"""

SWATCHES = [
    ("Cap", "#2E8B47"),
    ("Shadow", "#1E6633"),
    ("Highlight", "#52B86B"),
    ("Hair", "#F4C84A"),
    ("Hair shade", "#D69F2A"),
    ("Hair light", "#FFE68A"),
    ("Cream", "#F3EDE0"),
    ("Belt", "#6B4226"),
    ("Buckle", "#E8B931"),
    ("Boot", "#5A341D"),
    ("Skin", "#F6C9A0"),
    ("Blush", "#F0A08A"),
    ("Iris", "#2B6FCB"),
    ("Line", "#2A1F18"),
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
            f'<rect x="{cursor}" y="{y}" width="28" height="28" rx="7" fill="{color}" stroke="#2A1F18" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 13}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700" fill="#2A1F18">{name}</text>'
        )
        parts.append(
            f'<text x="{cursor + 36}" y="{y + 27}" font-family="Segoe UI, sans-serif" font-size="11" fill="#8A8178">{color}</text>'
        )
        cursor += 148
    return "\n".join(parts)


def proportion_mark(x: int, y: int) -> str:
    return f"""
    <text x="{x}" y="{y + 18}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.4">PROPORTIONS</text>
    <text x="{x}" y="{y + 52}" font-family="Georgia, Palatino Linotype, serif" font-size="32" fill="#2A1F18">1 : 2.4</text>
    <text x="{x}" y="{y + 74}" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">head to body</text>
    <rect x="{x + 168}" y="{y + 16}" width="18" height="20" rx="3" fill="#F4C84A" stroke="#2A1F18" stroke-width="1.4"/>
    <rect x="{x + 168}" y="{y + 36}" width="18" height="48" rx="3" fill="#2E8B47" stroke="#2A1F18" stroke-width="1.4"/>
    """


def panel(x, y, w, h) -> str:
    return f"""
    <rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="22" fill="#2A1F18" opacity="0.06"/>
    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="22" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>
    """


def place(group: str, cx: float, foot: float, ax: float, ay: float, scale: float) -> str:
    return (
        f'<g transform="translate({cx:.2f},{foot:.2f}) scale({scale}) '
        f'translate({-ax:.2f},{-ay:.2f})">{group}</g>'
    )


def page(width: int, height: int, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Link character sheet</title>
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


def build_turnaround(parts: dict[str, str]) -> str:
    width, height = 3200, 1520
    margin, gap = 44, 22
    panel_w = (width - margin * 2 - gap * 3) // 4
    panel_y, panel_h = 236, 1244
    foot = panel_y + panel_h - 36
    scale = 1.14
    views = [
        ("link-front", 246, 900, "01", "FRONT"),
        ("view-side", 236, 900, "02", "SIDE"),
        ("view-threeq", 250, 900, "03", "3/4 VIEW"),
        ("view-back", 246, 900, "04", "BACK"),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F8F9FB"/>',
        grid(width, height),
        '<text x="56" y="78" font-family="Georgia, Palatino Linotype, serif" font-size="58" fill="#2A1F18">LINK</text>',
        '<text x="210" y="64" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#2E8B47" letter-spacing="2.4">CLASSIC HERO</text>',
        '<text x="210" y="88" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.4">FULL CHARACTER DISPLAY  ·  TURNAROUND SHEET  ·  PHASE 1</text>',
        '<rect x="48" y="118" width="3104" height="96" rx="18" fill="#FFFFFF" stroke="#E6E8EC" stroke-width="2"/>',
        '<text x="72" y="148" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700" fill="#8A8178" letter-spacing="1.8">COLOR PALETTE</text>',
        swatch_row(72, 162),
        proportion_mark(2488, 124),
        '<defs>',
        DEFS,
        parts["eye-open"],
        "</defs>",
    ]
    for index, (gid, ax, ay, num, label) in enumerate(views):
        x = margin + index * (panel_w + gap)
        cx = x + panel_w / 2
        chunks.append(panel(x, panel_y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#2E8B47" letter-spacing="1.5">{num}</text>'
        )
        chunks.append(
            f'<text x="{x + 58}" y="{panel_y + 40}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2A1F18" letter-spacing="2.2">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 36}" y1="{foot}" x2="{x + panel_w - 36}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="7 7"/>'
        )
        chunks.append(place(parts[gid], cx, foot, ax, ay, scale))
    chunks.append(
        '<text x="56" y="1504" font-family="Segoe UI, sans-serif" font-size="13" fill="#8A8178">Shared foot baseline  ·  Head-to-body ratio 1 : 2.4  ·  Outline #2A1F18  ·  Vector rig in _design/link_rig.svg</text>'
    )
    return page(width, height, "\n".join(chunks))


def build_poses(parts: dict[str, str]) -> str:
    width, height = 3200, 1920
    margin, gap = 40, 18
    panel_w = (width - margin * 2 - gap * 3) // 4
    top = 132
    panel_h = (height - top - 36 - gap) // 2
    scale = 0.8
    # anchor x, anchor y. A higher anchor y floats the pose above the floor line.
    cells = [
        ("link-front", 246, 900, "IDLE", "alert"),
        ("pose-walk", 268, 900, "WALK", "stride"),
        ("pose-sit", 246, 900, "SIT", "sill"),
        ("pose-grab", 246, 980, "GRAB", "lifted"),
        ("pose-fall", 246, 980, "FALL", "air"),
        ("pose-peek", 390, 900, "PEEK", "edge"),
        ("pose-react", 246, 960, "REACT", "hop"),
        ("pose-sleep", 280, 910, "SLEEP", "floor"),
    ]
    chunks = [
        f'<rect width="{width}" height="{height}" fill="#F8F9FB"/>',
        grid(width, height),
        '<text x="48" y="62" font-family="Georgia, Palatino Linotype, serif" font-size="46" fill="#2A1F18">LINK</text>',
        '<text x="176" y="50" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700" fill="#2E8B47" letter-spacing="2">CORE MOVESET</text>',
        '<text x="176" y="74" font-family="Segoe UI, sans-serif" font-size="16" fill="#8A8178" letter-spacing="1.2">SIDE IMAGE PANEL  ·  POSE SHEET  ·  SAME RIG AND PALETTE</text>',
        '<defs>',
        DEFS,
        parts["eye-open"],
        parts["bangs-front"],
        "</defs>",
    ]
    for index, (gid, ax, ay, label, _kind) in enumerate(cells):
        col, row = index % 4, index // 4
        x = margin + col * (panel_w + gap)
        y = top + row * (panel_h + gap)
        foot = y + panel_h - 34
        cx = x + panel_w / 2
        chunks.append(panel(x, y, panel_w, panel_h))
        chunks.append(
            f'<text x="{x + 28}" y="{y + 38}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#2A1F18" letter-spacing="2.4">{label}</text>'
        )
        chunks.append(
            f'<line x1="{x + 32}" y1="{foot}" x2="{x + panel_w - 32}" y2="{foot}" stroke="#E4D8C4" stroke-width="2" stroke-dasharray="6 6"/>'
        )
        chunks.append(place(parts[gid], cx, foot, ax, ay, scale))
    return page(width, height, "\n".join(chunks))


def build_rig(parts: dict[str, str]) -> str:
    order = [
        "eye-open",
        "bangs-front",
        "link-front",
        "view-side",
        "view-threeq",
        "view-back",
        "pose-walk",
        "pose-sit",
        "pose-grab",
        "pose-fall",
        "pose-peek",
        "pose-react",
        "pose-sleep",
    ]
    body = "\n".join(parts[name] for name in order)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">
  <desc>Link cel-shaded chibi rig. Named groups are the reusable sources for turnaround views and poses. Nested groups inside link-front: body-front, head-front, eyes-happy, mouth-smile. Shared symbols: eye-open, bangs-front. Illustration source: redraw_art.py. Anchor notes are in build_sheets.py. Re-render sheets with render.ps1.</desc>
  <defs>
    {DEFS}
    {body}
  </defs>
  <rect width="1600" height="900" fill="#F8F9FB"/>
  <text x="80" y="120" font-family="Georgia, serif" font-size="54" fill="#2A1F18">Link vector rig</text>
  <text x="80" y="170" font-family="Segoe UI, sans-serif" font-size="20" fill="#8A8178">Groups live in defs. Reference them with use href="#link-front" and the pose/view ids.</text>
  <use href="#link-front" transform="translate(80,220) scale(0.55)"/>
  <use href="#view-side" transform="translate(420,220) scale(0.55)"/>
  <use href="#view-threeq" transform="translate(760,230) scale(0.5)"/>
  <use href="#view-back" transform="translate(1120,230) scale(0.55)"/>
</svg>
"""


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
    parts = load()
    turn_html = DESIGN / "turnaround.html"
    pose_html = DESIGN / "poses.html"
    rig = DESIGN / "link_rig.svg"
    turn_html.write_text(build_turnaround(parts), encoding="utf-8")
    pose_html.write_text(build_poses(parts), encoding="utf-8")
    rig.write_text(build_rig(parts), encoding="utf-8")
    render(turn_html, ROOT / "link_full_display.png", 3200, 1520)
    render(pose_html, ROOT / "link_side_panel.png", 3200, 1920)
    print("wrote", turn_html)
    print("wrote", pose_html)
    print("wrote", rig)


if __name__ == "__main__":
    main()
