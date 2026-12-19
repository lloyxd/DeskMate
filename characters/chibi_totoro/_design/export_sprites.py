"""Export Chibi-Totoro sprite strips through headless Edge + canvas alpha.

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

import chibi_rig as rig

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
SPRITE_DIR = ROOT / "sprites"
CHAR_JSON = ROOT / "character.json"

CELL = rig.CELL
FOOT_Y = 146
SIT_Y = 108
GRAB = (80, 58)
PEEK_X = 48

STATES = {
    "idle": {"sprite": "sprites/idle.png", "frames": 8, "fps": 8, "loop": True, "directional": False},
    "walk": {"sprite": "sprites/walk.png", "frames": 9, "fps": 12, "loop": True, "directional": True},
    "sit": {"sprite": "sprites/sit.png", "frames": 8, "fps": 6, "loop": True, "directional": False},
    "grab": {"sprite": "sprites/grab.png", "frames": 6, "fps": 12, "loop": True, "directional": False},
    "fall": {"sprite": "sprites/fall.png", "frames": 8, "fps": 12, "loop": True, "directional": False},
    "land": {"sprite": "sprites/land.png", "frames": 6, "fps": 14, "loop": False, "directional": False},
    "peek": {"sprite": "sprites/peek.png", "frames": 8, "fps": 8, "loop": True, "directional": True},
    "react": {"sprite": "sprites/react.png", "frames": 8, "fps": 14, "loop": False, "directional": False},
    "sleep": {"sprite": "sprites/sleep.png", "frames": 8, "fps": 4, "loop": True, "directional": False},
}
CUSTOM = {
    "statue_freeze": {"sprite": "sprites/statue_freeze.png", "frames": 6, "fps": 8, "loop": True, "directional": False},
    "burst_scurry": {"sprite": "sprites/burst_scurry.png", "frames": 8, "fps": 16, "loop": True, "directional": True},
    "fade_sneak": {"sprite": "sprites/fade_sneak.png", "frames": 8, "fps": 8, "loop": True, "directional": True},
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
    breath = (0.00, 0.02, 0.035, 0.02, 0.00, 0.015, -0.01, 0.00)[i]
    return rig.pose(
        view="threeq",
        body_sy=1.0 + breath,
        body_sx=1.0 - breath * 0.4,
        ear_l=(0, -3, 2, 8, 1, -2, 0, 0)[i],
        ear_r=(2, 1, -2, -4, 6, 1, 0, 2)[i],
        sack_y=(0, 0.5, 1.0, 0.4, -0.3, 0.2, 0.4, 0)[i],
        eye="blink" if i == 6 else "open",
        pupil_x=(0.3, 0.8, 1.1, 0.4, -0.4, 0.2, 0.3, 0.3)[i],
        pupil_y=(0.3, 0.2, 0.1, 0.4, 0.5, 0.3, 0.3, 0.3)[i],
    )


def _walk(i: int) -> rig.Pose:
    # 3-step gait: hops 1-2, then squash + tall stretch on the third.
    keys = (
        dict(sx=1.10, sy=0.88, lift=1, ear=-8, sack_y=3, elen=0.92),
        dict(sx=0.94, sy=1.08, lift=-3, ear=4, sack_y=-1, elen=1.04),
        dict(sx=0.98, sy=1.02, lift=-4, ear=2, sack_y=-3, elen=1.00),
        dict(sx=1.10, sy=0.88, lift=1, ear=-8, sack_y=3.2, elen=0.92),
        dict(sx=0.94, sy=1.08, lift=-3, ear=4, sack_y=-1, elen=1.04),
        dict(sx=0.98, sy=1.02, lift=-4, ear=2, sack_y=-3, elen=1.00),
        dict(sx=1.16, sy=0.80, lift=3, ear=-12, sack_y=4, elen=0.86),
        dict(sx=0.90, sy=1.10, lift=0, ear=10, sack_y=-8, elen=1.12),
        dict(sx=0.94, sy=1.10, lift=-2, ear=4, sack_y=-6, elen=1.08),
    )[i]
    return rig.pose(
        view="side",
        body_sx=keys["sx"],
        body_sy=keys["sy"],
        lift=keys["lift"],
        ear_l=keys["ear"],
        ear_r=keys["ear"] + 2,
        ear_len=keys["elen"],
        sack_y=keys["sack_y"],
        sack_rot=(6, -4, -8, 6, -4, -8, 10, -14, -6)[i],
        lean=4,
        foot_l=(0, -3 if i in (2, 5, 8) else 0),
        foot_r=(0, -2 if i in (2, 5, 8) else 0),
        pupil_x=1.0,
    )


def _sit(i: int) -> rig.Pose:
    scan = (-1.2, -0.4, 0.6, 1.2, 0.5, -0.5, -1.0, -1.2)[i]
    return rig.pose(
        view="threeq",
        sit=True,
        foot_y=SIT_Y,
        body_sy=1.0 + (0.00, 0.015, 0.025, 0.015, 0.00, 0.01, 0.02, 0.00)[i],
        ear_l=(-6, -2, 4, 8, 2, -4, -8, -6)[i],
        ear_r=(6, 8, 2, -4, -8, -2, 4, 6)[i],
        pupil_x=scan,
        eye="blink" if i == 4 else "open",
        sack_behind=False,
        sack_rot=-16,
    )


def _grab(i: int) -> rig.Pose:
    kick = (5, 1, -5, -7, -2, 4)[i]
    swing = (-6, -1, 5, 7, 2, -4)[i]
    return rig.pose(
        view="front",
        grab=True,
        foot_y=124,
        lift=-2,
        body_sy=1.08,
        body_rot=swing,
        ear_l=-10,
        ear_r=-8,
        foot_l=(kick * 0.35, kick * 0.2),
        foot_r=(-kick * 0.3, -kick * 0.15),
        sack_y=8,
        sack_rot=swing * 1.8,
        sack_behind=False,
        eye="wide",
    )


def _fall(i: int) -> rig.Pose:
    sway = (-5, -2, 2, 5, 5, 2, -2, -5)[i]
    return rig.pose(
        view="threeq",
        foot_y=132,
        lift=-8,
        body_rot=sway,
        ear_l=-18 + sway,
        ear_r=18 - sway,
        sack_y=-6,
        sack_rot=-16 - sway,
        eye="wide",
        foot_l=(-1, 3),
        foot_r=(2, 4),
    )


def _land(i: int) -> rig.Pose:
    keys = (
        dict(sx=0.96, sy=1.08, lift=-3, ear=-8),
        dict(sx=1.16, sy=0.78, lift=3, ear=12),
        dict(sx=0.92, sy=1.14, lift=-4, ear=-6),
        dict(sx=1.06, sy=0.92, lift=1, ear=4),
        dict(sx=0.98, sy=1.03, lift=-2, ear=-1),
        dict(sx=1.00, sy=1.00, lift=0, ear=0),
    )[i]
    return rig.pose(
        view="threeq",
        body_sx=keys["sx"],
        body_sy=keys["sy"],
        lift=keys["lift"],
        ear_l=keys["ear"],
        ear_r=keys["ear"] * 0.9,
        sack_y=( -4, 6, -6, 2, 0, 0)[i],
        eye="wide" if i < 2 else "open",
    )


def _peek(i: int) -> rig.Pose:
    # Ears poke first, then timid eyes.
    ear_show = (0, 2, 4, 6, 5, 3, 2, 0)[i]
    return rig.pose(
        view="threeq",
        peek=True,
        peek_edge=PEEK_X,
        clip_id=f"peek-{i}",
        cx=70,
        lift=-ear_show,
        ear_len=1.0 + ear_show * 0.03,
        ear_l=4 + ear_show,
        ear_r=6 + ear_show,
        head_dx=(0, 1, 3, 5, 4, 3, 2, 0)[i],
        eye="blink" if i == 6 else "wide",
        pupil_x=1.2,
        sack_x=-16,
    )


def _react(i: int) -> rig.Pose:
    keys = (
        dict(sx=1.04, sy=0.96, lift=0, ear=-18, eye="wide", hop=0),
        dict(sx=1.02, sy=0.98, lift=0, ear=-20, eye="wide", hop=0),
        dict(sx=1.10, sy=0.86, lift=2, ear=-8, eye="wide", hop=0),
        dict(sx=0.94, sy=1.10, lift=-4, ear=8, eye="happy", hop=-8),
        dict(sx=1.08, sy=0.88, lift=2, ear=2, eye="happy", hop=0),
        dict(sx=0.94, sy=1.10, lift=-4, ear=10, eye="happy", hop=-7),
        dict(sx=1.04, sy=0.96, lift=1, ear=2, eye="open", hop=0),
        dict(sx=1.00, sy=1.00, lift=0, ear=0, eye="open", hop=0),
    )[i]
    return rig.pose(
        view="threeq",
        body_sx=keys["sx"],
        body_sy=keys["sy"],
        lift=keys["lift"],
        ear_l=keys["ear"],
        ear_r=keys["ear"] + 1,
        ear_len=1.12 if i < 2 else 1.0,
        eye=keys["eye"],
        sack_y=(0, 0, 3, -6, 4, -5, 1, 0)[i],
    )


def _sleep(i: int) -> rig.Pose:
    breath = (0.00, 0.02, 0.035, 0.04, 0.03, 0.015, 0.00, 0.01)[i]
    return rig.pose(
        sleep=True,
        body_sy=1.0 + breath,
        body_sx=1.0 + breath * 0.35,
        ear_l=-10,
        ear_r=8,
        zzz=(0.25, 0.4, 0.6, 0.8, 1.0, 0.75, 0.5, 0.3)[i],
        sack_y=1,
    )


def _statue(i: int) -> rig.Pose:
    return rig.pose(
        view="front",
        ear_l=-2,
        ear_r=2,
        ear_len=1.16,
        eye="blink" if i == 4 else "wide",
        pupil_x=(-1.4, 1.3, -0.8, 1.5, 0.0, -1.1)[i],
        pupil_y=(0.2, -0.2, 0.6, 0.0, 0.2, 0.4)[i],
        sack_y=0,
        body_sx=1.0,
        body_sy=1.0,
    )


def _burst(i: int) -> rig.Pose:
    hop = i % 2
    return rig.pose(
        view="side",
        lean=10,
        body_sx=1.08 if hop == 0 else 0.92,
        body_sy=0.90 if hop == 0 else 1.12,
        lift=1 if hop == 0 else -3,
        ear_l=-10 if hop == 0 else 6,
        ear_r=-8 if hop == 0 else 8,
        sack_y=3 if hop == 0 else -6,
        sack_x=-4,
        sack_rot=8 if hop == 0 else -10,
        foot_l=(0, 0 if hop == 0 else -3),
        foot_r=(0, 0 if hop == 0 else -2),
        pupil_x=1.3,
    )


def _sneak(i: int) -> rig.Pose:
    tip = (0, -1, -2, -1, 0, -1, -2, -1)[i]
    return rig.pose(
        view="side",
        opacity=0.78,
        lean=3,
        lift=tip,
        ear_l=(-4, 2, 6, 1, -3, 3, 5, 0)[i],
        ear_r=(-2, 4, 3, -2, 1, 5, 2, -1)[i],
        foot_l=((0, 0), (2, -1), (3, 0), (1, 0), (0, 0), (-2, -1), (-3, 0), (-1, 0))[i],
        foot_r=((0, 0), (-2, -1), (-3, 0), (-1, 0), (0, 0), (2, -1), (3, 0), (1, 0))[i],
        sack_y=(0, 1, 0.4, -0.4, 0, 1, 0.4, -0.4)[i],
        pupil_x=0.9,
        eye="open",
    )


BUILDERS = {
    "idle": _idle,
    "walk": _walk,
    "sit": _sit,
    "grab": _grab,
    "fall": _fall,
    "land": _land,
    "peek": _peek,
    "react": _react,
    "sleep": _sleep,
    "statue_freeze": _statue,
    "burst_scurry": _burst,
    "fade_sneak": _sneak,
}


def build_svgs() -> dict[str, list[str]]:
    return {
        name: [rig.svg_doc(BUILDERS[name](i)) for i in range(spec["frames"])]
        for name, spec in ALL_SPECS.items()
    }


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
    tmp = Path(tempfile.mkdtemp(prefix="chibi-export-"))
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
    return {name: base64.b64decode(data_url.split(",", 1)[1]) for name, data_url in encoded.items()}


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


def lowest_opaque(rows: list[bytearray], frame: int, threshold: int = 80) -> int | None:
    x0 = frame * CELL
    for y in range(CELL - 1, -1, -1):
        row = rows[y]
        for x in range(x0, x0 + CELL):
            if row[x * 4 + 3] >= threshold:
                return y
    return None


def leftmost(rows: list[bytearray], frame: int, threshold: int = 24) -> tuple[int, int] | None:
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
        corners = (
            alpha_at(rows, 0, 0),
            alpha_at(rows, width - 1, 0),
            alpha_at(rows, 0, height - 1),
            alpha_at(rows, width - 1, height - 1),
        )
        if any(c != 0 for c in corners):
            errors.append(f"{name}: corner alpha {corners} (want 0)")
        min_alpha = 24 if name == "fade_sneak" else 32
        for frame in range(spec["frames"]):
            x0 = frame * CELL
            border = 0
            for x in range(x0, x0 + CELL):
                border += rows[0][x * 4 + 3] + rows[CELL - 1][x * 4 + 3]
            for y in range(CELL):
                border += rows[y][x0 * 4 + 3] + rows[y][(x0 + CELL - 1) * 4 + 3]
            bounds = cell_bounds(rows, frame, 12)
            opaque = 0
            for y in range(CELL):
                row = rows[y]
                for x in range(CELL):
                    if row[(x0 + x) * 4 + 3] >= min_alpha:
                        opaque += 1
            if opaque < 250:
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
    idle_low = max(lowest_opaque(decoded["idle"], i) or 0 for i in range(STATES["idle"]["frames"]))
    print(f"  idle lowest={idle_low} foot_y={anchors['foot_y']}")
    if abs(idle_low - anchors["foot_y"]) > 3:
        errors.append(f"idle sole y {idle_low} != foot_y {anchors['foot_y']}")
    sit_alpha = alpha_at(decoded["sit"], 80, anchors["sit_y"])
    print(f"  sit_y={anchors['sit_y']} alpha_at_center={sit_alpha}")
    if sit_alpha < 60:
        errors.append(f"sit_y {anchors['sit_y']} is not on the body (alpha {sit_alpha})")
    gx, gy = anchors["grab_point"]
    grab_alpha = alpha_at(decoded["grab"], gx, gy)
    print(f"  grab_point=[{gx},{gy}] alpha={grab_alpha}")
    if grab_alpha < 60:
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
    return {
        "foot_y": int(foot),
        "sit_y": SIT_Y,
        "grab_point": [GRAB[0], GRAB[1]],
        "peek_edge_x": int(grip[0] if grip else PEEK_X),
    }


def write_manifest(anchors: dict) -> None:
    manifest = {
        "schema_version": "1.0",
        "id": "chibi_totoro",
        "name": "Chibi-Totoro",
        "description": "Small white Totoro with a miniature bundle, darting hop-and-freeze desktop companion.",
        "frame_size": [CELL, CELL],
        "default_scale": 0.65,
        "facing_default": "right",
        "anchors": anchors,
        "states": STATES,
        "extensions": {
            "custom_states": CUSTOM,
            "app_triggers": [],
            "idle_weights": {
                "idle": 2.5,
                "walk": 3.0,
                "sit": 1.0,
                "peek": 2.0,
                "statue_freeze": 1.8,
                "burst_scurry": 1.0,
                "fade_sneak": 0.9,
            },
            "animation": {
                "preset": "darting_hop",
                "crossfade_duration": 0.12,
                "walk_speed": 64,
                "gravity_scale": 0.88,
                "layers": {
                    "breathe": 0.7,
                    "idle_sway": 1.1,
                    "walk_bounce": 0.7,
                    "momentum_tilt": 1.2,
                    "grab_pendulum": 1.1,
                    "land_squash": 0.95,
                    "float_drift": 0.45,
                    "hop_squash": 1.15,
                    "jitter": 0.2,
                },
                "state_overrides": {
                    "idle": {"hold_seconds": [1.6, 3.4]},
                    "walk": {"velocity_scale": 1.0, "hold_seconds": [1.4, 3.0]},
                    "sit": {"hold_seconds": [2.2, 4.5]},
                    "peek": {"hold_seconds": [1.6, 3.2]},
                    "statue_freeze": {
                        "crossfade": 0.07,
                        "hold_seconds": [0.8, 1.8],
                        "layer_weights": {"breathe": 0.08, "idle_sway": 0.05, "jitter": 0.0},
                    },
                    "burst_scurry": {"time_scale": 1.15, "hold_seconds": [0.7, 1.4], "velocity_scale": 1.1},
                    "fade_sneak": {"hold_seconds": [1.5, 2.8], "time_scale": 0.95},
                    "land": {"chain_next": "idle", "crossfade": 0.06},
                    "react": {"crossfade": 0.08},
                    "sleep": {"hold_seconds": [6.0, 12.0], "time_scale": 0.8},
                },
            },
        },
    }
    CHAR_JSON.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    print("rendering Chibi-Totoro sprite strips in headless Edge...", flush=True)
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
