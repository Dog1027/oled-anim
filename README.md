# oled-anim

**English** | [繁體中文](README.zh-TW.md)

Monochrome 128×64 OLED animations made with Pygame: every frame is computed on a PC and exported as data that a microcontroller plays back frame by frame.
The viewer steps forward and backward with buttons, so every animation can play in reverse (reverse playback is simply time running backwards).

- Display: any monochrome 128×64 screen (see [Output](#output) for the data format)
- Frames: 30 fps, pure black and white only
- Style: code-generated 3D models drawn as white line art (no shading)

## Roles

- **Script**: written by you, in the docstring at the top of each animation, `scenes/<name>.py`.
- **Animation code**: written by Claude from the script. Every time value in the code is read from the script, so retiming never needs a code change.
- **Playback firmware**: yours. This project only exports frame data.

For how to write a script and hand off changes, see the **[script and code workflow](docs/script-workflow.md)** (in Chinese).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just).

```bash
just setup   # uv sync: installs pygame-ce and numpy
```

## Commands

| Command | Purpose |
|---|---|
| `just list` | List all animations and their export status |
| `just sim <name>` | Play in the simulator; re-exports first if the scene file is newer than its output |
| `just sim <name> --real` | Show at the 1.3" OLED's physical size (press R while playing to toggle) |
| `just sim <name> --scale N` | Set the zoom factor |
| `just render <name>` | Export to `out/<name>/` only |
| `just render-all` | Export every animation |
| `just preview <name>` | Live preview without exporting |
| `just clean [name]` | Delete one animation's output (or all of it) |
| `uv run python .claude/skills/monochrome-pixel-pygame/scripts/check_scene.py <name> [--tags a,b]` | Check the rules (black and white only, reversible, no long frozen stretches, line spacing) and write a contact sheet to `out/.check/<name>.png`; `--tags` samples only the given script segments |

### Simulator controls

| Key | Action |
|---|---|
| Hold D or → | Play forward |
| Hold A or ← | Play backward |
| Release | Pause |
| (looping) | Wraps around at both ends: you can play backward right away (starting from the last frame), and playing past the end returns to frame 0 |
| R | Toggle zoomed / physical size |
| Home / End | Jump to start / end |
| Esc | Quit |

Physical-size mode converts using the DPI of the screen the window is on. A 50 mm calibration ruler is drawn below the display; if it is off, pass `--dpi <value>`.

## Adding an animation

Create `scenes/<name>.py` containing only the docstring (the script) and leave the rest to Claude. See the [workflow](docs/script-workflow.md) for the format.

## Layout

| Path | Contents |
|---|---|
| `scenes/<name>.py` | One animation: the script at the top, then the drawing code `draw(canvas, t)` |
| `lib/line3d.py` | Line-art 3D: mesh builders, camera, depth, line extraction, drawing to the canvas |
| `lib/script.py` | Reads the script's timeline |
| `lib/motion.py` | Easing and interpolation shared by scenes: `ease`, `phase`, `lerp` |
| `lib/oled.py` | OLED specs: 128×64, 1024 bytes per frame |
| `lib/project.py` | Finds the project root (standalone or as a submodule) |
| `main.py` | Preview / export |
| `sim.py` | OLED simulator |
| `assets/fonts/cubic11.ttf` | Cubic 11 (俐方體 11 號), a Traditional Chinese bitmap font used for all on-screen text; use it at size 12. SIL OFL, see `cubic11-LICENSE.txt` |
| `docs/` | Documentation (in Chinese) |
| `out/<name>/` | Output (see below) |
| `.claude/skills/monochrome-pixel-pygame/` | Instructions and check tools for Claude |

## Using it as a submodule in your own project

To keep your own animations in another (for example, private) repo, pull in oled-anim as a git submodule:

```bash
git submodule add <oled-anim URL> oled-anim
mkdir scenes && touch scenes/__init__.py
uv run oled-anim/main.py render <name>   # run from your project's root
```

The tools treat the nearest folder at or above the current directory that contains `scenes/` as the project root (or set the `OLED_ANIM_PROJECT` environment variable). They read `scenes/` and write `out/` there, while `lib/` and `assets/` always come from oled-anim.
In a scene, use `from lib.project import ASSETS` to reach oled-anim's `assets/` for fonts.
`uv run oled-anim/main.py` builds its environment from oled-anim's own `pyproject.toml` (in `oled-anim/.venv`), so the outer project does not need to install pygame-ce or numpy itself.

## Output

`just render <name>` creates `out/<name>/`:

| File | Purpose |
|---|---|
| `frames.h` | C array for the firmware |
| `frames.bin` | The same data as binary, read by the simulator |
| `meta.json` | Frame count, fps and other info |

Each frame is 1024 bytes in page format: 8 pages × 128 bytes, each byte a vertical strip of 8 pixels with bit0 at the top.
This is the layout of the display memory in common 128×64 controllers such as the SSD1306, SH1106 and SSD1309, so a frame can be copied straight to the screen.
Libraries that draw row-by-row bitmaps (for example Adafruit GFX `drawBitmap`) need the frames converted first.
The SH1106 has 132 columns internally, so data must be offset by 2 columns (most driver libraries handle this).
