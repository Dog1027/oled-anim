"""線條風格 3D：把程式產生的模型畫成 128x64 黑白線稿。

用法（在 scene 裡）：

    from lib import line3d as l3

    MODEL = l3.Model()
    CUP = MODEL.add(*l3.lathe(PROFILE, 48), priority=2)
    MODEL.build()

    def draw(canvas, t):
        canvas.fill(OFF)
        cam = l3.Camera(yaw=..., pitch=..., target=(0, 0.3, 0))
        lines, mask = l3.render(MODEL, cam)
        l3.blit(canvas, lines, mask)

線的種類：外輪廓（預設 2px）、物件交界（畫在 priority 高的那一側）、同物件前後重疊、
轉折處（相鄰面角度超過 crease_deg）、材質交界（畫在材質編號大的那一側）。
所有計算只依輸入參數，scene 只要用 t 算出相機與姿勢，就能正確倒放。
"""

import math
from dataclasses import dataclass

import numpy as np

from lib.oled import HEIGHT as H, WIDTH as W

NEAR = 0.05  # 近平面（相機前方這個距離以內的三角形不畫）


# ---------------------------------------------------------------- 網格產生
def lathe(profile, segments):
    """把 (r, y) 剖面繞 y 軸旋轉成網格。剖面頭尾放在軸上（r=0）就是封閉曲面。
    三角形順序：第 i 段剖面、第 j 格的兩個三角形索引是 2*(i*segments+j)、+1。"""
    a = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    verts = np.concatenate([
        np.stack([r * np.cos(a), np.full(segments, y), r * np.sin(a)], 1) for r, y in profile
    ])
    tris = []
    for i in range(len(profile) - 1):
        for j in range(segments):
            p, q = i * segments + j, i * segments + (j + 1) % segments
            tris += [(p, q, q + segments), (p, q + segments, p + segments)]
    return verts, np.array(tris)


def torus_arc(center, major, minor, u0, u1, nu=16, nv=8):
    """x-y 平面上的一段圓環（例如杯子把手）。u 為弧的角度範圍（弧度）。"""
    c = np.array([center[0], center[1], 0.0])
    verts = []
    for u in np.linspace(u0, u1, nu):
        d = np.array([math.cos(u), math.sin(u), 0.0])
        for v in np.linspace(0, 2 * np.pi, nv, endpoint=False):
            verts.append(c + major * d + minor * (math.cos(v) * d + math.sin(v) * np.array([0, 0, 1.0])))
    tris = []
    for i in range(nu - 1):
        for j in range(nv):
            p, q = i * nv + j, i * nv + (j + 1) % nv
            tris += [(p, q, q + nv), (p, q + nv, p + nv)]
    return np.array(verts), np.array(tris)


def tube(path, radii, nv=10):
    """沿 3D 折線的管子（例如壺嘴）。radii 可為單一值或每個點一個（做成錐形）。
    兩端開口；請以 two_sided=True、closed=False 加入，從開口看得到內壁。"""
    path = np.asarray(path, float)
    radii = np.broadcast_to(np.asarray(radii, float), (len(path),))
    verts = []
    for i, p in enumerate(path):
        d = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
        d /= np.linalg.norm(d)
        a = np.cross(d, [0.0, 0.0, 1.0])
        if np.linalg.norm(a) < 1e-6:
            a = np.cross(d, [1.0, 0.0, 0.0])
        a /= np.linalg.norm(a)
        b = np.cross(d, a)
        for v in np.linspace(0, 2 * np.pi, nv, endpoint=False):
            verts.append(p + radii[i] * (math.cos(v) * a + math.sin(v) * b))
    tris = []
    for i in range(len(path) - 1):
        for j in range(nv):
            p_, q = i * nv + j, i * nv + (j + 1) % nv
            tris += [(p_, q, q + nv), (p_, q + nv, p_ + nv)]
    return np.array(verts), np.array(tris)


def quad(corners):
    """四個角（依序繞一圈）組成的平面片，例如信封、紙張。請以 two_sided=True 加入。"""
    return np.asarray(corners, float), np.array([(0, 1, 2), (0, 2, 3)])


def disk(radius, y, segments):
    """水平圓面（單面，例如液面），請以 two_sided=True 加入。"""
    a = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    verts = np.concatenate([[[0, y, 0]], np.stack([radius * np.cos(a), np.full(segments, y), radius * np.sin(a)], 1)])
    return verts, np.array([(0, 1 + j, 1 + (j + 1) % segments) for j in range(segments)])


def box(sx, sy, sz, center=(0.0, 0.0, 0.0)):
    """長方體。"""
    c = np.array(center, float)
    v = np.array([[x, y, z] for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]) * [sx, sy, sz] + c
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, np.array([t for a, b, c_, d in quads for t in ((a, b, c_), (a, c_, d))])


def outward(verts, tris):
    """封閉網格：用有號體積判斷繞行方向，讓法向量朝外（背面剔除需要）。"""
    v0, v1, v2 = (verts[tris[:, k]] for k in range(3))
    if np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum() < 0:
        tris = tris[:, [0, 2, 1]]
    return tris


# ---------------------------------------------------------------- 模型
class Model:
    """一組物件。每個物件有自己的 id（從 1 開始）、priority、可選的材質與姿勢。"""

    def __init__(self):
        self._parts = []

    def add(self, verts, tris, priority=1, two_sided=False, closed=True, material=None):
        """加入一個物件，回傳它的 id。
        priority：與其他物件交界時，線畫在 priority 高的那一側（例如液面 > 杯子 > 碟子）。
          用「較近的一側」會在兩物件貼合處（杯底貼碟子）忽左忽右，斷成虛線。
        two_sided：開放的單面網格（液面、紙片）設 True，不做背面剔除。
        closed：封閉網格會自動統一法向量朝外；開放的弧形網格也大致適用。
        material：每個三角形的材質編號（int 陣列），材質交界會畫線，用來做花紋。"""
        verts = np.asarray(verts, float)
        tris = np.asarray(tris)
        if closed and not two_sided:
            tris = outward(verts, tris)
        mat = np.zeros(len(tris), int) if material is None else np.asarray(material, int)
        self._parts.append((verts, tris, priority, two_sided, mat))
        return len(self._parts)

    def build(self):
        verts, tris, oid, two, mat, vid = [], [], [], [], [], []
        base = 0
        for i, (v, t, _, ts, m) in enumerate(self._parts, start=1):
            verts.append(v)
            tris.append(t + base)
            oid.append(np.full(len(t), i))
            two.append(np.full(len(t), ts))
            mat.append(m)
            vid.append(np.full(len(v), i))
            base += len(v)
        self.verts = np.concatenate(verts)
        self.tris = np.concatenate(tris)
        self.tri_obj = np.concatenate(oid)
        self.tri_two_sided = np.concatenate(two)
        self.tri_mat = np.concatenate(mat)
        self.vert_obj = np.concatenate(vid)
        self.priority = np.array([0] + [p[2] for p in self._parts])
        return self


# ---------------------------------------------------------------- 相機
def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


@dataclass
class Camera:
    """yaw：繞垂直軸轉（弧度）；pitch：俯角（弧度，正值 = 從上往下看）。"""
    yaw: float = 0.0
    pitch: float = 0.5
    target: tuple = (0.0, 0.0, 0.0)
    dist: float = 3.4
    focal: float = 118.0          # 像素；越大物體越大
    center: tuple = (64.0, 33.0)  # 目標點在畫面上的位置

    def matrix(self):
        # 負號：讓上方往相機傾，等於從上往下看（正號會變成從下往上看）
        return rot_x(-self.pitch) @ rot_y(self.yaw)


def project(cam, pts):
    """世界座標 (N, 3) → 畫面座標 sx, sy 與深度 z（用來把 2D 粒子放在 3D 位置上）。"""
    p = (np.atleast_2d(np.asarray(pts, float)) - np.asarray(cam.target)) @ cam.matrix().T
    p[:, 2] += cam.dist
    return cam.center[0] + cam.focal * p[:, 0] / p[:, 2], cam.center[1] - cam.focal * p[:, 1] / p[:, 2], p[:, 2]


def pose_apply(pose, pts):
    """把 (R, T) 姿勢套到點上：R @ p + T。"""
    R, T = pose
    return np.atleast_2d(np.asarray(pts, float)) @ np.asarray(R).T + np.asarray(T)


def pivot_pose(R, pivot, offset=(0.0, 0.0, 0.0)):
    """繞 pivot 點旋轉 R 再平移 offset 的姿勢（例如杯子以著地的杯緣為支點搖晃）。"""
    p = np.asarray(pivot, float)
    return np.asarray(R), p - np.asarray(R) @ p + np.asarray(offset, float)


# ---------------------------------------------------------------- 光柵化
_PX, _PY = (a.ravel() for a in np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5))


def rasterize(model, cam, poses=None, clip_y=None):
    """回傳 (depth, obj, normal, mat)，形狀 (H, W)。背景 obj = 0。
    poses：{物件 id: (3x3 旋轉, 3 平移)}，在世界座標中先套用到該物件。
    clip_y：世界座標 y 低於這個值的部分不畫（例如插在沙裡的信，沙面以下看不到；
      不用畫一大片地面，切口會自然變成外輪廓）。"""
    verts = model.verts
    if poses:
        verts = verts.copy()
        for oid, (R, T) in poses.items():
            m = model.vert_obj == oid
            verts[m] = verts[m] @ np.asarray(R).T + np.asarray(T)
    cam_pts = (verts - np.asarray(cam.target)) @ cam.matrix().T
    cam_pts[:, 2] += cam.dist  # z 朝螢幕內
    sx = cam.center[0] + cam.focal * cam_pts[:, 0] / cam_pts[:, 2]
    sy = cam.center[1] - cam.focal * cam_pts[:, 1] / cam_pts[:, 2]

    tris = model.tris
    v0, v1, v2 = (cam_pts[tris[:, k]] for k in range(3))
    normals = np.cross(v1 - v0, v2 - v0)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12
    facing = np.einsum("ij,ij->i", normals, v0) < 0
    normals[~facing & model.tri_two_sided] *= -1
    idx = np.nonzero(facing | model.tri_two_sided)[0]

    X = np.stack([sx[tris[idx, k]] for k in range(3)], 1)
    Y = np.stack([sy[tris[idx, k]] for k in range(3)], 1)
    Z = np.stack([cam_pts[tris[idx, k], 2] for k in range(3)], 1)
    WY = np.stack([verts[tris[idx, k], 1] for k in range(3)], 1)
    area = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
    # 相機後面（或太近）的三角形整個不畫：投影會除以負的深度，畫出滿畫面的垃圾三角形。
    # 長的管子、平面要分段，跨過近平面時才只少一小段。
    ok = (np.abs(area) > 1e-9) & (Z.min(1) > NEAR)
    idx, X, Y, Z, WY, area = idx[ok], X[ok], Y[ok], Z[ok], WY[ok], area[ok]
    if clip_y is not None:
        keep = WY.max(1) >= clip_y
        idx, X, Y, Z, WY, area = idx[keep], X[keep], Y[keep], Z[keep], WY[keep], area[keep]

    # 依畫面上的高度排序後再分批：同一批的三角形在畫面上靠在一起，每批只要掃幾列，
    # 不用掃整個畫面（約快一倍）。深度比較只在「更近」時才換，順序不影響結果。
    o = np.argsort(Y.min(1), kind="stable")
    idx, X, Y, Z, WY, area = idx[o], X[o], Y[o], Z[o], WY[o], area[o]

    zbuf = np.full(W * H, np.inf)
    tbuf = np.full(W * H, -1)
    for s in range(0, len(idx), 128):
        x, y, z, ar = X[s:s + 128], Y[s:s + 128], Z[s:s + 128], area[s:s + 128, None]
        lo, hi = max(0, int(np.floor(y.min()))), min(H, int(np.ceil(y.max())) + 1)
        if lo >= hi:
            continue
        sl = slice(lo * W, hi * W)
        px, py = _PX[None, sl], _PY[None, sl]

        def edge(a, b):
            return (x[:, b, None] - x[:, a, None]) * (py - y[:, a, None]) - \
                   (y[:, b, None] - y[:, a, None]) * (px - x[:, a, None])

        w0, w1, w2 = edge(1, 2) / ar, edge(2, 0) / ar, edge(0, 1) / ar
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        # 透視正確的深度：在畫面上線性的是 1/z，不是 z（大片平面才不會算錯前後）
        inv = w0 / z[:, 0, None] + w1 / z[:, 1, None] + w2 / z[:, 2, None]
        if clip_y is not None:
            wy = WY[s:s + 128]
            yy = (w0 * wy[:, 0, None] / z[:, 0, None] + w1 * wy[:, 1, None] / z[:, 1, None]
                  + w2 * wy[:, 2, None] / z[:, 2, None]) / np.maximum(inv, 1e-9)
            inside &= yy >= clip_y
        depth = np.where(inside, 1.0 / np.maximum(inv, 1e-9), np.inf)
        best = depth.argmin(0)
        bd = depth[best, np.arange(depth.shape[1])]
        closer = bd < zbuf[sl]
        zbuf[sl] = np.where(closer, bd, zbuf[sl])
        tbuf[sl] = np.where(closer, idx[s + best], tbuf[sl])

    hit = tbuf >= 0
    t = np.maximum(tbuf, 0)
    zbuf[~hit] = 1e6  # 背景給有限的遠值，避免 inf - inf
    obj = np.where(hit, model.tri_obj[t], 0).reshape(H, W)
    nrm = np.where(hit[:, None], normals[t], 0).reshape(H, W, 3)
    mat = np.where(hit, model.tri_mat[t], 0).reshape(H, W)
    return zbuf.reshape(H, W), obj, nrm, mat


# ---------------------------------------------------------------- 線
def _neighbor(a, dy, dx, fill):
    """a 往 (dy, dx) 方向的鄰居，超出畫面的部分填 fill。"""
    pad = [(1, 1), (1, 1)] + [(0, 0)] * (a.ndim - 2)
    p = np.pad(a, pad, constant_values=fill)
    return p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W]


def find_lines(depth, obj, nrm, mat, priority, crease_deg=50.0, depth_jump=0.3):
    """從緩衝區找出所有線，回傳布林圖。
    depth_jump：同物件前後重疊的深度門檻。要大於「斜看平面時相鄰像素本來就有的深度差」，
      太小的話斜看的液面、桌面整片都會被當成邊線。"""
    lines = np.zeros((H, W), bool)
    me = obj > 0
    cos_c = math.cos(math.radians(crease_deg))
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        o2 = _neighbor(obj, dy, dx, 0)
        d2 = _neighbor(depth, dy, dx, 1e6)
        m2 = _neighbor(mat, dy, dx, 0)
        lines |= me & (o2 > 0) & (o2 != obj) & (priority[obj] > priority[o2])  # 物件交界
        same = me & (o2 == obj)
        lines |= same & (d2 - depth > depth_jump)                          # 自身前後重疊
        lines |= same & (m2 < mat)                                         # 材質交界
        if (dy, dx) in ((0, 1), (1, 0)):
            n2 = _neighbor(nrm, dy, dx, 0.0)
            lines |= same & (np.abs(d2 - depth) <= depth_jump) & ((nrm * n2).sum(2) < cos_c)  # 轉折
    return lines


def _grow(m):
    """往上下左右各擴 1px。"""
    g = m.copy()
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        g |= _neighbor(m, dy, dx, False)
    return g


def outline(cover, width=2, side="in"):
    """外輪廓：物件覆蓋範圍與背景交界處，寬 width px。
    side="in"：往物件內部長，剪影大小不變，但會吃掉內部 width-1 px。
    side="out"：第 1 px 在物件內、其餘往背景長，內部不受影響，剪影變大 width-1 px。"""
    edge = cover & _grow(~cover)  # 物件內、貼著背景的 1px
    if side == "in":
        ring, band = edge, edge
        for _ in range(width - 1):
            ring = cover & _grow(ring) & ~band
            band |= ring
        return band
    band = edge
    for _ in range(width - 1):
        band = band | (_grow(band) & ~cover)
    return band


def render(model, cam, poses=None, crease_deg=50.0, depth_jump=0.3, outline_px=2, outline_side="out",
           clear_near_outline=True, with_buffers=False, clip_y=None):
    """回傳 (lines, mask)：lines 是要畫成白色的線，mask 是要蓋掉後面 2D 內容的範圍。
    outline_px：外輪廓粗細。外輪廓 2px、內部線 1px，讓物件從背景跳出來（1-bit 少數做得出層次的方法）。
    outline_side：預設 "out"（往背景長）：靠近輪廓的內部線（例如杯口）不會和輪廓黏成粗帶；
      代價是小的鏤空（把手的洞）會縮 1px、剪影變大 1px。
    clear_near_outline：拿掉直接貼著外輪廓的內部線（預設開）。
    with_buffers：多回傳 (depth, obj)，給 plot() 做 2D 粒子的遮擋判斷。
    clip_y：見 rasterize。"""
    depth, obj, nrm, mat = rasterize(model, cam, poses, clip_y)
    cover = obj > 0
    lines = find_lines(depth, obj, nrm, mat, model.priority, crease_deg, depth_jump)
    ol = outline(cover, outline_px, outline_side)
    if clear_near_outline:
        # 內部線直接貼著外輪廓的話，兩者會黏成 ≥3px 的粗帶（例如碟緣下方的折線、
        # 小於 1px 的圓邊）。這些像素拿掉；離輪廓至少空 1px 的線不受影響。
        lines &= ~_grow(ol)
    if with_buffers:
        return lines | ol, cover | ol, depth, obj
    return lines | ol, cover | ol


def plot(canvas, cam, pts, depth=None, eps=0.02, width=1, obj=None, owner=None):
    """把 3D 點畫成白點（茶柱、水花、紙上的字線…），被前面的物件擋住的點不畫。
    depth 來自 render(..., with_buffers=True)；width=2 時往右下多畫一格。
    obj、owner：只畫在 obj 緩衝等於 owner 的像素上（例如紙上的字線只畫在那張紙看得到的地方，
      比深度容許值可靠，紙和其他平面貼很近時也不會透出來）。
    回傳畫出的像素數。點要夠密（相鄰點投影後 ≤1px）才會連成線。"""
    import pygame

    pts = np.asarray(pts, float).reshape(-1, 3)
    if len(pts) == 0:
        return 0
    sx, sy, z = project(cam, pts)
    X0, Y0 = np.floor(sx).astype(int), np.floor(sy).astype(int)
    offs = [(0, 0)] if width == 1 else [(0, 0), (1, 0), (0, 1), (1, 1)]
    hit = np.zeros((H, W), bool)
    for dx, dy in offs:
        X, Y = X0 + dx, Y0 + dy
        ok = (X >= 0) & (X < W) & (Y >= 0) & (Y < H) & (z > NEAR)
        X, Y, zz = X[ok], Y[ok], z[ok]
        if owner is not None:
            keep = obj[Y, X] == owner
            X, Y, zz = X[keep], Y[keep], zz[keep]
        if depth is not None:
            keep = zz <= depth[Y, X] + eps
            X, Y = X[keep], Y[keep]
        hit[Y, X] = True
    if hit.any():
        px = pygame.surfarray.pixels3d(canvas)
        px[hit.T] = 255
        del px
    return int(hit.sum())


def polyline(pts, step=0.02):
    """把 3D 折線補成間距 ≤ step 的密集點（給 plot 畫線用）。"""
    pts = np.atleast_2d(np.asarray(pts, float))
    out = [pts[:1]]
    for a, b in zip(pts[:-1], pts[1:]):
        k = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out.append(a + (b - a) * (np.arange(1, k + 1)[:, None] / k))
    return np.concatenate(out)


def blit(canvas, lines, mask=None):
    """畫到 pygame canvas：mask 範圍先塗黑（蓋住後面的 2D 內容），再畫白線。"""
    import pygame

    px = pygame.surfarray.pixels3d(canvas)
    if mask is not None:
        px[mask.T] = 0
    px[lines.T] = 255
    del px
