"""測試動畫：茶壺倒茶進茶杯（線條 3D）。

所有畫面都只由時間 t 決定（不累積狀態），所以影格反過來播就是真正的時間倒流：
茶柱倒飛回壺嘴、水花聚合、茶面下降、熱氣往下沉回杯中。

模型：壺身、壺蓋（含蓋鈕）用剖面旋轉，壺嘴是錐形管，把手是一段圓環；
茶杯沿用 cup 的剖面。茶面是單位圓面，用姿勢縮放成「這個高度的杯內半徑」。
茶柱、水花、熱氣是 3D 位置上的點，用深度判斷被杯壁擋住的部分。

時間軸（秒）：
  0.0–1.5   茶壺懸在杯子左上方，壺嘴冒熱氣
  1.5–3.0   茶壺傾斜，開始倒茶
  3.0–8.5   持續倒茶，越倒越斜，杯子漸滿、濺水花、杯中開始冒熱氣
  8.5–10.0  茶壺回正，茶柱尾端落下
  10.0–12   滿杯，熱氣上升
"""

import math
import random

import numpy as np
import pygame

from lib import line3d as l3

DURATION = 12
OFF = (0, 0, 0)

# ---------------------------------------------------------------- 模型
CUP_PROFILE = [
    (0.00, 0.06), (0.26, 0.06), (0.28, 0.00), (0.34, 0.00), (0.36, 0.05),
    (0.44, 0.18), (0.53, 0.38), (0.60, 0.58), (0.64, 0.74), (0.66, 0.80),
    (0.62, 0.80), (0.60, 0.74), (0.56, 0.58), (0.49, 0.38), (0.40, 0.20),
    (0.28, 0.12), (0.00, 0.11),
]
CUP_INNER = [(0.28, 0.12), (0.40, 0.20), (0.49, 0.38), (0.56, 0.58), (0.60, 0.74)]  # (r, y)
CUP_POS = np.array([1.02, 0.02, 0.0])
CUP_SCALE = 0.85  # 茶杯縮小，茶壺看起來才比杯子大
LEVEL_EMPTY, LEVEL_FULL = 0.12, 0.64

# 壺身：底 → 鼓起 → 肩 → 壺口（蓋子坐在 y=0.72）
POT_BODY = [
    (0.00, 0.00), (0.30, 0.00), (0.36, 0.05), (0.47, 0.17), (0.54, 0.34),
    (0.53, 0.50), (0.45, 0.64), (0.33, 0.72), (0.00, 0.72),
]
# 壺蓋與蓋鈕：蓋鈕底部的轉折會畫出一圈線
POT_LID = [
    (0.00, 0.96), (0.08, 0.95), (0.09, 0.88), (0.06, 0.85), (0.20, 0.81),
    (0.33, 0.73), (0.30, 0.72), (0.00, 0.72),
]
SPOUT_PATH = [(0.38, 0.20, 0), (0.58, 0.26, 0), (0.74, 0.38, 0), (0.85, 0.56, 0), (0.93, 0.70, 0)]
SPOUT_R = [0.11, 0.10, 0.08, 0.065, 0.055]
SPOUT_TIP = np.array(SPOUT_PATH[-1], float)
SPOUT_DIR = SPOUT_TIP - np.array(SPOUT_PATH[-2], float)
SPOUT_DIR /= np.linalg.norm(SPOUT_DIR)
POT_PIVOT = np.array([0.0, 0.36, 0.0])     # 繞壺身中心傾斜
POT_POS = np.array([-0.55, 1.30, 0.0])
POT_SCALE = 0.95     # 壺底中心的世界位置（回正時）

MODEL = l3.Model()
# priority：茶 > 壺蓋 > 壺嘴 > 把手 > 壺身、杯子（交界線畫在高的那一側）
CUP = MODEL.add(*l3.lathe(CUP_PROFILE, 48), priority=2)
CUP_HANDLE = MODEL.add(*l3.torus_arc((0.72, 0.47), 0.21, 0.07, -1.8, 1.8, 16, 8), priority=3)
TEA = MODEL.add(*l3.disk(1.0, 0.0, 40), priority=6, two_sided=True)
POT = MODEL.add(*l3.lathe(POT_BODY, 40), priority=2)
LID = MODEL.add(*l3.lathe(POT_LID, 32), priority=5)
SPOUT = MODEL.add(*l3.tube(SPOUT_PATH, SPOUT_R, 10), priority=4, two_sided=True, closed=False)
POT_HANDLE = MODEL.add(*l3.torus_arc((-0.55, 0.40), 0.24, 0.095, 1.75, 4.55, 16, 8), priority=3)
MODEL.build()


# ---------------------------------------------------------------- 時間軸
def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def phase(t, start, end):
    return ease((t - start) / (end - start))


def tilt(t):
    """茶壺傾斜角（度）。"""
    if t < 8.5:
        return 38 * phase(t, 1.5, 3.0) + 17 * phase(t, 3.0, 8.5)
    return 55 * (1 - phase(t, 8.5, 10.0))


POUR_START = 30.0  # 超過這個角度才流得出來


def flow(t):
    """出水量 0–1。"""
    return max(0.0, min(1.0, (tilt(t) - POUR_START) / 12))


def pot_pose(t):
    bob = 0.015 * math.sin(2 * math.pi * t / 5)  # 懸著的手微微晃
    R = l3.rot_z(-math.radians(tilt(t))) * POT_SCALE  # 姿勢矩陣也可以縮放
    return l3.pivot_pose(R, POT_PIVOT, POT_POS + [0, bob, 0])


def spout_tip(t):
    R, T = pot_pose(t)
    d = R @ SPOUT_DIR
    return R @ SPOUT_TIP + T, d / np.linalg.norm(d)


# 茶柱：每個時間點從壺嘴射出一小團水，之後只受重力。茶柱就是這些水團此刻位置連成的線。
STREAM_G = 9.0
EMIT_DT = 1 / 120
MAX_AGE = 0.6


def speed(f):
    return 0.80 + 0.90 * f


def parcel(tau, age):
    tip, d = spout_tip(tau)
    v = d * speed(flow(tau))
    return tip + v * age + np.array([0, -0.5 * STREAM_G * age * age, 0])


# 杯中水量：出水量的積分，倒進杯子要花一點時間（落下時間），先做成查表
_TS = np.arange(0, DURATION + 1e-9, 1 / 120)
_VOL = np.concatenate([[0], np.cumsum([flow(x) for x in _TS[:-1]]) / 120])
_VOL /= _VOL[-1]


def level(t):
    v = np.interp(t - 0.25, _TS, _VOL)  # 0.25 s ≈ 茶從壺嘴落到杯中的時間
    return LEVEL_EMPTY + (LEVEL_FULL - LEVEL_EMPTY) * v ** 0.8  # 杯子上寬下窄：越往上漲越慢


def inner_r(y):
    rs, ys = zip(*CUP_INNER)
    return float(np.interp(y, ys, rs))


def cup_pose():
    return np.eye(3) * CUP_SCALE, CUP_POS


def surface_y(t):
    """茶面的世界高度。"""
    return CUP_POS[1] + CUP_SCALE * level(t)


def tea_pose(t):
    r = inner_r(level(t)) * 0.99 * CUP_SCALE
    return np.diag([r, CUP_SCALE, r]), CUP_POS + [0, CUP_SCALE * level(t), 0]


def stream_points(t):
    """回傳 (點, 落點)。茶柱在杯內茶面或杯底就結束。"""
    pts, land = [], None
    surface = surface_y(t)
    ages = np.arange(0, MAX_AGE, EMIT_DT)
    for age in ages:
        tau = t - age
        if tau < 0 or flow(tau) <= 0:
            if pts:
                break  # 茶柱尾端：之後就沒有水了
            continue
        p = parcel(tau, age)
        if p[1] <= surface:
            land = p
            break
        pts.append(p)
    return pts, land


def splash_points(t):
    """落點附近的水花：每 0.06 s 噴出一顆，飛 0.3 s。"""
    out = []
    surface = surface_y(t)
    for k in range(int((t - 0.35) / 0.06), int(t / 0.06) + 1):
        t0 = k * 0.06
        age = t - t0
        if not (0 <= age < 0.3) or flow(t0 - 0.25) <= 0.05:
            continue
        rng = random.Random(5003 + k)
        ang = rng.uniform(0, 2 * math.pi)
        sp = rng.uniform(0.25, 0.55) * flow(t0 - 0.25)
        up = rng.uniform(0.8, 1.4)
        _, land = stream_points(t0)
        if land is None:
            continue
        p = land + [sp * math.cos(ang) * age, up * age - 0.5 * STREAM_G * age * age, sp * math.sin(ang) * age]
        if p[1] > surface:
            out.append(p)
    return out


def steam_wisps(t, origin, strength, seed, every=0.35, life=2.2):
    """熱氣：每隔 every 秒冒一縷，往上飄、左右擺，快消失時變短。"""
    out = []
    for k in range(int((t - life) / every), int(t / every) + 1):
        t0 = k * every
        age = t - t0
        if not (0 <= age < life):
            continue
        s = strength(t0)
        if s <= 0:
            continue
        rng = random.Random(seed + k)
        ox = origin(t0) + [rng.uniform(-0.15, 0.15) * s, 0, rng.uniform(-0.1, 0.1)]
        rise = 0.05 + 0.45 * age / life
        length = 0.16 * s * (1 - age / life) ** 0.7
        ph = rng.uniform(0, 6.28)
        hs = np.linspace(0, length, 12)
        out.append(np.stack([ox[0] + 0.04 * np.sin(14 * (rise + hs) + ph + 2 * age),
                             ox[1] + rise + hs,
                             np.full_like(hs, ox[2])], 1))
    return out


def pot_steam_strength(t):
    return 1.0 - phase(t, 1.2, 2.4) + 0.6 * phase(t, 10, 11)


def cup_steam_strength(t):
    return phase(t, 4.5, 7.5)


def camera(t):
    breath = math.sin(2 * math.pi * t / DURATION)
    return l3.Camera(
        yaw=math.radians(-14 + 0.6 * breath),
        pitch=math.radians(24 + 0.4 * math.sin(2 * math.pi * 2 * t / DURATION)),
        target=(0.05, 1.12, 0.0), dist=4.4, focal=96, center=(64, 31),
    )


def draw(canvas: pygame.Surface, t: float) -> None:
    canvas.fill(OFF)
    cam = camera(t)
    pp = pot_pose(t)
    poses = {POT: pp, LID: pp, SPOUT: pp, POT_HANDLE: pp,
             CUP: cup_pose(), CUP_HANDLE: cup_pose(), TEA: tea_pose(t)}
    lines, mask, depth, _ = l3.render(MODEL, cam, poses, with_buffers=True)
    l3.blit(canvas, lines, mask)

    pts, _ = stream_points(t)
    if len(pts) >= 2:
        l3.plot(canvas, cam, l3.polyline(pts, 0.015), depth, width=2)
    l3.plot(canvas, cam, splash_points(t), depth)
    for w in steam_wisps(t, lambda s: spout_tip(s)[0] + [0.02, 0.04, 0], pot_steam_strength, 101):
        l3.plot(canvas, cam, w, depth)
    for w in steam_wisps(t, lambda s: CUP_POS + [0, surface_y(s) + 0.12, 0], cup_steam_strength, 202, 0.3):
        l3.plot(canvas, cam, w, depth)
