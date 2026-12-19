# LinkClick

A lightweight Windows desktop companion. Link sits on the taskbar and window title bars, walks, peeks, naps, and can be dragged around. The sprite is a borderless layered window: pixels with alpha 0 are click-through, and the idle process stays near 20-35 MB of RAM.

The only Python dependency is Pillow. Windowing uses the Win32 API through `pywin32`, which is already installed with the supported Python.

## Run

From this folder:

```powershell
python -m pip install -r requirements.txt
python -m app
python -m app --character link --scale 0.75
```

`run.ps1` installs Pillow if it is missing, then launches the same module in a console:

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
powershell -ExecutionPolicy Bypass -File .\run.ps1 --character link --scale 0.75
```

`run_background.vbs` starts `pythonw.exe -m app` with no console window. Double-click it, or:

```text
wscript.exe .\run_background.vbs
```

Quit from the tray icon or by right-clicking the character and choosing **Quit**.

## Tray and right-click menu

Both the notification icon and a right-click on the character open the same menu:

- **Character** lists every valid folder under `characters/` and hot-swaps the selection.
- **Mode** is Active (autonomous), Stay Put, or Nap.
- **Summon to Center** and **Hop onto Active Window** move the character.
- **Hide / Show**, **Size** (50% through 150%), **Always on Top**, **Hide in Fullscreen**.
- **Start with Windows** writes or removes `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` using `pythonw.exe -m app` from this folder.

Settings are saved to `%APPDATA%\LinkClick\settings.json`.

Drag the character to pick them up. A quick click or rubbing the cursor back and forth plays the happy react animation. Letting go throws them; they fall, bounce off the screen edge, and land on a window top or the taskbar. If that window is moved, resized, minimized, or covered, they ride it or drop off.

## Add a character

Create `characters/<id>/character.json` and a `sprites/` folder next to it. Sheets are horizontal strips of equal frames. `frame_size` is one frame. `directional: true` is mirrored automatically when the character faces left.

`extensions` can be omitted. The core moveset still runs. When present:

- `custom_states` adds animations with the same fields as a core state.
- `idle_weights` biases what they do after sitting still (`idle`, `walk`, `sit`, `peek`, or a custom looping state).
- `app_triggers` matches the foreground process file name and/or a window title substring and holds a looping state while it matches.
- `animation` selects a motion preset and optional clip overrides. Packs without this block still get the `"default"` fluid layers.
- `companions` lists follower packs that trail the leader when **Show Companions** is on.

Optional `extensions.animation` / `extensions.companions`:

```json
"animation": {
  "preset": "default",
  "crossfade_duration": 0.22,
  "walk_speed": 58,
  "gravity_scale": 1.0,
  "layers": { "breathe": 1.0, "idle_sway": 0.85 },
  "state_overrides": {
    "idle": { "ping_pong": true, "time_scale": 0.9 }
  }
},
"companions": [
  { "id": "chu_totoro", "scale_ratio": 0.72, "follow_distance": 78, "follow_speed_ratio": 1.08, "y_offset": 0 }
]
```

Presets: `default`, `heavy_plush`, `energetic_waddle`, `darting_hop`, `soot_scurry`. Any state may also set `time_scale`, `ping_pong`, `crossfade`, `chain_next`, `hold_seconds` (number or `[min, max]`), `velocity_scale`, and `layer_weights`.

```json
{
  "schema_version": "1.0",
  "id": "link",
  "name": "Link",
  "description": "A calm desktop companion.",
  "frame_size": [192, 192],
  "default_scale": 0.75,
  "facing_default": "right",
  "anchors": {
    "foot_y": 182,
    "sit_y": 140,
    "grab_point": [96, 86],
    "peek_edge_x": 64
  },
  "states": {
    "idle":  { "sprite": "sprites/idle.png",  "frames": 4, "fps": 5,  "loop": true,  "directional": false },
    "walk":  { "sprite": "sprites/walk.png",  "frames": 6, "fps": 10, "loop": true,  "directional": true  },
    "sit":   { "sprite": "sprites/sit.png",   "frames": 4, "fps": 4,  "loop": true,  "directional": false },
    "grab":  { "sprite": "sprites/grab.png",  "frames": 4, "fps": 8,  "loop": true,  "directional": false },
    "fall":  { "sprite": "sprites/fall.png",  "frames": 2, "fps": 8,  "loop": true,  "directional": false },
    "land":  { "sprite": "sprites/land.png",  "frames": 3, "fps": 10, "loop": false, "directional": false },
    "peek":  { "sprite": "sprites/peek.png",  "frames": 4, "fps": 4,  "loop": true,  "directional": true  },
    "react": { "sprite": "sprites/react.png", "frames": 4, "fps": 9,  "loop": false, "directional": false },
    "sleep": { "sprite": "sprites/sleep.png", "frames": 4, "fps": 3,  "loop": true,  "directional": false }
  },
  "extensions": {
    "custom_states": {},
    "app_triggers": [],
    "idle_weights": {}
  }
}
```

Anchors are in source pixels of one frame. `foot_y` stands on a surface, `sit_y` rests on a title bar with the legs below it, `grab_point` stays under the cursor while dragging, and `peek_edge_x` meets a window edge.

## Checks

```powershell
python -m unittest discover -s tests -t .
python -m app --smoke-test 2 --character link
```

The unit tests build temporary character packs in memory-backed temp folders, so they do not read `characters/link`. `--smoke-test` runs the real overlay, tray, window tracker, and animator, prints RAM and the visible window count, then exits 0. If `characters/link` is not ready yet, the smoke test uses a generated placeholder and says `source=temporary`.
