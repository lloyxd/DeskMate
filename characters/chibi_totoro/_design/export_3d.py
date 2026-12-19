"""Render 3D Chibi-Totoro via Three.js/WebGL in headless Edge into 160x160 sprites & sheets."""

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
HTML_SCENE = DESIGN / "chibi_3d.html"

CELL = 160
PEEK_X = 48
SNEAK_OPACITY = 0.78
STATE_ORDER = (
    ("idle", 8),
    ("walk", 9),
    ("sit", 8),
    ("grab", 6),
    ("fall", 8),
    ("land", 6),
    ("peek", 8),
    ("react", 8),
    ("sleep", 8),
    ("statue_freeze", 6),
    ("burst_scurry", 8),
    ("fade_sneak", 8),
)


def clip_peek(img: Image.Image, edge_x: int = PEEK_X) -> Image.Image:
    """Hard-clip left of peek_edge_x so Chibi-Totoro emerges from a window edge."""
    out = img.copy()
    px = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(min(edge_x, w)):
            px[x, y] = (0, 0, 0, 0)
    return out


def apply_opacity(img: Image.Image, opacity: float) -> Image.Image:
    out = img.copy()
    r, g, b, a = out.split()
    a = a.point(lambda v: int(round(v * opacity)))
    return Image.merge("RGBA", (r, g, b, a))


def main() -> None:
    print("Capturing 3D Chibi-Totoro WebGL renders via headless Edge...")
    frames, _meta = r3d.capture_3d_scene(HTML_SCENE, timeout_s=180.0)
    SPRITE_DIR.mkdir(parents=True, exist_ok=True)

    idle_bottoms: list[int] = []
    for state, count in STATE_ORDER:
        seq = []
        for i in range(count):
            img = frames[f"sprite:{state}:{i}"].resize((CELL, CELL), Image.Resampling.LANCZOS)
            if state == "peek":
                img = clip_peek(img, PEEK_X)
            if state == "fade_sneak":
                img = apply_opacity(img, SNEAK_OPACITY)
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
    sit_y = max(84, min(128, (sit_bbox[3] - 18) if sit_bbox else 108))

    data = json.loads(CHAR_JSON.read_text(encoding="utf-8"))
    data["anchors"] = {
        "foot_y": foot_y,
        "sit_y": sit_y,
        "grab_point": [80, 58],
        "peek_edge_x": PEEK_X,
    }
    CHAR_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("Updated anchors:", data["anchors"])

    swatches = [
        ("Warm Fur", "#FCF9F2"),
        ("Cel Shadow", "#9CA9BE"),
        ("Rim Light", "#FFFFFF"),
        ("Ear", "#F7F3EC"),
        ("Nose", "#CF828F"),
        ("Bundle", "#E2C8A4"),
        ("Bundle Shade", "#BA9A74"),
        ("Ink Outline", "#32343D"),
    ]
    views = [
        ("01", "FRONT", frames["turn:front"]),
        ("02", "SIDE", frames["turn:side"]),
        ("03", "3/4 VIEW", frames["turn:three_quarter"]),
        ("04", "BACK", frames["turn:back"]),
    ]
    r3d.compose_turnaround_sheet(
        ROOT / "chibi_totoro_full_display.png",
        "CHIBI-TOTORO",
        "SMALL WHITE TOTORO  ·  3D CEL-PLUSH",
        "#8A7A88",
        swatches,
        views,
        "True 3D Three.js WebGL render  ·  Real PCF soft shadows & fur bump  ·  2x supersampled to 160x160 sprites",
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
        "STATUE",
    ]
    pose_clip = int(round(PEEK_X * (768 / CELL)))
    poses = [
        (lbl, clip_peek(frames[f"pose:{lbl}"], pose_clip) if lbl == "PEEK" else frames[f"pose:{lbl}"])
        for lbl in hero_labels
    ]
    r3d.compose_pose_sheet(ROOT / "chibi_totoro_side_panel.png", "CHIBI-TOTORO", "#8A7A88", poses, cols=3)
    print("Wrote 3D sheets: chibi_totoro_full_display.png & chibi_totoro_side_panel.png")


if __name__ == "__main__":
    main()
