"""Render 3D Chu-Totoro via Three.js/WebGL in headless Edge into 192x192 sprites & sheets."""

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
HTML_SCENE = DESIGN / "chu_3d.html"

CELL = 192
PEEK_X = 58
STATE_ORDER = (
    ("idle", 8),
    ("walk", 10),
    ("sit", 8),
    ("grab", 8),
    ("fall", 8),
    ("land", 6),
    ("peek", 8),
    ("react", 8),
    ("sleep", 10),
    ("sack_trot", 10),
    ("glance_startle", 8),
    ("acorn_hop", 8),
)


def clip_peek(img: Image.Image, edge_x: int = PEEK_X) -> Image.Image:
    """Hard-clip left of peek_edge_x so Chu-Totoro emerges from a window edge."""
    out = img.copy()
    px = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(min(edge_x, w)):
            px[x, y] = (0, 0, 0, 0)
    return out


def main() -> None:
    print("Capturing 3D Chu-Totoro WebGL renders via headless Edge...")
    frames, _meta = r3d.capture_3d_scene(HTML_SCENE, timeout_s=180.0)
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)

    idle_bottoms: list[int] = []
    for state, count in STATE_ORDER:
        seq = []
        for i in range(count):
            img = frames[f"sprite:{state}:{i}"].resize((CELL, CELL), Image.Resampling.LANCZOS)
            if state == "peek":
                img = clip_peek(img, PEEK_X)
            seq.append(img)
        strip = r3d.pack_strip(seq, CELL)
        out_path = SPRITE_DIR / f"{state}.png"
        strip.save(out_path, format="PNG")
        boxes = r3d.verify_strip(state, strip, count, CELL, margin=2)
        if state == "idle":
            idle_bottoms = [b[3] for b in boxes]
        print(f"  {state:16s}: {strip.size[0]}x{strip.size[1]}  bbox0={boxes[0]}")

    foot_y = int(round(sum(idle_bottoms) / len(idle_bottoms)))
    sit_frame = frames["sprite:sit:0"].resize((CELL, CELL), Image.Resampling.LANCZOS)
    sit_bbox = r3d.measure_bbox(sit_frame)
    sit_y = max(100, min(150, (sit_bbox[3] - 22) if sit_bbox else 124))

    data = json.loads(CHAR_JSON.read_text(encoding="utf-8"))
    data["anchors"] = {
        "foot_y": foot_y,
        "sit_y": sit_y,
        "grab_point": [96, 70],
        "peek_edge_x": PEEK_X,
    }
    CHAR_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("Updated anchors:", data["anchors"])

    swatches = [
        ("Sky Fur", "#6FAFD8"),
        ("Cel Shadow", "#2E5882"),
        ("Rim Light", "#E6F6FF"),
        ("Belly", "#FAF4E6"),
        ("Crescent", "#7A9BB4"),
        ("Ear", "#5A9BC4"),
        ("Sack", "#DEC29B"),
        ("Sack Shade", "#926E49"),
        ("Ink Outline", "#243848"),
    ]
    views = [
        ("01", "FRONT", frames["turn:front"]),
        ("02", "SIDE", frames["turn:side"]),
        ("03", "3/4 VIEW", frames["turn:three_quarter"]),
        ("04", "BACK", frames["turn:back"]),
    ]
    r3d.compose_turnaround_sheet(
        ROOT / "chu_totoro_full_display.png",
        "CHU-TOTORO",
        "MEDIUM BLUE TOTORO  ·  3D CEL-PLUSH",
        "#3A7CA5",
        swatches,
        views,
        "True 3D Three.js WebGL render  ·  Real PCF soft shadows & fur bump  ·  2x supersampled to 192x192 sprites",
    )

    hero_labels = [
        "IDLE",
        "WALK",
        "SIT",
        "GRAB",
        "FALL",
        "PEEK",
        "REACT",
        "SLEEP",
        "SACK-TROT",
    ]
    pose_clip = int(round(PEEK_X * (768 / CELL)))
    poses = [
        (lbl, clip_peek(frames[f"pose:{lbl}"], pose_clip) if lbl == "PEEK" else frames[f"pose:{lbl}"])
        for lbl in hero_labels
    ]
    r3d.compose_pose_sheet(ROOT / "chu_totoro_side_panel.png", "CHU-TOTORO", "#3A7CA5", poses, cols=3)
    print("Wrote 3D sheets: chu_totoro_full_display.png & chu_totoro_side_panel.png")


if __name__ == "__main__":
    main()
