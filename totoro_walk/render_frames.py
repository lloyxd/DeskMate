import cv2
import numpy as np
import json
import math
import os

W, H = 1280, 720
FPS = 16
DURATION = 12.0
TOTAL_FRAMES = int(FPS * DURATION)  # 192 individual frames
GROUND_SPEED = 210.0  # px/sec rightward scroll = trio walking straight left at steady marching speed

os.makedirs('totoro_walk/frames', exist_ok=True)

with open('totoro_walk/align_meta.json', 'r') as f:
    meta = json.load(f)

master_bg = cv2.imread('totoro_walk/assets/master_bg.png')
notes = [
    cv2.imread('totoro_walk/assets/note1.png', cv2.IMREAD_UNCHANGED),
    cv2.imread('totoro_walk/assets/note2.png', cv2.IMREAD_UNCHANGED),
    cv2.imread('totoro_walk/assets/note3.png', cv2.IMREAD_UNCHANGED),
]
acorns = [
    cv2.imread('totoro_walk/assets/acorn1.png', cv2.IMREAD_UNCHANGED),
    cv2.imread('totoro_walk/assets/acorn2.png', cv2.IMREAD_UNCHANGED),
]

# Preload all 8 aligned character cutouts
kf_cutouts = []
for fm in meta['frames']:
    entry = {'label': fm['label'], 'chars': {}}
    for name in ['Big', 'Chu', 'Chibi']:
        c = fm['chars'][name]
        img = cv2.imread(c['path'], cv2.IMREAD_UNCHANGED)
        entry['chars'][name] = {
            'img': img,
            'x': c['x_draw'],
            'y': c['y_draw'],
        }
    kf_cutouts.append(entry)

targets = meta['targets']
shadow_cfg = meta['shadow_cfg']
shadow_scales = [meta['shadow_scale'][fm['label']] for fm in meta['frames']]
bounce_ys = [meta['bounce_y'][fm['label']] for fm in meta['frames']]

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

def alpha_composite_topleft(canvas, fg_rgba, x0, y0):
    fh, fw = fg_rgba.shape[:2]
    bh, bw = canvas.shape[:2]
    x0i, y0i = int(round(x0)), int(round(y0))
    x1, y1 = x0i + fw, y0i + fh
    cx0, cy0 = max(0, x0i), max(0, y0i)
    cx1, cy1 = min(bw, x1), min(bh, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return canvas
    sx0, sy0 = cx0 - x0i, cy0 - y0i
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
    fg_p = fg_rgba[sy0:sy1, sx0:sx1, :3].astype(np.float32)
    a = fg_rgba[sy0:sy1, sx0:sx1, 3:4].astype(np.float32) / 255.0
    bg_p = canvas[cy0:cy1, cx0:cx1].astype(np.float32)
    canvas[cy0:cy1, cx0:cx1] = np.clip(fg_p * a + bg_p * (1.0 - a), 0, 255).astype(np.uint8)
    return canvas

def draw_soft_shadow(canvas, cx, cy, rx, ry, color_bgr=(162, 169, 174), opacity=0.72):
    mask = np.zeros((H, W), dtype=np.float32)
    cv2.ellipse(mask, (int(round(cx)), int(round(cy))), (max(2, int(round(rx))), max(2, int(round(ry)))), 0, 0, 360, opacity, -1, cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (5, 5), 1.0)[:, :, None]
    col = np.array(color_bgr, dtype=np.float32)[None, None, :]
    canvas[:] = np.clip(col * mask + canvas.astype(np.float32) * (1.0 - mask), 0, 255).astype(np.uint8)

# Pre-generate deterministic subtle minimalist ground details (tiny pebbles, wisps, delicate 2-blade grass tufts)
# Spaced across a looping world tile of width 2520px (= 12s * 210px/s -> seamless 12s loop!)
WORLD_W = int(round(DURATION * GROUND_SPEED))  # 2520 px exact!
rng = np.random.default_rng(42)
ground_items = []
for i in range(42):
    gx = float(rng.uniform(0, WORLD_W))
    gy = float(rng.uniform(634, 686))
    kind = rng.choice(['pebble', 'pebble', 'wisp', 'tuft'])
    size = float(rng.uniform(0.75, 1.35))
    ground_items.append((gx, gy, kind, size))

def draw_ground_details(canvas, scroll_x):
    overlay = canvas.copy()
    for gx, gy, kind, sz in ground_items:
        x = (gx + scroll_x) % WORLD_W - 80
        if x < -40 or x > W + 40:
            continue
        xi, yi = int(round(x)), int(round(gy))
        if kind == 'pebble':
            cv2.ellipse(overlay, (xi, yi), (int(round(5 * sz)), int(round(2.4 * sz))), 0, 0, 360, (158, 164, 152), -1, cv2.LINE_AA)
            cv2.ellipse(overlay, (xi, yi), (int(round(5 * sz)), int(round(2.4 * sz))), 0, 0, 360, (118, 124, 114), 1, cv2.LINE_AA)
        elif kind == 'wisp':
            cv2.line(overlay, (xi - int(11 * sz), yi), (xi + int(11 * sz), yi), (170, 173, 154), 2, cv2.LINE_AA)
        elif kind == 'tuft':
            # Subtle muted sage-olive 2-blade Ghibli grass wisp
            col = (128, 152, 122)
            cv2.line(overlay, (xi, yi), (xi - int(5 * sz), yi - int(9 * sz)), col, 2, cv2.LINE_AA)
            cv2.line(overlay, (xi + 1, yi), (xi + int(4 * sz), yi - int(7 * sz)), col, 2, cv2.LINE_AA)
    # Soft muted blend so background remains clean, minimalist, and faithful to ref.jpg
    cv2.addWeighted(overlay, 0.42, canvas, 0.58, 0, canvas)

# Schedule dropping acorns behind Chibi-Totoro!
# Period = 1.0s (one acorn drops per full stride cycle -> 12 acorns across 12s, seamless loop!)
ACORN_PERIOD = 1.0
acorn_spawn_times = [k * ACORN_PERIOD - 3.0 for k in range(18)]  # pre-seeded before t=0 so 2 acorns are already trailing at t=0!

def draw_acorns(canvas, t):
    # Chibi-Totoro's acorn sack exit point
    spawn_x = 1018.0
    spawn_y = 576.0
    ground_y = 631.0
    for idx, t0 in enumerate(acorn_spawn_times):
        age = t - t0
        if age < 0 or age > 3.2:
            continue
        spr = acorns[idx % len(acorns)]
        # Phase 1: Drop from sack with gentle rightward drift & arc (0 .. 0.34s)
        if age < 0.34:
            u = age / 0.34
            ax = spawn_x + 48.0 * u
            ay = spawn_y + (ground_y - spawn_y) * (u * u) - 18.0 * math.sin(math.pi * u)
            rot = -40.0 * u
            shad_r = 4.0 + 7.0 * u
            shad_op = 0.25 + 0.35 * u
        # Phase 2: Cute little ground bounce (0.34 .. 0.54s)
        elif age < 0.54:
            u = (age - 0.34) / 0.20
            dt_g = age - 0.34
            ax = spawn_x + 48.0 + GROUND_SPEED * dt_g
            ay = ground_y - 11.0 * math.sin(math.pi * u)
            rot = -40.0 - 25.0 * u
            shad_r = 10.0 - 2.0 * math.sin(math.pi * u)
            shad_op = 0.55
        # Phase 3: Resting on ground, scrolling steadily right at GROUND_SPEED as the trio walks left!
        else:
            dt_g = age - 0.34
            ax = spawn_x + 48.0 + GROUND_SPEED * dt_g
            ay = ground_y
            rot = 0.0 if (idx % 2 == 0) else -12.0
            shad_r = 11.0
            shad_op = 0.60
        if ax > W + 40:
            continue
        # Draw tiny ground shadow under acorn
        draw_soft_shadow(canvas, ax + 1, ground_y + 11, shad_r, 3.6, color_bgr=(162, 169, 174), opacity=shad_op)
        alpha_composite(canvas, spr, ax, ay, opacity=1.0, scale=0.95, angle_deg=rot)

# Schedule floating musical notes puffing out of Chu-Totoro's ocarina!
# Period = 0.375s (exact harmonic of 12s -> 32 notes across 12s, seamless loop!)
NOTE_PERIOD = 0.375
note_spawn_times = [k * NOTE_PERIOD - 1.5 for k in range(40)]

def draw_notes(canvas, t):
    # Just above/left of Chu-Totoro's ocarina
    base_x = 636.0
    base_y = 468.0
    life = 1.35
    for idx, t0 in enumerate(note_spawn_times):
        age = t - t0
        if age < 0 or age > life:
            continue
        u = age / life
        spr = notes[idx % len(notes)]
        # Alternate slightly left/right puff angles just like ref.jpg's 3-note cluster
        x_spread = (-18.0, 4.0, -6.0)[idx % 3]
        nx = base_x + x_spread + 34.0 * u + 10.0 * math.sin(u * math.pi * 2.5 + idx)
        ny = base_y - 118.0 * u
        # Smooth fade in (0..0.15) and fade out (0.65..1.0)
        if u < 0.15:
            op = u / 0.15
        elif u > 0.65:
            op = max(0.0, (1.0 - u) / 0.35)
        else:
            op = 1.0
        sc = 0.72 + 0.35 * min(1.0, u / 0.25)
        rot = 7.0 * math.sin(u * math.pi * 2.0 + idx)
        alpha_composite(canvas, spr, nx, ny, opacity=op * 0.92, scale=sc, angle_deg=rot)

print(f"Rendering {TOTAL_FRAMES} individual frames ({DURATION}s @ {FPS}fps)...")
for fidx in range(TOTAL_FRAMES):
    t = fidx / float(FPS)
    # 8 poses per 1.0s -> each keyframe held 2 frames at 16fps ("on twos")
    kf_idx = (fidx // 2) % 8
    next_kf_idx = (kf_idx + 1) % 8
    sub = fidx % 2  # 0 or 1

    canvas = master_bg.copy()

    # 1. Subtle scrolling ground details (exact walking straight forward speed!)
    scroll_x = t * GROUND_SPEED
    draw_ground_details(canvas, scroll_x)

    # 2. Smoothly interpolated elliptical ground shadows (update on ones @ 16fps!)
    sc_now = shadow_scales[kf_idx]
    sc_nxt = shadow_scales[next_kf_idx]
    sc_interp = sc_now if sub == 0 else 0.5 * (sc_now + sc_nxt)

    for name in ['Big', 'Chu', 'Chibi']:
        cx_t, yf_t, _ = targets[name]
        rx, ry, sdx, sdy = shadow_cfg[name]
        draw_soft_shadow(canvas, cx_t + sdx, yf_t + sdy, rx * sc_interp, ry * sc_interp)

    # 3. Trailing acorns behind Chibi-Totoro (behind or right alongside ground plane)
    draw_acorns(canvas, t)

    # 4. Crisp hand-drawn cel-shaded characters (on twos with micro vertical easing on sub=1!)
    dy_now = bounce_ys[kf_idx]
    dy_nxt = bounce_ys[next_kf_idx]
    micro_dy = 0.0 if sub == 0 else 0.35 * (dy_nxt - dy_now)

    entry = kf_cutouts[kf_idx]
    for name in ['Big', 'Chu', 'Chibi']:
        c = entry['chars'][name]
        b_mult = 1.0 if name == 'Big' else (0.85 if name == 'Chu' else 0.70)
        alpha_composite_topleft(canvas, c['img'], c['x'], c['y'] + micro_dy * b_mult)

    # 5. Floating musical notes from Chu-Totoro's ocarina (on ones @ 16fps!)
    draw_notes(canvas, t)

    out_path = f'totoro_walk/frames/frame_{fidx + 1:03d}.png'
    cv2.imwrite(out_path, canvas)

print(f"Successfully rendered {TOTAL_FRAMES} individual frames to totoro_walk/frames/!")
