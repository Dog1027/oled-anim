"""測試動畫：裝了茶的茶杯掉到碟子上，彈一下、搖晃、茶濺出來，最後靜止。

線條 3D（lib/line3d）。倒放時：濺出的茶滴飛回杯裡、杯子停止搖晃後
從碟子上跳起、飛回空中。

時間軸（秒）：
  0.0–1.0  茶杯懸在碟子上方，微微擺動、慢慢自轉（看把手）
  1.0–1.7  放開，茶杯加速落下，一邊傾斜
  1.7      杯緣一側先著地：彈起一小下、碟子震動、茶面晃動、茶滴濺出
  1.7–4.5  搖晃逐漸停止，茶滴落回碟子；2.2 起鏡頭慢慢推近、稍微往下看
  4.5–8.0  靜止，鏡頭微微呼吸
"""

import math
import random

import numpy as np
import pygame

from lib import line3d as l3

DURATION = 8

ON, OFF = (255, 255, 255), (0, 0, 0)

# ---------------------------------------------------------------- 模型
# 杯身剖面：外底中心 → 圈足 → 外壁 → 杯口 → 內壁 → 內底中心
CUP_PROFILE = [
    (0.00, 0.06), (0.26, 0.06), (0.28, 0.00), (0.34, 0.00), (0.36, 0.05),
    (0.44, 0.18), (0.53, 0.38), (0.60, 0.58), (0.64, 0.74), (0.66, 0.80),
    (0.62, 0.80), (0.60, 0.74), (0.56, 0.58), (0.49, 0.38), (0.40, 0.20),
    (0.28, 0.12), (0.00, 0.11),
]
# 杯碟剖面：上表面中心 → 碟緣 → 底面 → 底部中心
SAUCER_PROFILE = [
    (0.00, 0.00), (0.42, 0.00), (0.62, 0.03), (0.86, 0.09), (0.90, 0.09),
    (0.86, 0.05), (0.55, -0.03), (0.30, -0.06), (0.00, -0.06),
]
CUP_SEG = 48
TEA_Y = 0.64
TEA_R = 0.55        # 比內壁小一點：茶面晃動傾斜時不會穿出杯壁
FOOT_R = 0.34       # 圈足半徑：搖晃時的支點


MODEL = l3.Model()
# priority：茶 > 把手 > 杯身 > 杯碟
CUP = MODEL.add(*l3.lathe(CUP_PROFILE, CUP_SEG), priority=2)
SAUCER = MODEL.add(*l3.lathe(SAUCER_PROFILE, 44), priority=1)
TEA = MODEL.add(*l3.disk(TEA_R, TEA_Y, 40), priority=4, two_sided=True)
# 把手外伸一點、管徑 0.14（拉遠時約 3px），輪廓才不會和杯身黏在一起、也不會在一條線和兩條線之間閃
HANDLE = MODEL.add(*l3.torus_arc((0.72, 0.47), 0.21, 0.07, -1.8, 1.8, 16, 8), priority=3)
MODEL.build()

# ---------------------------------------------------------------- 時間與物理
T_RELEASE = 1.0
HOVER_H = 0.95                 # 懸空時杯底離碟面的高度（夠高，畫面上才不會貼著碟子的遠側邊緣）
FALL_T = 0.7                   # 落下時間
G = 2 * HOVER_H / FALL_T ** 2  # 讓 0.7 秒剛好落地的重力
T_HIT = T_RELEASE + FALL_T
V_HIT = G * FALL_T
BOUNCE_E = 0.3                 # 彈性係數
SPIN0 = math.radians(-20)
SPIN_RATE = 0.45               # 自轉速度（弧度/秒）
TILT_FALL_RATE = math.radians(18)


def hover_tilt(t):
    return math.radians(4) * math.sin(2 * math.pi * 0.7 * t)


TILT_HIT = hover_tilt(T_RELEASE) + TILT_FALL_RATE * FALL_T


def height(t):
    """杯底離碟面的高度。落地後只做一次可見的彈跳（第二次已小於 1px）。"""
    if t < T_RELEASE:
        return HOVER_H + 0.02 * math.sin(2 * math.pi * 0.5 * t)
    if t < T_HIT:
        a = t - T_RELEASE
        return max(0.0, HOVER_H + 0.02 * math.sin(2 * math.pi * 0.5 * T_RELEASE) - 0.5 * G * a * a)
    v, s = V_HIT * BOUNCE_E, t - T_HIT
    for _ in range(3):
        dur = 2 * v / G
        if s < dur:
            return v * s - 0.5 * G * s * s
        s -= dur
        v *= BOUNCE_E
    return 0.0


def tilt(t):
    """繞 z 軸的傾斜（弧度）：懸空微擺 → 落下時越來越斜 → 著地後衰減搖晃。"""
    if t < T_RELEASE:
        return hover_tilt(t)
    if t < T_HIT:
        return hover_tilt(T_RELEASE) + TILT_FALL_RATE * (t - T_RELEASE)
    s = t - T_HIT
    return TILT_HIT * math.exp(-2.0 * s) * math.cos(2 * math.pi * 2.2 * s)


def spin(t):
    if t < T_HIT:
        return SPIN0 + SPIN_RATE * t
    s = t - T_HIT
    return SPIN0 + SPIN_RATE * T_HIT + SPIN_RATE * (1 - math.exp(-3 * s)) / 3


def cup_pose(t):
    """自轉後以著地那側的圈足邊緣為支點傾斜，再抬高 height(t)。"""
    th = tilt(t)
    Rt = l3.rot_z(th)
    pivot = (-math.copysign(FOOT_R, th), 0.0, 0.0)  # 往哪邊斜，支點就在哪邊
    # 只有傾斜繞支點；自轉一律繞杯子中心軸。若把自轉也算進繞支點的旋轉，
    # 傾斜方向一變號（支點換邊）杯子就會被甩到別的位置，畫面整個跳動。
    _, T = l3.pivot_pose(Rt, pivot, (0.0, height(t), 0.0))
    return Rt @ l3.rot_y(spin(t)), T


def slosh(t):
    """茶面相對杯子的晃動角度（繞 x 軸），著地後衰減。"""
    if t < T_HIT:
        return 0.0
    s = t - T_HIT
    return math.radians(9) * math.exp(-1.6 * s) * math.sin(2 * math.pi * 1.6 * s)


def tea_pose(t):
    cr, ct = cup_pose(t)
    sr, st = l3.pivot_pose(l3.rot_x(slosh(t)), (0.0, TEA_Y, 0.0))
    return cr @ sr, cr @ st + ct


def saucer_pose(t):
    """碟子被撞到時快速震動幾下。"""
    if t < T_HIT:
        return np.eye(3), np.zeros(3)
    s = t - T_HIT
    a = math.radians(2.5) * math.exp(-5 * s) * math.sin(2 * math.pi * 7 * s)
    return l3.rot_x(a), np.zeros(3)


# ---------------------------------------------------------------- 茶滴（2D 粒子，位置由 3D 算出）
N_DROPS = 12
DROP_G = G


def drops(t):
    """回傳還在空中的茶滴世界座標。每滴的參數由 Random(i) 決定，只依 t 計算。"""
    if t < T_HIT:
        return np.zeros((0, 3))
    pose = cup_pose(T_HIT)
    out = []
    for i in range(N_DROPS):
        rng = random.Random(7919 + i)
        phi = rng.uniform(0, 2 * math.pi)
        start = l3.pose_apply(pose, [(TEA_R * 0.9 * math.cos(phi), TEA_Y, TEA_R * 0.9 * math.sin(phi))])[0]
        up = rng.uniform(1.3, 2.1)
        side = rng.uniform(0.35, 0.8)
        s = t - T_HIT - rng.uniform(0.0, 0.08)  # 不要全部同一格飛出
        if s < 0:
            continue
        p = start + np.array([side * math.cos(phi) * s, up * s - 0.5 * DROP_G * s * s, side * math.sin(phi) * s])
        if p[1] < 0.0 and s > 0.1:
            continue  # 落回碟面（或掉到桌面以下）就消失
        out.append(p)
    return np.array(out).reshape(-1, 3)


# ---------------------------------------------------------------- 繪製
def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def phase(t, start, end):
    return ease((t - start) / (end - start))


def camera(t):
    """前段拉遠（懸空的杯子和碟子都要入鏡），落地後推近成特寫。"""
    k = phase(t, 2.2, 4.5)
    breath = math.sin(2 * math.pi * t / DURATION)  # 整段一個週期，頭尾相接
    return l3.Camera(
        yaw=math.radians(-35 + 0.6 * breath),
        pitch=math.radians(23 + 3 * k + 0.4 * math.sin(2 * math.pi * 2 * t / DURATION)),
        target=(0.0, 0.82 - 0.47 * k, 0.0),
        dist=3.4,
        focal=74.0 + 22.0 * k,
        center=(64.0, 33.0),
    )


def draw(canvas: pygame.Surface, t: float) -> None:
    canvas.fill(OFF)
    cam = camera(t)
    cp = cup_pose(t)
    poses = {CUP: cp, HANDLE: cp, TEA: tea_pose(t), SAUCER: saucer_pose(t)}
    lines, mask = l3.render(MODEL, cam, poses)
    l3.blit(canvas, lines, mask)

    # 茶滴：還在杯口以下、杯身範圍內的先不畫（還在杯子裡面）
    ps = drops(t)
    if len(ps):
        cup_base = np.asarray(cp[1])
        sx, sy, _ = l3.project(cam, ps)
        for (x, y, z), px, py in zip(ps, sx, sy):
            inside = (y - cup_base[1] < 0.8) and math.hypot(x - cup_base[0], z - cup_base[2]) < 0.66
            if not inside and 0 <= px < 128 and 0 <= py < 64:
                canvas.set_at((int(px), int(py)), ON)
