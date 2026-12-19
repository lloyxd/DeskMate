"""Render 3D Oh-Totoro via Three.js/WebGL in headless Edge into 256x256 sprites & sheets."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "_tools" / "studio3d"))

import render_3d as r3d  # noqa: E402

DESIGN = Path(__file__).resolve().parent
ROOT = DESIGN.parent
SPRITE_DIR = ROOT / "sprites"
CHAR_JSON = ROOT / "character.json"
HTML_SCENE = DESIGN / "totoro_3d.html"

CELL = 256
STATE_ORDER = (
    ("idle", 10),
    ("walk", 12),
    ("sit", 10),
    ("grab", 8),
    ("fall", 10),
    ("land", 8),
    ("peek", 8),
    ("react", 10),
    ("sleep", 12),
    ("yawn_roar", 12),
    ("rain_listen", 10),
    ("happy_bounce", 10),
)


def clip_peek(img: Image.Image, edge_x: int = 78) -> Image.Image:
    """Hard-clip left of peek_edge_x so Totoro emerges seamlessly from a window edge."""
    out = img.copy()
    px = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(min(edge_x, w)):
            px[x, y] = (0, 0, 0, 0)
    return out


def main() -> None:
    print("Capturing 3D Oh-Totoro WebGL renders via headless Edge...")
    frames, _meta = r3d.capture_3d_scene(HTML_SCENE, timeout_s=150.0)
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)

    idle_bottoms: list[int] = []
    for state, count in STATE_ORDER:
        seq = []
        for i in range(count):
            img = frames[f"sprite:{state}:{i}"].resize((CELL, CELL), Image.Resampling.LANCZOS)
            if state == "peek":
                img = clip_peek(img, 78)
            seq.append(img)
        strip = r3d.pack_strip(seq, CELL)
        out_path = SPRITE_DIR / f"{state}.png"
        strip.save(out_path, format="PNG")
        boxes = r3d.verify_strip(state, strip, count, CELL, margin=2)
        if state == "idle":
            idle_bottoms = [b[3] for b in boxes]
        print(f"  {state:13s}: {strip.size[0]}x{strip.size[1]}  bbox0={boxes[0]}")

    foot_y = int(round(sum(idle_bottoms) / len(idle_bottoms)))
    # Measure sit hips cleanly (bottom of seated body above dangling feet)
    sit_frame = frames["sprite:sit:0"].resize((CELL, CELL), Image.Resampling.LANCZOS)
    sit_bbox = r3d.measure_bbox(sit_frame)
    sit_y = max(140, min(195, (sit_bbox[3] - 28) if sit_bbox else 168))

    # Update anchors in character.json while keeping all fluid animation & companion settings
    data = json.loads(CHAR_JSON.read_text(encoding="utf-8"))
    data["anchors"] = {
        "foot_y": foot_y,
        "sit_y": sit_y,
        "grab_point": [128, 92],
        "peek_edge_x": 78,
    }
    CHAR_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("Updated anchors:", data["anchors"])

    # Compose 3D turnaround & pose sheets
    swatches = [
        ("Coat", "#978275"),
        ("Cel Shadow", "#453233"),
        ("Rim Light", "#FFEEDA"),
        ("Belly", "#F5E9D9"),
        ("Chevron", "#9D7F70"),
        ("Ear", "#625049"),
        ("Leaf", "#68A642"),
        ("Leaf Shade", "#2B501A"),
        ("Ink Outline", "#2B201B"),
    ]
    views = [
        ("01", "FRONT", frames["turn:front"]),
        ("02", "SIDE", frames["turn:side"]),
        ("03", "3/4 VIEW", frames["turn:three_quarter"]),
        ("04", "BACK", frames["turn:back"]),
    ]
    r3d.compose_turnaround_sheet(
        ROOT / "totoro_full_display.png",
        "OH-TOTORO",
        "BIG TOTORO · 3D CEL-PLUSH",
        "#4E7A34",
        swatches,
        views,
        "True 3D Three.js WebGL render  ·  Real PCF soft shadows & fur bump  ·  2x supersampled to 256x256 sprites",
    )

    hero_labels = [
        "IDLE",
        "WALK",
        "SIT",
        "GRAB",
        "FALL / PARACHUTE",
        "PEEK",
        "REACT / GRIN",
        "SLEEP",
        "YAWN-ROAR",
        "RAIN-LISTEN",
    ]
    poses = [(lbl, clip_peek(frames[f"pose:{lbl}"], 234) if lbl == "PEEK" else frames[f"pose:{lbl}"]) for lbl in hero_labels]
    r3d.compose_pose_sheet(ROOT / "totoro_side_panel.png", "OH-TOTORO", "#4E7A34", poses, cols=5)
    print("Wrote 3D sheets: totoro_full_display.png & totoro_side_panel.png")


if __name__ == "__main__":
    main()
