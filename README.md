# DeskMate (Totoro Trio — Native Rust)

An ultra-lightweight native **Rust** Windows desktop companion featuring the hand-drawn 2D Studio Ghibli cel **Totoro Trio** (**Big Totoro**, **Chu-Totoro**, and **Chibi-Totoro**), along with the full animation-generation and sprite-pack pipeline used to create them.

Each character renders as a borderless Win32 `WS_EX_LAYERED` per-pixel alpha overlay (transparent pixels are click-through, with no console window). The standalone **`872 KB`** native binary runs all three characters in **`~21 MB` RAM** (`~15.8 MB` single character) and drops to **`0.00%` CPU** automatically when a fullscreen app or game is active.

## Highlights

- **Native Rust Win32 Engine** (`src/`): Pure Rust + Microsoft `windows-sys` bindings, lazy PNG decoding with an 8-state LRU premultiplied-BGRA cache, zero-upload `SetWindowPos` fast path, reentrancy-safe input handling, and decoupled 24 FPS / 8 FPS message loop.
- **45+ Hand-Drawn Cel Animations**:
  - **Big Totoro (`totoro_cel`)**: delayed-leaf jumps, leaf grab, bus-stop stomp, umbrella open/wonder/giggle/spin/balance/wind-flip/peek-a-boo, seed dance, roar laugh, belly yawn, spin hover.
  - **Chu-Totoro (`chu_totoro_cel`)**: kid jump, delayed-leaf jump, ball dribble/toss/nose-balance/kick, giant leaf hat, leaf chase/fan/parachute, ocarina jig, seed dance, dizzy spin.
  - **Chibi-Totoro (`chibi_totoro_cel`)**: boing hop, delayed-leaf jump, ball push/balance/boop/kick, leaf peek-a-boo/helicopter/chase/cushion, acorn juggle, seed dance, translucent disappearing poof.
- **Exact Interior Display Bounds**: Calibrated `body_half_width` / `body_height` anchors let characters walk right up to the exact display edges while preventing top clipping or bottom fall-off (even under maximized windows).
- **Smart Desktop Window Parkour**: Detects open restored application windows inside the work area and chooses between **wall-climbing** up a window border, **buoyant high fly-ups** (umbrella / leaf parachute / leaf helicopter), or **parabolic parkour jumps**.
- **Trio Taskbar Walk & Curious Peel-Offs**: Periodically marches all three in formation across the taskbar, distracts them **one by one** into independent play or window parkour, and regroups them later.

## Build & Run

Requires [Rust](https://rustup.rs/) (`x86_64-pc-windows-gnu` or `x86_64-pc-windows-msvc`):

```powershell
# Build & launch with one command
powershell -ExecutionPolicy Bypass -File .\run.ps1

# Or build and run directly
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

Right-click any character or the system tray icon to switch characters, change size/mode, summon to center, hop onto the active window, toggle companions/fullscreen hiding/Windows startup, or **Quit**.

## Project Layout

```text
├── Cargo.toml / Cargo.lock      # Native Rust crate manifest
├── src/                         # Win32 desktop companion engine (Rust)
│   ├── main.rs                  # App loop, CLI, actor orchestration, unit tests
│   ├── win32_overlay.rs         # Layered per-pixel alpha overlay & input
│   ├── window_tracker.rs        # Multi-monitor & DWM window surface tracker
│   ├── physics.rs               # Exact interior bounds, gravity, climb/fly parkour
│   ├── director.rs              # Smart parkour planner & TrioDirector parade cycle
│   ├── behavior.rs              # Autonomous curious state machine
│   ├── animation.rs             # Zero-copy BGRA clip player & spring transforms
│   ├── character_loader.rs      # Lazy PNG strip decoder & LRU BGRA cache
│   ├── tray.rs                  # In-memory HICON system tray & popup menu
│   ├── settings.rs              # %APPDATA%\LinkClick\settings.json & HKCU startup
│   └── rng.rs                   # Deterministic XorShift64 PRNG
├── characters/
│   ├── _schema/                 # Pack JSON schema contract
│   ├── totoro_cel/              # Big Totoro cel pack (manifest + 24 strips)
│   ├── chu_totoro_cel/          # Chu-Totoro cel pack (manifest + 25 strips)
│   └── chibi_totoro_cel/        # Chibi-Totoro cel pack (manifest + 25 strips)
├── totoro_walk/                 # Walk-cycle & 360° turnaround recreation scripts
│   ├── ref.jpg                  # Source reference artwork
│   ├── align_keyframes.py       # Keyframe alignment & polish
│   ├── render_frames.py         # 12s straight-walk frame/video renderer
│   ├── setup_360.py             # 8-angle turnaround directory setup
│   ├── slice_turnaround.py      # 2x2 turnaround sheet slicer
│   └── build_360_animations.py  # 360° walk-cycle RGBA & MP4 builder
├── totoro_behaviours/           # 45-behaviour animation & deskmate pack pipeline
│   ├── manifest.json            # Full 3×15 behaviour catalog
│   ├── setup_behaviours.py      # Behaviour directory scaffolder
│   ├── build_behaviours.py      # 2x2 sheet extractor, RGBA cleaner & MP4 builder
│   └── export_deskmate_packs.py # Exports totoro_cel, chu_totoro_cel, chibi_totoro_cel
└── run.ps1                      # One-step build & launch script
```

## Recreating the Character Animations & Packs

The animation pipeline scripts use Python (Pillow + NumPy + `ffmpeg` for optional MP4 previews):

```powershell
# 1. Walk cycle & 360° turnarounds
python totoro_walk/align_keyframes.py
python totoro_walk/render_frames.py
python totoro_walk/build_360_animations.py

# 2. Extract 45 behaviour loops (15 per character) from raw 2x2 sprite sheets
python totoro_behaviours/build_behaviours.py

# 3. Export calibrated desktop companion sprite strips & character.json packs
python totoro_behaviours/export_deskmate_packs.py
```

## Verification

```powershell
cargo test
.\target\release\linkclick.exe --smoke-test 2 --character totoro_cel
```
