# Fusion360API Python module
"""登山者の向きの平滑更新と登攀姿勢の方向計算を行う純粋関数を定義する。"""

from __future__ import annotations

from ..config import UP
from ..core.vec import (
    ZERO,
    Vec,
    orth,
    perp,
    v_add,
    v_cross,
    v_lerp,
    v_norm,
    v_scale,
    v_sub,
)


def climb_dirs(nrm: Vec, tan: Vec, ascending: bool) -> tuple:
    """登攀姿勢の (fwd, up): fwd = -n (腹を面へ)、up = 接線の n 直交成分 (降りなら反転、頭はアンカー側)。"""
    t = orth(tan, nrm)
    if not ascending:
        t = v_scale(t, -1.0)
    g = v_sub(
        UP, v_scale(nrm, nrm[2])
    )  # 面内の「真上」成分: 斜めの登攀でも体が傾かない
    up = v_norm(v_add(t, g))
    if up == ZERO:
        up = t if t != ZERO else perp(nrm)
    return v_scale(nrm, -1.0), up


def orient(
    prev: tuple[Vec, Vec, Vec] | None, tangent: Vec, normal: Vec, k: float, dt: float
) -> tuple:
    """(right, fwd, up) を指数平滑で更新。right = fwd x up、up = right x fwd。退化時は前回を維持。"""
    return orient_to(prev, v_norm(v_lerp(UP, normal, k)), tangent, dt)


def orient_to(
    prev: tuple[Vec, Vec, Vec] | None, up_t: Vec, tangent: Vec, dt: float
) -> tuple:
    """目標 up と前方向 (up 成分は除かれる) を与えて平滑更新する。"""
    if up_t == ZERO:
        up_t = prev[2] if prev else UP
    a = 1.0 if prev is None else min(1.0, 8.0 * dt)
    up = up_t if prev is None else v_norm(v_lerp(prev[2], up_t, a))
    if up == ZERO:
        up = up_t
    fwd_t = orth(tangent, up)
    if prev is None:
        fwd = fwd_t if fwd_t != ZERO else perp(up)
    else:
        pf = orth(prev[1], up)
        if pf == ZERO:
            pf = perp(up)
        fwd = pf
        if fwd_t != ZERO:
            f2 = orth(v_lerp(pf, fwd_t, a), up)
            if f2 != ZERO:
                fwd = f2
    right = v_norm(v_cross(fwd, up))
    return right, fwd, v_cross(right, fwd)
