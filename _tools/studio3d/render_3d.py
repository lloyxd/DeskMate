"""Fast local HTTP + Headless Edge WebGL batch renderer for 3D sprite packs.

Launches a local static+upload server on an ephemeral port, opens headless Edge
on a Three.js scene HTML page, receives 2x-supersampled transparent PNG frames
via HTTP POST, Lanczos-downsamples them to target cell size, stitches horizontal
sprite strips, and composes high-res turnaround & pose display sheets.
"""

from __future__ import annotations

import base64
import io
import json
import subprocess
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDIO_DIR = Path(__file__).resolve().parent


def edge_path() -> Path:
    for candidate in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.is_file():
            return candidate
    raise SystemExit("Microsoft Edge was not found; 3D sprite export needs headless Edge.")


class _CaptureState:
    def __init__(self) -> None:
        self.frames: dict[str, Image.Image] = {}
        self.meta: dict = {}
        self.error: str | None = None
        self.done = threading.Event()
        self.lock = threading.Lock()


class _StudioHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, state: _CaptureState, **kwargs) -> None:
        self._state = state
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(str(exc).encode("utf-8"))
            return

        if self.path == "/frame":
            name = str(payload["name"])
            data_url = str(payload["dataURL"])
            _, encoded = data_url.split(",", 1)
            image = Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGBA")
            with self._state.lock:
                self._state.frames[name] = image
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
            return

        if self.path == "/done":
            with self._state.lock:
                self._state.meta = payload if isinstance(payload, dict) else {}
            self._state.done.set()
            self.send_response(200)
            self.send_header("Content-Length", "4")
            self.end_headers()
            self.wfile.write(b"done")
            return

        if self.path == "/error":
            with self._state.lock:
                self._state.error = str(payload.get("error") or "unknown browser error")
            self._state.done.set()
            self.send_response(200)
            self.send_header("Content-Length", "8")
            self.end_headers()
            self.wfile.write(b"recorded")
            return

        self.send_response(404)
        self.end_headers()


def capture_3d_scene(html_path: Path, timeout_s: float = 120.0) -> tuple[dict[str, Image.Image], dict]:
    """Run ``html_path`` inside headless Edge with WebGL and collect all posted PNG frames."""
    html_resolved = html_path.resolve()
    rel = html_resolved.relative_to(REPO_ROOT).as_posix()

    state = _CaptureState()
    handler = partial(_StudioHandler, directory=str(REPO_ROOT), state=state)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{port}/{rel}"
    cmd = [
        str(edge_path()),
        "--headless=new",
        "--enable-webgl",
        "--ignore-gpu-blocklist",
        "--autoplay-policy=no-user-gesture-required",
        "--disable-background-timer-throttling",
        "--window-size=800,800",
        "--virtual-time-budget=60000",
        "--dump-dom",
        url,
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        finished = state.done.wait(timeout=timeout_s)
        if not finished:
            proc.kill()
            _, err = proc.communicate(timeout=5)
            raise RuntimeError(
                f"3D capture timed out after {timeout_s}s for {html_path.name}. stderr={err.decode('utf-8', 'ignore')[:600]}"
            )
        if state.error:
            raise RuntimeError(f"Browser error in {html_path.name}:\n{state.error}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
        server.shutdown()
        server.server_close()
    return state.frames, state.meta


def pack_strip(frames: list[Image.Image], cell_size: int) -> Image.Image:
    """Lanczos-downsample supersampled RGBA frames and stitch into a horizontal strip."""
    strip = Image.new("RGBA", (cell_size * len(frames), cell_size), (0, 0, 0, 0))
    for i, frame in enumerate(frames):
        if frame.size != (cell_size, cell_size):
            frame = frame.resize((cell_size, cell_size), Image.Resampling.LANCZOS)
        strip.paste(frame, (i * cell_size, 0))
    return strip


def measure_bbox(img: Image.Image) -> tuple[int, int, int, int] | None:
    return img.getchannel("A").getbbox()


def verify_strip(name: str, strip: Image.Image, frames: int, cell: int, margin: int = 2) -> list[tuple[int, int, int, int]]:
    assert strip.mode == "RGBA", f"{name} not RGBA"
    assert strip.size == (frames * cell, cell), f"{name} wrong size {strip.size}"
    boxes = []
    for i in range(frames):
        sub = strip.crop((i * cell, 0, (i + 1) * cell, cell))
        bbox = measure_bbox(sub)
        assert bbox is not None, f"{name} frame {i} is empty"
        assert sub.getpixel((0, 0))[3] == 0, f"{name} frame {i} top-left corner not transparent"
        if bbox[0] < margin or bbox[1] < margin or bbox[2] > cell - margin or bbox[3] > cell - margin:
            print(f"  [warn] {name} frame {i} close to edge: bbox={bbox} in {cell}x{cell}")
        boxes.append(bbox)
    return boxes


def _load_font(size: int, bold: bool = False, serif: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = []
    if serif:
        candidates += [r"C:\Windows\Fonts\georgia.ttf", r"C:\Windows\Fonts\pala.ttf"]
    elif bold:
        candidates += [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
    else:
        candidates += [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def compose_turnaround_sheet(
    out_path: Path,
    title: str,
    subtitle: str,
    accent: str,
    swatches: list[tuple[str, str]],
    views: list[tuple[str, str, Image.Image]],
    footer: str,
) -> None:
    """Compose a clean 3200x1520 artbook turnaround display sheet from 3D RGBA renders."""
    w, h = 3200, 1520
    bg = Image.new("RGBA", (w, h), (248, 249, 251, 255))
    draw = ImageDraw.Draw(bg)

    # Subtle drafting grid
    for x in range(0, w, 40):
        draw.line([(x, 0), (x, h)], fill=(230, 234, 240, 220), width=1)
    for y in range(0, h, 40):
        draw.line([(0, y), (w, y)], fill=(230, 234, 240, 220), width=1)

    f_title = _load_font(56, serif=True)
    f_sub = _load_font(18, bold=True)
    f_meta = _load_font(16)
    f_swatch_b = _load_font(14, bold=True)
    f_swatch = _load_font(12)
    f_num = _load_font(16, bold=True)
    f_lbl = _load_font(20, bold=True)

    draw.text((56, 28), title, fill="#2A1F18", font=f_title)
    title_w = draw.textbbox((56, 28), title, font=f_title)[2]
    draw.text((title_w + 28, 38), subtitle, fill=accent, font=f_sub)
    draw.text((title_w + 28, 66), "3D STUDIO GHIBLI RENDER  ·  FULL CHARACTER DISPLAY  ·  TURNAROUND SHEET", fill="#8A8178", font=f_meta)

    # Swatch bar
    draw.rounded_rectangle((48, 118, w - 48, 214), radius=18, fill="#FFFFFF", outline="#E6E8EC", width=2)
    draw.text((72, 132), "COLOR PALETTE", fill="#8A8178", font=f_swatch_b)
    cursor = 72
    step = min(190, max(132, (w - 160) // max(1, len(swatches))))
    for name, hex_c in swatches:
        draw.rounded_rectangle((cursor, 160, cursor + 30, 190), radius=7, fill=hex_c, outline="#2A1F18", width=2)
        draw.text((cursor + 40, 158), name, fill="#2A1F18", font=f_swatch_b)
        draw.text((cursor + 40, 176), hex_c, fill="#8A8178", font=f_swatch)
        cursor += step

    margin, gap = 44, 22
    panel_w = (w - margin * 2 - gap * 3) // 4
    panel_y, panel_h = 236, 1236
    foot_y = panel_y + panel_h - 60

    for idx, (num, label, img) in enumerate(views):
        px = margin + idx * (panel_w + gap)
        draw.rounded_rectangle((px + 4, panel_y + 8, px + panel_w + 4, panel_y + panel_h + 8), radius=22, fill=(42, 31, 24, 15))
        draw.rounded_rectangle((px, panel_y, px + panel_w, panel_y + panel_h), radius=22, fill="#FFFFFF", outline="#E6E8EC", width=2)
        draw.text((px + 28, panel_y + 24), num, fill=accent, font=f_num)
        draw.text((px + 60, panel_y + 22), label, fill="#2A1F18", font=f_lbl)
        # Dashed baseline
        for dx in range(px + 36, px + panel_w - 36, 16):
            draw.line([(dx, foot_y), (min(dx + 8, px + panel_w - 36), foot_y)], fill="#E4D8C4", width=2)
        # Fit 3D render generously inside panel, resting on foot_y
        target = min(panel_w - 40, panel_h - 140)
        scaled = img.resize((target, target), Image.Resampling.LANCZOS)
        bbox = measure_bbox(scaled)
        bottom = bbox[3] if bbox else target
        ox = px + (panel_w - target) // 2
        oy = foot_y - bottom
        bg.alpha_composite(scaled, (ox, oy))

    draw.text((56, h - 32), footer, fill="#8A8178", font=f_meta)
    bg.convert("RGB").save(out_path, format="PNG")


def compose_pose_sheet(
    out_path: Path,
    title: str,
    accent: str,
    poses: list[tuple[str, Image.Image]],
    cols: int = 5,
) -> None:
    """Compose a 3200x1920 dynamic 3D pose showcase sheet."""
    w, h = 3200, 1920
    bg = Image.new("RGBA", (w, h), (248, 249, 251, 255))
    draw = ImageDraw.Draw(bg)

    for x in range(0, w, 40):
        draw.line([(x, 0), (x, h)], fill=(230, 234, 240, 220), width=1)
    for y in range(0, h, 40):
        draw.line([(0, y), (w, y)], fill=(230, 234, 240, 220), width=1)

    f_title = _load_font(48, serif=True)
    f_sub = _load_font(17, bold=True)
    f_meta = _load_font(16)
    f_lbl = _load_font(18, bold=True)

    draw.text((48, 24), title, fill="#2A1F18", font=f_title)
    title_w = draw.textbbox((48, 24), title, font=f_title)[2]
    draw.text((title_w + 26, 32), "3D CORE MOVESET & SIGNATURE POSES", fill=accent, font=f_sub)
    draw.text((title_w + 26, 58), "SIDE IMAGE PANEL  ·  3D WEBGL SPRITE KEYFRAMES  ·  STUDIO GHIBLI CEL-PLUSH", fill="#8A8178", font=f_meta)

    rows = (len(poses) + cols - 1) // cols
    margin, gap = 40, 20
    top = 120
    panel_w = (w - margin * 2 - gap * (cols - 1)) // cols
    panel_h = (h - top - 40 - gap * (rows - 1)) // rows

    for idx, (label, img) in enumerate(poses):
        c, r = idx % cols, idx // cols
        px = margin + c * (panel_w + gap)
        py = top + r * (panel_h + gap)
        foot_y = py + panel_h - 46
        draw.rounded_rectangle((px + 4, py + 8, px + panel_w + 4, py + panel_h + 8), radius=22, fill=(42, 31, 24, 15))
        draw.rounded_rectangle((px, py, px + panel_w, py + panel_h), radius=22, fill="#FFFFFF", outline="#E6E8EC", width=2)
        draw.text((px + 24, py + 22), label, fill="#2A1F18", font=f_lbl)
        for dx in range(px + 28, px + panel_w - 28, 16):
            draw.line([(dx, foot_y), (min(dx + 8, px + panel_w - 28), foot_y)], fill="#E4D8C4", width=2)
        target = min(panel_w - 36, panel_h - 90)
        scaled = img.resize((target, target), Image.Resampling.LANCZOS)
        ox = px + (panel_w - target) // 2
        oy = py + 58 + (panel_h - 86 - target) // 2
        bg.alpha_composite(scaled, (ox, oy))

    bg.convert("RGB").save(out_path, format="PNG")
