# Fusion360API Python module
"""山頂・出発点の選択と A* 経路探索を定義する。"""

from __future__ import annotations

import heapq
import math
import time
from collections.abc import Callable

from ..config import (
    COS_PROHIBIT,
    ROPE_ENABLED,
    W_AIR,
    W_DOWN,
    W_OVERHANG,
    W_PROHIBIT,
    W_SLOPE,
)
from .vec import Vec, v_dot, v_len, v_norm, v_sub


def pick_summit(verts: list, diag: float) -> int:
    """最高点付近の重心に最も近い頂点を山頂として返す。"""
    zmax = max(v[2] for v in verts)
    top = [i for i, v in enumerate(verts) if v[2] >= zmax - 0.002 * diag]
    cx = sum(verts[i][0] for i in top) / len(top)
    cy = sum(verts[i][1] for i in top) / len(top)
    return min(top, key=lambda i: (verts[i][0] - cx) ** 2 + (verts[i][1] - cy) ** 2)


def connected_component(adj: list, src: int) -> set:
    """src から到達できる頂点集合を返す。"""
    seen = {src}
    stack = [src]
    while stack:
        u = stack.pop()
        for v in adj[u]:
            if v not in seen:
                seen.add(v)
                stack.append(v)
    return seen


def pick_starts(verts: list, normals: list, eye: Vec, comp: set, k: int = 5) -> list:
    """summit と同じ連結成分内の、下位 10% 高さの頂点から視点側を向くものを k 個。"""
    if not comp:
        return []
    zs = [verts[i][2] for i in comp]
    zmin, zmax = min(zs), max(zs)
    xs = [verts[i][0] for i in comp]
    ys = [verts[i][1] for i in comp]
    cdiag = math.sqrt(
        (max(xs) - min(xs)) ** 2 + (max(ys) - min(ys)) ** 2 + (zmax - zmin) ** 2
    )
    low = [i for i in comp if verts[i][2] <= zmin + 0.1 * (zmax - zmin)]
    cand = [i for i in low if normals[i][2] >= COS_PROHIBIT]
    if not cand:  # 底面しか無い等: 法線 z が大きいもの (縁) を採用
        low.sort(key=lambda i: -normals[i][2])
        cand = low[: max(10, len(low) // 4)]

    def score(i: int) -> tuple:
        """目の方向を向く法線ほど小さく、同点なら低い頂点を優先するソートキー。"""
        d = v_norm(v_sub(eye, verts[i]))
        return (-v_dot(normals[i], d), verts[i][2])

    cand.sort(key=score)
    sep = 0.1 * cdiag
    picked: list = []
    for i in cand:
        if all(v_len(v_sub(verts[i], verts[j])) >= sep for j in picked):
            picked.append(i)
            if len(picked) >= k:
                return picked
    for i in cand:  # 間隔条件で足りなければ残りで埋める
        if i not in picked:
            picked.append(i)
            if len(picked) >= k:
                break
    return picked


# ---------------------------------------------------------------------------
# 6. A*
# ---------------------------------------------------------------------------


def edge_cost(verts: list, normals: list, u: int, v: int) -> float:
    """辺 u-v の移動コスト (斜面・下り・オーバーハング罰込み) を返す。"""
    pu, pv = verts[u], verts[v]
    d = v_sub(pv, pu)
    length = v_len(d)
    if length < 1e-12:
        return 0.0
    nzu, nzv = normals[u][2], normals[v][2]
    nz = max(-1.0, min(1.0, 0.5 * (nzu + nzv)))
    s = math.acos(nz) / (math.pi / 2)
    down = max(0.0, -d[2]) / length
    p = 1.0 if (nzu < COS_PROHIBIT or nzv < COS_PROHIBIT) else 0.0
    wp = W_OVERHANG if ROPE_ENABLED else W_PROHIBIT
    return length * (1.0 + W_SLOPE * s + W_DOWN * down + wp * p)


def astar(
    verts: list,
    normals: list,
    adj: list,
    s: int,
    g: int,
    timeout: float,
    tick: Callable[[], None] | None = None,
    *,
    air: set | None = None,
) -> list | None:
    """頂点 index 列を返す。到達不能/タイムアウトは None。air の辺は距離 * W_AIR のコスト。"""
    t0 = time.perf_counter()
    goal = verts[g]

    def h(i: int) -> float:
        """頂点 i からゴールまでの直線距離 (ヒューリスティック)。"""
        return v_len(v_sub(verts[i], goal))

    gs = {s: 0.0}
    prev: dict = {}
    closed: set = set()
    heap = [(h(s), s)]
    pops = 0
    while heap:
        _, u = heapq.heappop(heap)
        if u in closed:
            continue
        closed.add(u)
        pops += 1
        if tick is not None and pops % 2000 == 0:
            tick()
        if time.perf_counter() - t0 >= timeout:
            return None
        if u == g:
            path = [u]
            while u in prev:
                u = prev[u]
                path.append(u)
            path.reverse()
            return path
        gu = gs[u]
        for v in adj[u]:
            if v in closed:
                continue
            if air is not None and (u, v) in air:
                c = gu + v_len(v_sub(verts[v], verts[u])) * W_AIR
            else:
                c = gu + edge_cost(verts, normals, u, v)
            if c < gs.get(v, float("inf")):
                gs[v] = c
                prev[v] = u
                heapq.heappush(heap, (c + h(v), v))
    return None
