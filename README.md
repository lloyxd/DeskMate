# LinkClick (DeskMate)

A lightweight native **Rust** Windows desktop companion. Characters walk along the taskbar, climb and fly across open application windows, react curiously to your cursor and each other, nap when idle, and can be dragged or tossed around the screen.

Each character renders as a borderless Win32 `WS_EX_LAYERED` per-pixel alpha window (transparent pixels are click-through, with no console window). The standalone **`872 KB`** native binary runs a full 3-character Studio Ghibli cel trio in **`~21 MB` RAM** (`~15.8 MB` single character) and drops to **`0.00%` CPU** when a fullscreen app or game is active.

## Highlights

- **Native Rust runtime** (`src/`): Pure Rust + Microsoft `windows-sys` Win32/DWM bindings, lazy PNG decoding with an 8-state LRU premultiplied-BGRA cache, zero-upload `SetWindowPos` fast path, and decoupled 24 FPS / 8 FPS message loop.
- **Totoro Trio (Ghibli Cel)** (`totoro_cel`, `chu_totoro_cel`, `chibi_totoro_cel`): 45+ hand-drawn cel animations (umbrella tricks, delayed-leaf jumps, ball games, acorn juggling, leaf helicopter spins, disappearing poofs).
- **Exact interior display bounds**: Calibrated `body_half_width` / `body_height` anchors keep characters walking right up to the exact display edges while guaranteeing they never clip above the top or fall off the bottom taskbar (even under maximized windows).
- **Smart desktop window parkour**: Automatically detects open/restored application windows inside the work area and chooses between **wall-climbing** up the window border, **buoyant high fly-ups** (umbrella/leaf/helicopter), or **parabolic parkour jumps** onto or between windows.
- **Trio taskbar walk & curious peel-offs**: Big Totoro, Chu-Totoro, and Chibi-Totoro periodically march together in formation along the taskbar, get distracted **one by one** to explore or parkour on their own, and later regroup on the taskbar.

## Build & Run (Rust)

Requires [Rust](https://rustup.rs/) (`x86_64-pc-windows-gnu` or `x86_64-pc-windows-msvc`):

```powershell
cargo build --release
.\target\release\linkclick.exe --character totoro_cel
```

CLI options:

```powershell
.\target\release\linkclick.exe --character totoro_cel --scale 0.75
.\target\release\linkclick.exe --character chu_totoro_cel
.\target\release\linkclick.exe --character chibi_totoro_cel
.\target\release\linkclick.exe --smoke-test 2 --character totoro_cel
```

Quit from the system tray icon or by right-clicking any character and choosing **Quit**.

## Tray and Right-Click Menu

Both the notification icon and a right-click on any character open the same menu:

- **Character** lists every valid pack under `characters/` and hot-swaps on the fly.
- **Mode**: Active (Autonomous), Stay Put, or Nap (Sleep).
- **Summon to Center** and **Hop onto Active Window**.
- **Show / Hide**, **Size** (50%–150%), **Always on Top**, **Hide in Fullscreen**, **Show Companions**.
- **Start with Windows** writes or removes `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.

Settings persist to `%APPDATA%\LinkClick\settings.json`.

- **Click** or **pet** (rub cursor back and forth) to trigger the happy react animation.
- **Drag & throw** to toss a character; they bounce cleanly inside the interior display borders and land on an open window or the taskbar.
- If a window they stand on is moved, resized, minimized, or maximized, they ride along or drop cleanly onto the taskbar.

## Adding a Character Pack

Create `characters/<id>/character.json` with a `sprites/` folder of horizontal PNG strips. `frame_size` is one frame; `directional: true` mirrors automatically when facing left.

```json
{
  "schema_version": "1.0",
  "id": "totoro_cel",
  "name": "Totoro Trio (Ghibli Cel)",
  "frame_size": [256, 256],
  "default_scale": 0.85,
  "facing_default": "right",
  "anchors": {
    "foot_y": 238,
    "sit_y": 238,
    "grab_point": [128, 132],
    "peek_edge_x": 96,
    "body_half_width": 58,
    "body_height": 160
  },
  "states": {
    "idle":  { "sprite": "sprites/idle.png",  "frames": 8, "fps": 4,   "loop": true,  "directional": false },
    "walk":  { "sprite": "sprites/walk.png",  "frames": 8, "fps": 8,   "loop": true,  "directional": true  },
    "sit":   { "sprite": "sprites/sit.png",   "frames": 6, "fps": 4,   "loop": true,  "directional": false },
    "grab":  { "sprite": "sprites/grab.png",  "frames": 4, "fps": 7,   "loop": true,  "directional": false },
    "fall":  { "sprite": "sprites/fall.png",  "frames": 4, "fps": 6,   "loop": true,  "directional": false },
    "land":  { "sprite": "sprites/land.png",  "frames": 3, "fps": 8,   "loop": false, "directional": false },
    "peek":  { "sprite": "sprites/peek.png",  "frames": 6, "fps": 4,   "loop": true,  "directional": true  },
    "react": { "sprite": "sprites/react.png", "frames": 8, "fps": 6,   "loop": false, "directional": false },
    "sleep": { "sprite": "sprites/sleep.png", "frames": 4, "fps": 2.5, "loop": true,  "directional": false }
  },
  "extensions": {
    "custom_states": {},
    "idle_weights": {},
    "app_triggers": [],
    "choreography": {
      "curiosity_radius": 260.0,
      "curiosity_chance": 0.42,
      "approach_cursor": true,
      "shy_cursor": false,
      "window_leap_chance": 0.34,
      "peer_notice_chance": 0.28,
      "curious_states": [],
      "play_states": []
    },
    "animation": {
      "preset": "curious_cel",
      "crossfade_duration": 0.0,
      "walk_speed": 48,
      "gravity_scale": 0.52
    },
    "companions": [
      { "id": "chu_totoro_cel", "scale_ratio": 0.82, "behavior_mode": "independent" }
    ]
  }
}
```

Optional anchor keys `body_half_width` and `body_height` define the visible silhouette extent (in source frame pixels) for tight interior display clamping.

Presets: `default`, `curious_cel`, `heavy_plush`, `energetic_waddle`, `darting_hop`, `soot_scurry`.

## Tests & Smoke Checks

```powershell
# Rust unit tests & live Win32 smoke check
cargo test
.\target\release\linkclick.exe --smoke-test 2 --character totoro_cel
```

## Legacy Python Runtime

The original Python + Pillow + `pywin32` implementation remains in `app/` and `tests/` for reference:

```powershell
python -m pip install -r requirements.txt
pythonw -m app --character totoro_cel
python -m unittest discover -s tests -t .
```
