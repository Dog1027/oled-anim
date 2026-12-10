"""測試動畫：3D 茶杯（線條版），轉一圈。

模型由程式產生，用 lib/line3d 畫成線稿：
  - 杯身、杯碟：剖面旋轉（lathe）；把手：一段圓環；茶：圓面
  - 只畫白線：外輪廓（2px）、物件交界、杯口與圈足的轉折
  - 杯身不加花紋（方塊框看起來不像花紋），轉動方向靠把手看出來

時間軸（秒）：
  0–12  茶杯繞垂直軸轉一圈，相機俯角在 24°–36° 間緩慢起伏
         （起點與終點畫面相同，可無縫循環）
"""

import math

import pygame

from lib import line3d as l3

DURATION = 12

OFF = (0, 0, 0)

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
    (0.86, 0.05), (0.62, -0.01), (0.40, -0.05), (0.36, -0.07), (0.00, -0.07),
]
CUP_SEG = 48
TEA_Y = 0.66        # 比杯口低一點，茶面邊緣才不會和杯口的線擠在一起


MODEL = l3.Model()
# priority：茶 > 把手 > 杯身 > 杯碟（交界線畫在高的那一側）
MODEL.add(*l3.lathe(CUP_PROFILE, CUP_SEG), priority=2)
saucer_v, saucer_t = l3.lathe(SAUCER_PROFILE, 44)
MODEL.add(saucer_v - [0, 0.001, 0], saucer_t, priority=1)
MODEL.add(*l3.disk(0.578, TEA_Y, 40), priority=4, two_sided=True)
MODEL.add(*l3.torus_arc((0.66, 0.47), 0.17, 0.045, -1.75, 1.75, 16, 8), priority=3)
MODEL.build()


def camera(t):
    return l3.Camera(
        yaw=2 * math.pi * t / DURATION + math.radians(-35),
        pitch=math.radians(30 + 6 * math.sin(2 * math.pi * t / DURATION)),
        target=(0.0, 0.32, 0.0),
    )


def draw(canvas: pygame.Surface, t: float) -> None:
    canvas.fill(OFF)
    lines, mask = l3.render(MODEL, camera(t))
    l3.blit(canvas, lines, mask)
