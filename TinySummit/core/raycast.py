# Fusion360API Python module
"""三角形メッシュに対する線分の交差判定 (一様グリッド + DDA) を定義する。"""

from __future__ import annotations

import math
from collections.abc import Callable

from .vec import Tri, Vec

_TICK_EVERY = 2000  # グリッド構築でこの三角形数ごとに tick を呼ぶ


class TriGrid:
    """三角形を AABB で一様グリッドへ登録し、線分との最初の交差を求める。"""

    def __init__(
        self,
        verts: list[Vec],
        tris: list[Tri],
        cell: float,
        tick: Callable[[], None] | None = None,
    ) -> None:
        """三角形を AABB で一様グリッドのセルへ登録する。"""
        self.verts = verts
        self.tris = tris
        self.cell = cell if cell > 0.0 else 1.0
        self.inv = 1.0 / self.cell
        self.cells: dict[tuple[int, int, int], list[int]] = {}
        inv = self.inv
        floor = math.floor
        cells = self.cells
        for t, (i, j, k) in enumerate(tris):
            if tick is not None and t % _TICK_EVERY == 0:
                tick()
            a, b, c = verts[i], verts[j], verts[k]
            x0 = floor(min(a[0], b[0], c[0]) * inv)
            x1 = floor(max(a[0], b[0], c[0]) * inv)
            y0 = floor(min(a[1], b[1], c[1]) * inv)
            y1 = floor(max(a[1], b[1], c[1]) * inv)
            z0 = floor(min(a[2], b[2], c[2]) * inv)
            z1 = floor(max(a[2], b[2], c[2]) * inv)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    for z in range(z0, z1 + 1):
                        cells.setdefault((x, y, z), []).append(t)

    def _hit_tri(self, t: int, a: Vec, d: Vec) -> float | None:
        """線分 a + s*d (s∈[0,1]) と三角形 t の交差パラメータ s (両面, Möller–Trumbore)。"""
        i, j, k = self.tris[t]
        v0, v1, v2 = self.verts[i], self.verts[j], self.verts[k]
        e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
        e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
        p = (
            d[1] * e2[2] - d[2] * e2[1],
            d[2] * e2[0] - d[0] * e2[2],
            d[0] * e2[1] - d[1] * e2[0],
        )
        det = e1[0] * p[0] + e1[1] * p[1] + e1[2] * p[2]
        if abs(det) < 1e-30:
            return None
        inv_det = 1.0 / det
        s = (a[0] - v0[0], a[1] - v0[1], a[2] - v0[2])
        u = (s[0] * p[0] + s[1] * p[1] + s[2] * p[2]) * inv_det
        if u < 0.0 or u > 1.0:
            return None
        q = (
            s[1] * e1[2] - s[2] * e1[1],
            s[2] * e1[0] - s[0] * e1[2],
            s[0] * e1[1] - s[1] * e1[0],
        )
        v = (d[0] * q[0] + d[1] * q[1] + d[2] * q[2]) * inv_det
        if v < 0.0 or u + v > 1.0:
            return None
        return (e2[0] * q[0] + e2[1] * q[1] + e2[2] * q[2]) * inv_det

    def first_hit(self, a: Vec, b: Vec, t_min: float = 0.0) -> float | None:
        """線分 a→b の最初の交差の割合 t∈(t_min, 1] を返す。無ければ None。"""
        d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        cs, inv = self.cell, self.inv
        cur = [math.floor(a[q] * inv) for q in range(3)]
        step = [0, 0, 0]
        tmax = [math.inf, math.inf, math.inf]
        tdel = [math.inf, math.inf, math.inf]
        for q in range(3):
            if d[q] > 0.0:
                step[q] = 1
                tmax[q] = ((cur[q] + 1) * cs - a[q]) / d[q]
                tdel[q] = cs / d[q]
            elif d[q] < 0.0:
                step[q] = -1
                tmax[q] = (cur[q] * cs - a[q]) / d[q]
                tdel[q] = -cs / d[q]
        best: float | None = None
        seen: set[int] = set()
        cells = self.cells
        for _ in range(100_000):  # 安全上限
            for t in cells.get((cur[0], cur[1], cur[2]), ()):
                if t in seen:
                    continue
                seen.add(t)
                s = self._hit_tri(t, a, d)
                if s is not None and t_min < s <= 1.0 and (best is None or s < best):
                    best = s
            exit_t = min(tmax)
            if best is not None and best <= exit_t:
                return best
            if exit_t > 1.0:
                break
            q = tmax.index(exit_t)
            cur[q] += step[q]
            tmax[q] += tdel[q]
        return best
