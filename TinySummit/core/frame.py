# Fusion360API Python module
"""Fusion のワールド座標と内部 (Z-up) 座標の変換を定義する。"""

from __future__ import annotations

from .matrix import M16
from .vec import Vec


def to_internal(p: Vec, y_up: bool) -> Vec:
    """ワールド座標を内部 Z-up 座標へ変換する。Z-up のときは恒等。"""
    if not y_up:
        return p
    x, y, z = p
    return (x, -z, y)


def to_world(p: Vec, y_up: bool) -> Vec:
    """内部 Z-up 座標をワールド座標へ戻す。Z-up のときは恒等。"""
    if not y_up:
        return p
    a, b, c = p
    return (a, c, -b)


def world_m16(y_up: bool) -> M16 | None:
    """内部座標からワールド座標への 4x4 行列 (row-major) を返す。Z-up なら None。"""
    if not y_up:
        return None
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, -1.0, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]  # fmt: skip
