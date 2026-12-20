import os
import sys
import math
import json
import subprocess
import cv2
import numpy as np

BASE = "totoro_behaviours"
SIZE = 720
FPS = 16
TOTAL_FRAMES = 64  # 4.00s @ 16 fps

CHAR_CFG = {
    "big_totoro":   {"target_h": 445, "ground_y": 635, "shadow_rx": 118, "shadow_ry": 24},
    "chu_totoro":   {"target_h": 380, "ground_y": 630, "shadow_rx": 88,  "shadow_ry": 20},
    "chibi_totoro": {"target_h": 360, "ground_y": 630, "shadow_rx": 66,  "shadow_ry": 16},
}

RAIN_ANIMS = {"04_umbrella_open_wonder", "05_umbrella_bounce_giggle", "03_bus_stop_mega_jump"}
MUSIC_ANIMS = {"12_ocarina_happy_dance"}
SPARKLE_ANIMS = {"11_seed_growth_dance", "13_seed_growth_dance"}
INVISIBLE_ANIMS = {"15_invisible_pop_surprise"}


def load_manifest():
    with open(os.path.join(BASE, "manifest.json"), "r", encoding="utf-8") as f:
        return json.load(f)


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


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / max(1e-6, (edge1 - edge0)), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def normalize_character_colors(rgba, char_name):
    """
    Harmonize white stomach/body regions to consistent crisp Studio Ghibli off-white
    (#FCFBF7 / #FCFBF6) while preserving dark outlines, belly chevrons, gray/blue fur,
    green leaves, terracotta-red ball, rosy cheeks, navy umbrella, wooden handle,
    ocarina, brown acorn sack, and Chibi's taupe ear/forehead shadow.
    """
    out = rgba.copy()
    bgr = out[:, :, :3].astype(np.float32)
    alpha = out[:, :, 3]
    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_BGR2HSV).astype(np.float32)
    H, S, V = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    is_green = _smoothstep(30.0, 40.0, H) * (1.0 - _smoothstep(84.0, 94.0, H)) * _smoothstep(32.0, 52.0, S)
    is_blue = _smoothstep(88.0, 98.0, H) * (1.0 - _smoothstep(140.0, 150.0, H)) * _smoothstep(24.0, 44.0, S)
    # Protect red/terracotta ball & pink rosy blush cheeks
    is_red_pink = ((1.0 - _smoothstep(14.0, 22.0, H)) + _smoothstep(155.0, 165.0, H)) * _smoothstep(35.0, 55.0, S)
    is_red_pink = np.clip(is_red_pink, 0.0, 1.0)

    if char_name == "big_totoro":
        v_w = _smoothstep(200.0, 224.0, V)
        s_w = 1.0 - _smoothstep(70.0, 90.0, S)
        w = v_w * s_w * (1.0 - is_green) * (1.0 - is_blue) * (1.0 - is_red_pink)
        target_bgr = np.array([247.0, 251.0, 252.0], dtype=np.float32)
    elif char_name == "chu_totoro":
        v_w = _smoothstep(202.0, 224.0, V)
        s_w = 1.0 - _smoothstep(60.0, 82.0, S)
        w = v_w * s_w * (1.0 - is_green) * (1.0 - is_blue) * (1.0 - is_red_pink)
        target_bgr = np.array([247.0, 251.0, 252.0], dtype=np.float32)
    else:  # chibi_totoro
        # Crisp ivory-white body (#FCFBF6) while preserving brown acorn sack (S>=95, V<=190), green leaf, and pink cheeks
        v_w = _smoothstep(220.0, 231.0, V)
        s_w = 1.0 - _smoothstep(34.0, 41.0, S)
        w = v_w * s_w * (1.0 - is_green) * (1.0 - is_blue) * (1.0 - is_red_pink)
        target_bgr = np.array([246.0, 251.0, 252.0], dtype=np.float32)

    w = w * (alpha > 10).astype(np.float32)
    w3 = w[:, :, None]
    new_bgr = bgr * (1.0 - w3) + target_bgr[None, None, :] * w3
    out[:, :, :3] = np.clip(new_bgr, 0, 255).astype(np.uint8)
    return out


def extract_quadrants_rgba(sheet_path, char_name):
    """
    Slice a 2x2 sprite sheet on solid cream (#EAE5CD) into 4 full-quadrant RGBA images
    [TL, TR, BL, BR] preserving exact relative positions of character + detached props
    (floating leaves, tossed balls, spilled acorns) and true jump heights!
    """
    img = cv2.imread(sheet_path)
    if img is None:
        raise FileNotFoundError(sheet_path)
    H, W = img.shape[:2]
    hy, hx = H // 2, W // 2
    boxes = [(0, 0, hx, hy), (hx, 0, W, hy), (0, hy, hx, H), (hx, hy, W, H)]

    quads = []
    for (x0, y0, x1, y1) in boxes:
        q_img = img[y0:y1, x0:x1].copy()
        qh, qw = q_img.shape[:2]

        # Sample background cream from outer 10px border of this quadrant
        bpx = np.concatenate([
            q_img[:10, :].reshape(-1, 3),
            q_img[-10:, :].reshape(-1, 3),
            q_img[:, :10].reshape(-1, 3),
            q_img[:, -10:].reshape(-1, 3),
        ], axis=0)
        bg_med = np.median(bpx, axis=0).astype(np.float32)

        diff = np.linalg.norm(q_img.astype(np.float32) - bg_med[None, None, :], axis=2)
        hsv = cv2.cvtColor(q_img, cv2.COLOR_BGR2HSV)
        S, V = hsv[:, :, 1], hsv[:, :, 2]

        # Exterior walkable flat cream background (never crosses dark outlines OR pure white #FCFBF6 whose diff~50!)
        cand_bg = (diff < 26.0).astype(np.uint8)

        ff = cand_bg.copy()
        mask_ff = np.zeros((qh + 2, qw + 2), np.uint8)
        for x in range(0, qw, 4):
            if ff[0, x] == 1:
                cv2.floodFill(ff, mask_ff, (x, 0), 2)
            if ff[qh - 1, x] == 1:
                cv2.floodFill(ff, mask_ff, (x, qh - 1), 2)
        for y in range(0, qh, 4):
            if ff[y, 0] == 1:
                cv2.floodFill(ff, mask_ff, (0, y), 2)
            if ff[y, qw - 1] == 1:
                cv2.floodFill(ff, mask_ff, (qw - 1, y), 2)

        fg = (ff != 2).astype(np.uint8)
        # Strip any outer 6px frame border artifact / divider line
        fg[:6, :] = 0
        fg[-6:, :] = 0
        fg[:, :6] = 0
        fg[:, -6:] = 0

        # Safely punch interior cream background pockets (e.g. between arm, head, and umbrella shaft/canopy)
        # for big_totoro and chu_totoro (never touch Chibi's white body!).
        # Their bellies are pure white (#FCFBF7, diff~45 from #EAE5CD), whereas true background pockets match bg_med tightly (diff<13).
        if char_name in ("big_totoro", "chu_totoro"):
            inner_bg = ((fg == 1) & (diff < 13.0)).astype(np.uint8)
            nl_h, lb_h, st_h, _ = cv2.connectedComponentsWithStats(inner_bg)
            for i in range(1, nl_h):
                area = st_h[i, cv2.CC_STAT_AREA]
                if 20 <= area <= 28000:
                    fg[lb_h == i] = 0
        else:
            # For chibi_totoro, safely punch enclosed cream pockets inside arched leaf handles ABOVE his head
            ys_fg, _ = np.where(fg > 0)
            if len(ys_fg) > 0:
                fg_top, fg_bot = int(ys_fg.min()), int(ys_fg.max())
                upper_cut = fg_top + int((fg_bot - fg_top) * 0.70)
                inner_bg = ((fg == 1) & (diff < 10.0)).astype(np.uint8)
                nl_h, lb_h, st_h, cen_h = cv2.connectedComponentsWithStats(inner_bg)
                for i in range(1, nl_h):
                    area = st_h[i, cv2.CC_STAT_AREA]
                    y_bot_c = st_h[i, cv2.CC_STAT_TOP] + st_h[i, cv2.CC_STAT_HEIGHT]
                    if 60 <= area <= 25000 and y_bot_c <= upper_cut:
                        fg[lb_h == i] = 0

        # Remove tiny dust speckles (<35px) while keeping detached floating leaves, acorns, balls
        n_lab, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
        clean_fg = np.zeros_like(fg)
        for i in range(1, n_lab):
            if stats[i, cv2.CC_STAT_AREA] >= 35:
                clean_fg[labels == i] = 1

        ero = cv2.erode(clean_fg, np.ones((3, 3), np.uint8), iterations=1)
        alpha = cv2.GaussianBlur(clean_fg.astype(np.float32), (3, 3), 0.6)
        alpha[ero > 0] = 1.0
        alpha_u8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
        rgba = np.dstack([q_img, alpha_u8])
        rgba = normalize_character_colors(rgba, char_name)
        quads.append(rgba)
    return quads


def analyze_quadrant(rgba):
    """Find main character body stats (largest component) + full foreground bbox."""
    alpha = (rgba[:, :, 3] > 128).astype(np.uint8)
    ys, xs = np.where(alpha > 0)
    if len(xs) == 0:
        H, W = rgba.shape[:2]
        return {
            "all_box": (0, 0, W, H),
            "body_box": (W // 4, H // 4, 3 * W // 4, 3 * H // 4),
            "body_cx": W / 2.0,
            "body_bottom": H * 0.85,
            "body_h": H * 0.5,
            "body_mid_w": W * 0.3,
        }
    all_box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)

    n_lab, labels, stats, centroids = cv2.connectedComponentsWithStats(alpha)
    best_i = 1
    best_area = -1
    for i in range(1, n_lab):
        if stats[i, cv2.CC_STAT_AREA] > best_area:
            best_area = stats[i, cv2.CC_STAT_AREA]
            best_i = i

    bx = int(stats[best_i, cv2.CC_STAT_LEFT])
    by = int(stats[best_i, cv2.CC_STAT_TOP])
    bw = int(stats[best_i, cv2.CC_STAT_WIDTH])
    bh = int(stats[best_i, cv2.CC_STAT_HEIGHT])
    body_mask = (labels == best_i).astype(np.uint8)
    # Torso width at 50%-75% of body height (robust to raised arms/umbrellas)
    y_m0 = by + int(bh * 0.50)
    y_m1 = by + int(bh * 0.78)
    mid_slice = body_mask[y_m0:max(y_m0 + 1, y_m1), :]
    col_any = np.where(mid_slice.any(axis=0))[0]
    mid_w = float(col_any.max() - col_any.min() + 1) if len(col_any) > 0 else float(bw)
    body_cx = float(centroids[best_i][0])
    return {
        "all_box": all_box,
        "body_box": (bx, by, bx + bw, by + bh),
        "body_cx": body_cx,
        "body_bottom": float(by + bh),
        "body_h": float(bh),
        "body_mid_w": mid_w,
    }


def align_and_compose_keyframes(quads, char_name):
    """
    Preserve true jump height, squash/stretch, and detached prop positions across all 8 poses!
    Computes ONE consistent scale per sheet (harmonizing sheet_B to sheet_A if needed),
    uses the grounded frames' bottom baseline as ground_y, and records each frame's air_gap
    for dynamic shadow sizing!
    """
    cfg = CHAR_CFG[char_name]
    infos = [analyze_quadrant(q) for q in quads]

    # Keep sheet_A and sheet_B on unified 1:1 camera scale (both sheets use locked 1024x1024 quadrant specs)
    sheet_b_mult = 1.0

    # Reference standing height: median of poses 0, 7 (usually neutral start/end) & 70th pct body_h
    ref_h = float(np.percentile([infos[i]["body_h"] * (1.0 if i < 4 else sheet_b_mult) for i in range(8)], 60))
    base_scale = cfg["target_h"] / max(40.0, ref_h)

    # Check if any frame (including high floating leaf/ball/open umbrella) would exceed top margin
    # Calculate grounded baseline per sheet in source pixels
    bot_a = float(np.percentile([infos[i]["body_bottom"] for i in range(4)], 85))
    bot_b = float(np.percentile([infos[i]["body_bottom"] for i in range(4, 8)], 85))

    max_above_ground = 0.0
    max_half_w = 0.0
    for i, inf in enumerate(infos):
        sc = base_scale * (1.0 if i < 4 else sheet_b_mult)
        bot_ref = bot_a if i < 4 else bot_b
        ax0, ay0, ax1, ay1 = inf["all_box"]
        above = (bot_ref - ay0) * sc
        if above > max_above_ground:
            max_above_ground = above
        hw = max(abs(inf["body_cx"] - ax0), abs(ax1 - inf["body_cx"])) * sc
        if hw > max_half_w:
            max_half_w = hw

    # Fit comfortably inside 720x720 with at least 26px top margin and 26px side margin
    avail_h = cfg["ground_y"] - 26.0
    avail_hw = SIZE / 2.0 - 26.0
    fit_mult = 1.0
    if max_above_ground > avail_h:
        fit_mult = min(fit_mult, avail_h / max_above_ground)
    if max_half_w > avail_hw:
        fit_mult = min(fit_mult, avail_hw / max_half_w)
    base_scale *= fit_mult

    # Also compute median body_cx per sheet so character stays anchored smoothly while allowing side hops
    cx_med_a = float(np.median([infos[i]["body_cx"] for i in range(4)]))
    cx_med_b = float(np.median([infos[i]["body_cx"] for i in range(4, 8)]))

    placed = []
    for i, (q, inf) in enumerate(zip(quads, infos)):
        sc = base_scale * (1.0 if i < 4 else sheet_b_mult)
        bot_ref = bot_a if i < 4 else bot_b
        cx_ref = cx_med_a if i < 4 else cx_med_b

        ax0, ay0, ax1, ay1 = inf["all_box"]
        crop = q[ay0:ay1, ax0:ax1]
        nw = max(4, int(round(crop.shape[1] * sc)))
        nh = max(4, int(round(crop.shape[0] * sc)))
        interp = cv2.INTER_AREA if sc < 1.0 else cv2.INTER_CUBIC
        res = cv2.resize(crop, (nw, nh), interpolation=interp)

        # Position on 720x720 canvas preserving true jump offset & lateral hop offset!
        # Subtle damping (0.55) on horizontal deviation keeps character centered without losing playful side-to-side hops
        dx_src = (inf["body_cx"] - cx_ref) * 0.55
        crop_cx_offset = (inf["body_cx"] - ax0) * sc
        x_left = SIZE / 2.0 + dx_src * sc - crop_cx_offset

        # True vertical offset from sheet ground baseline (positive air_gap = higher in air!)
        air_gap_src = max(0.0, bot_ref - inf["body_bottom"])
        # Clamp tiny <8px baseline jitter to 0 so grounded feet never jitter vertically
        if air_gap_src * sc < 8.0:
            air_gap_px = 0.0
            y_top = cfg["ground_y"] - (inf["body_bottom"] - ay0) * sc
        else:
            air_gap_px = air_gap_src * sc
            y_top = cfg["ground_y"] - (bot_ref - ay0) * sc

        # Ensure bottom of full prop/body stays inside canvas
        if y_top + nh > SIZE - 12:
            y_top = SIZE - 12 - nh
        if y_top < 8:
            y_top = 8

        placed.append({
            "img": res,
            "x_left": float(x_left),
            "y_top": float(y_top),
            "w": nw,
            "h": nh,
            "air_gap": float(air_gap_px),
            "shadow_cx": float(SIZE / 2.0 + dx_src * sc),
        })
    return placed


def alpha_composite_tl(canvas, fg_rgba, x_left, y_top, opacity=1.0):
    if opacity <= 0.01:
        return canvas
    fh, fw = fg_rgba.shape[:2]
    bh, bw = canvas.shape[:2]
    x0 = int(round(x_left))
    y0 = int(round(y_top))
    x1, y1 = x0 + fw, y0 + fh
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(bw, x1), min(bh, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return canvas
    sx0, sy0 = cx0 - x0, cy0 - y0
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
    fg_p = fg_rgba[sy0:sy1, sx0:sx1, :3].astype(np.float32)
    a = (fg_rgba[sy0:sy1, sx0:sx1, 3:4].astype(np.float32) / 255.0) * opacity
    bg_p = canvas[cy0:cy1, cx0:cx1].astype(np.float32)
    canvas[cy0:cy1, cx0:cx1] = np.clip(fg_p * a + bg_p * (1.0 - a), 0, 255).astype(np.uint8)
    return canvas


def draw_soft_shadow(canvas, cx, cy, rx, ry, color_bgr=(162, 169, 174), opacity=0.68):
    H, W = canvas.shape[:2]
    mask = np.zeros((H, W), dtype=np.float32)
    cv2.ellipse(
        mask,
        (int(round(cx)), int(round(cy))),
        (max(3, int(round(rx))), max(2, int(round(ry)))),
        0, 0, 360, opacity, -1, cv2.LINE_AA,
    )
    mask = cv2.GaussianBlur(mask, (9, 9), 1.8)[:, :, None]
    col = np.array(color_bgr, dtype=np.float32)[None, None, :]
    canvas[:] = np.clip(col * mask + canvas.astype(np.float32) * (1.0 - mask), 0, 255).astype(np.uint8)


def draw_static_ground_pebbles(canvas, seed=77, horizon_y=545):
    """Minimalist Studio Ghibli ground pebbles & grass tufts matching 360 walk scenes."""
    rng = np.random.default_rng(seed)
    overlay = canvas.copy()
    for _ in range(22):
        xi = int(rng.uniform(35, SIZE - 35))
        yi = int(rng.uniform(horizon_y, SIZE - 20))
        kind = rng.choice(["pebble", "pebble", "wisp", "tuft"])
        sz = float(rng.uniform(0.75, 1.2))
        if kind == "pebble":
            cv2.ellipse(overlay, (xi, yi), (int(round(5 * sz)), int(round(2.2 * sz))), 0, 0, 360, (158, 164, 152), -1, cv2.LINE_AA)
            cv2.ellipse(overlay, (xi, yi), (int(round(5 * sz)), int(round(2.2 * sz))), 0, 0, 360, (118, 124, 114), 1, cv2.LINE_AA)
        elif kind == "wisp":
            cv2.line(overlay, (xi - int(10 * sz), yi), (xi + int(10 * sz), yi), (170, 173, 154), 2, cv2.LINE_AA)
        else:
            col = (128, 152, 122)
            cv2.line(overlay, (xi, yi), (xi - int(5 * sz), yi - int(8 * sz)), col, 2, cv2.LINE_AA)
            cv2.line(overlay, (xi + 1, yi), (xi + int(4 * sz), yi - int(7 * sz)), col, 2, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.34, canvas, 0.66, 0, canvas)


def draw_rain_overlay(canvas, frame_idx, seed=202):
    """Delicate translucent Ghibli rain streaks looping seamlessly over 64 frames."""
    rng = np.random.default_rng(seed)
    overlay = canvas.copy()
    t = frame_idx / float(TOTAL_FRAMES)
    for _ in range(36):
        x0 = float(rng.uniform(-40, SIZE + 40))
        y_init = float(rng.uniform(0, SIZE))
        speed_mult = int(rng.choice([2, 3]))
        length = float(rng.uniform(18, 34))
        y = (y_init + t * SIZE * speed_mult) % (SIZE + 60) - 30
        x = x0 - (y * 0.08)
        cv2.line(
            overlay,
            (int(round(x)), int(round(y))),
            (int(round(x - length * 0.08)), int(round(y + length))),
            (185, 198, 204),
            1,
            cv2.LINE_AA,
        )
    cv2.addWeighted(overlay, 0.42, canvas, 0.58, 0, canvas)


def draw_sparkles_overlay(canvas, frame_idx, seed=303):
    """Subtle floating golden-green forest sparkles for the seed-growing ritual dance."""
    rng = np.random.default_rng(seed)
    overlay = canvas.copy()
    t = frame_idx / float(TOTAL_FRAMES)
    for i in range(14):
        bx = float(rng.uniform(110, SIZE - 110))
        by_init = float(rng.uniform(140, 620))
        phase = float(rng.uniform(0, 1))
        u = (t * 2.0 + phase) % 1.0
        y = by_init - u * 160.0
        x = bx + math.sin(u * math.tau * 1.5 + i) * 14.0
        rad = max(2, int(round(4.5 * math.sin(u * math.pi))))
        if rad > 1:
            col = (145, 210, 175) if i % 2 == 0 else (155, 225, 240)
            xi, yi = int(round(x)), int(round(y))
            cv2.line(overlay, (xi - rad * 2, yi), (xi + rad * 2, yi), col, 2, cv2.LINE_AA)
            cv2.line(overlay, (xi, yi - rad * 2), (xi, yi + rad * 2), col, 2, cv2.LINE_AA)
            cv2.circle(overlay, (xi, yi), max(1, rad // 2), (235, 250, 255), -1, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.65, canvas, 0.35, 0, canvas)


def load_notes_assets():
    notes = []
    for i in (1, 2):
        p = f"totoro_walk/assets/note_{i}.png"
        if os.path.exists(p):
            im = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            if im is not None:
                notes.append(im)
    return notes


def draw_music_notes(canvas, notes, frame_idx):
    if not notes:
        return
    t = frame_idx / float(TOTAL_FRAMES)
    for k in range(3):
        u = (t * 2.0 + k / 3.0) % 1.0
        op = math.sin(u * math.pi)
        if op < 0.08:
            continue
        nx = 360 + math.sin(u * math.tau + k * 1.9) * 55 + (k - 1) * 42
        ny = 250 - u * 140
        spr = notes[k % len(notes)]
        sc = 0.72 + 0.18 * math.sin(u * math.pi)
        nh = max(4, int(round(spr.shape[0] * sc)))
        nw = max(4, int(round(spr.shape[1] * sc)))
        spr_r = cv2.resize(spr, (nw, nh), interpolation=cv2.INTER_AREA)
        alpha_composite_tl(canvas, spr_r, nx - nw / 2.0, ny - nh / 2.0, opacity=op * 0.9)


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


def process_behaviour(char_name, slug, label, pacing, master_bg, notes):
    adir = os.path.join(BASE, char_name, slug)
    sheet_a = os.path.join(adir, "raw", "sheet_A.png")
    sheet_b = os.path.join(adir, "raw", "sheet_B.png")
    if not (os.path.exists(sheet_a) and os.path.exists(sheet_b)):
        print(f"[SKIP] Missing raw sheets for {char_name}/{slug}")
        return False

    kf_dir = os.path.join(adir, "keyframes")
    fr_dir = os.path.join(adir, "frames")
    os.makedirs(kf_dir, exist_ok=True)
    os.makedirs(fr_dir, exist_ok=True)

    quads_a = extract_quadrants_rgba(sheet_a, char_name)
    quads_b = extract_quadrants_rgba(sheet_b, char_name)
    quads = quads_a + quads_b

    placed = align_and_compose_keyframes(quads, char_name)
    for idx, p in enumerate(placed, start=1):
        cv2.imwrite(os.path.join(kf_dir, f"kf_{idx:02d}.png"), p["img"])

    cfg = CHAR_CFG[char_name]
    bg_with_ground = master_bg.copy()
    seed_val = sum(ord(c) for c in (char_name + slug)) % 997
    draw_static_ground_pebbles(bg_with_ground, seed=seed_val)

    # Save 4x2 contact sheet for fast visual audit
    tiles = []
    for idx, p in enumerate(placed):
        tile = bg_with_ground.copy()
        air_ratio = min(1.0, p["air_gap"] / 180.0)
        sh_sc = 1.0 - 0.42 * air_ratio
        sh_op = 0.68 * (1.0 - 0.48 * air_ratio)
        draw_soft_shadow(tile, p["shadow_cx"], cfg["ground_y"], cfg["shadow_rx"] * sh_sc, cfg["shadow_ry"] * sh_sc, opacity=sh_op)
        char_op = 0.24 if (slug in INVISIBLE_ANIMS and idx in (3, 4)) else (0.62 if (slug in INVISIBLE_ANIMS and idx in (2, 5)) else 1.0)
        alpha_composite_tl(tile, p["img"], p["x_left"], p["y_top"], opacity=char_op)
        cv2.putText(tile, f"P{idx + 1}", (14, 38), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (60, 58, 52), 2, cv2.LINE_AA)
        tiles.append(cv2.resize(tile, (360, 360), interpolation=cv2.INTER_AREA))
    row1 = np.hstack(tiles[:4])
    row2 = np.hstack(tiles[4:])
    sheet_vis = np.vstack([row1, row2])
    cv2.imwrite(os.path.join(adir, "contact_sheet.jpg"), sheet_vis, [cv2.IMWRITE_JPEG_QUALITY, 90])

    # Render 64 frames @ 16 fps (4.00s seamless loop)
    hold = 2 if pacing == "action" else 4
    for f in range(TOTAL_FRAMES):
        pose_idx = (f // hold) % 8
        sub_f = f % hold
        p = placed[pose_idx]

        frame = bg_with_ground.copy()
        air_ratio = min(1.0, p["air_gap"] / 180.0)
        # Subtle breathing/alive micro-offset on hold frames so 16fps feels smooth and lively
        micro_y = math.sin((f / float(TOTAL_FRAMES)) * math.tau * 4.0) * 1.6
        if hold == 4:
            # Tiny progressive micro-nudge toward next pose's vertical position on frame 3 of 4
            p_next = placed[(pose_idx + 1) % 8]
            if sub_f == 3:
                micro_y += np.clip((p_next["y_top"] - p["y_top"]) * 0.14, -4.0, 4.0)

        sh_sc = (1.0 - 0.42 * air_ratio) * (1.0 - micro_y * 0.004)
        sh_op = 0.68 * (1.0 - 0.48 * air_ratio)
        draw_soft_shadow(frame, p["shadow_cx"], cfg["ground_y"], cfg["shadow_rx"] * sh_sc, cfg["shadow_ry"] * sh_sc, opacity=sh_op)

        if slug in INVISIBLE_ANIMS:
            # Smooth translucent fade-in/out for Chibi's disappearing trick
            cycle_u = (f % 32) / 32.0
            if 0.30 <= cycle_u <= 0.66:
                mid = abs(cycle_u - 0.48) / 0.18
                char_op = 0.18 + 0.82 * (mid ** 1.8)
            else:
                char_op = 1.0
        else:
            char_op = 1.0

        alpha_composite_tl(frame, p["img"], p["x_left"], p["y_top"] + micro_y, opacity=char_op)

        if slug in RAIN_ANIMS:
            draw_rain_overlay(frame, f, seed=seed_val + 11)
        if slug in SPARKLE_ANIMS:
            draw_sparkles_overlay(frame, f, seed=seed_val + 29)
        if slug in MUSIC_ANIMS:
            draw_music_notes(frame, notes, f)

        cv2.imwrite(os.path.join(fr_dir, f"frame_{f + 1:03d}.png"), frame)

    out_mp4 = os.path.join(adir, f"{char_name}_{slug}.mp4")
    encode_mp4(os.path.join(fr_dir, "frame_%03d.png"), out_mp4, fps=FPS)
    print(f"Rendered {char_name}/{slug}: {TOTAL_FRAMES} frames + {os.path.basename(out_mp4)}")
    return True


def build_character_showcases(char_name, anims):
    """Build 5x3 animated showcase grid MP4, preview JPG, and sequential 30s reel MP4."""
    cdir = os.path.join(BASE, char_name)
    avail = []
    for slug, label, pacing in anims:
        fr_dir = os.path.join(cdir, slug, "frames")
        if os.path.exists(os.path.join(fr_dir, f"frame_{TOTAL_FRAMES:03d}.png")):
            avail.append((slug, label, fr_dir))
    if len(avail) < 15:
        print(f"[INFO] {char_name}: {len(avail)}/15 complete; skipping full showcase until all 15 finish.")
        return

    # 1. 5x3 Animated Grid (1800x1080, 360x360 per tile, 64 frames = 4.0s)
    grid_tmp = os.path.join(cdir, "_grid_frames")
    os.makedirs(grid_tmp, exist_ok=True)
    tw, th = 360, 360
    for f in range(1, TOTAL_FRAMES + 1):
        canvas = np.zeros((th * 3, tw * 5, 3), dtype=np.uint8)
        for idx, (slug, label, fr_dir) in enumerate(avail):
            r, c = divmod(idx, 5)
            im = cv2.imread(os.path.join(fr_dir, f"frame_{f:03d}.png"))
            tile = cv2.resize(im, (tw, th), interpolation=cv2.INTER_AREA)
            # Clean subtle caption at top-left
            txt = f"{idx + 1:02d}. {label}"
            if len(txt) > 28:
                txt = txt[:27] + "."
            cv2.putText(tile, txt, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (240, 236, 220), 3, cv2.LINE_AA)
            cv2.putText(tile, txt, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (55, 52, 46), 1, cv2.LINE_AA)
            canvas[r * th:(r + 1) * th, c * tw:(c + 1) * tw] = tile
        cv2.imwrite(os.path.join(grid_tmp, f"grid_{f:03d}.png"), canvas)
        if f == 12:
            cv2.imwrite(os.path.join(cdir, f"{char_name}_15_showcase_preview.jpg"), canvas, [cv2.IMWRITE_JPEG_QUALITY, 90])

    grid_mp4 = os.path.join(cdir, f"{char_name}_15_showcase_grid.mp4")
    encode_mp4(os.path.join(grid_tmp, "grid_%03d.png"), grid_mp4, fps=FPS)

    # 2. Sequential 30s Reel (2.0s = 32 frames per behaviour x 15 = 480 frames @ 16 fps)
    reel_tmp = os.path.join(cdir, "_reel_frames")
    os.makedirs(reel_tmp, exist_ok=True)
    out_idx = 0
    for idx, (slug, label, fr_dir) in enumerate(avail):
        for f in range(1, 33):
            out_idx += 1
            im = cv2.imread(os.path.join(fr_dir, f"frame_{f:03d}.png"))
            txt = f"{idx + 1:02d}/15  {label}"
            cv2.putText(im, txt, (24, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (242, 238, 224), 4, cv2.LINE_AA)
            cv2.putText(im, txt, (24, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (52, 49, 44), 2, cv2.LINE_AA)
            cv2.imwrite(os.path.join(reel_tmp, f"reel_{out_idx:04d}.png"), im)

    reel_mp4 = os.path.join(cdir, f"{char_name}_15_reel.mp4")
    encode_mp4(os.path.join(reel_tmp, "reel_%04d.png"), reel_mp4, fps=FPS)

    # Clean up temporary showcase frame directories
    import shutil
    shutil.rmtree(grid_tmp, ignore_errors=True)
    shutil.rmtree(reel_tmp, ignore_errors=True)
    print(f"Built {os.path.basename(grid_mp4)}, {os.path.basename(reel_mp4)}, and {char_name}_15_showcase_preview.jpg!")


def main():
    manifest = load_manifest()
    master_bg = build_master_bg_720()
    notes = load_notes_assets()

    args = sys.argv[1:]
    if not args:
        targets = list(manifest.keys())
    else:
        targets = args

    for t in targets:
        if "/" in t:
            char_name, slug = t.split("/", 1)
            for s, lbl, pac in manifest[char_name]:
                if s == slug:
                    process_behaviour(char_name, s, lbl, pac, master_bg, notes)
        else:
            char_name = t
            for s, lbl, pac in manifest[char_name]:
                process_behaviour(char_name, s, lbl, pac, master_bg, notes)
            build_character_showcases(char_name, manifest[char_name])


if __name__ == "__main__":
    main()
