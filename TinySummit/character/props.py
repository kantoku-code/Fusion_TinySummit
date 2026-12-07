# Fusion360API Python module
"""旗 (ポールと布) の形状データを生成する。"""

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
