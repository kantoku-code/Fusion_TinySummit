# Fusion360API Python module
"""4x4 行列 (row-major 16 要素) の純粋関数を定義する。"""

from __future__ import annotations

import math

from .vec import Vec

M16 = list[float]


def m_identity() -> M16:
    """単位行列を返す。"""
    return [
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
    ]


def m_frame(origin: Vec, x: Vec, y: Vec, z: Vec) -> M16:
    """列が x,y,z 軸、平行移動が origin の剛体行列。"""
    return [
        x[0], y[0], z[0], origin[0],
        x[1], y[1], z[1], origin[1],
        x[2], y[2], z[2], origin[2],
        0.0, 0.0, 0.0, 1.0,
    ]  # fmt: skip


def m_trans(v: Vec) -> M16:
    """平行移動行列を返す。"""
    m = m_identity()
    m[3], m[7], m[11] = v
    return m


def m_rot_x(a: float) -> M16:
    """X 軸まわりの回転行列を返す。"""
    c, s = math.cos(a), math.sin(a)
    m = m_identity()
    m[5], m[6], m[9], m[10] = c, -s, s, c
    return m


def m_rot_y(a: float) -> M16:
    """Y 軸まわりの回転行列を返す。"""
    c, s = math.cos(a), math.sin(a)
    m = m_identity()
    m[0], m[2], m[8], m[10] = c, s, -s, c
    return m


def m_rot_z(a: float) -> M16:
    """Z 軸まわりの回転行列を返す。"""
    c, s = math.cos(a), math.sin(a)
    m = m_identity()
    m[0], m[1], m[4], m[5] = c, -s, s, c
    return m


def m_scale(s: float) -> M16:
    """一様スケール。"""
    m = m_identity()
    m[0] = m[5] = m[10] = s
    return m


def m_mul(a: M16, b: M16) -> M16:
    """a * b (b を先に適用)。"""
    return [
        sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4))
        for r in range(4)
        for c in range(4)
    ]


def m_apply(m: M16, p: Vec) -> Vec:
    """行列 m で点 p を変換する。"""
    x, y, z = p
    return (
        m[0] * x + m[1] * y + m[2] * z + m[3],
        m[4] * x + m[5] * y + m[6] * z + m[7],
        m[8] * x + m[9] * y + m[10] * z + m[11],
    )
