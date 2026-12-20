import os
import cv2
import numpy as np

BASE = "totoro_walk/characters_360"
CHARS = [
    ("big_totoro", "Big"),
    ("chu_totoro", "Chu"),
    ("chibi_totoro", "Chibi"),
]
ANGLES = [
    "01_front",
    "02_front_left",
    "03_side_left",
    "04_back_left",
    "05_back",
    "06_back_right",
    "07_side_right",
    "08_front_right",
]
KF_NAMES = [
    "01_ContactA",
    "02_DownA",
    "03_PassingA",
    "04_UpA",
    "05_ContactB",
    "06_DownB",
    "07_PassingB",
    "08_UpB",
]

# Flat warm cream background sampled from center of ref.jpg (BGR: 205, 229, 234 -> #EAE5CD)
CREAM_BGR = (205, 229, 234)


def composite_centered_on_cream(rgba, canvas_size=720, fill_ratio=0.72):
    """Center an RGBA cutout cleanly on a solid warm cream square canvas."""
    alpha = rgba[:, :, 3]
    ys, xs = np.where(alpha > 20)
    x0, x1 = xs.min(), xs.max() + 1
    y0, y1 = ys.min(), ys.max() + 1
    crop = rgba[y0:y1, x0:x1]
    ch, cw = crop.shape[:2]
    scale = (canvas_size * fill_ratio) / max(ch, cw)
    nw, nh = max(2, int(round(cw * scale))), max(2, int(round(ch * scale)))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(crop, (nw, nh), interpolation=interp)

    canvas = np.full((canvas_size, canvas_size, 3), CREAM_BGR, dtype=np.uint8)
    ox = (canvas_size - nw) // 2
    oy = int(canvas_size * 0.86) - nh  # feet grounded cleanly around 86% height
    oy = max(16, min(canvas_size - nh - 16, oy))

    a = resized[:, :, 3:4].astype(np.float32) / 255.0
    fg = resized[:, :, :3].astype(np.float32)
    bg = canvas[oy:oy + nh, ox:ox + nw].astype(np.float32)
    canvas[oy:oy + nh, ox:ox + nw] = np.clip(fg * a + bg * (1.0 - a), 0, 255).astype(np.uint8)
    return canvas


for char_dir, prefix in CHARS:
    char_root = os.path.join(BASE, char_dir)
    os.makedirs(char_root, exist_ok=True)
    for ang in ANGLES:
        os.makedirs(os.path.join(char_root, ang, "raw"), exist_ok=True)
        os.makedirs(os.path.join(char_root, ang, "keyframes"), exist_ok=True)
        os.makedirs(os.path.join(char_root, ang, "frames"), exist_ok=True)

    # Create clean single-character reference on cream + copy existing 8 side-left cutouts
    strip_tiles = []
    for idx, kf in enumerate(KF_NAMES, start=1):
        src = f"totoro_walk/cutouts/{kf}_{prefix}.png"
        rgba = cv2.imread(src, cv2.IMREAD_UNCHANGED)
        if rgba is None:
            raise FileNotFoundError(src)
        # Save RGBA cutout directly into 03_side_left/keyframes/
        dst_cut = os.path.join(char_root, "03_side_left", "keyframes", f"kf_{idx:02d}_{kf.split('_')[1]}.png")
        cv2.imwrite(dst_cut, rgba)
        tile = composite_centered_on_cream(rgba, canvas_size=720, fill_ratio=0.72)
        if idx == 1:
            cv2.imwrite(os.path.join(char_root, "ref_side_left.png"), tile)
        strip_tiles.append(cv2.resize(tile, (360, 360), interpolation=cv2.INTER_AREA))

    # Also save a 4x2 reference strip of the character's side-left walk cycle
    row1 = np.hstack(strip_tiles[:4])
    row2 = np.hstack(strip_tiles[4:])
    strip = np.vstack([row1, row2])
    cv2.imwrite(os.path.join(char_root, "ref_side_left_walk_strip.png"), strip)
    print(f"Prepared {char_dir}: ref_side_left.png, ref_side_left_walk_strip.png, and 8 side_left keyframes.")

print("All folders and character references ready!")
