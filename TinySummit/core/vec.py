# Fusion360API Python module
"""ベクトル演算の純粋関数を定義する。"""

from __future__ import annotations

import math

Vec = tuple[float, float, float]
Tri = tuple[int, int, int]

ZERO: Vec = (0.0, 0.0, 0.0)


def v_add(a: Vec, b: Vec) -> Vec:
    """ベクトルの和。"""
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_sub(a: Vec, b: Vec) -> Vec:
    """ベクトルの差 a - b。"""
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_scale(a: Vec, s: float) -> Vec:
    """ベクトルの s 倍。"""
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a: Vec, b: Vec) -> float:
    """内積。"""
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a: Vec, b: Vec) -> Vec:
    """外積。"""
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_len(a: Vec) -> float:
    """ベクトルの長さ。"""
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a: Vec) -> Vec:
    """正規化したベクトルを返す。零に近ければ零ベクトル。"""
    n = v_len(a)
    if n < 1e-12:
        return (0.0, 0.0, 0.0)
    return (a[0] / n, a[1] / n, a[2] / n)


def v_lerp(a: Vec, b: Vec, t: float) -> Vec:
    """a から b への線形補間。"""
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def smoothstep(u: float) -> float:
    """0 から 1 へ滑らかに変化する補間値を返す (入力は 0〜1 に丸める)。"""
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def orth(v: Vec, up: Vec) -> Vec:
    """v から up 成分を除いて正規化。退化なら零ベクトル。"""
    w = v_sub(v, v_scale(up, v_dot(v, up)))
    n = v_len(w)
    return v_scale(w, 1.0 / n) if n > 1e-6 else (0.0, 0.0, 0.0)


def perp(up: Vec) -> Vec:
    """up に垂直な単位ベクトルを 1 つ返す。"""
    a = (1.0, 0.0, 0.0) if abs(up[0]) < 0.9 else (0.0, 1.0, 0.0)
    return orth(a, up)


def clamp01(x: float) -> float:
    """x を 0〜1 に丸める。"""
    return max(0.0, min(1.0, x))
