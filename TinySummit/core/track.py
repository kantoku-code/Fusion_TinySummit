# Fusion360API Python module
"""経路の後処理、弧長テーブル付き Track、ロープ区間検出を定義する。"""

from __future__ import annotations

import bisect
import math

from ..config import (
    ROPE_ENTER_DEG,
    ROPE_EXIT_DEG,
    ROPE_MERGE_GAP_H,
    ROPE_MIN_LEN_H,
    UP,
)
from .vec import Vec, v_add, v_cross, v_dot, v_len, v_lerp, v_norm, v_scale, v_sub


def path_length(pts: list) -> float:
    """折れ線の全長を返す。"""
    return sum(v_len(v_sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1))


def resample(pts: list, step: float) -> list:
    """折れ線を弧長 step 間隔で再サンプル (始点・終点は保持)。"""
    if len(pts) < 2 or step <= 0:
        return list(pts)
    out = [pts[0]]
    carry = step  # 次のサンプルまでの残り距離
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        seg = v_len(v_sub(b, a))
        pos = 0.0
        while seg - pos >= carry and seg > 1e-12:
            pos += carry
            out.append(v_lerp(a, b, pos / seg))
            carry = step
        carry -= seg - pos
    if v_len(v_sub(out[-1], pts[-1])) > 1e-9:
        if len(out) > 1 and v_len(v_sub(out[-1], pts[-1])) < 0.5 * step:
            out[-1] = pts[-1]
        else:
            out.append(pts[-1])
    return out


def laplacian_smooth(pts: list, iters: int = 2, w: float = 0.5) -> list:
    """端点を固定したラプラシアン平滑化を行う。"""
    cur = list(pts)
    for _ in range(iters):
        nxt = [cur[0]]
        for i in range(1, len(cur) - 1):
            mid = v_scale(v_add(cur[i - 1], cur[i + 1]), 0.5)
            nxt.append(v_lerp(cur[i], mid, w))
        if len(cur) > 1:
            nxt.append(cur[-1])
        cur = nxt
    return cur


def closest_on_tri(p: Vec, a: Vec, b: Vec, c: Vec) -> Vec:
    """三角形 abc 上の p の最近点 (Voronoi 領域法)。"""
    ab, ac, ap = v_sub(b, a), v_sub(c, a), v_sub(p, a)
    d1, d2 = v_dot(ab, ap), v_dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return a
    bp = v_sub(p, b)
    d3, d4 = v_dot(ab, bp), v_dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return b
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        return v_add(a, v_scale(ab, d1 / (d1 - d3)))
    cp = v_sub(p, c)
    d5, d6 = v_dot(ab, cp), v_dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return c
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        return v_add(a, v_scale(ac, d2 / (d2 - d6)))
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return v_add(b, v_scale(v_sub(c, b), w))
    denom = 1.0 / (va + vb + vc)
    return v_add(a, v_add(v_scale(ab, vb * denom), v_scale(ac, vc * denom)))


def tri_normal(verts: list, tri: tuple) -> Vec:
    """三角形の単位法線を返す。"""
    i, j, k = tri
    return v_norm(v_cross(v_sub(verts[j], verts[i]), v_sub(verts[k], verts[i])))


def reproject(
    pts: list, vidx_path: list, verts: list, tris: list, vtris: list
) -> tuple:
    """pts を表面へ再投影。各点の最寄り生経路頂点の 1-ring 三角形のみ探索。

    戻り値: (表面上の点列, 各点の三角形法線)。
    """
    raw = [verts[i] for i in vidx_path]
    out_p, out_n = [], []
    for p in pts:
        best = min(range(len(raw)), key=lambda r: v_len(v_sub(raw[r], p)))
        v0 = vidx_path[best]
        cand: set = set(vtris[v0])
        for t in list(cand):
            for vi in tris[t]:
                cand.update(vtris[vi])
        bp, bn, bd = p, UP, float("inf")
        for t in cand:
            tri = tris[t]
            q = closest_on_tri(p, verts[tri[0]], verts[tri[1]], verts[tri[2]])
            d = v_len(v_sub(q, p))
            if d < bd:
                bp, bn, bd = q, tri_normal(verts, tri), d
        out_p.append(bp)
        out_n.append(bn)
    return out_p, out_n


class Track:
    """弧長テーブル付き経路。positions は法線方向に 0.04*H オフセットして返す。"""

    def __init__(self, pts: list, normals: list, H: float) -> None:
        """点列・法線と弧長テーブルを初期化する。"""
        self.pts = pts
        self.normals = normals
        self.offset = 0.04 * H
        self.s = [0.0]
        for i in range(len(pts) - 1):
            self.s.append(self.s[-1] + v_len(v_sub(pts[i + 1], pts[i])))
        self.length = self.s[-1]

    def sample(self, s: float) -> tuple:
        """(pos, tangent, normal, slope_k)。slope_k は 0 (水平)..1 (垂直以上)。"""
        n = len(self.pts)
        s = max(0.0, min(self.length, s))
        i = min(max(bisect.bisect_right(self.s, s) - 1, 0), max(n - 2, 0))
        j = min(i + 1, n - 1)
        seg = self.s[j] - self.s[i]
        f = (s - self.s[i]) / seg if seg > 1e-12 else 0.0
        pos = v_lerp(self.pts[i], self.pts[j], f)
        nrm = v_norm(v_lerp(self.normals[i], self.normals[j], f))
        if nrm == (0.0, 0.0, 0.0):
            nrm = UP
        tan = v_norm(v_sub(self.pts[j], self.pts[i]))
        k = math.acos(max(-1.0, min(1.0, nrm[2]))) / (math.pi / 2)
        return v_add(pos, v_scale(nrm, self.offset)), tan, nrm, max(0.0, min(1.0, k))


# ---------------------------------------------------------------------------
# 7b. Rope sections / schedule (pure)
# ---------------------------------------------------------------------------


def rope_sections(track: Track, H: float) -> list:
    """[(s0, s1, ascending)] 弧長区間。斜面角のヒステリシスで検出し、近い区間は結合、短い区間は捨てる。

    ascending: s0 側より s1 側が高い (アンカーは高い側の端)。
    """
    raw: list = []
    inside = False
    start = 0.0
    for i, n in enumerate(track.normals):
        ang = math.degrees(math.acos(max(-1.0, min(1.0, n[2]))))
        if not inside and ang >= ROPE_ENTER_DEG:
            inside, start = True, track.s[i]
        elif inside and ang < ROPE_EXIT_DEG:
            raw.append([start, track.s[i]])
            inside = False
    if inside:
        raw.append([start, track.length])
    merged: list = []
    for s0, s1 in raw:
        if merged and s0 - merged[-1][1] < ROPE_MERGE_GAP_H * H:
            merged[-1][1] = s1
        else:
            merged.append([s0, s1])
    out = []
    for s0, s1 in merged:
        if s1 - s0 >= ROPE_MIN_LEN_H * H:
            out.append((s0, s1, track.sample(s1)[0][2] >= track.sample(s0)[0][2]))
    return out


def is_air(section: tuple) -> bool:
    """ロープ区間がボディ間の空中区間 (4 番目の要素が真) か判定する。"""
    return len(section) > 3 and bool(section[3])


def rope_polyline(track: Track, sa: float, sb: float, H: float) -> list:
    """経路沿いに表面から 0.08H 外側へ浮かせた点列 (弦で模型を貫かない)。"""
    d = abs(sb - sa)
    if d < 1e-6:
        return []
    n = max(2, int(math.ceil(d / (H / 3.0))) + 1)
    out = []
    for i in range(n):
        pos, _, nrm, _ = track.sample(sa + (sb - sa) * i / (n - 1))
        out.append(v_add(pos, v_scale(nrm, 0.08 * H - track.offset)))
    return out
