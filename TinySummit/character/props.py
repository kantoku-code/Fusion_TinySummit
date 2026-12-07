# Fusion360API Python module
"""小道具 (旗・コーヒーカップ・クマ・花・雪) の形状データを生成する。

ローカル座標は原点=接地点、+Y 前、+Z 上 (H 倍)。戻り値は (coords, normals, idx)。
"""

from __future__ import annotations

import math

from .model import box

FLAG_NX, FLAG_NY = 6, 4


def coffee_cup(H: float) -> tuple:
    """コーヒーカップ (原点=底面中心, +Z 上)。本体 + 取っ手。(coords, normals, idx)。"""
    coords: list = []
    normals: list = []
    idx: list = []
    for c, n, i in (
        box(0.0, 0.0, 0.045 * H, 0.07 * H, 0.07 * H, 0.09 * H),
        box(0.04 * H, 0.0, 0.045 * H, 0.02 * H, 0.02 * H, 0.05 * H),
    ):
        base = len(coords) // 3
        coords += c
        normals += n
        idx += [base + q for q in i]
    return coords, normals, idx


def flag_pole(H: float) -> tuple:
    """細い棒 (ローカル: 底面 z=0、高さ 1.3H)。"""
    return box(0.0, 0.0, 0.65 * H, 0.03 * H, 0.03 * H, 1.3 * H)


def cloth_coords(H: float, t: float, nx: int = FLAG_NX, ny: int = FLAG_NY) -> list:
    """旗布の頂点 (flat)。棒側 (i=0) は固定、先端ほど振幅が大きい。index = j*(nx+1)+i。"""
    w, h = 0.5 * H, 0.3 * H
    x0, ztop = 0.015 * H, 1.28 * H
    out = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            f = i / nx
            x = x0 + w * f
            y = 0.08 * H * f * math.sin(2.0 * math.pi * 1.2 * f - 6.0 * t)
            out += [x, y, ztop - h * j / ny]
    return out


def cloth_indices(nx: int = FLAG_NX, ny: int = FLAG_NY) -> list:
    """両面表示のため表裏の巻き方向を両方出す。"""
    idx = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c, d = a + 1, a + nx + 2, a + nx + 1
            idx += [a, b, c, a, c, d, a, c, b, a, d, c]
    return idx


FLAG_NORMALS = [0.0, 1.0, 0.0, 0.0, -1.0, 0.0]  # 0: 表 (+Y) / 1: 裏 (-Y)


def cloth_normal_indices(nx: int = FLAG_NX, ny: int = FLAG_NY) -> list:
    """cloth_indices と同じ並び (1 quad = 表 6 + 裏 6) で法線 index を返す。"""
    return ([0] * 6 + [1] * 6) * (nx * ny)


def _merge(boxes: list[tuple]) -> tuple:
    """複数の (coords, normals, idx) を 1 つのメッシュへ結合する。"""
    coords: list = []
    normals: list = []
    idx: list = []
    for c, n, i in boxes:
        base = len(coords) // 3
        coords += c
        normals += n
        idx += [base + q for q in i]
    return coords, normals, idx


def bear(H: float) -> tuple:
    """クマ (四足、全長約 1.1H、背の高さ 0.75H)。(coords, normals, idx)。"""
    parts = [box(0.0, 0.0, 0.5 * H, 0.5 * H, 1.0 * H, 0.5 * H)]  # 胴
    parts.append(box(0.0, 0.4 * H, 0.6 * H, 0.4 * H, 0.4 * H, 0.4 * H))  # 頭
    parts.append(box(0.0, 0.6 * H, 0.55 * H, 0.16 * H, 0.1 * H, 0.14 * H))  # 鼻先
    for x in (-0.13, 0.13):
        parts.append(box(x * H, 0.4 * H, 0.85 * H, 0.1 * H, 0.1 * H, 0.1 * H))  # 耳
    for x in (-0.17, 0.17):
        for y in (-0.38, 0.38):
            parts.append(box(x * H, y * H, 0.15 * H, 0.15 * H, 0.15 * H, 0.3 * H))  # 脚
    return _merge(parts)


def flower(H: float) -> list:
    """花 (高さ約 0.35H)。[(color_key, coords, normals, idx), ...]。"""
    stem = [box(0.0, 0.0, 0.14 * H, 0.015 * H, 0.015 * H, 0.28 * H)]
    zc = 0.31 * H
    petals = [
        box(dx * 0.04 * H, dy * 0.04 * H, zc, 0.04 * H, 0.04 * H, 0.012 * H)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
    ]
    center = [box(0.0, 0.0, zc, 0.04 * H, 0.04 * H, 0.03 * H)]
    return [
        ("stem", *_merge(stem)),
        ("petal", *_merge(petals)),
        ("flower_center", *_merge(center)),
    ]


_OCTA_V = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def _octa_faces() -> list:
    """正八面体の各面を頂点 index の組 (外向き巻き順) で返す。"""
    faces = []
    for ix in (0, 1):
        for iy in (2, 3):
            for iz in (4, 5):
                sg = _OCTA_V[ix][0] * _OCTA_V[iy][1] * _OCTA_V[iz][2]
                faces.append((ix, iy, iz) if sg > 0 else (ix, iz, iy))
    return faces


_OCTA_F = _octa_faces()


def snow_coords(points: list, size: float) -> list:
    """雪粒 (正八面体) の頂点座標のみ (flat)。頂点順は snow_mesh と同じ。"""
    h = size / 2.0
    out: list = []
    for px, py, pz in points:
        for vx, vy, vz in _OCTA_V:
            out += [px + vx * h, py + vy * h, pz + vz * h]
    return out


def snow_mesh(points: list, size: float) -> tuple:
    """各点に正八面体 (6 頂点 / 8 三角形) を置いた単一メッシュ。法線 index = idx。"""
    coords = snow_coords(points, size)
    normals: list = []
    idx: list = []
    for k in range(len(points)):
        for v in _OCTA_V:
            normals += [float(v[0]), float(v[1]), float(v[2])]
        for f in _OCTA_F:
            idx += [6 * k + q for q in f]
    return coords, normals, idx
