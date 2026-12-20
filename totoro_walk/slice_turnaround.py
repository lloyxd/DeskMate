import sys
import os
import cv2
import numpy as np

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
CREAM_BGR = (205, 229, 234)


def slice_turnaround(char_dir):
    base = os.path.join("totoro_walk/characters_360", char_dir)
    path = os.path.join(base, "turnaround_sheet.png")
    img = cv2.imread(path)
    if img is None:
        raise FileNotFoundError(path)
    H, W = img.shape[:2]
    # 4 cols x 2 rows
    cw = W // 4
    ch = H // 2
    for idx, ang in enumerate(ANGLES):
        r = idx // 4
        c = idx % 4
        x0, x1 = c * cw, (c + 1) * cw if c < 3 else W
        y0, y1 = r * ch, (r + 1) * ch if r < 1 else H
        cell = img[y0:y1, x0:x1]
        # Pad into a clean 720x720 square using the cell's border cream color
        border_col = tuple(int(v) for v in np.median(cell[:10, :10].reshape(-1, 3), axis=0))
        side = max(cell.shape[0], cell.shape[1])
        sq = np.full((side, side, 3), border_col, dtype=np.uint8)
        ox = (side - cell.shape[1]) // 2
        oy = (side - cell.shape[0]) // 2
        sq[oy:oy + cell.shape[0], ox:ox + cell.shape[1]] = cell
        out_sq = cv2.resize(sq, (720, 720), interpolation=cv2.INTER_CUBIC)
        out_path = os.path.join(base, ang, "ref_angle.png")
        cv2.imwrite(out_path, out_sq)
    print(f"Sliced 8 ref_angle.png images for {char_dir}")


if __name__ == "__main__":
    for c in sys.argv[1:]:
        slice_turnaround(c)
