---
name: monochrome-pixel-pygame
description: Create, edit, or debug 128x64 1-bit test animations (scenes) for this project's SH1106 OLED in Pygame. Use whenever the user asks for a new test animation/測試動畫, wants to change an existing scene in scenes/, mentions the OLED, frames.h, render/sim, reverse playback (倒放/逆播), 3D models/line art (3D 模型/線條), pixel jitter, or pixel fonts in this project — even if they don't say "Pygame" or "skill".
---

# monochrome-pixel-pygame

Build animations for a 128x64 monochrome SH1106 OLED (1.3", white pixels). Each animation is rendered offline into frame data that an ESP32-C3 plays back frame by frame. The user steps through frames themselves — holding a key to play forward *or backward* — so every frame must be reproducible from its timestamp alone.

The user handles the ESP32 firmware. Only work on the Pygame side unless asked.

## Project layout

| Path | Purpose |
|---|---|
| `scenes/<name>.py` | One animation per file, exposes `draw(canvas, t)` |
| `main.py` | Preview / render framework (don't put animation code here) |
| `sim.py` | OLED simulator that plays `out/<name>/frames.bin` |
| `out/<name>/` | Render output: `frames.h` (ESP32), `frames.bin` + `meta.json` (sim) |
| `lib/line3d.py` | Line-art 3D renderer: mesh builders, camera, z-buffer, line extraction, blit |
| `assets/fonts/cubic11.ttf` | Cubic 11 pixel font with Traditional Chinese glyphs (use size 12; SIL OFL) |

Commands (run from project root): `just list`, `just preview <name>`, `just render <name>`, `just sim <name>` (hold D/→ forward, A/← backward; `--real` or R shows the 1.3" panel's physical size).

## Working with the user's script

The user writes the script; Claude writes the code. Follow `docs/script-workflow.md` (in Chinese, written for the user). In short:

- The timeline in the scene's docstring is the single source of truth. Each line is `start [tag] description` (a segment ends where the next one starts) and the last line is `<time> 結束` (the video length). Read it with `T = script.timeline(__doc__)`, set `DURATION = T.duration`, and derive **every** time in the code from tags (`T["flap"].start`, `.mid`, `.sub(0.0, 0.5)`), including camera keyframes. Never hard-code a second that appears in the script. Then a timing edit needs no code change.
- Docstring sections: the user's intro and timeline (never rewrite their text; only add tags to new lines), **做法** (Claude's interpretation per tag), and **待確認** (open questions; ask rather than guess).
- Letter text lives in the docstring's 信的內容 section (`- [tag] 「…」`, may span lines; ／ line break, ＃ page break). Read it with `pages.texts(__doc__)` and lay it out with `pages.Letter(text, T[tag], pages.font_measure(font()))`: it wraps, paginates, schedules write/hold/flip per page, appends the heart, and lists `warnings` (segment too short, with a suggested length). Missing glyphs raise `TextError`. Page flips are 3D; page dots go in the right margin (x 119–123).
- The sim loops at both ends like the ESP32: reverse works from frame 0 (wraps to the last frame), forward wraps back to frame 0.
- When the user says they changed the script, read `git diff` on the scene to see exactly which lines changed, and touch only those segments.
- Check with `check_scene.py <name> --tags <changed tags>` (the contact sheet then shows the start, middle and end of those segments, labelled with tags).
- Report back as: segments handled and how each was interpreted; the contact sheet; what still needs watching in the sim (pacing, very short segments).


Start every new scene from this skeleton:

```python
"""動畫：<one-line summary>

時間軸（秒）：
0.0   [intro]  <stage>
2.0   [main]   <stage>
10.0  結束

做法（Claude 維護，說明怎麼解讀上面的劇本）：
  - [intro] ...

待確認：
  （無）
"""
import random
from pathlib import Path

import pygame

from lib import script

T = script.timeline(__doc__)  # all times come from the script above
DURATION = T.duration         # optional FPS (default 30)

ON, OFF = (255, 255, 255), (0, 0, 0)

FONT_PATH = ASSETS / "fonts" / "cubic11.ttf"  # from lib.project import ASSETS (works when oled-anim is a submodule)
_font = None

def font():
    global _font  # lazy: scenes are imported before pygame.init()
    if _font is None:
        _font = pygame.font.Font(FONT_PATH, 12)
    return _font

def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)

def phase(t, start, end):
    return ease((t - start) / (end - start))

def draw(canvas: pygame.Surface, t: float) -> None:
    canvas.fill(OFF)
    ...
```

Write the timeline in the docstring first; it makes pacing easy to discuss and adjust. Drive every stage with `phase(t, *T["tag"].span)` so the user's timing edits flow through without code changes.

## Default style: line-art 3D

The user chose this style for all animations going forward: objects are 3D models generated in code and drawn as white lines on black, with no lighting or shading. Build objects with `lib/line3d.py`; use plain 2D `pygame.draw` only for things that are naturally flat (text, UI, particles such as steam or droplets) and composite them with the 3D lines.

```python
import math
from lib import line3d as l3

MODEL = l3.Model()
CUP = MODEL.add(*l3.lathe(PROFILE, 48), priority=2)  # returns object id
TEA = MODEL.add(*l3.disk(0.57, 0.66, 40), priority=4, two_sided=True)
MODEL.build()  # once, at import time

def draw(canvas, t):
    canvas.fill(OFF)
    # ...2D background here...
    cam = l3.Camera(yaw=..., pitch=math.radians(30), target=(0, 0.3, 0))
    lines, mask = l3.render(MODEL, cam, poses={CUP: (l3.rot_z(tilt(t)), (x, y, z))})
    l3.blit(canvas, lines, mask)  # mask blacks out 2D content behind objects
    # ...2D foreground (text) here...
```

Builders: `lathe(profile, seg)` for anything round (cups, pots, bottles; profile runs axis → outside → axis), `torus_arc` for handles and rings, `tube(path, radii)` for spouts and pipes, `disk` for liquid surfaces, `quad` for paper/envelopes, `box`. For 2D elements placed in 3D (liquid streams, droplets, steam, marks drawn on paper), render with `with_buffers=True` and draw them with `l3.plot(canvas, cam, pts, depth, obj=obj, owner=ID)` so objects in front hide them; `l3.polyline` densifies a 3D path into plot-able points. `teapot.py` (stream, splashes, steam, scaled poses) and `letter.py` (flat panels, folding paper, text on a 3D sheet) are also reference scenes. Animate with `poses` (per-object rotation + translation, in world space) and the `Camera`; compute both from `t`. `scenes/cup.py` (spinning cup) and `scenes/cup_drop.py` (physics, particles, camera push-in) are the reference scenes.

**Before designing a 3D scene, read `references/line-art-3d.md`** — sizing in pixels, modelling, camera, motion and line-weight techniques learned from this project's tests. The ones that matter most:
- **Line–gap–line needs ≥3px.** Any part's thickness should project to either ≥3px (two lines) or ≤1px (one line); 1.5–2.5px flickers between the two as it moves. At the default camera, 1 model unit ≈ 35px.
- **Give every object a `priority`**, otherwise boundary lines break into dashes where objects touch.
- **Kinks sharper than `crease_deg` (50°) become lines**; place them deliberately and keep angles well away from the threshold.
- **3/4 view, pitch 20–40°, main object 40–55px tall.** Show a symmetric object's rotation with real features (a handle) rather than added patterns.
- **Move 1–3px per frame.** Keep still stretches alive with a slow ±0.5° camera sway.
- **Outer outline is 2px by default** (`outline_side="out"`), interior lines 1px — keep holes ≥4px so they don't close up.

## Rules, and why

**`draw` must be a pure function of `t`.** Playback is user-scrubbed in both directions, and reverse playback should look like time running backward. Any state carried between calls (accumulators, `dt` integration, particle lists, global `random`) makes frame N differ depending on how you got there. So:
- Compute positions in closed form from `t`. For things that need history (fill level from flow rate, etc.), precompute a lookup table at import time and index it by `t`.
- For particles, iterate over spawn indices whose lifetime covers `t`, and derive each particle's properties from `random.Random(seed + index)`.
- Never use `random.random()`, `time`, `clock.tick()` deltas, or mutable module globals inside `draw`.

**Only pure black and pure white.** The OLED pixel is on or off; `to_sh1106` thresholds at 127, so any gray becomes unpredictable noise. Render text with `antialias=False`, use `pygame.draw` (not `aaline`/`gfxdraw.aa*`), and don't scale or blur the canvas.

**Design at native 128x64.** Thin features and text vanish if drawn larger and scaled down. Zpix full-width glyphs are 12px wide, so at most 9 CJK characters per line and about 4 lines on screen; center text blocks by computing the width.

**Keep the picture visibly alive.** Because the user drives playback, a frozen stretch looks like nothing is happening. If a section is static for more than about a second, add an intentional line boil: re-seed small ±1px offsets per object at ~10 Hz, e.g. `random.Random(int(t * 10) * 1009 + i)`. Keep it subtle — mostly vertical, horizontal moves rare — so neighbouring glyphs don't collide.

**Avoid shading and dithering.** The chosen style is lines only. If a fill is ever needed, keep the pattern anchored to screen coordinates (`(x + y) % 2`); patterns that move with an object shimmer.

**Rotate geometry, not bitmaps.** Rotating polygon vertices and redrawing is crisp. Rotating a small rendered surface with `pygame.transform.rotate` produces jagged, shimmering pixels.

**Favour visibly one-way motion for reversible scenes.** Falling liquid, splashes, rising/fading steam, things unfolding — these read clearly as "time reversed" when played backward.

## Workflow

1. Write or edit `scenes/<name>.py` from the skeleton, building objects with `lib/line3d.py`.
2. Run the checker; it renders every frame and verifies the rules above:
   ```bash
   uv run python .claude/skills/monochrome-pixel-pygame/scripts/check_scene.py <name>
   ```
   It reports non-black/white pixels, frames that change when drawn in reverse or shuffled order, and still stretches over 1 second, then writes a contact sheet (default `out/.check/<name>.png`, which survives re-rendering; pass `--times 0,2.5,5` to choose frames).
   It also prints **spacing warnings**: spots where a 3x3 block is all white, i.e. lines touching each other or the 2px outline and merging into a band. These don't fail the check (some scenes fill shapes on purpose, like a heart), but in line-art 3D they almost always mean two edges are too close; it lists the time ranges, flags spots that keep appearing and disappearing (a part ~2px wide flipping between one and two lines), and writes `out/.check/<name>_spacing.png` with the worst frames marked in red. Look at that image and fix what isn't intentional.
3. Look at the contact sheet image. Check composition, clipping at screen edges, leftover elements from earlier stages, text legibility, and for 3D: broken/dashed lines, edges merging into thick bands, and whether motion is readable. Fix and re-run until clean. For tuning (camera angle, thresholds), render a few options side by side in one image rather than iterating one at a time.
4. `just render <name>` to produce `out/<name>/`. Rendering is all-or-nothing, so a failed or aborted render keeps the previous output.
5. Tell the user to try `just sim <name>`. You can't drive the sim window interactively, so say that you verified via the checker and contact sheet, not by playing it.

Use `SDL_VIDEODRIVER=dummy` when running anything headless.
