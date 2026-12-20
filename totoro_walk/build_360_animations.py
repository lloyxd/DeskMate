import os
import sys
import math
import json
import subprocess
import cv2
import numpy as np

BASE = "totoro_walk/characters_360"
CHARS = ["big_totoro", "chu_totoro", "chibi_totoro"]
ANGLES = [
    ("01_front",       0),
    ("02_front_left",  45),
    ("03_side_left",   90),
    ("04_back_left",   135),
    ("05_back",        180),
    ("06_back_right",  225),
    ("07_side_right",  270),
    ("08_front_right", 315),
]
KF_LABELS = [
    "01_ContactA",
    "02_DownA",
    "03_PassingA",
    "04_UpA",
    "05_ContactB",
    "06_DownB",
    "07_PassingB",
    "08_UpB",
]

SIZE = 720
FPS = 16
DURATION = 4.0
TOTAL_FRAMES = int(FPS * DURATION)  # 64 frames = 4 full 8-pose strides (on twos)

# Target visual height on 720x720 canvas for each character
CHAR_CFG = {
    "big_totoro":   {"target_h": 485, "ground_y": 625, "shadow_rx": 122, "shadow_ry": 26, "speed": 150.0, "bounce_mult": 1.0},
    "chu_totoro":   {"target_h": 410, "ground_y": 620, "shadow_rx": 92,  "shadow_ry": 22, "speed": 135.0, "bounce_mult": 0.9},
    "chibi_totoro": {"target_h": 395, "ground_y": 620, "shadow_rx": 70,  "shadow_ry": 18, "speed": 120.0, "bounce_mult": 0.85},
}

BOUNCE_Y = [0.0, 5.0, -3.0, -11.0, 0.0, 5.0, -3.0, -11.0]
SHADOW_SCALE = [1.00, 1.05, 0.94, 0.87, 1.00, 1.05, 0.94, 0.87]


def build_master_bg_720():
    """Fit smooth warm cream radial vignette matching totoro_walk/ref.jpg."""
    ref = cv2.imread("totoro_walk/ref.jpg")
    ref_r = cv2.resize(ref, (1280, 720), interpolation=cv2.INTER_CUBIC)
    yy_r, xx_r = np.mgrid[0:720, 0:1280]
    r_ref = np.sqrt(((xx_r - 640.0) / 640.0) ** 2 + ((yy_r - 360.0) / 360.0) ** 2)
    mask_ref = (
        (yy_r < 55)
        | (xx_r > 1210)
        | ((xx_r > 550) & (xx_r < 1100) & (yy_r < 260))
        | ((yy_r > 685) & ((xx_r < 120) | (xx_r > 1160)))
    )
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    r_sq = np.sqrt(((xx - SIZE / 2.0) / (SIZE / 2.0)) ** 2 + ((yy - SIZE / 2.0) / (SIZE / 2.0)) ** 2)
    bg = np.zeros((SIZE, SIZE, 3), dtype=np.float32)
    for c in range(3):
        coef = np.polyfit(r_ref[mask_ref], ref_r[:, :, c][mask_ref], 3)
        bg[:, :, c] = np.polyval(coef, np.clip(r_sq, 0.0, 1.35))
    return np.clip(bg, 0, 255).astype(np.uint8)


def extract_sheet_quadrants_rgba(sheet_path):
    """
    Slice a 2x2 sprite sheet on solid warm cream into 4 clean RGBA cutouts:
    [Top-Left, Top-Right, Bottom-Left, Bottom-Right].
    Uses exterior flood-fill in color space relative to the sheet's border cream color,
    so Chibi-Totoro's white body (enclosed by dark ink outline) is preserved 100%!
    """
    img = cv2.imread(sheet_path)
    if img is None:
        raise FileNotFoundError(sheet_path)
    H, W = img.shape[:2]

    # Sample background cream color from outer border strip
    border_px = np.concatenate([
        img[:8, :].reshape(-1, 3),
        img[-8:, :].reshape(-1, 3),
        img[:, :8].reshape(-1, 3),
        img[:, -8:].reshape(-1, 3),
    ], axis=0)
    bg_med = np.median(border_px, axis=0).astype(np.float32)

    # Color distance from cream background
    diff = np.linalg.norm(img.astype(np.float32) - bg_med[None, None, :], axis=2)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    S, V = hsv[:, :, 1], hsv[:, :, 2]

    # Walkable exterior pixels: close to cream bg OR light neutral shadow (never dark outline V<145)
    cand_bg = ((diff < 36.0) | ((V > 165) & (S < 42) & (diff < 65.0))).astype(np.uint8)

    # Seed flood-fill from outer borders AND along the vertical/horizontal midlines (where cream)
    ff = cand_bg.copy()
    mask_ff = np.zeros((H + 2, W + 2), np.uint8)
    seeds = []
    for x in range(0, W, 8):
        seeds.append((x, 0))
        seeds.append((x, H - 1))
        seeds.append((x, H // 2))
    for y in range(0, H, 8):
        seeds.append((0, y))
        seeds.append((W - 1, y))
        seeds.append((W // 2, y))
    for sx, sy in seeds:
        if ff[sy, sx] == 1:
            cv2.floodFill(ff, mask_ff, (sx, sy), 2)

    fg_hard = (ff != 2).astype(np.uint8)

    # Strip any thin stray border artifact within outer 4px
    fg_hard[:4, :] = 0
    fg_hard[-4:, :] = 0
    fg_hard[:, :4] = 0
    fg_hard[:, -4:] = 0

    # Assign foreground components to quadrants (0=TL, 1=TR, 2=BL, 3=BR)
    n_lab, labels, stats, centroids = cv2.connectedComponentsWithStats(fg_hard)
    quad_masks = [np.zeros((H, W), dtype=np.uint8) for _ in range(4)]

    # Check if any giant component spans across quadrants (touching poses)
    large_comps = [i for i in range(1, n_lab) if stats[i, cv2.CC_STAT_AREA] > 600]
    spans_quads = False
    for i in large_comps:
        bw = stats[i, cv2.CC_STAT_WIDTH]
        bh = stats[i, cv2.CC_STAT_HEIGHT]
        if bw > W * 0.56 or bh > H * 0.56:
            spans_quads = True
            break

    if not spans_quads:
        for i in large_comps:
            cx, cy = centroids[i]
            q = (2 if cy >= H / 2.0 else 0) + (1 if cx >= W / 2.0 else 0)
            quad_masks[q][labels == i] = 1
    else:
        # Clean quadrant fallback split at midpoint
        hy, hx = H // 2, W // 2
        boxes = [(0, 0, hx, hy), (hx, 0, W, hy), (0, hy, hx, H), (hx, hy, W, H)]
        for q, (x0, y0, x1, y1) in enumerate(boxes):
            sub = fg_hard[y0:y1, x0:x1]
            nl, lb, st, _ = cv2.connectedComponentsWithStats(sub)
            for i in range(1, nl):
                if st[i, cv2.CC_STAT_AREA] > 500:
                    quad_masks[q][y0:y1, x0:x1][lb == i] = 1

    cutouts = []
    for q in range(4):
        m = quad_masks[q]
        ys, xs = np.where(m > 0)
        if len(xs) == 0:
            # Emergency fallback: simple crop of quadrant
            hy, hx = H // 2, W // 2
            bx = [(0, 0, hx, hy), (hx, 0, W, hy), (0, hy, hx, H), (hx, hy, W, H)][q]
            crop_bgr = img[bx[1]:bx[3], bx[0]:bx[2]]
            rgba = np.dstack([crop_bgr, np.full(crop_bgr.shape[:2], 255, dtype=np.uint8)])
            cutouts.append(rgba)
            continue

        # Also clean any small interior background holes between legs/umbrella handle that are pure cream
        x0, x1 = max(0, xs.min() - 2), min(W, xs.max() + 3)
        y0, y1 = max(0, ys.min() - 2), min(H, ys.max() + 3)
        crop_bgr = img[y0:y1, x0:x1]
        crop_m = m[y0:y1, x0:x1]

        # Smooth 1px anti-aliased alpha edge while keeping interior 100% opaque
        ero = cv2.erode(crop_m, np.ones((3, 3), np.uint8), iterations=1)
        alpha = cv2.GaussianBlur(crop_m.astype(np.float32), (3, 3), 0.6)
        alpha[ero > 0] = 1.0
        alpha_u8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
        rgba = np.dstack([crop_bgr, alpha_u8])
        cutouts.append(rgba)
    return cutouts


def alpha_composite(canvas, fg_rgba, x_pos, y_pos, opacity=1.0, scale=1.0, angle_deg=0.0):
    if opacity <= 0.01:
        return canvas
    spr = fg_rgba
    if abs(scale - 1.0) > 0.01:
        nh = max(2, int(round(spr.shape[0] * scale)))
        nw = max(2, int(round(spr.shape[1] * scale)))
        spr = cv2.resize(spr, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    if abs(angle_deg) > 0.2:
        sh, sw = spr.shape[:2]
        M = cv2.getRotationMatrix2D((sw / 2.0, sh / 2.0), angle_deg, 1.0)
        spr = cv2.warpAffine(spr, M, (sw, sh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    fh, fw = spr.shape[:2]
    bh, bw = canvas.shape[:2]
    x0 = int(round(x_pos - fw / 2.0))
    y0 = int(round(y_pos - fh / 2.0))
    x1, y1 = x0 + fw, y0 + fh
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(bw, x1), min(bh, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return canvas
    sx0, sy0 = cx0 - x0, cy0 - y0
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
    fg_p = spr[sy0:sy1, sx0:sx1, :3].astype(np.float32)
    a = (spr[sy0:sy1, sx0:sx1, 3:4].astype(np.float32) / 255.0) * opacity
    bg_p = canvas[cy0:cy1, cx0:cx1].astype(np.float32)
    canvas[cy0:cy1, cx0:cx1] = np.clip(fg_p * a + bg_p * (1.0 - a), 0, 255).astype(np.uint8)
    return canvas


def draw_soft_shadow(canvas, cx, cy, rx, ry, color_bgr=(162, 169, 174), opacity=0.68):
    H, W = canvas.shape[:2]
    mask = np.zeros((H, W), dtype=np.float32)
    cv2.ellipse(mask, (int(round(cx)), int(round(cy))), (max(2, int(round(rx))), max(2, int(round(ry)))), 0, 0, 360, opacity, -1, cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (7, 7), 1.4)[:, :, None]
    col = np.array(color_bgr, dtype=np.float32)[None, None, :]
    canvas[:] = np.clip(col * mask + canvas.astype(np.float32) * (1.0 - mask), 0, 255).astype(np.uint8)


def make_ground_field(seed=101, tile_w=800, tile_h=400, count=26):
    rng = np.random.default_rng(seed)
    items = []
    for _ in range(count):
        gx = float(rng.uniform(0, tile_w))
        gy = float(rng.uniform(0, tile_h))
        kind = rng.choice(["pebble", "pebble", "wisp", "tuft"])
        sz = float(rng.uniform(0.75, 1.25))
        items.append((gx, gy, kind, sz))
    return items, tile_w, tile_h


def draw_directional_ground(canvas, items, tile_w, tile_h, dx, dy, horizon_y=520):
    """Draw minimalist Ghibli ground pebbles/wisps scrolling seamlessly in (dx, dy)."""
    overlay = canvas.copy()
    for gx, gy, kind, sz in items:
        px = (gx + dx) % tile_w - 40
        py = horizon_y + ((gy + dy) % tile_h) * 0.55  # ground plane band: y in [520..740]
        if px < -30 or px > SIZE + 30 or py < horizon_y + 10 or py > SIZE + 20:
            continue
        xi, yi = int(round(px)), int(round(py))
        if kind == "pebble":
            cv2.ellipse(overlay, (xi, yi), (int(round(5 * sz)), int(round(2.3 * sz))), 0, 0, 360, (158, 164, 152), -1, cv2.LINE_AA)
            cv2.ellipse(overlay, (xi, yi), (int(round(5 * sz)), int(round(2.3 * sz))), 0, 0, 360, (118, 124, 114), 1, cv2.LINE_AA)
        elif kind == "wisp":
            cv2.line(overlay, (xi - int(10 * sz), yi), (xi + int(10 * sz), yi), (170, 173, 154), 2, cv2.LINE_AA)
        elif kind == "tuft":
            col = (128, 152, 122)
            cv2.line(overlay, (xi, yi), (xi - int(5 * sz), yi - int(8 * sz)), col, 2, cv2.LINE_AA)
            cv2.line(overlay, (xi + 1, yi), (xi + int(4 * sz), yi - int(7 * sz)), col, 2, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.36, canvas, 0.64, 0, canvas)


def normalize_cutouts(raw_cutouts, target_h):
    """
    Normalize 8 RGBA cutouts with sheet-consistent scaling (preserving squash & stretch
    while preventing scale pop between sheet_A [0..3] and sheet_B [4..7]).
    Returns list of dicts: {img, cx_mass, h, w}.
    """
    heights = [c.shape[0] for c in raw_cutouts]
    med_all = float(np.median(heights))
    med_a = float(np.median(heights[:4]))
    med_b = float(np.median(heights[4:]))
    scale_a = target_h / max(10.0, med_a)
    scale_b = target_h / max(10.0, med_b)

    normed = []
    for idx, c in enumerate(raw_cutouts):
        sc = scale_a if idx < 4 else scale_b
        # Tight clamp individual frame height within ±3.5% to prevent any single-frame size pop
        pred_h = c.shape[0] * sc
        if pred_h > target_h * 1.035:
            sc = (target_h * 1.035) / c.shape[0]
        elif pred_h < target_h * 0.965:
            sc = (target_h * 0.965) / c.shape[0]
        nw = max(4, int(round(c.shape[1] * sc)))
        nh = max(4, int(round(c.shape[0] * sc)))
        interp = cv2.INTER_AREA if sc < 1.0 else cv2.INTER_CUBIC
        res = cv2.resize(c, (nw, nh), interpolation=interp)

        # Horizontal center of mass of opaque body
        alpha = res[:, :, 3].astype(np.float32)
        col_w = alpha.sum(axis=0)
        tot = col_w.sum()
        cx_mass = float((np.arange(nw) * col_w).sum() / tot) if tot > 0 else nw / 2.0
        normed.append({"img": res, "cx_mass": cx_mass, "w": nw, "h": nh})
    return normed


def encode_mp4(frame_pattern, out_mp4, fps=FPS):
    frame_pattern = os.path.normpath(frame_pattern)
    out_mp4 = os.path.normpath(out_mp4)
    tmp_mp4 = out_mp4 + ".tmp.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", frame_pattern,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "17",
        "-movflags", "+faststart",
        tmp_mp4,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {out_mp4}: {r.stderr[-400:]}")
    os.replace(tmp_mp4, out_mp4)


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / max(1e-6, (edge1 - edge0)), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def normalize_character_colors(rgba, char_name):
    """
    Harmonize stomach/white regions to one crisp, consistent Studio Ghibli off-white
    (#FCFBF7, BGR=(247, 251, 252)) across every frame and angle while leaving all dark
    ink outlines, belly chevrons, gray/blue fur, wooden umbrella handle, ocarina, brown
    acorn sack, green leaves, and Chibi's forehead shadow completely untouched.
    """
    out = rgba.copy()
    bgr = out[:, :, :3].astype(np.float32)
    alpha = out[:, :, 3]
    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_BGR2HSV).astype(np.float32)
    H, S, V = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    # Soft exclusions for green leaves/stems and blue fur/navy umbrella
    is_green = _smoothstep(30.0, 40.0, H) * (1.0 - _smoothstep(82.0, 92.0, H)) * _smoothstep(35.0, 55.0, S)
    is_blue = _smoothstep(88.0, 98.0, H) * (1.0 - _smoothstep(138.0, 148.0, H)) * _smoothstep(25.0, 45.0, S)

    if char_name == "big_totoro":
        # Belly/teeth/eye whites: V in [230..255], S in [0..72]; wooden handle has S in [101..135], V<=205
        v_w = _smoothstep(200.0, 224.0, V)
        s_w = 1.0 - _smoothstep(72.0, 92.0, S)
        w = v_w * s_w * (1.0 - is_green) * (1.0 - is_blue)
        target_bgr = np.array([247.0, 251.0, 252.0], dtype=np.float32)  # #FCFBF7 crisp white
    elif char_name == "chu_totoro":
        # Belly/eye whites: V in [230..255], S in [0..45]; ocarina has S in [103..125], V<=198
        v_w = _smoothstep(202.0, 224.0, V)
        s_w = 1.0 - _smoothstep(62.0, 85.0, S)
        w = v_w * s_w * (1.0 - is_green) * (1.0 - is_blue)
        target_bgr = np.array([247.0, 251.0, 252.0], dtype=np.float32)  # #FCFBF7 crisp white
    else:  # chibi_totoro
        # White body (including 01_front beige V=234, S=32) vs taupe forehead/ear shadow (V<=232, S>=37) & brown sack (S>=95)
        v_w = _smoothstep(231.0, 236.0, V)
        s_w = 1.0 - _smoothstep(33.0, 36.5, S)
        w = v_w * s_w * (1.0 - is_green) * (1.0 - is_blue)
        target_bgr = np.array([246.0, 251.0, 252.0], dtype=np.float32)  # #FCFBF6 crisp ivory-white

    # Only affect opaque/semi-opaque character pixels
    w = w * (alpha > 10).astype(np.float32)
    w3 = w[:, :, None]
    new_bgr = bgr * (1.0 - w3) + target_bgr[None, None, :] * w3
    out[:, :, :3] = np.clip(new_bgr, 0, 255).astype(np.uint8)
    return out


def process_character_angle(char_name, ang_name, deg, master_bg, notes, acorns):
    ang_dir = os.path.join(BASE, char_name, ang_name)
    kf_dir = os.path.join(ang_dir, "keyframes")
    fr_dir = os.path.join(ang_dir, "frames")
    os.makedirs(kf_dir, exist_ok=True)
    os.makedirs(fr_dir, exist_ok=True)

    # 1. Load or extract the 8 RGBA keyframes
    if ang_name == "03_side_left":
        raw_cutouts = []
        for idx, kfl in enumerate(KF_LABELS, start=1):
            p = os.path.join(kf_dir, f"kf_{idx:02d}_{kfl.split('_')[1]}.png")
            im = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            if im is None:
                raise FileNotFoundError(p)
            im = normalize_character_colors(im, char_name)
            cv2.imwrite(p, im)
            raw_cutouts.append(im)
    else:
        sheet_a = os.path.join(ang_dir, "raw", "sheet_A.png")
        sheet_b = os.path.join(ang_dir, "raw", "sheet_B.png")
        if not (os.path.exists(sheet_a) and os.path.exists(sheet_b)):
            print(f"[SKIP] Missing raw sheets for {char_name}/{ang_name}")
            return None
        cuts_a = extract_sheet_quadrants_rgba(sheet_a)
        cuts_b = extract_sheet_quadrants_rgba(sheet_b)
        raw_cutouts = [normalize_character_colors(c, char_name) for c in (cuts_a + cuts_b)]
        for idx, (kfl, cut) in enumerate(zip(KF_LABELS, raw_cutouts), start=1):
            out_kf = os.path.join(kf_dir, f"kf_{idx:02d}_{kfl.split('_')[1]}.png")
            cv2.imwrite(out_kf, cut)

    cfg = CHAR_CFG[char_name]
    normed = normalize_cutouts(raw_cutouts, cfg["target_h"])

    # 2. Save 4x2 contact sheet of aligned keyframes for visual inspection
    tiles = []
    for idx, n in enumerate(normed):
        tile = master_bg.copy()
        draw_soft_shadow(tile, SIZE / 2.0, cfg["ground_y"], cfg["shadow_rx"] * SHADOW_SCALE[idx], cfg["shadow_ry"] * SHADOW_SCALE[idx])
        im = n["img"]
        x0 = int(round(SIZE / 2.0 - n["cx_mass"]))
        y0 = int(round(cfg["ground_y"] - n["h"] + BOUNCE_Y[idx] * cfg["bounce_mult"]))
        alpha_composite(tile, im, x0 + n["w"] / 2.0, y0 + n["h"] / 2.0)
        cv2.putText(tile, KF_LABELS[idx], (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (70, 65, 55), 2, cv2.LINE_AA)
        tiles.append(cv2.resize(tile, (360, 360), interpolation=cv2.INTER_AREA))
    cs = np.vstack([np.hstack(tiles[:4]), np.hstack(tiles[4:])])
    cv2.imwrite(os.path.join(ang_dir, "contact_sheet.jpg"), cs, [cv2.IMWRITE_JPEG_QUALITY, 92])

    # 3. Compute exact seamless-loop directional scroll vector!
    # deg: 0=front(toward viewer -> ground moves UP), 90=left(ground moves RIGHT),
    #      180=back(away -> ground moves DOWN), 270=right(ground moves LEFT)
    rad = math.radians(deg)
    # Unit scroll direction (opposite of character travel)
    ux = math.sin(rad)       # +1 at 90° (side_left), -1 at 270° (side_right)
    uy = -math.cos(rad)      # -1 at 0° (front), +1 at 180° (back)

    # Exact integer tile loop distances over DURATION = 4.0s
    # Choose tile_w, tile_h so (ux * speed * DURATION) wraps cleanly by an integer multiple!
    tile_w, tile_h = 800, 400
    # Snap total displacement over DURATION to exact multiple of tile_w / tile_h (0 or ±1 tile)
    tot_dx = round(ux) * tile_w if abs(ux) > 0.2 else 0.0
    tot_dy = round(uy) * tile_h if abs(uy) > 0.2 else 0.0
    # For 45° diagonals (|ux|≈0.707, |uy|≈0.707), 1 tile in x (800px) and 1 tile in y (400px -> *0.55 = 220px) is perfect!
    items, tw, th = make_ground_field(seed=100 + deg, tile_w=tile_w, tile_h=tile_h, count=26)

    # 4. Render all 64 frames (4.0s @ 16fps)
    rendered_frames = []
    for fidx in range(TOTAL_FRAMES):
        t = fidx / float(FPS)
        u_loop = fidx / float(TOTAL_FRAMES)  # [0, 1) exact periodic!
        kf_idx = (fidx // 2) % 8
        next_kf = (kf_idx + 1) % 8
        sub = fidx % 2

        canvas = master_bg.copy()

        # Ground scroll
        draw_directional_ground(canvas, items, tw, th, tot_dx * u_loop, tot_dy * u_loop, horizon_y=510)

        # Ground shadow
        sc_now = SHADOW_SCALE[kf_idx]
        sc_nxt = SHADOW_SCALE[next_kf]
        sc_i = sc_now if sub == 0 else 0.5 * (sc_now + sc_nxt)
        draw_soft_shadow(canvas, SIZE / 2.0, cfg["ground_y"], cfg["shadow_rx"] * sc_i, cfg["shadow_ry"] * sc_i)

        # Character-specific behind-character props (Chibi acorns when walking toward front/sides)
        if char_name == "chibi_totoro":
            # Acorns trail in scroll direction (ux, uy): behind character!
            # Draw BEFORE character if trailing upward (front/front-diag), AFTER if trailing downward (back/back-diag)
            draw_acorns_behind = (uy < -0.1)
            if draw_acorns_behind:
                draw_chibi_acorns(canvas, t, ux, uy, cfg["ground_y"], acorns)

        # Crisp cel-shaded character with micro vertical easing on sub=1
        dy_now = BOUNCE_Y[kf_idx]
        dy_nxt = BOUNCE_Y[next_kf]
        y_off = (dy_now if sub == 0 else (dy_now + 0.38 * (dy_nxt - dy_now))) * cfg["bounce_mult"]
        # Subtle lateral waddle in front/back views
        waddle_x = 0.0
        if deg in (0, 180):
            waddle_x = 4.0 * math.sin(2.0 * math.pi * (t / 1.0))

        n = normed[kf_idx]
        cx_draw = SIZE / 2.0 + waddle_x + (n["w"] / 2.0 - n["cx_mass"])
        cy_draw = cfg["ground_y"] - n["h"] / 2.0 + y_off
        alpha_composite(canvas, n["img"], cx_draw, cy_draw)

        # Foreground props
        if char_name == "chibi_totoro" and not (uy < -0.1):
            draw_chibi_acorns(canvas, t, ux, uy, cfg["ground_y"], acorns)
        elif char_name == "chu_totoro":
            draw_chu_notes(canvas, t, deg, notes)

        out_frame = os.path.join(fr_dir, f"frame_{fidx + 1:03d}.png")
        cv2.imwrite(out_frame, canvas)
        rendered_frames.append(canvas)

    # 5. Encode per-angle MP4
    out_mp4 = os.path.join(ang_dir, f"{char_name}_{ang_name}_walk.mp4")
    encode_mp4(os.path.join(fr_dir, "frame_%03d.png"), out_mp4, fps=FPS)
    print(f"Rendered {char_name}/{ang_name}: 64 frames + {os.path.basename(out_mp4)}")
    return rendered_frames, normed


def draw_chu_notes(canvas, t, deg, notes):
    """Puff cute floating musical notes from Chu-Totoro's ocarina (period=0.5s, seamless 4s loop)."""
    # Ocarina mouth / clear float origin in 720x720 canvas by angle
    rad = math.radians(deg)
    if deg == 0:
        ox = 415.0
        oy = 275.0
    elif deg == 180:
        ox = 360.0
        oy = 255.0
    else:
        ox = 360.0 - 118.0 * math.sin(rad)
        oy = 350.0
    period = 0.5
    life = 1.25
    # Pre-seed for seamless 4.0s wrap
    for k in range(-3, 10):
        t0 = k * period
        age = t - t0
        if age < 0 or age > life:
            continue
        u = age / life
        spr = notes[k % len(notes)]
        spread = (-16.0, 14.0, -4.0)[k % 3]
        nx = ox + spread + 28.0 * math.sin(rad) * u + 10.0 * math.sin(u * math.pi * 2.5 + k)
        ny = oy - 125.0 * u
        op = (u / 0.16) if u < 0.16 else (max(0.0, (1.0 - u) / 0.32) if u > 0.68 else 1.0)
        sc = 0.78 + 0.38 * min(1.0, u / 0.25)
        rot = 7.0 * math.sin(u * math.pi * 2.0 + k)
        alpha_composite(canvas, spr, nx, ny, opacity=op * 0.90, scale=sc, angle_deg=rot)


def draw_chibi_acorns(canvas, t, ux, uy, ground_y, acorns):
    """Drop cute trailing acorns from Chibi-Totoro's back sack in scroll direction (ux, uy)."""
    period = 1.0  # 1 acorn per stride -> exact 4.0s loop
    sx = 360.0 + ux * 68.0
    sy = ground_y - 95.0 + uy * 12.0
    for k in range(-3, 6):
        t0 = k * period
        age = t - t0
        if age < 0 or age > 2.4:
            continue
        spr = acorns[k % len(acorns)]
        if age < 0.30:
            u = age / 0.30
            ax = sx + ux * 36.0 * u
            ay = sy + (ground_y - sy) * (u * u) - 16.0 * math.sin(math.pi * u)
            rot = -38.0 * u * (1 if ux >= 0 else -1)
            shad_op = 0.22 + 0.35 * u
        elif age < 0.48:
            u = (age - 0.30) / 0.18
            dt = age - 0.30
            ax = sx + ux * (36.0 + 145.0 * dt)
            ay = ground_y + uy * 48.0 * dt - 10.0 * math.sin(math.pi * u)
            rot = -38.0 - 22.0 * u
            shad_op = 0.55
        else:
            dt = age - 0.30
            ax = sx + ux * (36.0 + 145.0 * dt)
            ay = ground_y + uy * 48.0 * dt
            rot = 0.0 if (k % 2 == 0) else -10.0
            shad_op = max(0.0, 0.55 * (1.0 - max(0.0, (age - 1.9) / 0.5)))
        op = max(0.0, 1.0 - max(0.0, (age - 1.9) / 0.5))
        if ax < -30 or ax > SIZE + 30 or ay < 470 or ay > SIZE + 25 or op <= 0.02:
            continue
        draw_soft_shadow(canvas, ax, ay + 12, 11, 3.8, opacity=shad_op)
        alpha_composite(canvas, spr, ax, ay, opacity=op, scale=1.05, angle_deg=rot)


def build_character_showcases(char_name, angle_frames_map, master_bg):
    """Build 4x2 all-angles grid MP4, 360° turntable MP4, and 8x8 all-angles contact sheet."""
    char_dir = os.path.join(BASE, char_name)
    avail = [(ang, deg) for ang, deg in ANGLES if ang in angle_frames_map]
    if len(avail) < 8:
        print(f"[INFO] {char_name}: only {len(avail)}/8 angles ready; skipping 360 showcases for now.")
        return

    # 1. 4x2 Grid Showcase MP4 (1440x720, 4.0s @ 16fps)
    grid_dir = os.path.join(char_dir, "_tmp_grid_frames")
    os.makedirs(grid_dir, exist_ok=True)
    nice_labels = {
        "01_front": "0 deg Front",
        "02_front_left": "45 deg Front-Left",
        "03_side_left": "90 deg Side-Left",
        "04_back_left": "135 deg Back-Left",
        "05_back": "180 deg Back",
        "06_back_right": "225 deg Back-Right",
        "07_side_right": "270 deg Side-Right",
        "08_front_right": "315 deg Front-Right",
    }
    for fidx in range(TOTAL_FRAMES):
        tiles = []
        for ang, _ in ANGLES:
            fr = cv2.resize(angle_frames_map[ang][fidx], (360, 360), interpolation=cv2.INTER_AREA)
            cv2.putText(fr, nice_labels[ang], (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (68, 63, 52), 2, cv2.LINE_AA)
            tiles.append(fr)
        grid = np.vstack([np.hstack(tiles[:4]), np.hstack(tiles[4:])])
        cv2.imwrite(os.path.join(grid_dir, f"frame_{fidx + 1:03d}.png"), grid)
    encode_mp4(os.path.join(grid_dir, "frame_%03d.png"), os.path.join(char_dir, f"{char_name}_360_grid.mp4"), fps=FPS)

    # Save first frame of grid as quick PNG preview
    cv2.imwrite(os.path.join(char_dir, f"{char_name}_360_preview.jpg"), cv2.imread(os.path.join(grid_dir, "frame_001.png")), [cv2.IMWRITE_JPEG_QUALITY, 92])

    # 2. 360° Turntable MP4 (720x720, 8.0s @ 16fps = 128 frames, 1 full 1.0s stride per angle!)
    turn_dir = os.path.join(char_dir, "_tmp_turn_frames")
    os.makedirs(turn_dir, exist_ok=True)
    out_idx = 1
    for ang, _ in ANGLES:
        # 16 frames = 1 full 8-pose stride at 16fps (seamless transition to next angle at exact ContactA phase!)
        for fidx in range(16):
            fr = angle_frames_map[ang][fidx].copy()
            cv2.putText(fr, f"{char_name.replace('_', ' ').title()}  |  {nice_labels[ang]}", (20, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (68, 63, 52), 2, cv2.LINE_AA)
            cv2.imwrite(os.path.join(turn_dir, f"frame_{out_idx:03d}.png"), fr)
            out_idx += 1
    encode_mp4(os.path.join(turn_dir, "frame_%03d.png"), os.path.join(char_dir, f"{char_name}_360_turntable.mp4"), fps=FPS)

    # Clean temp folders
    for tmp in (grid_dir, turn_dir):
        for fn in os.listdir(tmp):
            os.remove(os.path.join(tmp, fn))
        os.rmdir(tmp)

    print(f"Built {char_name}_360_grid.mp4, {char_name}_360_turntable.mp4, and {char_name}_360_preview.jpg!")


def main():
    target_chars = sys.argv[1:] if len(sys.argv) > 1 else CHARS
    master_bg = build_master_bg_720()
    notes = [cv2.imread(f"totoro_walk/assets/note{i}.png", cv2.IMREAD_UNCHANGED) for i in (1, 2, 3)]
    acorns = [cv2.imread(f"totoro_walk/assets/acorn{i}.png", cv2.IMREAD_UNCHANGED) for i in (1, 2)]

    for char_name in target_chars:
        angle_frames_map = {}
        for ang_name, deg in ANGLES:
            res = process_character_angle(char_name, ang_name, deg, master_bg, notes, acorns)
            if res is not None:
                angle_frames_map[ang_name] = res[0]
        build_character_showcases(char_name, angle_frames_map, master_bg)


if __name__ == "__main__":
    main()
