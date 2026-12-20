import cv2
import numpy as np
import os

W, H = 1280, 720
os.makedirs('totoro_walk/keyframes_aligned', exist_ok=True)
os.makedirs('totoro_walk/cutouts', exist_ok=True)
os.makedirs('totoro_walk/assets', exist_ok=True)

# 1. Build clean master radial vignette background from ref.jpg
ref = cv2.imread('totoro_walk/ref.jpg')
ref_r = cv2.resize(ref, (W, H), interpolation=cv2.INTER_CUBIC)
yy, xx = np.mgrid[0:H, 0:W]
r_norm = np.sqrt(((xx - W/2.0)/(W/2.0))**2 + ((yy - H/2.0)/(H/2.0))**2)
mask_bg_ref = (
    (yy < 55)
    | (xx > W - 70)
    | ((xx > 550) & (xx < 1100) & (yy < 260))
    | ((yy > H - 35) & ((xx < 120) | (xx > W - 120)))
)
master_bg = np.zeros((H, W, 3), dtype=np.float32)
for c in range(3):
    coef = np.polyfit(r_norm[mask_bg_ref], ref_r[:, :, c][mask_bg_ref], 3)
    master_bg[:, :, c] = np.polyval(coef, r_norm)
master_bg_u8 = np.clip(master_bg, 0, 255).astype(np.uint8)
cv2.imwrite('totoro_walk/assets/master_bg.png', master_bg_u8)

kfs = [
    ('01_ContactA', 'totoro_walk/keyframes/kf_strideA_1.jpg'),
    ('02_DownA',    'totoro_walk/keyframes/kf_strideA_2.jpg'),
    ('03_PassingA', 'totoro_walk/keyframes/kf_03_passingA.png'),
    ('04_UpA',      'totoro_walk/keyframes/kf_04_upA.png'),
    ('05_ContactB', 'totoro_walk/keyframes/kf_strideB.jpg'),
    ('06_DownB',    'totoro_walk/keyframes/kf_06_downB.png'),
    ('07_PassingB', 'totoro_walk/keyframes/kf_passingB.png'),
    ('08_UpB',      'totoro_walk/keyframes/kf_08_upB.png'),
]

def extract_character_mask(img_bgr):
    """
    Bulletproof cel-art segmentation:
    Flood-fill ONLY within (V > 152 and S < 55) from image exterior.
    - Strips the smooth warm-beige vignette AND the flat gray ground shadows cleanly.
    - CANNOT enter any dark outline (V < 140), gray-brown Totoro fur (V < 160), dark-blue umbrella,
      blue Chu-Totoro, green leaves, or Chibi-Totoro's white body (enclosed by its dark outline!).
    """
    h, w = img_bgr.shape[:2]
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    S, V = hsv[:, :, 1], hsv[:, :, 2]

    # Candidate exterior pixels: warm beige bg OR cool-gray ground shadow (not outlines, not colorful, not dark fur)
    # Also check color distance from warm-beige/cool-gray axis (no strong blue/green/brown tint)
    b = img_bgr[:, :, 0].astype(np.int16)
    g = img_bgr[:, :, 1].astype(np.int16)
    r = img_bgr[:, :, 2].astype(np.int16)
    # Gray-brown Totoro body is around BGR=(118, 134, 140) -> V ~ 140, clearly < 158!
    # Ground shadow is around BGR=(163, 173, 179) -> V ~ 179, S ~ 23!
    # Cream background is around BGR=(188..218, 217..237, 223..240) -> V ~ 223..240, S ~ 20..42!
    cand_bg = ((V > 158) & (S < 55) & ((r - b) > -5) & ((g - b) > -5)).astype(np.uint8)

    # Slightly erode dark-outline barrier? No, cand_bg is ALREADY 0 on dark outlines (V < 140)!
    # Flood-fill cand_bg starting from the 4 outer edges
    ff = cand_bg.copy()
    mask_ff = np.zeros((h + 2, w + 2), np.uint8)
    for x in range(0, w, 16):
        if ff[0, x] == 1:
            cv2.floodFill(ff, mask_ff, (x, 0), 2)
        if ff[h - 1, x] == 1:
            cv2.floodFill(ff, mask_ff, (x, h - 1), 2)
    for y in range(0, h, 16):
        if ff[y, 0] == 1:
            cv2.floodFill(ff, mask_ff, (0, y), 2)
        if ff[y, w - 1] == 1:
            cv2.floodFill(ff, mask_ff, (w - 1, y), 2)

    ext_bg = (ff == 2)
    fg_hard = (~ext_bg).astype(np.uint8)

    # Also remove tiny enclosed background loops (like inside umbrella hook or between Chibi's curved stem and ear)
    # Wait: Chibi's stem is open on the right, so it's ALREADY reached by exterior flood-fill!
    # Remove any small stray specks (< 400 px)
    n_lab, labels, stats, _ = cv2.connectedComponentsWithStats(fg_hard)
    clean_fg = np.zeros_like(fg_hard)
    for i in range(1, n_lab):
        if stats[i, cv2.CC_STAT_AREA] > 400:
            clean_fg[labels == i] = 1

    # Remove any 1-2px shadow fringe left along bottom of feet by dilating ext_bg slightly?
    # Better: keep full 1px anti-aliased outline crisp!
    ero = cv2.erode(clean_fg, np.ones((3, 3), np.uint8), iterations=1)
    alpha = cv2.GaussianBlur(clean_fg.astype(np.float32), (3, 3), 0.65)
    alpha[ero > 0] = 1.0
    return alpha, clean_fg

frames_bgr = {}
for label, path in kfs:
    im = cv2.imread(path)
    frames_bgr[label] = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)

# FIX 1: Patch ALL 5 missing belly chevrons on 04_UpA using 01_ContactA (where all 5 are 100% visible!)
im01 = frames_bgr['01_ContactA']
im04 = frames_bgr['04_UpA'].copy()

def find_belly_top_cx(im):
    # Strictly below mouth (y >= 315), inside belly x=[180, 380]
    sub = im[315:540, 180:380]
    cream = (sub[:, :, 0] > 205) & (sub[:, :, 1] > 225) & (sub[:, :, 2] > 235)
    ys, xs = np.where(cream)
    return 180 + int(np.median(xs)), 315 + int(ys.min())

bx01, by01 = find_belly_top_cx(im01)
bx04, by04 = find_belly_top_cx(im04)
print(f"Belly anchor 01=({bx01},{by01}), 04=({bx04},{by04})")

# Grab generous upper-belly box from 01_ContactA containing ALL 5 chevrons
y0_1, y1_1 = by01 + 10, by01 + 145
x0_1, x1_1 = bx01 - 85, bx01 + 85
patch01 = im01[y0_1:y1_1, x0_1:x1_1]
is_non_cream = ((patch01[:, :, 0] < 195) | (patch01[:, :, 1] < 215) | (patch01[:, :, 2] < 225)).astype(np.uint8)
n_l, lab, st, _ = cv2.connectedComponentsWithStats(is_non_cream)
chev_mask = np.zeros_like(is_non_cream)
ph, pw = patch01.shape[:2]
chev_count = 0
for i in range(1, n_l):
    x, y, cw, ch, area = st[i]
    if x > 2 and y > 2 and (x + cw) < pw - 2 and (y + ch) < ph - 2 and 40 < area < 2500:
        chev_mask[lab == i] = 1
        chev_count += 1
print(f"Copied {chev_count} chevrons ({chev_mask.sum()} px) from 01_ContactA -> 04_UpA")

chev_alpha = cv2.GaussianBlur(cv2.dilate(chev_mask.astype(np.float32), np.ones((3, 3), np.uint8)), (3, 3), 0.7)
y0_4, y1_4 = by04 + 6, by04 + 141
x0_4, x1_4 = bx04 - 85, bx04 + 85
dst = im04[y0_4:y1_4, x0_4:x1_4].astype(np.float32)
dst_is_cream = ((dst[:, :, 0] > 195) & (dst[:, :, 1] > 215) & (dst[:, :, 2] > 225)).astype(np.float32)
dst_is_cream = cv2.erode(dst_is_cream, np.ones((3, 3), np.uint8))
m3 = (chev_alpha * dst_is_cream)[:, :, None]
im04[y0_4:y1_4, x0_4:x1_4] = np.clip(patch01.astype(np.float32) * m3 + dst * (1.0 - m3), 0, 255).astype(np.uint8)
frames_bgr['04_UpA'] = im04

# FIX 2: Clean tiny stray chest chevrons on Chu-Totoro in 03_PassingA (search generous chest box y=455..560)
im03 = frames_bgr['03_PassingA'].copy()
sub_chu = im03[455:565, 650:725]
is_white = (sub_chu[:, :, 0] > 215) & (sub_chu[:, :, 1] > 215) & (sub_chu[:, :, 2] > 215)
if is_white.sum() > 80:
    white_col = np.median(sub_chu[is_white], axis=0)
    # Paint over small blue/gray marks inside Chu's white chest (around y=470..520, x=665..705)
    non_w = (~is_white).astype(np.uint8)
    nl, lb, sts, _ = cv2.connectedComponentsWithStats(non_w)
    cleaned = 0
    for i in range(1, nl):
        x, y, cw, ch, area = sts[i]
        # Interior or small chevron touching only top chest edge
        if 10 < area < 450 and x > 1 and (x + cw) < sub_chu.shape[1] - 1 and y > 1 and (y + ch) < sub_chu.shape[0] - 1:
            sub_chu[lb == i] = white_col
            cleaned += 1
    # Also check any blue-gray chevron pixel inside the white belly hull
    contours, _ = cv2.findContours(is_white.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        largest = max(contours, key=cv2.contourArea)
        hull = cv2.convexHull(largest)
        hull_mask = np.zeros(is_white.shape, dtype=np.uint8)
        cv2.drawContours(hull_mask, [hull], -1, 1, -1)
        # Erode hull slightly to stay strictly inside white belly
        hull_in = cv2.erode(hull_mask, np.ones((5, 5), np.uint8))
        stray = (hull_in == 1) & (~is_white)
        sub_chu[stray] = white_col
        cleaned += int(stray.sum())
    print(f"Cleaned Chu-Totoro chest in 03_PassingA ({cleaned} px/blobs)")
    im03[455:565, 650:725] = sub_chu
frames_bgr['03_PassingA'] = im03

# Segment each frame into 3 crisp shadow-free character cutouts!
char_data = {name: {} for name in ['Big', 'Chu', 'Chibi']}

for label, _ in kfs:
    im = frames_bgr[label]
    alpha, fg = extract_character_mask(im)
    col_sum = fg.sum(axis=0)
    g1 = 550 + int(np.argmin(col_sum[550:660]))
    g2 = 815 + int(np.argmin(col_sum[815:935]))
    zones = [('Big', 0, g1), ('Chu', g1, g2), ('Chibi', g2, W)]
    for name, x0, x1 in zones:
        m = np.zeros_like(fg)
        m[:, x0:x1] = fg[:, x0:x1]
        ys, xs = np.where(m > 0)
        y_min, y_max = ys.min(), ys.max()
        # Anchor X on the UPPER 55% of the character (head & torso) so kicking legs/arms don't jitter torso!
        y_cut = y_min + int((y_max - y_min) * 0.55)
        upper_m = m.copy()
        upper_m[y_cut:, :] = 0
        uys, uxs = np.where(upper_m > 0)
        cx_torso = float(np.mean(uxs))
        y_feet = float(y_max)
        char_h = float(y_max - y_min)
        a_zone = np.zeros_like(alpha)
        a_zone[:, x0:x1] = alpha[:, x0:x1]
        rgba = np.dstack([im, np.clip(a_zone * 255, 0, 255).astype(np.uint8)])
        x_lo, x_hi = max(0, xs.min() - 4), min(W, xs.max() + 5)
        y_lo, y_hi = max(0, ys.min() - 4), min(H, ys.max() + 5)
        crop = rgba[y_lo:y_hi, x_lo:x_hi]
        char_data[name][label] = {
            'crop': crop,
            'cx_local': cx_torso - x_lo,
            'yfeet_local': y_feet - y_lo,
            'h': char_h,
            'cx_orig': cx_torso,
            'yfeet_orig': y_feet,
        }
        cv2.imwrite(f'totoro_walk/cutouts/{label}_{name}.png', crop)

# Compute canonical target horizontal center, ground foot level, and height from 01_ContactA & 05_ContactB
targets = {}
for name in ['Big', 'Chu', 'Chibi']:
    cx_t = 0.5 * (char_data[name]['01_ContactA']['cx_orig'] + char_data[name]['05_ContactB']['cx_orig'])
    yf_t = 0.5 * (char_data[name]['01_ContactA']['yfeet_orig'] + char_data[name]['05_ContactB']['yfeet_orig'])
    h_t  = 0.5 * (char_data[name]['01_ContactA']['h'] + char_data[name]['05_ContactB']['h'])
    targets[name] = (cx_t, yf_t, h_t)
    print(f"Target {name:5s}: cx={cx_t:.1f}, yfeet={yf_t:.1f}, h={h_t:.1f}")

# Physical walk-cycle vertical bounce offset (negative = bouncing UP, positive = squashing DOWN)
# Shadows stay pinned on the ground plane and shrink slightly on Up / widen slightly on Down!
bounce_y = {
    '01_ContactA':  0.0,
    '02_DownA':    +7.0,
    '03_PassingA': -3.0,
    '04_UpA':     -15.0,
    '05_ContactB':  0.0,
    '06_DownB':    +7.0,
    '07_PassingB': -3.0,
    '08_UpB':     -15.0,
}

shadow_scale = {
    '01_ContactA': 1.00,
    '02_DownA':    1.04,
    '03_PassingA': 0.94,
    '04_UpA':      0.86,
    '05_ContactB': 1.00,
    '06_DownB':    1.04,
    '07_PassingB': 0.94,
    '08_UpB':      0.86,
}

# Canonical oval shadow dimensions (rx, ry, dx_offset_from_cx, dy_offset_from_yfeet) matching ref.jpg!
shadow_cfg = {
    'Big':   (178, 28, +18, -6),
    'Chu':   ( 90, 21,  +4, -4),
    'Chibi': ( 56, 15,  +2, -3),
}

def draw_soft_shadow(canvas, cx, cy, rx, ry, color_bgr=(162, 169, 174), opacity=0.72):
    overlay = canvas.copy()
    cv2.ellipse(overlay, (int(round(cx)), int(round(cy))), (int(round(rx)), int(round(ry))), 0, 0, 360, color_bgr, -1, cv2.LINE_AA)
    # Slight 2px soft edge blur on shadow mask
    mask = np.zeros(canvas.shape[:2], dtype=np.float32)
    cv2.ellipse(mask, (int(round(cx)), int(round(cy))), (int(round(rx)), int(round(ry))), 0, 0, 360, opacity, -1, cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (5, 5), 1.0)[:, :, None]
    return np.clip(overlay.astype(np.float32) * mask + canvas.astype(np.float32) * (1.0 - mask), 0, 255).astype(np.uint8)

def alpha_composite(bg_bgr, fg_rgba, x_pos, y_pos):
    out = bg_bgr.copy()
    fh, fw = fg_rgba.shape[:2]
    bh, bw = out.shape[:2]
    x0, y0 = int(round(x_pos)), int(round(y_pos))
    x1, y1 = x0 + fw, y0 + fh
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(bw, x1), min(bh, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return out
    sx0, sy0 = cx0 - x0, cy0 - y0
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
    fg_p = fg_rgba[sy0:sy1, sx0:sx1, :3].astype(np.float32)
    a = (fg_rgba[sy0:sy1, sx0:sx1, 3:4].astype(np.float32)) / 255.0
    bg_p = out[cy0:cy1, cx0:cx1].astype(np.float32)
    out[cy0:cy1, cx0:cx1] = np.clip(fg_p * a + bg_p * (1.0 - a), 0, 255).astype(np.uint8)
    return out

# Save alignment metadata so the 12-second renderer can reuse the exact cutouts and shadows!
import json
meta = {'targets': targets, 'bounce_y': bounce_y, 'shadow_scale': shadow_scale, 'shadow_cfg': shadow_cfg, 'frames': []}

grid = np.zeros((H * 2, W * 4, 3), dtype=np.uint8)
for idx, (label, _) in enumerate(kfs):
    canvas = master_bg_u8.copy()
    frame_meta = {'label': label, 'chars': {}}
    # Draw clean shadows FIRST on the ground plane
    for name in ['Big', 'Chu', 'Chibi']:
        cx_t, yf_t, h_t = targets[name]
        rx, ry, sdx, sdy = shadow_cfg[name]
        sc = shadow_scale[label]
        canvas = draw_soft_shadow(canvas, cx_t + sdx, yf_t + sdy, rx * sc, ry * sc)
    # Composite characters on top
    for name in ['Big', 'Chu', 'Chibi']:
        d = char_data[name][label]
        cx_t, yf_t, h_t = targets[name]
        crop = d['crop']
        scale = 1.0
        ratio = h_t / d['h']
        if ratio > 1.05 or ratio < 0.95:
            scale = float(np.clip(ratio, 0.92, 1.08))
            nw = int(round(crop.shape[1] * scale))
            nh = int(round(crop.shape[0] * scale))
            crop = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_CUBIC)
        cx_loc = d['cx_local'] * scale
        yf_loc = d['yfeet_local'] * scale
        b_mult = 1.0 if name == 'Big' else (0.85 if name == 'Chu' else 0.70)
        x_draw = cx_t - cx_loc
        y_draw = yf_t - yf_loc + bounce_y[label] * b_mult
        canvas = alpha_composite(canvas, crop, x_draw, y_draw)
        cutout_path = f'totoro_walk/cutouts/aligned_{label}_{name}.png'
        cv2.imwrite(cutout_path, crop)
        frame_meta['chars'][name] = {
            'path': cutout_path,
            'x_draw': float(x_draw),
            'y_draw': float(y_draw),
        }
    meta['frames'].append(frame_meta)
    out_path = f'totoro_walk/keyframes_aligned/kf_{idx+1:02d}_{label[3:]}.png'
    cv2.imwrite(out_path, canvas)
    tile = canvas.copy()
    cv2.putText(tile, label, (25, 55), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (40, 40, 40), 4, cv2.LINE_AA)
    row, col = idx // 4, idx % 4
    grid[row*H:(row+1)*H, col*W:(col+1)*W] = tile

with open('totoro_walk/align_meta.json', 'w') as f:
    json.dump(meta, f, indent=2)

grid_small = cv2.resize(grid, (1600, 450), interpolation=cv2.INTER_AREA)
cv2.imwrite('totoro_walk/aligned_contact_sheet.jpg', grid_small, [cv2.IMWRITE_JPEG_QUALITY, 92])
print('Aligned all 8 keyframes cleanly!')
