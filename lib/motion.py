"""動作的緩動與內插，scene 共用。

用法（scene 裡）：

    from lib.motion import ease, phase, lerp
    k = phase(t, *T["flap"].span)   # 這一段的進度 0–1，頭尾平滑
    y = lerp(0.8, 1.9, k)
"""


def ease(x):
    """0–1 的平滑曲線（smoothstep），超出範圍會夾在 0、1。"""
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def phase(t, start, end):
    """t 在 start–end 之間的進度，套上 ease：start 以前是 0，end 以後是 1。"""
    return ease((t - start) / (end - start))


def lerp(a, b, k):
    """a 到 b 的線性內插，k = 0 是 a、k = 1 是 b。"""
    return a + (b - a) * k
