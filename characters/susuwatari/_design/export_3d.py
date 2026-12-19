"""Render 3D Susuwatari via Three.js/WebGL in headless Edge into 96x96 sprites & sheets."""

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
HTML_SCENE = DESIGN / "soot_3d.html"

CELL = 96
PEEK_EDGE_X = 30
STATE_ORDER = (
    ("idle", 8),
    ("walk", 8),
    ("sit", 8),
    ("grab", 6),
    ("fall", 8),
    ("land", 6),
    ("peek", 8),
    ("react", 8),
    ("sleep", 8),
    ("hover_bob", 8),
    ("scatter_reform", 10),
    ("candy_carry", 8),
)


def clip_peek(img: Image.Image, edge_x: int = PEEK_EDGE_X) -> Image.Image:
    """Hard-clip left of peek_edge_x so the soot sprite peeks from a window edge."""
    out = img.copy()
    px = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(min(edge_x, w)):
            px[x, y] = (0, 0, 0, 0)
    return out


def main() -> None:
    print("Capturing 3D Susuwatari WebGL renders via headless Edge...")
    frames, _meta = r3d.capture_3d_scene(HTML_SCENE, timeout_s=180.0)
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)

    idle_bottoms: list[int] = []
    sit_bottoms: list[int] = []
    grab_centers: list[tuple[int, int]] = []
    warnings = 0
    for state, count in STATE_ORDER:
        seq = []
        for i in range(count):
            img = frames[f"sprite:{state}:{i}"].resize((CELL, CELL), Image.Resampling.LANCZOS)
            if state == "peek":
                img = clip_peek(img, PEEK_EDGE_X)
            seq.append(img)
        strip = r3d.pack_strip(seq, CELL)
        out_path = SPRITE_DIR / f"{state}.png"
        strip.save(out_path, format="PNG")
        boxes = r3d.verify_strip(state, strip, count, CELL, margin=2)
        for i, bbox in enumerate(boxes):
            if bbox[0] < 2 or bbox[1] < 2 or bbox[2] > CELL - 2 or bbox[3] > CELL - 2:
                warnings += 1
        if state == "idle":
            idle_bottoms = [b[3] for b in boxes]
        if state == "sit":
            sit_bottoms = [b[3] for b in boxes]
        if state == "grab":
            grab_centers = [((b[0] + b[2]) // 2, (b[1] + b[3]) // 2) for b in boxes]
        print(f"  {state:16s}: {strip.size[0]}x{strip.size[1]}  bbox0={boxes[0]}")

    foot_y = int(round(sum(idle_bottoms) / len(idle_bottoms)))
    sit_y = int(round(sum(sit_bottoms) / len(sit_bottoms))) if sit_bottoms else 62
    sit_y = max(48, min(78, sit_y - 8))
    if grab_centers:
        gx = int(round(sum(c[0] for c in grab_centers) / len(grab_centers)))
        gy = int(round(sum(c[1] for c in grab_centers) / len(grab_centers)))
    else:
        gx, gy = 48, 40

    data = json.loads(CHAR_JSON.read_text(encoding="utf-8"))
    data["anchors"] = {
        "foot_y": foot_y,
        "sit_y": sit_y,
        "grab_point": [gx, gy],
        "peek_edge_x": PEEK_EDGE_X,
    }
    CHAR_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("Updated anchors:", data["anchors"])
    print(f"Clipping warnings: {warnings}")

    swatches = [
        ("Soot Velvet", "#222029"),
        ("Obsidian Shadow", "#0D0C12"),
        ("Lavender Rim", "#908CA8"),
        ("Bristle", "#2A2833"),
        ("Sclera", "#FFFFFF"),
        ("Pupil", "#111114"),
        ("Konpeito Pink", "#FFB5C8"),
        ("Konpeito Gold", "#FFE484"),
        ("Zzz", "#C8C4D0"),
    ]
    views = [
        ("01", "FRONT", frames["turn:front"]),
        ("02", "SIDE-HOP STRETCH", frames["turn:side"]),
        ("03", "3/4 KONPEITO", frames["turn:three_quarter"]),
        ("04", "BACK / LAND SQUASH", frames["turn:back"]),
    ]
    r3d.compose_turnaround_sheet(
        ROOT / "susuwatari_full_display.png",
        "SUSUWATARI",
        "SOOT SPRITE  ·  3D CEL-PLUSH",
        "#6A6680",
        swatches,
        views,
        "True 3D Three.js WebGL render  ·  Fibonacci bristles & glossy 3D eyes  ·  2x+ supersampled to 96x96 sprites",
    )

    hero_labels = [
        "IDLE",
        "WALK",
        "SIT",
        "GRAB",
        "FALL",
        "LAND",
        "PEEK",
        "REACT",
        "SLEEP",
        "HOVER BOB",
        "SCATTER",
        "CANDY CARRY",
    ]
    peek_edge_hi = int(round(512 * PEEK_EDGE_X / CELL))
    poses = [
        (lbl, clip_peek(frames[f"pose:{lbl}"], peek_edge_hi) if lbl == "PEEK" else frames[f"pose:{lbl}"])
        for lbl in hero_labels
    ]
    r3d.compose_pose_sheet(ROOT / "susuwatari_side_panel.png", "SUSUWATARI", "#6A6680", poses, cols=4)
    print("Wrote 3D sheets: susuwatari_full_display.png & susuwatari_side_panel.png")


if __name__ == "__main__":
    main()
