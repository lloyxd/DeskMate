"""Export Oh-Totoro gameplay sprite strips from the parametric vector rig.

Renders each pose with headless Edge onto a transparent canvas (SVG image
drawn with drawImage, then canvas.toDataURL) so anti-aliased edges composite
against alpha 0.

Re-run from this folder:

    python export_sprites.py
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

import totoro_rig as rig

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
SPRITE_DIR = ROOT / "sprites"
CHAR_JSON = ROOT / "character.json"

CELL = rig.CELL
SAFE = (8, 8, 248, 248)

STATES = {
    "idle": {"sprite": "sprites/idle.png", "frames": 10, "fps": 6, "loop": True, "directional": False},
    "walk": {"sprite": "sprites/walk.png", "frames": 12, "fps": 8, "loop": True, "directional": True},
    "sit": {"sprite": "sprites/sit.png", "frames": 10, "fps": 5, "loop": True, "directional": False},
    "grab": {"sprite": "sprites/grab.png", "frames": 8, "fps": 8, "loop": True, "directional": False},
    "fall": {"sprite": "sprites/fall.png", "frames": 10, "fps": 8, "loop": True, "directional": False},
    "land": {"sprite": "sprites/land.png", "frames": 8, "fps": 10, "loop": False, "directional": False},
    "peek": {"sprite": "sprites/peek.png", "frames": 8, "fps": 5, "loop": True, "directional": True},
    "react": {"sprite": "sprites/react.png", "frames": 10, "fps": 10, "loop": False, "directional": False},
    "sleep": {"sprite": "sprites/sleep.png", "frames": 12, "fps": 4, "loop": True, "directional": False},
}

CUSTOM_STATES = {
    "yawn_roar": {
        "sprite": "sprites/yawn_roar.png",
        "frames": 12,
        "fps": 8,
        "loop": False,
        "directional": False,
        "crossfade": 0.25,
        "chain_next": "idle",
        "layer_weights": {"breathe": 0.9, "idle_sway": 0.2},
    },
    "rain_listen": {
        "sprite": "sprites/rain_listen.png",
        "frames": 10,
        "fps": 6,
        "loop": True,
        "directional": False,
        "hold_seconds": [5.0, 9.0],
        "layer_weights": {"breathe": 0.7, "idle_sway": 0.45, "float_drift": 0.2},
    },
    "happy_bounce": {
        "sprite": "sprites/happy_bounce.png",
        "frames": 10,
        "fps": 10,
        "loop": False,
        "directional": False,
        "crossfade": 0.14,
        "chain_next": "idle",
        "layer_weights": {"hop_squash": 0.85, "land_squash": 0.7},
    },
}

FRAME_COUNT = {name: spec["frames"] for name, spec in {**STATES, **CUSTOM_STATES}.items()}


def edge_path() -> Path:
    for candidate in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.is_file():
            return candidate
    raise SystemExit("Microsoft Edge was not found; sprite export needs headless Edge.")


def _breath(index: int, count: int, amp: float = 0.06) -> float:
    # Ease in on the inhale, slightly longer exhale.
    t = index / max(1, count - 1)
    if t < 0.45:
        u = t / 0.45
        return 1.0 + amp * (u * u * (3 - 2 * u))
    u = (t - 0.45) / 0.55
    return 1.0 + amp * (1.0 - u * u * (3 - 2 * u))


def idle_pose(index: int) -> rig.Pose:
    sy = _breath(index, 10, 0.055)
    sx, sy = rig.volume(sy)
    lag = max(0, index - 2)
    ear = (0.0, 1.2, 2.4, 2.0, 0.6, -0.8, -1.6, -1.0, 0.4, 1.8)[lag]
    leaf = (0.0, 0.4, 1.0, 1.6, 1.2, 0.4, -0.4, -1.0, -0.6, 0.2)[max(0, index - 3)]
    pose = rig.Pose(
        uid=f"idle-{index}",
        body_sx=sx,
        body_sy=sy,
        belly_sx=sx,
        belly_sy=sy,
        ear_l=ear,
        ear_r=-ear * 0.7,
        whisker=((index % 5) - 2) * 0.45,
        leaf_dy=leaf,
        leaf_bend=leaf * 0.8,
        tail=((index % 6) - 2.5) * 0.5,
        pupil_dx=0.4 if index in (3, 4) else 0.0,
        blink=1.0 if index >= 8 else 0.0,
    )
    return pose


def walk_pose(index: int) -> rig.Pose:
    # Two-step waddle. Contact 0 and 6, belly down 1 and 7, ears lag, leaf later.
    phase = index / 12.0
    contact = index in (0, 6)
    down = index in (1, 7)
    passing = index in (2, 8)
    up = index in (3, 9)
    sy = 0.94 if down else 0.97 if contact else 1.02 if up else 1.01 if passing else 0.99
    sx, sy = rig.volume(sy)
    sway = (-4.0, -5.0, -2.0, 0.5, 2.5, 4.0, 5.0, 2.0, -0.5, -2.5, -3.5, -4.0)[index]
    step = index < 6
    foot_l = ((-8, 0), (-6, 1), (-2, -3), (2, -5), (6, -2), (8, 0), (7, 0), (4, 1), (0, -3), (-3, -5), (-6, -2), (-8, 0))[index]
    foot_r = ((7, 0), (4, 1), (0, -3), (-3, -5), (-6, -2), (-8, 0), (-8, 0), (-6, 1), (-2, -3), (2, -5), (6, -2), (8, 0))[index]
    ear_i = (index - 2) % 12
    ear = (-3.5, -4.5, -2.0, 1.0, 3.0, 4.0, 4.5, 2.0, -1.0, -3.0, -4.0, -3.5)[ear_i]
    leaf_i = (index - 3) % 12
    leaf = (2.4, 3.0, 1.6, 0.2, -1.4, -2.6, -3.0, -1.6, -0.2, 1.4, 2.6, 2.8)[leaf_i]
    return rig.Pose(
        view="side",
        uid=f"walk-{index}",
        body_sx=sx,
        body_sy=sy,
        belly_sx=sx * (1.03 if down else 1.0),
        belly_sy=sy,
        body_dx=sway * 0.35,
        lean=sway * 0.55,
        ear_l=ear,
        ear_r=-ear * 0.8,
        whisker=(1.4 if up else -0.6 if down else 0.3),
        foot_l=foot_l,
        foot_r=foot_r,
        tail=-sway * 0.7,
        leaf_dy=leaf,
        leaf_bend=leaf,
        paw_l="rest",
        paw_r="hold",
        pupil_dx=0.8,
    )


def sit_pose(index: int) -> rig.Pose:
    sy = _breath(index, 10, 0.045)
    sx, sy = rig.volume(sy)
    swing = (0.0, 1.6, 2.4, 1.2, -0.4, -1.8, -2.4, -1.2, 0.2, 1.0)[index]
    return rig.Pose(
        sit=True,
        uid=f"sit-{index}",
        body_sx=sx,
        body_sy=sy,
        belly_sx=sx,
        belly_sy=sy,
        ear_l=swing * 0.4,
        ear_r=-swing * 0.3,
        whisker=swing * 0.25,
        foot_l=(swing, abs(swing) * 0.3),
        foot_r=(-swing, abs(swing) * 0.25),
        leaf_dy=swing * 0.4,
        leaf_bend=swing * 0.5,
        paw_l="rest",
        paw_r="hold",
        blink=1.0 if index == 8 else 0.0,
        tail=-swing * 0.4,
    )


def grab_pose(index: int) -> rig.Pose:
    sway = (-4.0, -2.0, 1.5, 4.0, 2.5, -0.5, -3.0, -3.5)[index]
    kick = (6.0, 2.0, -5.0, -7.0, -2.0, 5.0, 7.0, 3.0)[index]
    stretch = (1.04, 1.05, 1.03, 1.02, 1.04, 1.05, 1.03, 1.03)[index]
    sx, sy = rig.volume(stretch)
    return rig.Pose(
        grab=True,
        uid=f"grab-{index}",
        body_sx=sx,
        body_sy=sy,
        belly_sy=sy,
        lean=sway,
        ear_l=-8.0 - sway * 0.3,
        ear_r=8.0 - sway * 0.3,
        ear_droop=1.0,
        paw_l="dangle",
        paw_r="hold",
        paw_l_dy=kick * 0.4,
        foot_l=(kick * 0.6, 1 + abs(kick) * 0.15),
        foot_r=(-kick * 0.6, 2 + abs(kick) * 0.12),
        leaf_bend=sway * 0.7,
        leaf_dx=sway * 0.4,
        leaf_dy=abs(sway) * 0.2,
        whisker=sway * 0.2,
        expression="wonder" if index in (0, 1) else "calm",
        tail=-sway * 0.5,
    )


def fall_pose(index: int) -> rig.Pose:
    sway = (-3.5, -2.0, 0.0, 2.0, 3.5, 2.0, 0.0, -2.0, -3.5, -2.5)[index]
    cup = (0.7, 0.9, 1.0, 0.85, 0.65, 0.8, 1.0, 0.9, 0.7, 0.75)[index]
    return rig.Pose(
        uid=f"fall-{index}",
        hop_y=-16.0 - (1.0 if index in (3, 4, 5) else 0.0),
        body_sx=0.97,
        body_sy=1.04,
        lean=sway,
        paw_l="dangle",
        paw_r="hold",
        ear_l=-4.0 + sway * 0.2,
        ear_r=4.0 + sway * 0.2,
        ear_droop=0.4,
        foot_l=(-2 + sway * 0.2, 10),
        foot_r=(2 + sway * 0.2, 12),
        leaf_cup=cup,
        leaf_bend=sway * 0.55,
        leaf_dx=sway * 0.15,
        leaf_dy=-cup * 1.5,
        whisker=sway * 0.25,
        tail=-sway * 0.6,
        expression="calm",
    )


def land_pose(index: int) -> rig.Pose:
    # pre-contact, plant, squash, hold, rebound, leaf pop, settle, idle match
    specs = (
        dict(hop_y=-6, sy=1.06, sx=0.95, ear=6, leaf= -1, splay=0.2, expr="calm"),
        dict(hop_y=0, sy=0.96, sx=1.04, ear=2, leaf=0, splay=0.6, expr="calm"),
        dict(hop_y=0, sy=0.82, sx=1.16, ear=14, leaf=4, splay=1.4, expr="wonder"),
        dict(hop_y=0, sy=0.84, sx=1.14, ear=12, leaf=3, splay=1.2, expr="calm"),
        dict(hop_y=-4, sy=1.04, sx=0.97, ear=-6, leaf=-2, splay=0.3, expr="calm"),
        dict(hop_y=-2, sy=1.02, sx=0.99, ear=-2, leaf=-2, splay=0.1, expr="calm"),
        dict(hop_y=0, sy=0.97, sx=1.03, ear=3, leaf=1, splay=0.4, expr="calm"),
        dict(hop_y=0, sy=1.00, sx=1.00, ear=0, leaf=0, splay=0.0, expr="calm"),
    )[index]
    return rig.Pose(
        uid=f"land-{index}",
        hop_y=specs["hop_y"],
        body_sx=specs["sx"],
        body_sy=specs["sy"],
        belly_sx=specs["sx"],
        belly_sy=specs["sy"],
        ear_l=specs["ear"],
        ear_r=-specs["ear"],
        ear_droop=0.8 if index in (2, 3) else 0.0,
        foot_splay=specs["splay"],
        leaf_dy=specs["leaf"],
        leaf_cup=0.5 if index == 0 else 0.0,
        expression=specs["expr"],
        whisker=2.0 if index in (2, 3) else 0.0,
        paw_r="hold",
    )


def peek_pose(index: int) -> rig.Pose:
    lean = (0.0, 2.0, 3.5, 2.0, 0.5, 1.5, 2.5, 1.0)[index]
    return rig.Pose(
        peek=True,
        uid=f"peek-{index}",
        body_dx=lean,
        ear_r=-6.0 - lean,
        ear_l=2.0,
        pupil_dx=1.8,
        whisker=lean * 0.4,
        blink=1.0 if index == 6 else 0.0,
        expression="calm",
        leaf_dy=lean * 0.3,
    )


def react_pose(index: int) -> rig.Pose:
    specs = (
        dict(hop=0, sy=0.90, sx=1.10, grin=False, ear=4, paws="rest"),
        dict(hop=0, sy=0.86, sx=1.14, grin=False, ear=6, paws="rest"),
        dict(hop=-6, sy=1.05, sx=0.96, grin=True, ear=-8, paws="wave"),
        dict(hop=-14, sy=1.06, sx=0.95, grin=True, ear=-12, paws="wave"),
        dict(hop=-16, sy=1.03, sx=0.98, grin=True, ear=-10, paws="wave"),
        dict(hop=-12, sy=1.02, sx=0.99, grin=True, ear=-6, paws="wave"),
        dict(hop=-4, sy=0.92, sx=1.08, grin=True, ear=8, paws="rest"),
        dict(hop=0, sy=0.88, sx=1.12, grin=True, ear=10, paws="rest"),
        dict(hop=0, sy=0.96, sx=1.04, grin=True, ear=3, paws="rest"),
        dict(hop=0, sy=1.00, sx=1.00, grin=False, ear=0, paws="hold"),
    )[index]
    return rig.Pose(
        uid=f"react-{index}",
        hop_y=specs["hop"],
        body_sx=specs["sx"],
        body_sy=specs["sy"],
        belly_sx=specs["sx"],
        belly_sy=specs["sy"],
        expression="grin" if specs["grin"] else "calm",
        ear_l=specs["ear"],
        ear_r=-specs["ear"],
        paw_l="wave" if specs["paws"] == "wave" else "rest",
        paw_r="wave" if specs["paws"] == "wave" else "hold",
        leaf=specs["paws"] != "wave",
        whisker=1.6 if specs["grin"] else 0.0,
        foot_splay=0.8 if index in (6, 7) else 0.0,
    )


def sleep_pose(index: int) -> rig.Pose:
    # Frames 0-5 inhale, 6-11 exhale, tiny hold at peak.
    if index <= 5:
        u = index / 5.0
        heave = 0.10 * (u * u * (3 - 2 * u))
    else:
        u = (index - 6) / 5.0
        heave = 0.10 * (1.0 - u * u * (3 - 2 * u))
    sy = 0.94 + heave
    sx = 1.06 - heave * 0.45
    return rig.Pose(
        uid=f"sleep-{index}",
        expression="sleep",
        body_sx=sx,
        body_sy=sy,
        belly_sx=sx * 1.02,
        belly_sy=sy * 1.04,
        paw_l="tuck",
        paw_r="tuck",
        leaf=False,
        zzz=0.35 + 0.65 * ((index % 6) / 5.0),
        ear_l=3.0 if index == 10 else 0.4 * (index % 3),
        ear_r=-0.3 * (index % 3),
        whisker=0.2,
    )


def yawn_pose(index: int) -> rig.Pose:
    if index <= 2:
        expr, sy, mouth_ready = "calm", 1.00 + index * 0.01, False
    elif index <= 5:
        expr, sy, mouth_ready = "wonder", 1.04 + (index - 3) * 0.02, False
    elif index <= 9:
        expr, sy, mouth_ready = "yawn", 1.06, True
    else:
        expr, sy, mouth_ready = "calm", 1.04 - (index - 10) * 0.03, False
    sx, sy = rig.volume(sy)
    return rig.Pose(
        uid=f"yawn-{index}",
        expression=expr,
        body_sx=sx,
        body_sy=sy,
        belly_sx=sx,
        belly_sy=sy,
        paw_l="wave" if mouth_ready else "rest",
        paw_r="wave" if mouth_ready else "hold",
        leaf=not mouth_ready,
        ear_l=-4.0 if mouth_ready else 1.0,
        ear_r=4.0 if mouth_ready else -1.0,
        whisker=2.4 if mouth_ready else 0.4,
        blink=0.0,
    )


def rain_pose(index: int) -> rig.Pose:
    drop = index in (4, 5)
    hop = -5.0 if index == 7 else -2.0 if index == 8 else 0.0
    wonder = index >= 5
    return rig.Pose(
        uid=f"rain-{index}",
        expression="wonder" if wonder else "calm",
        rain=True,
        droplets=1.0 if drop or index in (6, 7) else 0.35,
        leaf_cup=0.7 if drop else 0.25,
        leaf_dy=4.0 if drop else 1.0 if index == 6 else 0.0,
        leaf_bend=3.0 if drop else 0.4,
        whisker=2.6 if drop else 0.5,
        hop_y=hop,
        pupil_dy=-0.8 if wonder else 0.0,
        body_sy=(0.97 if index == 7 else 1.0 + 0.012 * ((index % 4) - 1.5)),
        whisker_curl=0.3 * ((index % 3) - 1),
        ear_l=(-3.0 if wonder else 0.4 * ((index % 3) - 1)),
        ear_r=(3.0 if wonder else -0.3 * ((index % 3) - 1)),
        paw_r="hold",
    )


def bounce_pose(index: int) -> rig.Pose:
    specs = (
        dict(hop=0, sy=0.88, sx=1.12, grin=False, drop=0.2),
        dict(hop=0, sy=0.84, sx=1.16, grin=False, drop=0.3),
        dict(hop=-8, sy=1.06, sx=0.95, grin=True, drop=0.6),
        dict(hop=-16, sy=1.08, sx=0.94, grin=True, drop=1.0),
        dict(hop=-18, sy=1.04, sx=0.96, grin=True, drop=1.0),
        dict(hop=-12, sy=1.02, sx=0.98, grin=True, drop=0.8),
        dict(hop=-4, sy=0.90, sx=1.10, grin=True, drop=0.5),
        dict(hop=0, sy=0.86, sx=1.14, grin=True, drop=0.3),
        dict(hop=0, sy=0.95, sx=1.05, grin=True, drop=0.1),
        dict(hop=0, sy=1.00, sx=1.00, grin=True, drop=0.0),
    )[index]
    return rig.Pose(
        uid=f"bounce-{index}",
        hop_y=specs["hop"],
        body_sx=specs["sx"],
        body_sy=specs["sy"],
        belly_sx=specs["sx"],
        belly_sy=specs["sy"],
        expression="grin" if specs["grin"] else "calm",
        paw_l="wave" if specs["hop"] < -8 else "rest",
        paw_r="hold",
        ear_l=-10 if specs["hop"] < -8 else 4,
        ear_r=10 if specs["hop"] < -8 else -4,
        droplets=specs["drop"],
        rain=specs["drop"] > 0.2,
        leaf_cup=0.4 if specs["hop"] < -10 else 0.0,
        leaf_dy=-2 if specs["hop"] < -10 else 1,
        whisker=1.8 if specs["grin"] else 0.2,
        foot_splay=0.9 if index in (6, 7) else 0.0,
    )


BUILDERS = {
    "idle": idle_pose,
    "walk": walk_pose,
    "sit": sit_pose,
    "grab": grab_pose,
    "fall": fall_pose,
    "land": land_pose,
    "peek": peek_pose,
    "react": react_pose,
    "sleep": sleep_pose,
    "yawn_roar": yawn_pose,
    "rain_listen": rain_pose,
    "happy_bounce": bounce_pose,
}


def build_svgs() -> dict[str, list[str]]:
    return {
        name: [rig.render_pose(builder(index)) for index in range(FRAME_COUNT[name])]
        for name, builder in BUILDERS.items()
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
    tmp = Path(tempfile.mkdtemp(prefix="totoro-export-"))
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
        "--virtual-time-budget=90000",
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


def cell_bounds(image: Image.Image, frame: int, threshold: int = 24) -> tuple[int, int, int, int] | None:
    crop = image.crop((frame * CELL, 0, (frame + 1) * CELL, CELL))
    alpha = crop.getchannel("A")
    box = alpha.point(lambda a: 255 if a >= threshold else 0).getbbox()
    return box


def lowest_opaque(image: Image.Image, frame: int, threshold: int = 128) -> int | None:
    crop = image.crop((frame * CELL, 0, (frame + 1) * CELL, CELL))
    pix = crop.load()
    for y in range(CELL - 1, -1, -1):
        for x in range(CELL):
            if pix[x, y][3] >= threshold:
                return y
    return None


def leftmost(image: Image.Image, frame: int, threshold: int = 128) -> tuple[int, int] | None:
    crop = image.crop((frame * CELL, 0, (frame + 1) * CELL, CELL))
    pix = crop.load()
    for x in range(CELL):
        for y in range(CELL):
            if pix[x, y][3] >= threshold:
                return x, y
    return None


def opaque_count(image: Image.Image, frame: int, threshold: int = 128) -> int:
    crop = image.crop((frame * CELL, 0, (frame + 1) * CELL, CELL))
    return sum(1 for a in crop.getchannel("A").get_flattened_data() if a >= threshold)


def measure_anchors(images: dict[str, Image.Image]) -> dict:
    idle = images["idle"]
    foot = max(lowest_opaque(idle, i) or 0 for i in range(FRAME_COUNT["idle"]))
    peek = leftmost(images["peek"], 0)
    if peek is None:
        raise SystemExit("peek frame has no pixels")
    grab = images["grab"]
    gx, gy = 128, 92
    if grab.getpixel((gx, gy))[3] < 80:
        # Search nearby for the scruff if the default pixel is thin.
        found = None
        for y in range(84, 104):
            for x in range(118, 139):
                if grab.getpixel((x, y))[3] >= 128:
                    found = (x, y)
                    break
            if found:
                break
        if found:
            gx, gy = found
    sit = images["sit"]
    sit_y = int(rig.SIT_Y)
    if sit.getpixel((128, sit_y))[3] < 80:
        for y in range(sit_y - 8, sit_y + 12):
            if sit.getpixel((128, y))[3] >= 128:
                sit_y = y
                break
    return {
        "foot_y": int(foot),
        "sit_y": int(sit_y),
        "grab_point": [int(gx), int(gy)],
        "peek_edge_x": int(peek[0]),
    }


def write_manifest(anchors: dict) -> None:
    manifest = {
        "schema_version": "1.0",
        "id": "totoro",
        "name": "Oh-Totoro",
        "description": "Big Totoro desktop companion with a leaf umbrella, heavy plush motion, and bus-stop curiosities.",
        "frame_size": [CELL, CELL],
        "default_scale": 0.85,
        "facing_default": "right",
        "anchors": anchors,
        "states": STATES,
        "extensions": {
            "custom_states": CUSTOM_STATES,
            "app_triggers": [],
            "idle_weights": {
                "idle": 4.5,
                "walk": 2.2,
                "sit": 2.5,
                "peek": 0.9,
                "rain_listen": 1.6,
                "yawn_roar": 0.7,
                "happy_bounce": 0.8,
            },
            "animation": {
                "preset": "heavy_plush",
                "crossfade_duration": 0.30,
                "walk_speed": 34,
                "gravity_scale": 0.58,
                "layers": {
                    "breathe": 0.85,
                    "idle_sway": 0.55,
                    "walk_bounce": 0.40,
                    "momentum_tilt": 0.22,
                    "grab_pendulum": 0.90,
                    "land_squash": 0.75,
                    "float_drift": 0.70,
                    "hop_squash": 0.65,
                    "jitter": 0.00,
                },
                "state_overrides": {
                    "walk": {"velocity_scale": 0.85},
                    "fall": {"velocity_scale": 0.4, "layer_weights": {"float_drift": 1.0}},
                    "sleep": {"crossfade": 0.50, "hold_seconds": [10.0, 16.0]},
                    "idle": {"hold_seconds": [4.5, 8.5]},
                    "land": {"crossfade": 0.06, "chain_next": "idle"},
                    "yawn_roar": {"crossfade": 0.25, "chain_next": "idle"},
                    "happy_bounce": {"crossfade": 0.14, "chain_next": "idle"},
                    "rain_listen": {"chain_next": "happy_bounce"},
                },
            },
            "companions": [
                {"id": "chu_totoro", "scale_ratio": 0.72, "follow_distance": 96, "follow_speed_ratio": 1.12, "y_offset": 0},
                {"id": "chibi_totoro", "scale_ratio": 0.58, "follow_distance": 168, "follow_speed_ratio": 1.24, "y_offset": 0},
                {"id": "susuwatari", "scale_ratio": 0.65, "follow_distance": 226, "follow_speed_ratio": 1.35, "y_offset": 0},
            ],
        },
    }
    CHAR_JSON.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def verify(images: dict[str, Image.Image], anchors: dict) -> list[str]:
    errors: list[str] = []
    print("\nVerification")
    min_x, min_y, max_x, max_y = SAFE
    for name, count in FRAME_COUNT.items():
        image = images[name]
        width, height = image.size
        print(f"  {name}: {width}x{height} mode={image.mode}")
        if (width, height) != (count * CELL, CELL):
            errors.append(f"{name}: size {width}x{height}, expected {count * CELL}x{CELL}")
        if image.mode != "RGBA":
            errors.append(f"{name}: mode {image.mode}, expected RGBA")
        corners = (
            image.getpixel((0, 0))[3],
            image.getpixel((width - 1, 0))[3],
            image.getpixel((0, height - 1))[3],
            image.getpixel((width - 1, height - 1))[3],
        )
        if any(c != 0 for c in corners):
            errors.append(f"{name}: corner alpha {corners} (want 0)")
        for frame in range(count):
            bounds = cell_bounds(image, frame)
            opaque = opaque_count(image, frame)
            if bounds is None or opaque < 400:
                errors.append(f"{name} frame {frame}: empty or too few pixels ({opaque})")
                continue
            x0, y0, x1, y1 = bounds
            # getbbox is exclusive on the far edge
            x1 -= 1
            y1 -= 1
            print(f"    frame {frame}: bbox=({x0},{y0})-({x1},{y1}) opaque={opaque}")
            if x0 < min_x or y0 < min_y or x1 > max_x or y1 > max_y:
                errors.append(
                    f"{name} frame {frame}: bbox ({x0},{y0})-({x1},{y1}) outside [{min_x}..{max_x}, {min_y}..{max_y}]"
                )
    idle_feet = [lowest_opaque(images["idle"], i) for i in range(FRAME_COUNT["idle"])]
    print(f"  idle feet={idle_feet} foot_y={anchors['foot_y']}")
    sit_low = max(lowest_opaque(images["sit"], i) or 0 for i in range(FRAME_COUNT["sit"]))
    print(f"  sit_y={anchors['sit_y']} lowest_sit={sit_low}")
    if sit_low <= anchors["sit_y"] + 8:
        errors.append(f"sit feet do not dangle below sit_y ({sit_low} vs {anchors['sit_y']})")
    gx, gy = anchors["grab_point"]
    grab_alpha = images["grab"].getpixel((gx, gy))[3]
    print(f"  grab_point={[gx, gy]} alpha={grab_alpha}")
    if grab_alpha < 80:
        errors.append(f"grab_point {[gx, gy]} alpha {grab_alpha} is not on the body")
    grips = [leftmost(images["peek"], i) for i in range(FRAME_COUNT["peek"])]
    print(f"  peek grips={grips} peek_edge_x={anchors['peek_edge_x']}")
    return errors


def main() -> None:
    print("building SVG frames...", flush=True)
    svgs = build_svgs()
    print("rendering sprite strips in headless Edge...", flush=True)
    pngs = render_strips(svgs)
    missing = [name for name in FRAME_COUNT if name not in pngs]
    if missing:
        raise SystemExit(f"missing strips: {missing}")
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)
    images: dict[str, Image.Image] = {}
    for name, blob in pngs.items():
        path = SPRITE_DIR / f"{name}.png"
        path.write_bytes(blob)
        images[name] = Image.open(path).convert("RGBA")
    anchors = measure_anchors(images)
    write_manifest(anchors)
    errors = verify(images, anchors)
    print("\nAnchors")
    print(json.dumps(anchors, indent=2))
    print("\nFiles")
    print(CHAR_JSON)
    for name in FRAME_COUNT:
        path = SPRITE_DIR / f"{name}.png"
        print(f"{path}  {path.stat().st_size} bytes")
    if errors:
        print("\nFAILED")
        for err in errors:
            print(" -", err)
        raise SystemExit(1)
    print("\nPASSED all sprite checks")


if __name__ == "__main__":
    main()
