"""OLED 播放模擬器：讀取 out/<名稱>/ 的輸出，模擬 128x64 SH1106 的畫面。

    uv run sim.py <名稱>              播放 out/<名稱>/（先用 main.py render <名稱> 輸出）
    uv run sim.py <名稱> --scale 4    指定放大倍數（1 = 128x64 個螢幕像素）
    uv run sim.py <名稱> --real       以 1.3 吋 OLED 的實際物理大小顯示
    uv run sim.py                     列出可播放的動畫

放大模式：以整數倍放大，像素不會變形；預設自動選出符合螢幕的最大倍數，視窗可拖曳縮放。
實際大小模式：依視窗所在螢幕的 DPI，顯示和 1.3 吋 OLED 一樣大的畫面（顯示區 29.42 x 14.70 mm）。
  DPI 從螢幕 EDID 與 GNOME 的 monitors.xml 自動取得，視窗拖到另一台螢幕會自動切換；
  畫面下方有 50 mm 校正尺，用尺量量看，不準的話加 --dpi 指定。

操作：按住 D 或 → 正播、按住 A 或 ← 逆播、放開暫停（頭尾相接循環：一開始就能逆播，順播到底會重來）
      R 切換放大 / 實際大小，Home / End 跳到頭尾，Esc 離開
"""

import argparse
import glob
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")  # 不用聲音；有些系統的音效驅動在結束時會卡住
import pygame  # noqa: E402

from lib import project  # noqa: E402
from lib.oled import FRAME_SIZE, HEIGHT, WIDTH  # noqa: E402

HUD_FONT_SIZE = 32  # 狀態列字級，不隨放大倍數改變
HUD_PAD = 10
HUD_H = HUD_FONT_SIZE + 2 * HUD_PAD
GRID_MIN_SCALE = 4  # 放大到這個倍數以上才畫像素間的細縫
OUT_DIR = project.root() / "out"  # 見 lib/project.py

# 白色 OLED：亮點白、不亮的地方是真正的全黑
PIXEL_ON = (245, 248, 255)
PIXEL_OFF = (0, 0, 0)
BG = (0, 0, 0)

# 1.3 吋 SH1106 128x64 的顯示區（像素間距約 0.23 mm）
OLED_MM = (29.42, 14.70)
CAL_MM = 50  # 校正尺長度


def available() -> list[str]:
    return sorted(p.parent.name for p in OUT_DIR.glob("*/meta.json"))


def load_frames(name: str) -> tuple[np.ndarray, int]:
    """讀取 out/<名稱>/，回傳 (影格數, 64, 128) 的布林陣列與 fps。"""
    folder = OUT_DIR / name
    meta = json.loads((folder / "meta.json").read_text())
    count, fps = meta["frames"], meta["fps"]
    data = np.fromfile(folder / "frames.bin", dtype=np.uint8)
    if data.size != count * FRAME_SIZE:
        sys.exit(f"{folder}/frames.bin 長度不符：{data.size} bytes，預期 {count * FRAME_SIZE}")
    pages = data.reshape(count, HEIGHT // 8, WIDTH)  # (frame, page, x)
    bits = (pages[..., None] >> np.arange(8)) & 1  # (frame, page, x, bit)
    img = bits.transpose(0, 1, 3, 2).reshape(count, HEIGHT, WIDTH)  # y = page*8+bit
    return img.astype(bool), fps


def make_pixel_grid(scale: int) -> pygame.Surface:
    """每個像素之間留一條細縫，看起來像 OLED。"""
    w, h = WIDTH * scale, HEIGHT * scale
    grid = pygame.Surface((w, h), pygame.SRCALPHA)
    gap = (0, 0, 0, 255)
    for x in range(0, w, scale):
        pygame.draw.line(grid, gap, (x, 0), (x, h))
    for y in range(0, h, scale):
        pygame.draw.line(grid, gap, (0, y), (w, y))
    return grid


def fit_scale(w: int, h: int) -> int:
    """在 w x h 的空間（含底部狀態列）裡能放的最大整數倍。"""
    return max(1, min(w // WIDTH, (h - HUD_H) // HEIGHT))


def auto_scale() -> int:
    info = pygame.display.Info()
    if info.current_w <= 0 or info.current_h <= 0:
        return 8
    return fit_scale(int(info.current_w * 0.85), int(info.current_h * 0.85))


def hud_text(step: int, frame: int, count: int, sec: float, mode: str) -> str:
    state = {1: "> PLAY", -1: "< REWIND", 0: "|| PAUSE"}[step]
    return f"{state}   {frame}/{count - 1}   {sec:.2f}s   {mode}"


# ---------------------------------------------------------------- 螢幕實際尺寸
def _edid_info():
    """{接頭名稱: 螢幕寬度 mm}，從 /sys/class/drm 的 EDID 讀取（只取已連接的）。"""
    out = {}
    for p in glob.glob("/sys/class/drm/card*-*/edid"):
        d = Path(p).parent
        try:
            if (d / "status").read_text().strip() != "connected":
                continue
            e = (d / "edid").read_bytes()
        except OSError:
            continue
        if len(e) < 128:
            continue
        t = e[54:72]  # 第一個詳細時序描述：有 mm 精度的尺寸
        mm = t[12] | ((t[14] & 0xF0) << 4) or e[21] * 10
        if mm:
            out[d.name.split("-", 1)[1]] = mm
    return out


def detect_monitors():
    """回傳各螢幕在邏輯座標中的範圍與每 mm 邏輯像素數：
    [{"name", "x", "y", "w", "h", "ppmm", "primary"}]。取不到就回傳空串列。"""
    mm = _edid_info()
    cfg = Path.home() / ".config" / "monitors.xml"
    if not cfg.exists() or not mm:
        return []
    try:
        root = ET.parse(cfg).getroot()
    except ET.ParseError:
        return []
    for conf in root.findall("configuration"):
        mons = []
        for lm in conf.findall("logicalmonitor"):
            conn = lm.findtext("monitor/monitorspec/connector")
            w = lm.findtext("monitor/mode/width")
            h = lm.findtext("monitor/mode/height")
            if conn is None or w is None:
                continue
            scale = float(lm.findtext("scale") or 1)
            lw, lh = int(w) / scale, int(h) / scale  # 邏輯像素（視窗用的單位）
            mons.append({
                "name": conn, "x": int(lm.findtext("x") or 0), "y": int(lm.findtext("y") or 0),
                "w": lw, "h": lh, "ppmm": lw / mm[conn] if conn in mm else None,
                "primary": lm.findtext("primary") == "yes",
            })
        # 用「接頭剛好是目前已連接的那些」的那組設定
        if mons and {m["name"] for m in mons} == set(mm) and all(m["ppmm"] for m in mons):
            return mons
    return []


def current_monitor(mons):
    """視窗中心所在的螢幕；取不到位置時用主螢幕。"""
    if not mons:
        return None
    try:
        win = pygame.Window.from_display_module()
        cx = win.position[0] + win.size[0] / 2
        cy = win.position[1] + win.size[1] / 2
        for m in mons:
            if m["x"] <= cx < m["x"] + m["w"] and m["y"] <= cy < m["y"] + m["h"]:
                return m
    except Exception:
        pass
    return next((m for m in mons if m["primary"]), mons[0])


def draw_ruler(surface, font, x, y, ppmm):
    """50 mm 校正尺：每 10 mm 一格。"""
    length = CAL_MM * ppmm
    col = (150, 150, 150)
    pygame.draw.line(surface, col, (x, y), (x + length, y))
    for k in range(CAL_MM // 10 + 1):
        tx = x + k * 10 * ppmm
        pygame.draw.line(surface, col, (tx, y - 4), (tx, y + 4))
    label = font.render(f"{CAL_MM} mm", True, col)
    surface.blit(label, (x + length + 8, y - label.get_height() // 2))


def main() -> None:
    names = available()
    parser = argparse.ArgumentParser(description="SH1106 128x64 OLED 模擬器")
    parser.add_argument("name", nargs="?", help="out/ 裡的動畫名稱")
    parser.add_argument("--scale", type=int, help="放大倍數（整數），預設自動")
    parser.add_argument("--real", action="store_true", help="以 1.3 吋 OLED 的實際物理大小顯示（也可按 R 切換）")
    parser.add_argument("--dpi", type=float, help="手動指定螢幕 DPI（實際大小模式用，自動偵測不準時）")
    args = parser.parse_args()
    if args.name is None:
        print("用法：uv run sim.py <名稱> [--scale N]")
        print("可播放：" + (", ".join(names) if names else "（無，請先 render）"))
        sys.exit(1)
    name = args.name
    if name not in names:
        sys.exit(f"out/{name}/ 尚未輸出，請先執行：uv run main.py render {name}\n"
                 f"可播放：{', '.join(names) or '（無）'}")
    if args.scale is not None and args.scale < 1:
        sys.exit("--scale 必須是 1 以上的整數")
    frames, fps = load_frames(name)
    count = len(frames)

    pygame.init()
    scale = args.scale or auto_scale()
    font = pygame.font.Font(None, HUD_FONT_SIZE)
    small = pygame.font.Font(None, 22)
    real = args.real
    monitors = [] if args.dpi else detect_monitors()
    widest = hud_text(1, count - 1, count, (count - 1) / fps, "REAL 1.3in  eDP-1 256dpi")
    min_w = font.size(widest)[0] + 2 * HUD_PAD  # 狀態列文字完整顯示所需寬度
    window = pygame.display.set_mode(
        (max(WIDTH * scale, min_w), HEIGHT * scale + HUD_H), pygame.RESIZABLE
    )
    pygame.display.set_caption(f"SH1106 模擬器：{name} — 按住 D/→ 正播、A/← 逆播，R 切換實際大小")
    oled = pygame.Surface((WIDTH, HEIGHT))
    clock = pygame.time.Clock()

    lut = np.array([PIXEL_OFF, PIXEL_ON], dtype=np.uint8)
    grid, grid_scale = None, 0
    frame = 0
    # 自己記錄按住的鍵（只認視窗開啟後按下的）：直接問系統「哪些鍵按著」，
    # 有時會把開視窗前的按鍵狀態帶進來，影片就會自己動起來。
    held = set()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYUP:
                held.discard(event.key)
            elif event.type == pygame.WINDOWFOCUSLOST:
                held.clear()  # 切到別的視窗時放開的鍵收不到 KEYUP
            elif event.type == pygame.KEYDOWN:
                held.add(event.key)
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_HOME:
                    frame = 0
                elif event.key == pygame.K_END:
                    frame = count - 1
                elif event.key == pygame.K_r:
                    real = not real

        forward = bool(held & {pygame.K_d, pygame.K_RIGHT})
        backward = bool(held & {pygame.K_a, pygame.K_LEFT})
        step = int(forward) - int(backward)
        frame = (frame + step) % count  # 和 ESP32 一樣循環：順播到底回到第 0 格，第 0 格逆播接最後一格

        win_w, win_h = window.get_size()
        pygame.surfarray.blit_array(oled, lut[frames[frame].T.astype(np.uint8)])
        window.fill(BG)

        if real:
            # 實際大小：OLED 顯示區 29.42 x 14.70 mm 換算成目前螢幕的邏輯像素。
            # 一個 OLED 像素常常不到 1 個螢幕像素，所以先最近鄰放大再平滑縮小（面積平均），
            # 灰階程度就是肉眼在這個大小下會看到的樣子。
            if args.dpi:
                ppmm, where = args.dpi / 25.4, f"{args.dpi:g}dpi (manual)"
            else:
                mon = current_monitor(monitors)
                ppmm = mon["ppmm"] if mon else 96 / 25.4
                where = f"{mon['name']} {ppmm * 25.4:.0f}dpi" if mon else "96dpi (guess)"
            ow, oh = max(1, round(OLED_MM[0] * ppmm)), max(1, round(OLED_MM[1] * ppmm))
            ox, oy = (win_w - ow) // 2, max(0, (win_h - HUD_H - oh) // 2 - 16)
            big = pygame.transform.scale(oled, (WIDTH * 8, HEIGHT * 8))
            window.blit(pygame.transform.smoothscale(big, (ow, oh)), (ox, oy))
            # 顯示區外框（模組的玻璃邊緣位置），方便看出大小
            pygame.draw.rect(window, (45, 45, 45), (ox - 3, oy - 3, ow + 6, oh + 6), 1)
            ruler_w = CAL_MM * ppmm
            draw_ruler(window, small, (win_w - ruler_w) / 2 - 20, oy + oh + 24, ppmm)
            mode = f"REAL 1.3in  {where}"
        else:
            # 放大模式：依目前視窗大小決定整數倍數，畫面置中
            scale = fit_scale(win_w, win_h)
            ow, oh = WIDTH * scale, HEIGHT * scale
            ox, oy = (win_w - ow) // 2, max(0, (win_h - HUD_H - oh) // 2)
            window.blit(pygame.transform.scale(oled, (ow, oh)), (ox, oy))
            if scale >= GRID_MIN_SCALE:
                if grid_scale != scale:
                    grid, grid_scale = make_pixel_grid(scale), scale
                window.blit(grid, (ox, oy))
            mode = f"x{scale}"

        hud = hud_text(step, frame, count, frame / fps, mode)
        window.blit(font.render(hud, True, (220, 220, 220)), (HUD_PAD, win_h - HUD_H + HUD_PAD))
        bar_w = round(win_w * frame / (count - 1))
        pygame.draw.rect(window, (90, 140, 220), (0, win_h - 4, bar_w, 4))

        pygame.display.flip()
        clock.tick(fps)

    pygame.quit()


if __name__ == "__main__":
    main()
