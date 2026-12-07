# Fusion360API Python module
"""ボディ間 (連結成分間) の空中リンク生成と、空中ロープ区間の処理を定義する。"""

from __future__ import annotations

import math
from collections.abc import Callable

from ..config import (
    AIR_MIN_GAP_H,
    AIR_SAG_RATIO,
    COS_PROHIBIT,
    ROPE_MIN_LEN_H,
    UP,
)
from .track import Track, laplacian_smooth, reproject, resample
from .vec import Tri, Vec, v_len, v_lerp, v_scale, v_sub


def components(adj: list) -> list[list[int]]:
    """隣接リストの連結成分 (頂点 index 列) を返す。"""
    seen = [False] * len(adj)
    out: list[list[int]] = []
    for s in range(len(adj)):
        if seen[s]:
            continue
        seen[s] = True
        comp = [s]
        stack = [s]
        while stack:
            u = stack.pop()
            for v in adj[u]:
                if not seen[v]:
                    seen[v] = True
                    comp.append(v)
                    stack.append(v)
        out.append(comp)
    return out


def _nearest(idx: list[int], verts: list, p: Vec) -> int:
    """idx のうち p に最も近い頂点 index を返す。"""
    px, py, pz = p
    best, bd = idx[0], float("inf")
    for i in idx:
        v = verts[i]
        d = (v[0] - px) ** 2 + (v[1] - py) ** 2 + (v[2] - pz) ** 2
        if d < bd:
            best, bd = i, d
    return best


def _centroid(idx: list[int], verts: list) -> Vec:
    """頂点集合の重心を返す。"""
    n = len(idx)
    return (
        sum(verts[i][0] for i in idx) / n,
        sum(verts[i][1] for i in idx) / n,
        sum(verts[i][2] for i in idx) / n,
    )


def _alternate(a: int, A: list[int], B: list[int], verts: list) -> tuple[int, int]:
    """a から交互最近傍射影で (a, b) を収束させる (最大 8 回)。"""
    b = _nearest(B, verts, verts[a])
    for _ in range(8):
        a2 = _nearest(A, verts, verts[b])
        if a2 == a:
            break
        a = a2
        b = _nearest(B, verts, verts[a])
    return a, b


def nearest_pair(
    A_idx: list[int], B_idx: list[int], verts: list
) -> tuple[int, int, float]:
    """2 頂点集合間の近似最近傍ペア (a, b, 距離) を交互射影で求める。"""
    a0 = _nearest(A_idx, verts, _centroid(B_idx, verts))
    b0 = _nearest(B_idx, verts, _centroid(A_idx, verts))
    a1, b1 = _alternate(a0, A_idx, B_idx, verts)
    b2, a2 = _alternate(b0, B_idx, A_idx, verts)
    d1 = v_len(v_sub(verts[a1], verts[b1]))
    d2 = v_len(v_sub(verts[a2], verts[b2]))
    return (a1, b1, d1) if d1 <= d2 else (a2, b2, d2)


def air_links(
    verts: list,
    normals: list,
    tris: list,
    adj: list,
    tick: Callable[[], None] | None = None,
    blocked: Callable[[Vec, Vec], bool] | None = None,
) -> set[tuple[int, int]]:
    """連結成分ごとの最近傍ペアを空中リンクとして adj へ追加し、双方向の辺集合を返す。

    blocked(p, q) が True (線分がメッシュを貫く) のリンクは保留する。
    保留リンクは、全ペア処理後に距離の短い順で、両端の成分がまだ
    つながっていない場合だけ採用する (成分の孤立を防ぐ)。
    """
    comps = [c for c in components(adj) if len(c) >= 3]
    cands = []
    for c in comps:
        good = [i for i in c if normals[i][2] >= COS_PROHIBIT]
        cands.append(good or c)
    accepted: list[tuple[int, int, int, int]] = []
    held: list[tuple[float, int, int, int, int]] = []
    for x in range(len(comps)):
        for y in range(x + 1, len(comps)):
            if tick is not None:
                tick()
            a, b, d = nearest_pair(cands[x], cands[y], verts)
            if blocked is not None and blocked(verts[a], verts[b]):
                held.append((d, x, y, a, b))
            else:
                accepted.append((x, y, a, b))
    parent = list(range(len(comps)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for x, y, _, _ in accepted:
        parent[find(x)] = find(y)
    held.sort(key=lambda h: h[0])
    for _, x, y, a, b in held:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry
            accepted.append((x, y, a, b))
    links: set[tuple[int, int]] = set()
    for _, _, a, b in accepted:
        adj[a].append(b)
        adj[b].append(a)
        links.add((a, b))
        links.add((b, a))
    return links


def sag_curve(a: Vec, b: Vec, H: float) -> list[Vec]:
    """a から b へたるむ放物線ロープの内部点列 (両端を除く) を返す。"""
    span = v_len(v_sub(b, a))
    n = max(2, math.ceil(span / (H / 3.0)))
    out = []
    for i in range(1, n):
        t = i / n
        sag = AIR_SAG_RATIO * span * 4.0 * t * (1.0 - t)
        out.append(v_sub(v_lerp(a, b, t), v_scale(UP, sag)))
    return out


def split_path(
    path: list[int], air: set, verts: list, min_gap: float
) -> list[list[int]]:
    """経路を min_gap 以上の空中辺で分割した頂点列のリストを返す。"""
    chunks: list[list[int]] = [[path[0]]]
    for i in range(len(path) - 1):
        u, v = path[i], path[i + 1]
        if (u, v) in air and v_len(v_sub(verts[v], verts[u])) >= min_gap:
            chunks.append([v])
        else:
            chunks[-1].append(v)
    return chunks


def _chunk_points(
    chunk: list[int], verts: list, tris: list, vtris: list, normals: list, H: float
) -> tuple[list[Vec], list[Vec]]:
    """1 チャンクの経路を再サンプル・平滑化・表面再投影した点列と法線を返す。"""
    if len(chunk) < 2:
        return [verts[chunk[0]]], [normals[chunk[0]]]
    pts = resample([verts[i] for i in chunk], H / 3.0)
    pts = laplacian_smooth(pts, 2, 0.5)
    return reproject(pts, chunk, verts, tris, vtris)


def build_track_points(
    path: list[int],
    air: set,
    verts: list,
    tris: list[Tri],
    vtris: list,
    normals: list,
    H: float,
) -> tuple[list[Vec], list[Vec], list[tuple[int, int]]]:
    """経路から軌道点列・法線・空中区間の点 index スパンを作る。"""
    pts: list[Vec] = []
    pn: list[Vec] = []
    spans: list[tuple[int, int]] = []
    for chunk in split_path(path, air, verts, AIR_MIN_GAP_H * H):
        cp, cn = _chunk_points(chunk, verts, tris, vtris, normals, H)
        if pts:
            sag = sag_curve(pts[-1], cp[0], H)
            i0 = len(pts) - 1
            pts.extend(sag)
            pn.extend([UP] * len(sag))
            spans.append((i0, len(pts)))
        pts.extend(cp)
        pn.extend(cn)
    return pts, pn, spans


def _asc(track: Track, s0: float, s1: float) -> bool:
    """s1 側が s0 側以上に高いか判定する。"""
    return track.sample(s1)[0][2] >= track.sample(s0)[0][2]


def merge_air_sections(track: Track, steep: list, spans: list, H: float) -> list:
    """急斜面ロープ区間から空中区間との重なりを除き、空中区間と合わせて s0 順で返す。"""
    air = sorted((track.s[i0], track.s[i1]) for i0, i1 in spans)
    out: list = [(a0, a1, _asc(track, a0, a1), True) for a0, a1 in air]
    min_len = ROPE_MIN_LEN_H * H
    for sec in steep:
        pieces = [(sec[0], sec[1])]
        for a0, a1 in air:
            nxt = []
            for p0, p1 in pieces:
                if a1 <= p0 or a0 >= p1:
                    nxt.append((p0, p1))
                    continue
                if a0 > p0:
                    nxt.append((p0, a0))
                if a1 < p1:
                    nxt.append((a1, p1))
            pieces = nxt
        for p0, p1 in pieces:
            if (p0, p1) == (sec[0], sec[1]):
                out.append(sec)
            elif p1 - p0 >= min_len:
                out.append((p0, p1, _asc(track, p0, p1)))
    out.sort(key=lambda s: s[0])
    return out
