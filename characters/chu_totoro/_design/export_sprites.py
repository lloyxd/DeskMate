"""Export Chu-Totoro sprite strips through headless Edge + canvas alpha.

Re-run from this folder:

    python export_sprites.py
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import chu_rig as rig

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
SPRITE_DIR = ROOT / "sprites"
CHAR_JSON = ROOT / "character.json"

CELL = rig.CELL
FOOT_Y = 176
SIT_Y = 124
GRAB = (96, 70)
PEEK_X = 58

STATES = {
    "idle": {"sprite": "sprites/idle.png", "frames": 8, "fps": 8, "loop": True, "directional": False},
    "walk": {"sprite": "sprites/walk.png", "frames": 10, "fps": 12, "loop": True, "directional": True},
    "sit": {"sprite": "sprites/sit.png", "frames": 8, "fps": 6, "loop": True, "directional": False},
    "grab": {"sprite": "sprites/grab.png", "frames": 8, "fps": 10, "loop": True, "directional": False},
    "fall": {"sprite": "sprites/fall.png", "frames": 8, "fps": 10, "loop": True, "directional": False},
    "land": {"sprite": "sprites/land.png", "frames": 6, "fps": 12, "loop": False, "directional": False},
    "peek": {"sprite": "sprites/peek.png", "frames": 8, "fps": 6, "loop": True, "directional": True},
    "react": {"sprite": "sprites/react.png", "frames": 8, "fps": 12, "loop": False, "directional": False},
    "sleep": {"sprite": "sprites/sleep.png", "frames": 10, "fps": 4, "loop": True, "directional": False},
}
CUSTOM = {
    "sack_trot": {"sprite": "sprites/sack_trot.png", "frames": 10, "fps": 14, "loop": True, "directional": True},
    "glance_startle": {
        "sprite": "sprites/glance_startle.png",
        "frames": 8,
        "fps": 10,
        "loop": False,
        "directional": False,
        "chain_next": "sack_trot",
    },
    "acorn_hop": {
        "sprite": "sprites/acorn_hop.png",
        "frames": 8,
        "fps": 12,
        "loop": False,
        "directional": False,
        "chain_next": "idle",
    },
}
ALL_SPECS = {**STATES, **CUSTOM}


def edge_path() -> Path:
    for candidate in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.is_file():
            return candidate
    raise SystemExit("Microsoft Edge was not found; sprite export needs headless Edge.")


def _idle(i: int) -> rig.Pose:
    breath = (0.00, 0.025, 0.045, 0.035, 0.015, 0.00, -0.01, 0.00)[i]
    ear_l = (0, -2, -3, 6, 2, 0, -1, 0)[i]
    ear_r = (2, 1, 0, -3, 1, 2, 0, 2)[i]
    sack_y = (0.0, 0.6, 1.2, 0.8, 0.2, -0.4, 0.2, 0.0)[i]
    return rig.pose(
        view="threeq",
        body_sy=1.0 + breath,
        body_sx=1.0 - breath * 0.45,
        ear_l=ear_l,
        ear_r=ear_r,
        sack_y=sack_y,
        sack_rot=(-4, -2, 0, 2, 1, -1, -3, -4)[i],
        eye="blink" if i == 6 else "open",
        pupil_x=(0.5, 0.6, 0.4, 0.8, 0.5, 0.3, 0.5, 0.5)[i],
        tail=(-4, -2, 0, 3, 1, -2, -3, -4)[i],
    )


def _walk_like(i: int, hurried: bool = False) -> rig.Pose:
    # Two-step waddle. Sack lags ~2 frames and slaps on contact.
    squash = (1.08, 1.10, 0.98, 0.94, 1.08, 1.10, 0.98, 0.94, 1.02, 1.05)
    stretch = (0.92, 0.90, 1.03, 1.08, 0.92, 0.90, 1.03, 1.08, 1.00, 0.95)
    lift = (0, 1, -3, -6, 0, 1, -3, -6, -2, 0)
    bob = (2, 3, -1, -3, 2, 3, -1, -3, 0, 1)
    foot_l = ((-4, 0), (-2, 1), (2, -2), (6, -1), (4, 0), (1, 0), (-3, -2), (-6, -1), (-5, 0), (-4, 0))
    foot_r = ((4, 0), (2, 0), (-3, -2), (-6, -1), (-4, 0), (-2, 1), (2, -2), (6, -1), (5, 0), (4, 0))
    sack_y = (3.5, 4.2, 1.0, -3.5, -1.0, 3.8, 4.4, 1.2, -3.2, 1.5)  # lagged slap
    sack_rot = (10, 14, 6, -8, -4, 12, 15, 5, -10, 4)
    sack_sy = (0.88, 0.84, 1.02, 1.10, 1.00, 0.88, 0.84, 1.02, 1.08, 0.94)
    lean = 8 if hurried else 3
    return rig.pose(
        view="side",
        body_sx=squash[i],
        body_sy=stretch[i],
        lift=lift[i],
        head_dy=bob[i],
        lean=lean + (2 if i in (3, 7) else 0),
        ear_l=(-8, -10, -2, 6, -6, -10, -2, 6, 0, -6)[i],
        ear_r=(-4, -8, 0, 8, -4, -8, 0, 8, 2, -4)[i],
        foot_l=foot_l[i],
        foot_r=foot_r[i],
        sack_y=sack_y[i] - (2 if hurried else 0),
        sack_x=(-2, -3, 0, 3, 2, -2, -3, 0, 4, 1)[i],
        sack_rot=sack_rot[i],
        sack_sy=sack_sy[i],
        sack_sx=2.0 - sack_sy[i],
        tail=(8, 10, 2, -6, 6, 10, 2, -6, 0, 6)[i],
        pupil_x=1.1,
        mouth="smile" if hurried else "none",
        acorn=hurried and i in (3, 4, 7, 8),
    )


def _sit(i: int) -> rig.Pose:
    swing = (-10, -4, 6, 12, 6, -2, -8, -10)[i]
    return rig.pose(
        view="threeq",
        sit=True,
        foot_y=SIT_Y,
        body_sy=1.0 + (0.00, 0.02, 0.03, 0.02, 0.00, 0.015, 0.025, 0.00)[i],
        ear_l=(-2, 0, 3, 1, -1, 2, 0, -2)[i],
        ear_r=(2, 1, -2, 0, 2, -1, 1, 2)[i],
        foot_l=(swing * 0.15, swing * 0.08),
        foot_r=(-swing * 0.12, -swing * 0.06),
        sack_x=-28,
        sack_y=18,
        sack_rot=-22,
        sack_behind=False,
        eye="blink" if i == 5 else "open",
        mouth="smile",
        tail=swing * 0.2,
    )


def _grab(i: int) -> rig.Pose:
    swing = (-8, -3, 4, 9, 5, -1, -6, -8)[i]
    kick = (6, 2, -5, -8, -3, 3, 7, 6)[i]
    return rig.pose(
        view="front",
        grab=True,
        foot_y=148,
        lift=-8,
        body_sy=1.06,
        body_sx=0.96,
        body_rot=swing,
        ear_l=-12 + swing * 0.3,
        ear_r=-10 - swing * 0.3,
        foot_l=(kick * 0.4, kick * 0.15),
        foot_r=(-kick * 0.35, -kick * 0.12),
        sack_x=10 + swing * 1.4,
        sack_y=6 + abs(swing) * 0.4,
        sack_rot=swing * 2.2,
        sack_behind=False,
        eye="wide",
        mouth="o",
        tail=-swing,
    )


def _fall(i: int) -> rig.Pose:
    sway = (-6, -3, 1, 5, 6, 3, -1, -5)[i]
    return rig.pose(
        view="threeq",
        foot_y=158,
        lift=-10,
        body_rot=sway,
        body_sy=1.04,
        ear_l=-16 + sway,
        ear_r=-14 - sway,
        foot_l=(-2, 4),
        foot_r=(3, 5),
        sack_x=-18 - sway,
        sack_y=-10,
        sack_rot=-28 - sway,
        sack_sy=1.12,
        sack_sx=0.90,
        eye="wide",
        mouth="o",
        tail=sway,
    )


def _land(i: int) -> rig.Pose:
    specs = (
        dict(sx=0.97, sy=1.03, lift=-3, sack_y=-8, sack_rot=-16, ear=-10, eye="wide"),
        dict(sx=1.14, sy=0.82, lift=4, sack_y=8, sack_rot=18, ear=12, eye="wide"),
        dict(sx=1.10, sy=0.86, lift=2, sack_y=10, sack_rot=14, ear=8, eye="open"),
        dict(sx=0.97, sy=1.04, lift=-3, sack_y=-4, sack_rot=-8, ear=-6, eye="open"),
        dict(sx=1.04, sy=0.96, lift=1, sack_y=2, sack_rot=4, ear=2, eye="open"),
        dict(sx=1.00, sy=1.00, lift=0, sack_y=0, sack_rot=-4, ear=0, eye="open"),
    )[i]
    return rig.pose(
        view="threeq",
        body_sx=specs["sx"],
        body_sy=specs["sy"],
        lift=specs["lift"],
        ear_l=specs["ear"],
        ear_r=specs["ear"] * 0.8,
        sack_y=specs["sack_y"],
        sack_rot=specs["sack_rot"],
        sack_sy=0.86 if i in (1, 2) else 1.0,
        eye=specs["eye"],
        mouth="smile" if i >= 4 else "none",
    )


def _peek(i: int) -> rig.Pose:
    bob = (0, -3, -1, -4, -2, 0, -2, 0)[i]
    return rig.pose(
        view="threeq",
        peek=True,
        peek_edge=PEEK_X,
        clip_id=f"peek-{i}",
        cx=78,
        lift=bob,
        head_dx=4 + (0, 3, 1, 4, 2, 0, 2, 0)[i],
        ear_l=(-4, 2, 0, 6, 1, -2, 3, -4)[i],
        ear_r=(2, 6, 3, 8, 4, 1, 5, 2)[i],
        eye="blink" if i == 6 else "wide",
        pupil_x=1.4,
        sack_behind=True,
        sack_x=-20,
        opacity=1.0,
    )


def _react(i: int) -> rig.Pose:
    keys = (
        dict(sx=1.10, sy=0.88, lift=2, eye="wide", mouth="o", sack_y=2, hop=0),
        dict(sx=1.12, sy=0.84, lift=3, eye="wide", mouth="o", sack_y=4, hop=0),
        dict(sx=0.96, sy=1.04, lift=-2, eye="wide", mouth="o", sack_y=-6, hop=-8),
        dict(sx=0.97, sy=1.03, lift=-3, eye="happy", mouth="grin", sack_y=-10, hop=-12),
        dict(sx=0.98, sy=1.02, lift=-4, eye="happy", mouth="grin", sack_y=-8, hop=-6),
        dict(sx=1.08, sy=0.90, lift=2, eye="happy", mouth="grin", sack_y=6, hop=0),
        dict(sx=1.03, sy=0.97, lift=0, eye="open", mouth="smile", sack_y=2, hop=0),
        dict(sx=1.00, sy=1.00, lift=0, eye="open", mouth="smile", sack_y=0, hop=0),
    )[i]
    return rig.pose(
        view="threeq",
        body_sx=keys["sx"],
        body_sy=keys["sy"],
        lift=keys["lift"],
        ear_l=-14 if i < 3 else (8 if i < 6 else 0),
        ear_r=-12 if i < 3 else (10 if i < 6 else 2),
        sack_y=keys["sack_y"],
        sack_rot=(-6, 8, -18, -22, -10, 16, 4, -4)[i],
        eye=keys["eye"],
        mouth=keys["mouth"],
        tail=(0, 4, -8, -10, -4, 8, 2, 0)[i],
    )


def _sleep(i: int) -> rig.Pose:
    breath = (0.00, 0.02, 0.04, 0.05, 0.04, 0.02, 0.00, -0.01, 0.00, 0.01)[i]
    zzz = (0.2, 0.35, 0.5, 0.7, 0.85, 1.0, 0.8, 0.55, 0.35, 0.2)[i]
    return rig.pose(
        sleep=True,
        body_sx=1.0 + breath * 0.4,
        body_sy=1.0 + breath,
        ear_l=(-8, -7, -6, -6, -7, -8, -10, -8, -8, -8)[i],
        ear_r=(6, 6, 5, 4, 5, 6, 8, 6, 6, 6)[i],
        sack_y=(2, 2.4, 3, 3.2, 2.8, 2.2, 1.8, 1.6, 1.8, 2)[i],
        zzz=zzz,
        eye="sleep",
    )


def _glance(i: int) -> rig.Pose:
    keys = (
        dict(sx=1.08, sy=0.92, lift=1, glance=0.0, ear=0, sack_rot=4, eye="open"),
        dict(sx=1.12, sy=0.86, lift=2, glance=0.1, ear=-4, sack_rot=10, eye="wide"),
        dict(sx=1.04, sy=0.96, lift=0, glance=0.7, ear=-16, sack_rot=18, eye="wide"),
        dict(sx=1.00, sy=1.00, lift=0, glance=1.0, ear=-18, sack_rot=22, eye="wide"),
        dict(sx=1.00, sy=1.00, lift=0, glance=1.0, ear=-16, sack_rot=16, eye="wide"),
        dict(sx=1.06, sy=0.92, lift=2, glance=0.6, ear=-8, sack_rot=8, eye="wide"),
        dict(sx=1.10, sy=0.88, lift=3, glance=0.2, ear=-2, sack_rot=2, eye="open"),
        dict(sx=1.08, sy=0.90, lift=2, glance=0.0, ear=4, sack_rot=-4, eye="open"),
    )[i]
    return rig.pose(
        view="side",
        body_sx=keys["sx"],
        body_sy=keys["sy"],
        lift=keys["lift"],
        glance=keys["glance"],
        ear_l=keys["ear"],
        ear_r=keys["ear"] + 2,
        sack_rot=keys["sack_rot"],
        sack_y=abs(keys["sack_rot"]) * 0.15,
        eye=keys["eye"],
        mouth="o" if 2 <= i <= 5 else "none",
        lean=-4 if i >= 5 else 0,
        pupil_x=-1.2 if i in (3, 4) else 0.8,
    )


def _acorn_hop(i: int) -> rig.Pose:
    keys = (
        dict(sx=1.10, sy=0.88, lift=2, sack_y=3, sack_rot=8),
        dict(sx=0.96, sy=1.04, lift=-2, sack_y=-2, sack_rot=-6),
        dict(sx=0.97, sy=1.03, lift=-3, sack_y=-8, sack_rot=-16),
        dict(sx=0.98, sy=1.02, lift=-3, sack_y=-10, sack_rot=-20),
        dict(sx=1.00, sy=1.00, lift=-5, sack_y=-6, sack_rot=-10),
        dict(sx=1.12, sy=0.84, lift=3, sack_y=8, sack_rot=16),
        dict(sx=1.04, sy=0.96, lift=0, sack_y=3, sack_rot=6),
        dict(sx=1.00, sy=1.00, lift=0, sack_y=0, sack_rot=-4),
    )[i]
    return rig.pose(
        view="side",
        body_sx=keys["sx"],
        body_sy=keys["sy"],
        lift=keys["lift"],
        sack_y=keys["sack_y"],
        sack_rot=keys["sack_rot"],
        ear_l=(-4, -10, -14, -12, -6, 10, 2, 0)[i],
        ear_r=(-2, -8, -12, -10, -4, 12, 3, 2)[i],
        eye="happy" if 2 <= i <= 4 else "open",
        mouth="grin" if 2 <= i <= 5 else "smile",
        foot_l=(0, -4 if 2 <= i <= 4 else 0),
        foot_r=(0, -3 if 2 <= i <= 4 else 0),
    )


BUILDERS = {
    "idle": _idle,
    "walk": lambda i: _walk_like(i, False),
    "sit": _sit,
    "grab": _grab,
    "fall": _fall,
    "land": _land,
    "peek": _peek,
    "react": _react,
    "sleep": _sleep,
    "sack_trot": lambda i: _walk_like(i, True),
    "glance_startle": _glance,
    "acorn_hop": _acorn_hop,
}


def build_svgs() -> dict[str, list[str]]:
    out = {}
    for name, spec in ALL_SPECS.items():
        builder = BUILDERS[name]
        out[name] = [rig.svg_doc(builder(i)) for i in range(spec["frames"])]
    return out


def render_strips(svgs: dict[str, list[str]]) -> dict[str, bytes]:
    payload = json.dumps(svgs).replace("<", "\\u003c")
    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>html,body{{margin:0;background:transparent}}</style>
</head>
<body>
<pre id="out">PENDING</pre>
<script type="application/json" id="jobs">{payload}</script>
<script>
const jobs = JSON.parse(document.getElementById("jobs").textContent);
function loadSvg(svg) {{
  return new Promise((resolve, reject) => {{
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("svg image failed"));
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }});
}}
(async () => {{
  try {{
    const out = {{}};
    for (const name of Object.keys(jobs)) {{
      const frames = jobs[name];
      const canvas = document.createElement("canvas");
      canvas.width = frames.length * {CELL};
      canvas.height = {CELL};
      const ctx = canvas.getContext("2d", {{alpha: true}});
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (let i = 0; i < frames.length; i++) {{
        const img = await loadSvg(frames[i]);
        ctx.drawImage(img, i * {CELL}, 0, {CELL}, {CELL});
      }}
      out[name] = canvas.toDataURL("image/png");
    }}
    document.getElementById("out").textContent = "BEGIN_SPRITES\\n" + JSON.stringify(out) + "\\nEND_SPRITES";
  }} catch (err) {{
    document.getElementById("out").textContent = "SPRITE_ERROR " + (err && err.stack ? err.stack : err);
  }}
}})();
</script>
</body>
</html>
"""
    tmp = Path(tempfile.mkdtemp(prefix="chu-export-"))
    html_path = tmp / "strips.html"
    user_dir = tmp / "edge-profile"
    html_path.write_text(html, encoding="utf-8")
    url = "file:///" + html_path.resolve().as_posix()
    cmd = [
        str(edge_path()),
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--hide-scrollbars",
        "--allow-file-access-from-files",
        "--virtual-time-budget=60000",
        "--dump-dom",
        f"--user-data-dir={user_dir}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=180)
        text = proc.stdout.decode("utf-8", errors="replace")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    match = re.search(r'<pre id="out">(.*?)</pre>', text, re.DOTALL)
    if not match:
        tail = text[-1500:] if text else proc.stderr.decode("utf-8", errors="replace")[-1500:]
        raise SystemExit(f"Edge did not return a sprite document.\n{tail}")
    body = match.group(1).strip()
    if body.startswith("SPRITE_ERROR") or body == "PENDING" or "BEGIN_SPRITES" not in body:
        raise SystemExit(f"Edge sprite render failed:\n{body[:2000]}")
    raw = body.split("BEGIN_SPRITES", 1)[1].split("END_SPRITES", 1)[0].strip()
    encoded = json.loads(raw)
    pngs: dict[str, bytes] = {}
    for name, data_url in encoded.items():
        pngs[name] = base64.b64decode(data_url.split(",", 1)[1])
    return pngs


def paeth(left: int, up: int, upper_left: int) -> int:
    estimate = left + up - upper_left
    dist_left = abs(estimate - left)
    dist_up = abs(estimate - up)
    dist_upper_left = abs(estimate - upper_left)
    if dist_left <= dist_up and dist_left <= dist_upper_left:
        return left
    if dist_up <= dist_upper_left:
        return up
    return upper_left


def decode_png(data: bytes) -> tuple[int, int, int, int, list[bytearray]]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("not a PNG")
    pos = 8
    width = height = color_type = bit_depth = interlace = None
    idat = []
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        kind = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat.append(chunk)
        elif kind == b"IEND":
            break
    if interlace:
        raise SystemExit("interlaced PNG is not expected from canvas export")
    if color_type != 6 or bit_depth != 8:
        raise SystemExit(f"expected 8-bit RGBA, got color={color_type} depth={bit_depth}")
    raw = zlib.decompress(b"".join(idat))
    stride = width * 4
    rows: list[bytearray] = []
    index = 0
    prev = bytearray(stride)
    for _y in range(height):
        filter_type = raw[index]
        index += 1
        scan = bytearray(raw[index : index + stride])
        index += stride
        recon = bytearray(stride)
        for x in range(stride):
            left = recon[x - 4] if x >= 4 else 0
            up = prev[x]
            upper_left = prev[x - 4] if x >= 4 else 0
            value = scan[x]
            if filter_type == 0:
                recon[x] = value
            elif filter_type == 1:
                recon[x] = (value + left) & 255
            elif filter_type == 2:
                recon[x] = (value + up) & 255
            elif filter_type == 3:
                recon[x] = (value + ((left + up) // 2)) & 255
            elif filter_type == 4:
                recon[x] = (value + paeth(left, up, upper_left)) & 255
            else:
                raise SystemExit(f"bad png filter {filter_type}")
        rows.append(recon)
        prev = recon
    return width, height, color_type, bit_depth, rows


def alpha_at(rows: list[bytearray], x: int, y: int) -> int:
    return rows[y][x * 4 + 3]


def cell_bounds(rows: list[bytearray], frame: int, threshold: int = 16) -> tuple[int, int, int, int] | None:
    x0 = frame * CELL
    min_x, min_y, max_x, max_y = CELL, CELL, -1, -1
    for y in range(CELL):
        row = rows[y]
        for x in range(CELL):
            if row[(x0 + x) * 4 + 3] >= threshold:
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if max_x < 0:
        return None
    return min_x, min_y, max_x, max_y


def lowest_opaque(rows: list[bytearray], frame: int, threshold: int = 128) -> int | None:
    x0 = frame * CELL
    for y in range(CELL - 1, -1, -1):
        row = rows[y]
        for x in range(x0, x0 + CELL):
            if row[x * 4 + 3] >= threshold:
                return y
    return None


def leftmost(rows: list[bytearray], frame: int, threshold: int = 32) -> tuple[int, int] | None:
    x0 = frame * CELL
    for x in range(CELL):
        for y in range(CELL):
            if rows[y][(x0 + x) * 4 + 3] >= threshold:
                return x, y
    return None


def verify(pngs: dict[str, bytes], anchors: dict) -> list[str]:
    errors: list[str] = []
    decoded = {}
    print("\nVerification")
    for name, spec in ALL_SPECS.items():
        width, height, color_type, bit_depth, rows = decode_png(pngs[name])
        decoded[name] = rows
        expected_w = spec["frames"] * CELL
        print(f"  {name}: {width}x{height} color={color_type} depth={bit_depth}")
        if (width, height) != (expected_w, CELL):
            errors.append(f"{name}: size {width}x{height}, expected {expected_w}x{CELL}")
        if color_type != 6 or bit_depth != 8:
            errors.append(f"{name}: not 8-bit RGBA")
        corners = (
            alpha_at(rows, 0, 0),
            alpha_at(rows, width - 1, 0),
            alpha_at(rows, 0, height - 1),
            alpha_at(rows, width - 1, height - 1),
        )
        if any(c != 0 for c in corners):
            errors.append(f"{name}: corner alpha {corners} (want 0)")
        for frame in range(spec["frames"]):
            x0 = frame * CELL
            border = 0
            for x in range(x0, x0 + CELL):
                border += rows[0][x * 4 + 3] + rows[CELL - 1][x * 4 + 3]
            for y in range(CELL):
                border += rows[y][x0 * 4 + 3] + rows[y][(x0 + CELL - 1) * 4 + 3]
            bounds = cell_bounds(rows, frame, 16)
            opaque = 0
            for y in range(CELL):
                row = rows[y]
                for x in range(CELL):
                    if row[(x0 + x) * 4 + 3] >= 32:
                        opaque += 1
            if opaque < 400:
                errors.append(f"{name} frame {frame}: only {opaque} visible pixels")
            if bounds is None:
                errors.append(f"{name} frame {frame}: empty")
                continue
            min_x, min_y, max_x, max_y = bounds
            if min_x < 1 or min_y < 1 or max_x > CELL - 2 or max_y > CELL - 2 or border:
                errors.append(
                    f"{name} frame {frame}: clips the cell border "
                    f"bbox=({min_x},{min_y})-({max_x},{max_y}) border_alpha={border}"
                )
    idle_rows = decoded["idle"]
    foot = anchors["foot_y"]
    idle_low = max(lowest_opaque(idle_rows, i) or 0 for i in range(STATES["idle"]["frames"]))
    print(f"  idle lowest={idle_low} foot_y={foot}")
    if abs(idle_low - foot) > 3:
        errors.append(f"idle sole y {idle_low} != foot_y {foot}")
    sit_rows = decoded["sit"]
    sit_alpha = alpha_at(sit_rows, 96, anchors["sit_y"])
    print(f"  sit_y={anchors['sit_y']} alpha_at_center={sit_alpha}")
    if sit_alpha < 80:
        errors.append(f"sit_y {anchors['sit_y']} is not on the body (alpha {sit_alpha})")
    gx, gy = anchors["grab_point"]
    grab_alpha = alpha_at(decoded["grab"], gx, gy)
    print(f"  grab_point=[{gx},{gy}] alpha={grab_alpha}")
    if grab_alpha < 80:
        errors.append(f"grab_point [{gx},{gy}] alpha {grab_alpha} is not on the body")
    grips = [leftmost(decoded["peek"], i) for i in range(STATES["peek"]["frames"])]
    print(f"  peek leftmost={grips}")
    grip_xs = [g[0] for g in grips if g]
    if not grip_xs:
        errors.append("peek has no pixels")
    elif abs(min(grip_xs) - anchors["peek_edge_x"]) > 2:
        errors.append(f"peek_edge_x {anchors['peek_edge_x']} != leftmost {min(grip_xs)}")
    return errors


def measure_anchors(pngs: dict[str, bytes]) -> dict:
    _w, _h, _c, _d, idle_rows = decode_png(pngs["idle"])
    _w, _h, _c, _d, peek_rows = decode_png(pngs["peek"])
    foot = max(lowest_opaque(idle_rows, i) or 0 for i in range(STATES["idle"]["frames"]))
    grip = leftmost(peek_rows, 0)
    peek_x = grip[0] if grip else PEEK_X
    return {
        "foot_y": int(foot),
        "sit_y": SIT_Y,
        "grab_point": [GRAB[0], GRAB[1]],
        "peek_edge_x": int(peek_x),
    }


def write_manifest(anchors: dict) -> None:
    manifest = {
        "schema_version": "1.0",
        "id": "chu_totoro",
        "name": "Chu-Totoro",
        "description": "Medium blue Totoro with a tan acorn sack, brisk waddle-trot desktop companion.",
        "frame_size": [CELL, CELL],
        "default_scale": 0.75,
        "facing_default": "right",
        "anchors": anchors,
        "states": STATES,
        "extensions": {
            "custom_states": CUSTOM,
            "app_triggers": [],
            "idle_weights": {
                "idle": 3.0,
                "walk": 3.8,
                "sit": 1.6,
                "peek": 1.2,
                "sack_trot": 1.6,
                "glance_startle": 0.7,
                "acorn_hop": 0.8,
            },
            "animation": {
                "preset": "energetic_waddle",
                "crossfade_duration": 0.20,
                "walk_speed": 52,
                "gravity_scale": 1.0,
                "layers": {
                    "breathe": 0.9,
                    "idle_sway": 1.0,
                    "walk_bounce": 1.2,
                    "momentum_tilt": 1.15,
                    "grab_pendulum": 1.05,
                    "land_squash": 1.05,
                    "float_drift": 0.4,
                    "hop_squash": 0.55,
                    "jitter": 0.1,
                },
                "state_overrides": {
                    "idle": {"hold_seconds": [2.4, 5.0], "time_scale": 1.0},
                    "walk": {"velocity_scale": 0.9, "hold_seconds": [2.0, 4.5]},
                    "sit": {"hold_seconds": [3.0, 6.5], "crossfade": 0.28},
                    "peek": {"hold_seconds": [1.8, 3.4]},
                    "sack_trot": {"hold_seconds": [1.4, 2.8], "time_scale": 1.08, "velocity_scale": 1.0},
                    "glance_startle": {"chain_next": "sack_trot", "crossfade": 0.12},
                    "acorn_hop": {"chain_next": "idle", "crossfade": 0.14},
                    "land": {"chain_next": "idle", "crossfade": 0.08},
                    "react": {"crossfade": 0.10},
                    "sleep": {"hold_seconds": [6.0, 12.0], "time_scale": 0.85},
                },
            },
        },
    }
    CHAR_JSON.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    print("rendering Chu-Totoro sprite strips in headless Edge...", flush=True)
    pngs = render_strips(build_svgs())
    missing = [name for name in ALL_SPECS if name not in pngs]
    if missing:
        raise SystemExit(f"missing strips: {missing}")
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)
    for name, blob in pngs.items():
        (SPRITE_DIR / f"{name}.png").write_bytes(blob)
    anchors = measure_anchors(pngs)
    write_manifest(anchors)
    errors = verify(pngs, anchors)
    print("\nAnchors")
    print(json.dumps(anchors, indent=2))
    print("\nFiles")
    print(CHAR_JSON)
    for name in ALL_SPECS:
        path = SPRITE_DIR / f"{name}.png"
        print(f"{path}  {path.stat().st_size} bytes")
    if errors:
        print("\nFAILED")
        for err in errors:
            print(" -", err)
        raise SystemExit(1)
    print("\nPASSED all sprite checks")


if __name__ == "__main__":
    sys.path.insert(0, str(DESIGN))
    main()
