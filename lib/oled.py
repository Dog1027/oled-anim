"""128x64 單色螢幕的規格：main.py、sim.py、lib/line3d.py 共用。"""

WIDTH, HEIGHT = 128, 64
FRAME_SIZE = WIDTH * HEIGHT // 8  # 一格 1024 bytes：8 個 page × 128 bytes
