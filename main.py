"""128x64 單色動畫的預覽與輸出，給 SH1106 OLED 逐幀播放。

每個動畫是 scenes/<名稱>.py，裡面寫 draw(canvas, t)。
可選擇性定義 FPS（預設 30）、DURATION（秒，預設 30）。
畫圖規則：只用白和黑兩色，畫字時 antialias=False。

    uv run main.py preview <名稱>   即時預覽
    uv run main.py render <名稱>    輸出到 out/<名稱>/：
        frames.h             SH1106 page 格式，給 ESP32
        frames.bin           同樣的資料（原始 bytes），給 sim.py
        meta.json            fps、影格數等資訊
    uv run main.py list             列出所有動畫與輸出狀態
"""

import argparse
import importlib
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")  # 不用聲音；有些系統的音效驅動在結束時會卡住
import pygame  # noqa: E402

from lib import project  # noqa: E402
from lib.script import ScriptError  # noqa: E402

WIDTH, HEIGHT = 128, 64
FRAME_SIZE = WIDTH * HEIGHT // 8  # 1024
SCALE = 8  # 預覽放大倍數

ROOT = project.use()  # 專案根目錄：單獨使用時是這裡，當 submodule 時是外層專案
SCENES_DIR = ROOT / "scenes"
OUT_DIR = ROOT / "out"


def scene_names() -> list[str]:
    return sorted(p.stem for p in SCENES_DIR.glob("*.py") if not p.stem.startswith("_"))


def load_scene(name: str):
    if name not in scene_names():
        sys.exit(f"找不到動畫 scenes/{name}.py。現有：{', '.join(scene_names()) or '（無）'}")
    try:
        module = importlib.import_module(f"scenes.{name}")
    except ScriptError as e:
        sys.exit(f"scenes/{name}.py 的劇本格式有誤：{e}\n（規範見 docs/script-workflow.md）")
    fps = getattr(module, "FPS", 30)
    duration = getattr(module, "DURATION", 30)
    return module, fps, round(fps * duration)


def to_sh1106(canvas: pygame.Surface) -> bytes:
    """轉成 SH1106/SSD1306 page 格式：8 個 page × 128 bytes，
    每個 byte 是垂直 8 個像素，bit0 在最上面。"""
    return pack(pygame.surfarray.array3d(canvas)[:, :, 0] > 127)


def pack(px: np.ndarray) -> bytes:
    """(x, y) 布林陣列 → page 格式 bytes。"""
    bits = px.reshape(WIDTH, HEIGHT // 8, 8)  # (x, page, bit)
    packed = (bits * (1 << np.arange(8))).sum(axis=2).astype(np.uint8)
    return packed.T.tobytes()  # page 優先


def write_header(path: Path, name: str, frames: list[bytes], fps: int) -> None:
    with path.open("w") as f:
        f.write(f"// 動畫：{name}，由 main.py 自動產生，請勿手動修改\n")
        f.write("#pragma once\n#include <stdint.h>\n\n")
        f.write(f"#define FRAME_COUNT {len(frames)}\n#define FRAME_FPS {fps}\n\n")
        f.write(f"const uint8_t frames[FRAME_COUNT][{FRAME_SIZE}] = {{\n")
        for data in frames:
            f.write("  {\n")
            for i in range(0, len(data), 32):
                f.write("    " + ",".join(f"0x{b:02x}" for b in data[i : i + 32]) + ",\n")
            f.write("  },\n")
        f.write("};\n")


def run(name: str, render: bool) -> None:
    module, fps, total = load_scene(name)
    if render:
        # 輸出不開視窗（否則 just sim 會先跳出輸出中的畫面），進度印在終端機
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    pygame.init()
    window = pygame.display.set_mode((WIDTH * SCALE, HEIGHT * SCALE))
    pygame.display.set_caption(f"{name} — 128x64 preview")
    canvas = pygame.Surface((WIDTH, HEIGHT))
    clock = pygame.time.Clock()

    # 先輸出到暫存資料夾，完整成功才換掉 out/<名稱>，避免留下做一半的檔案
    final_dir = OUT_DIR / name
    tmp_dir = OUT_DIR / f".{name}.tmp"
    frames: list[bytes] = []
    if render:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True)

    for frame in range(total):
        if any(e.type == pygame.QUIT for e in pygame.event.get()):
            break

        module.draw(canvas, frame / fps)
        pygame.transform.scale(canvas, window.get_size(), window)  # 最近鄰放大
        pygame.display.flip()

        if render:
            px = pygame.surfarray.array3d(canvas)[:, :, 0] > 127
            frames.append(pack(px))
            if frame % fps == 0 or frame == total - 1:
                print(f"\r輸出 {name}：{frame + 1}/{total} 格", end="", flush=True)
        else:
            clock.tick(fps)
    pygame.quit()

    if not render:
        return
    print()
    if len(frames) != total:
        shutil.rmtree(tmp_dir)
        sys.exit(f"中途關閉，保留原本的 out/{name}/")

    write_header(tmp_dir / "frames.h", name, frames, fps)
    (tmp_dir / "frames.bin").write_bytes(b"".join(frames))
    meta = {"name": name, "fps": fps, "frames": total, "width": WIDTH, "height": HEIGHT}
    (tmp_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    shutil.rmtree(final_dir, ignore_errors=True)
    tmp_dir.rename(final_dir)
    print(f"已輸出 out/{name}/（{total} 格，{total * FRAME_SIZE // 1024} KB，{total / fps:g} 秒）")


def list_all() -> None:
    rendered = {p.name for p in OUT_DIR.glob("*") if (p / "meta.json").exists()}
    names = sorted(set(scene_names()) | rendered)
    if not names:
        print("（還沒有任何動畫）")
    for n in names:
        src = SCENES_DIR / f"{n}.py"
        if n not in rendered:
            status = "未輸出"
        elif not src.exists():
            status = "已輸出（原始檔已不存在）"
        elif src.stat().st_mtime > (OUT_DIR / n / "frames.bin").stat().st_mtime:
            status = "已輸出，但原始檔有更新"
        else:
            status = "已輸出"
        print(f"  {n:20s} {status}")


def main() -> None:
    parser = argparse.ArgumentParser(description="128x64 OLED 動畫預覽 / 輸出")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("preview", "render"):
        sub.add_parser(cmd).add_argument("name", help="scenes/ 裡的動畫名稱")
    sub.add_parser("list")
    args = parser.parse_args()

    if args.cmd == "list":
        list_all()
    else:
        run(args.name, render=args.cmd == "render")


if __name__ == "__main__":
    main()
