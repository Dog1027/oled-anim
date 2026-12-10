"""測試動畫：信封打開，對折的信紙抽出攤開，文字逐字寫上並微微抖動（線條 3D）。

影片由使用者自己按鍵前進 / 倒退，所以文字完成後仍以 10 Hz 微抖，
讓人知道畫面有在動。所有畫面只由 t 決定，倒放就是時間倒流：
字被擦回橫線、信紙折回去塞進信封、封口蓋上。

模型：信封是三片平面（背面、正面、封口三角形），正面用材質畫出 V 字摺線；
信紙是上下兩半，以中線為摺線。字線（還沒寫的字）是貼在紙上的 3D 線段，
跟著紙一起移動、翻折。鏡頭最後正對信紙，讓信紙剛好填滿畫面，文字用 2D 字型寫上。

時間軸（秒）：
  0.0–1.2  信封靜止，封口愛心跳動，鏡頭微微晃
  1.2–2.2  封口往前翻開，翻到信封後面
  2.2–3.6  對折的信紙往上抽出
  3.6–5.0  信封往下離開、信紙攤開，鏡頭轉到正面推近，信紙填滿畫面
  5.0–7.8  逐字寫上，每個字取代它位置上的橫線
  7.8–10   全文停留微抖，右上角小愛心跳動
"""

import math
import random
from pathlib import Path

import numpy as np
import pygame

from lib import line3d as l3

DURATION = 10

ON, OFF = (255, 255, 255), (0, 0, 0)

FONT_PATH = Path(__file__).parent.parent / "assets" / "fonts" / "cubic11.ttf"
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


def lerp(a, b, k):
    return a + (b - a) * k


# ---------------------------------------------------------------- 時間軸
T_FLAP = (1.2, 2.2)
T_RISE = (2.2, 3.6)
T_OPEN = (3.6, 5.0)     # 信封離開、鏡頭推近
T_UNFOLD = (3.7, 4.7)
T_WRITE = (5.0, 7.8)
T_HEART = 7.8

# ---------------------------------------------------------------- 文字（全形字寬 12，一行最多 9 字）
LINES = [
    "嗨！",
    "這是一封測試信，",
    "文字會微微抖動，",
    "告訴你影片在動。",
]
CHAR_W = 12
ROW_Y = [5, 17, 34, 46]   # 中間空出來：攤開信紙的摺線在 y=32，不要壓到字
TEXT_X = (128 - CHAR_W * max(len(s) for s in LINES)) // 2
CELLS = [
    (ch, TEXT_X + col * CHAR_W, ROW_Y[row])
    for row, line in enumerate(LINES)
    for col, ch in enumerate(line)
]

HEART_SMALL = [".X.X.", "XXXXX", "XXXXX", ".XXX.", "..X.."]
HEART_BIG = [".XX.XX.", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX..", "...X..."]

# ---------------------------------------------------------------- 模型
ENV_W, ENV_H = 2.4, 1.4          # 信封（底邊中心在原點，封口摺線在 y = ENV_H）
FLAP_H = 0.62
PAPER_W, PAPER_H = 2.1, 1.0      # 攤開的信紙；對折後高 0.5，放得進信封
HALF = PAPER_H / 2
PAPER_IN_Y = 0.85                # 信紙在信封裡時，底邊的高度
PAPER_OUT_Y = 1.90               # 抽出後底邊的高度
PAPER_MID = PAPER_OUT_Y + HALF   # 攤開後信紙中心（也是摺線）的高度

# 最後的鏡頭：正對信紙，信紙投影成 x 3..124、y 3..60（外輪廓再往外 2px）
FINAL_DIST = 4.0
FINAL_PX = 58.0                  # 每單位幾個像素
FINAL_CENTER = (64.0, 32.0)

w2, h2 = ENV_W / 2, ENV_H
# 正面：底部三角形（材質 1）與兩側（材質 0）交界就是 V 字摺線
FRONT_H = 1.30  # 正面比封口摺線低一點（真的信封也是），兩條線才不會擠在一起
_front_v = np.array([(-w2, 0, 0), (w2, 0, 0), (w2, FRONT_H, 0), (-w2, FRONT_H, 0), (0, 0.50, 0)], float) + [0, 0, -0.02]  # 相機在 -z 那一側，正面往 -z
_front_t = np.array([(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)])

MODEL = l3.Model()
ENV_BACK = MODEL.add(*l3.quad([(-w2, 0, 0.02), (w2, 0, 0.02), (w2, h2, 0.02), (-w2, h2, 0.02)]),
                     priority=1, two_sided=True)
ENV_FRONT = MODEL.add(_front_v, _front_t, priority=3, two_sided=True, material=[1, 0, 0, 0])
# 封口：以摺線為原點的三角形，蓋著時尖端朝下、在正面前方一點
FLAP = MODEL.add(np.array([(-w2, 0, 0), (w2, 0, 0), (0, -FLAP_H, 0)]), np.array([(0, 1, 2)]),
                 priority=1, two_sided=True)  # 和背面同一張紙：打開後兩者之間不畫線
# 信紙下半（原點在底邊中心）與上半（原點在摺線中心，攤開時往上）
PAPER_LO = MODEL.add(*l3.quad([(-PAPER_W / 2, 0, 0), (PAPER_W / 2, 0, 0),
                               (PAPER_W / 2, HALF, 0), (-PAPER_W / 2, HALF, 0)]), priority=5, two_sided=True)
PAPER_UP = MODEL.add(*l3.quad([(-PAPER_W / 2, 0, 0), (PAPER_W / 2, 0, 0),
                               (PAPER_W / 2, HALF, 0), (-PAPER_W / 2, HALF, 0)]), priority=6, two_sided=True)
MODEL.build()


def screen_to_paper(sx, sy):
    """最後鏡頭下的畫面座標 → 攤開信紙上的位置（相對信紙中心）。"""
    return (sx - FINAL_CENTER[0]) / FINAL_PX, -(sy - FINAL_CENTER[1]) / FINAL_PX


def _dash(x, y):
    """每個字格裡的一小段橫線，回傳 (屬於上半?, 該半張紙局部座標的點)。"""
    pts = []
    for px in np.arange(x + 1, x + CHAR_W - 2, 0.5):
        u, v = screen_to_paper(px + 0.5, y + 7.5)
        pts.append((u, v))
    upper = pts[0][1] > 0
    local = [(u, v if upper else v + HALF, 0.0) for u, v in pts]  # 上半以摺線為原點，下半以底邊為原點
    return upper, np.array(local)


DASHES = [_dash(x, y) for _, x, y in CELLS]


# ---------------------------------------------------------------- 姿勢（全部只由 t 算出）
def env_drop(t):
    return -2.4 * phase(t, *T_OPEN) ** 1.6


def env_pose(t):
    return np.eye(3), np.array([0.0, env_drop(t), 0.0])


def flap_angle(t):
    """0 = 蓋著，π = 翻到信封後面。往前翻（朝相機）。"""
    return math.pi * phase(t, *T_FLAP)


def flap_pose(t):
    # 蓋著時在正面前方（z=-0.03）；打開後摺線要和背面上緣（z=+0.02）完全重合，否則中間會漏出細縫
    z = lerp(-0.03, 0.02, phase(t, *T_FLAP))
    return l3.rot_x(flap_angle(t)), np.array([0.0, ENV_H + env_drop(t), z])


def paper_y(t):
    return lerp(PAPER_IN_Y, PAPER_OUT_Y, phase(t, *T_RISE))


def paper_lo_pose(t):
    return np.eye(3), np.array([0.0, paper_y(t), 0.0])


def paper_up_pose(t):
    """上半張：對折時往前蓋在下半張上（略往前 0.008，避免深度打架），攤開時往前翻上來。
    相機在 -z 那一側，所以「往前」是 -z。"""
    a = -math.pi * (1 - phase(t, *T_UNFOLD))
    gap = -0.008 * min(1.0, -a / 0.3)
    return l3.rot_x(a), np.array([0.0, paper_y(t) + HALF, gap])


def camera(t):
    k_rise = phase(t, *T_RISE)
    k = phase(t, *T_OPEN)
    sway = (1 - k) * math.sin(2 * math.pi * t / 4)
    focal0 = lerp(112, 98, k_rise)
    return l3.Camera(
        yaw=math.radians(lerp(-16 + 0.8 * sway, 0.0, k)),
        pitch=math.radians(lerp(14 + 0.5 * sway, 0.0, k)),
        target=(0.0, lerp(lerp(0.72, 1.30, k_rise), PAPER_MID, k), 0.0),
        dist=FINAL_DIST,
        focal=lerp(focal0, FINAL_PX * FINAL_DIST, k ** 1.3),
        center=(64.0, lerp(33.0, FINAL_CENTER[1], k)),
    )


# ---------------------------------------------------------------- 2D 部分
def written(t):
    k = max(0.0, min(1.0, (t - T_WRITE[0]) / (T_WRITE[1] - T_WRITE[0])))
    return round(len(CELLS) * k)


def boil(t, key):
    """10 Hz 微抖：大多上下 1px，偶爾左右 1px。"""
    rng = random.Random(int(t * 10) * 1009 + key)
    return rng.choice((0,) * 8 + (-1, 1)), rng.choice((0, 0, 0, -1, 1))


def beating(t, start):
    return t >= start and ((t - start) % 0.6) < 0.12


def draw_bitmap(canvas, rows, cx, cy, bg=True):
    h, w = len(rows), len(rows[0])
    x0, y0 = cx - w // 2, cy - h // 2
    if bg:
        pygame.draw.rect(canvas, OFF, (x0 - 1, y0 - 1, w + 2, h + 2))
    for dy, row in enumerate(rows):
        for dx, c in enumerate(row):
            if c == "X":
                canvas.set_at((x0 + dx, y0 + dy), ON)


def faces_camera(cam, R):
    """平面的正面（局部 -z，攤開時朝相機的那面）是否朝向相機。"""
    return (cam.matrix() @ (np.asarray(R) @ [0.0, 0.0, -1.0]))[2] < 0


# ---------------------------------------------------------------- 繪製
def draw(canvas: pygame.Surface, t: float) -> None:
    canvas.fill(OFF)
    cam = camera(t)
    ep = env_pose(t)
    lo, up = paper_lo_pose(t), paper_up_pose(t)
    poses = {ENV_BACK: ep, ENV_FRONT: ep, FLAP: flap_pose(t), PAPER_LO: lo, PAPER_UP: up}
    lines, mask, depth, obj = l3.render(MODEL, cam, poses, with_buffers=True)
    l3.blit(canvas, lines, mask)

    # 還沒寫的字：貼在紙上的橫線，跟著紙移動、翻折；被信封擋住的部分不畫
    n = written(t)
    up_visible = faces_camera(cam, up[0])
    for i, (upper, pts) in enumerate(DASHES):
        if i < n or (upper and not up_visible):
            continue
        l3.plot(canvas, cam, l3.pose_apply(up if upper else lo, pts), depth, eps=0.05,
                obj=obj, owner=PAPER_UP if upper else PAPER_LO)

    # 封口愛心：蓋著、正面朝相機時才看得到
    fa = flap_angle(t)
    if fa < math.radians(70):
        sx, sy, _ = l3.project(cam, l3.pose_apply(flap_pose(t), [(0.0, -FLAP_H * 0.62, -0.005)]))
        heart = HEART_BIG if beating(t, 0.0) else HEART_SMALL
        draw_bitmap(canvas, heart, int(sx[0]), int(sy[0]))

    # 寫上的字（鏡頭已經停在正面，畫面座標固定）
    for i, (ch, x, y) in enumerate(CELLS[:n]):
        dx, dy = boil(t, i)
        canvas.blit(font().render(ch, False, ON), (x + dx, y + dy))

    if t >= T_HEART:
        dx, dy = boil(t, 999)
        heart = HEART_BIG if beating(t, T_HEART) else HEART_SMALL
        draw_bitmap(canvas, heart, 108 + dx, 12 + dy, bg=False)
