"""Check scenes/<name>.py against the project rules and write a contact sheet.

    uv run python .claude/skills/monochrome-pixel-pygame/scripts/check_scene.py <name>
        [--times 0,1.5,3 | --tags flap,paper] [--out PATH]

Contact sheet frames: --times if given; otherwise, when the scene's docstring has a
script timeline (lib/script.py), the start, middle and last frame of every segment
(--tags limits that to the segments that changed); otherwise 12 evenly spaced frames.

Checks:
  1. Only pure black / pure white pixels (no gray from antialiasing)
  2. draw() depends only on t: redrawing in reverse and shuffled order matches
     the forward pass (hidden state would break the user's reverse playback)
  3. No stretch longer than 1 second where the picture is completely frozen
Exits 1 if any check fails.

Also reports spacing warnings (do not affect the exit code, since some scenes
fill shapes on purpose): spots where a 3x3 block is entirely white, meaning two
lines touch or a line touches the 2px outline and they merge into a band >=3px.
If spots come and go repeatedly, some part is likely ~2px wide and flips between
one and two lines as it moves. The worst frames are written to
out/.check/<name>_spacing.png with the spots marked in red.
"""

import argparse
import importlib
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")  # 不用聲音；有些系統的音效驅動在結束時會卡住
import numpy as np  # noqa: E402
import pygame  # noqa: E402

ENGINE = Path(__file__).resolve().parents[4]  # oled-anim (resolve: this skill may be symlinked)
sys.path.insert(0, str(ENGINE))
from lib import project  # noqa: E402
from lib.oled import HEIGHT as H, WIDTH as W  # noqa: E402


def find_root() -> Path:
    root = project.root()  # nearest folder with scenes/ (oled-anim itself or the outer project)
    if not (root / "scenes").is_dir():
        sys.exit("Project root not found (needs scenes/); run inside the project")
    return root


def render(module, t: float, canvas: pygame.Surface) -> np.ndarray:
    module.draw(canvas, t)
    return pygame.surfarray.array3d(canvas).copy()


def thick_spots(white: np.ndarray) -> np.ndarray:
    """(W, H) bool -> pixels whose whole 3x3 neighbourhood is white."""
    p = np.pad(white, 1)
    out = np.ones_like(white)
    for dx in (0, 1, 2):
        for dy in (0, 1, 2):
            out &= p[dx:dx + W, dy:dy + H]
    return out


def grow3(m: np.ndarray) -> np.ndarray:
    p = np.pad(m, 1)
    out = np.zeros_like(m)
    for dx in (0, 1, 2):
        for dy in (0, 1, 2):
            out |= p[dx:dx + W, dy:dy + H]
    return out


def spacing_report(forward, fps, name, root, scale=3):
    """Find merged-line spots; print a summary and write a marked sheet. Returns summary lines."""
    spots = [thick_spots(img[:, :, 0] > 127) for img in forward]
    counts = np.array([s.sum() for s in spots])
    has = counts > 0
    if not has.any():
        return ["Spacing: OK, no lines merged into bands of 3px or more"], None

    # contiguous ranges (gaps of <= 2 frames are bridged)
    ranges, start, last = [], None, None
    for i in np.nonzero(has)[0]:
        if start is None:
            start = last = i
        elif i - last <= 3:
            last = i
        else:
            ranges.append((start, last))
            start = last = i
    ranges.append((start, last))
    toggles = int(np.abs(np.diff(has.astype(int))).sum())

    lines = [f"Spacing: {has.sum()}/{len(forward)} frames have lines merged into bands of 3px or more"]
    for a, b in sorted(ranges, key=lambda r: -counts[r[0]:r[1] + 1].max())[:6]:
        peak = a + int(counts[a:b + 1].argmax())
        lines.append(f"    {a / fps:.2f}s-{b / fps:.2f}s, worst at {peak / fps:.2f}s ({counts[peak]} px)")
    if len(ranges) > 6:
        lines.append(f"    ... and {len(ranges) - 6} more ranges")
    if toggles >= 8:
        lines.append(f"    Spots appear and disappear {toggles} times: a part ~2px wide is probably "
                     "flipping between one and two lines (make it >=3px or <=1px)")

    # worst frames, at least 0.5s apart
    picked = []
    for i in np.argsort(-counts):
        if counts[i] == 0 or len(picked) == 6:
            break
        if all(abs(i - j) >= fps // 2 for j in picked):
            picked.append(int(i))
    picked.sort()
    cols, label_h, gap = 3, 14, 6
    rows = (len(picked) + cols - 1) // cols
    cell_w, cell_h = W * scale + gap, H * scale + label_h + gap
    sheet = pygame.Surface((cols * cell_w + gap, rows * cell_h + gap))
    sheet.fill((60, 60, 70))
    small = pygame.font.Font(None, 18)
    for k, i in enumerate(picked):
        img = forward[i].copy()
        mark = grow3(spots[i]) & (img[:, :, 0] > 127)
        img[mark] = (255, 60, 60)
        x = gap + (k % cols) * cell_w
        y = gap + (k // cols) * cell_h
        sheet.blit(small.render(f"{i / fps:.2f}s  #{i}  {counts[i]} px", True, (230, 230, 230)), (x, y))
        sheet.blit(pygame.transform.scale(pygame.surfarray.make_surface(img), (W * scale, H * scale)), (x, y + label_h))
    out = root / "out" / ".check" / f"{name}_spacing.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(sheet, out)
    lines.append(f"    Marked frames: {out}")
    return lines, out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--times", help="comma-separated seconds for the contact sheet")
    ap.add_argument("--tags", help="comma-separated script tags: sample only these segments")
    ap.add_argument("--out", help="contact sheet PNG path")
    args = ap.parse_args()

    root = find_root()
    sys.path.insert(0, str(root))
    if not (root / "scenes" / f"{args.name}.py").exists():
        sys.exit(f"scenes/{args.name}.py not found")
    pygame.init()
    pygame.display.set_mode((1, 1))
    try:
        module = importlib.import_module(f"scenes.{args.name}")
    except ValueError as e:  # lib.script.ScriptError: show the message, not a traceback
        if type(e).__name__ != "ScriptError":
            raise
        print(f"Script error in scenes/{args.name}.py: {e}")
        sys.exit(1)
    fps = getattr(module, "FPS", 30)
    total = round(fps * getattr(module, "DURATION", 30))
    canvas = pygame.Surface((W, H))
    problems = []

    forward = [render(module, i / fps, canvas) for i in range(total)]

    # 1. colors
    for i, img in enumerate(forward):
        colors = np.unique(img.reshape(-1, 3), axis=0)
        bad = [tuple(int(v) for v in c) for c in colors
               if tuple(c) not in ((0, 0, 0), (255, 255, 255))]
        if bad:
            problems.append(f"frame {i} ({i / fps:.2f}s) has non-black/white colors, e.g. {bad[:3]}")
            break

    # 2. order independence
    reverse = list(range(total - 1, -1, -1))
    shuffled = reverse[:]
    random.Random(0).shuffle(shuffled)
    for label, seq in (("reverse", reverse), ("shuffled", shuffled)):
        for i in seq:
            if not np.array_equal(render(module, i / fps, canvas), forward[i]):
                problems.append(
                    f"{label}-order redraw of frame {i} ({i / fps:.2f}s) differs: "
                    "draw() depends on state other than t"
                )
                break

    # 3. frozen stretches
    still_start = None
    for i in range(1, total + 1):
        same = i < total and np.array_equal(forward[i], forward[i - 1])
        if same and still_start is None:
            still_start = i - 1
        if not same and still_start is not None:
            if (i - 1 - still_start) / fps > 1.0:
                problems.append(
                    f"{still_start / fps:.2f}s-{(i - 1) / fps:.2f}s is completely frozen; "
                    "the user may think playback stopped (add line boil)"
                )
            still_start = None

    # contact sheet
    tl = getattr(module, "T", None)
    if args.times:
        times = [float(x) for x in args.times.split(",")]
    elif tl is not None and hasattr(tl, "sample_times"):
        times = tl.sample_times(args.tags.split(",") if args.tags else None, fps)
    else:
        times = [total / fps * k / 12 for k in range(12)]
    seg_of = {}
    if tl is not None and hasattr(tl, "segments"):
        for t in times:
            seg = next((s for s in tl.segments if s.start <= t < s.end), None) \
                or next((s for s in tl.segments if abs(t - s.end) < 1e-9), None)
            if seg:
                seg_of[t] = seg.tag
    scale, cols, label_h, gap = 3, 3, 14, 6
    rows = (len(times) + cols - 1) // cols
    cell_w, cell_h = W * scale + gap, H * scale + label_h + gap
    sheet = pygame.Surface((cols * cell_w + gap, rows * cell_h + gap))
    sheet.fill((60, 60, 70))
    small = pygame.font.Font(None, 18)
    for k, t in enumerate(times):
        i = min(total - 1, max(0, round(t * fps)))
        x = gap + (k % cols) * cell_w
        y = gap + (k // cols) * cell_h
        tag = f"  [{seg_of[t]}]" if t in seg_of else ""
        sheet.blit(small.render(f"{i / fps:.2f}s  #{i}{tag}", True, (230, 230, 230)), (x, y))
        img = pygame.surfarray.make_surface(forward[i])
        sheet.blit(pygame.transform.scale(img, (W * scale, H * scale)), (x, y + label_h))
    out = Path(args.out) if args.out else root / "out" / ".check" / f"{args.name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(sheet, out)

    print(f"{args.name}: {total} frames, {fps} fps, {total / fps:g}s")
    if problems:
        print("Problems:")
        for p in problems:
            print("  - " + p)
    else:
        print("OK: black/white only, depends only on t, no frozen stretch over 1s")
    print(f"Contact sheet: {out}")
    for w in getattr(module, "WARNINGS", []):  # 劇本相關的提醒（例如信太長、那一段時間不夠）
        print("Script warning: " + w)
    old = root / "out" / ".check" / f"{args.name}_spacing.png"
    old.unlink(missing_ok=True)
    for line in spacing_report(forward, fps, args.name, root)[0]:
        print(line)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
