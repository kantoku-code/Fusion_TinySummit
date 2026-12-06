# Fusion360API Python module
"""メッシュ (頂点・三角形) の併合・隣接・縫合を行う純粋関数を定義する。"""

from __future__ import annotations

import math

from ..config import UP
from .matrix import m_apply
from .vec import Tri, Vec, v_cross, v_dot, v_len, v_norm, v_sub

Chunk = tuple[list[Vec], list[Tri]]


def _weld(chunks: list[Chunk], tol: float) -> tuple[list[Vec], list[Tri], list[int]]:
    """chunks の重複頂点を併合し、頂点ごとの所有チャンク番号 (複数由来は -1) も返す。"""
    inv = 1.0 / tol
    tol2 = tol * tol
    grid: dict = {}
    verts: list[Vec] = []
    tris: list[Tri] = []
    owner: list[int] = []
    floor = math.floor
    for ci, (cv, ct) in enumerate(chunks):
        remap = []
        for p in cv:
            kx, ky, kz = floor(p[0] * inv), floor(p[1] * inv), floor(p[2] * inv)
            found = -1
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for j in grid.get((kx + dx, ky + dy, kz + dz), ()):
                            q = verts[j]
                            d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
                            if d[0] * d[0] + d[1] * d[1] + d[2] * d[2] <= tol2:
                                found = j
                                break
                        if found >= 0:
                            break
                    if found >= 0:
                        break
                if found >= 0:
                    break
            if found < 0:
                found = len(verts)
                verts.append(p)
                owner.append(ci)
                grid.setdefault((kx, ky, kz), []).append(found)
            elif owner[found] != ci:
                owner[found] = -1
            remap.append(found)
        for a, b, c in ct:
            i, j, k = remap[a], remap[b], remap[c]
            if i == j or j == k or i == k:
                continue
            n = v_cross(v_sub(verts[j], verts[i]), v_sub(verts[k], verts[i]))
            if v_len(n) < 1e-14:
                continue
            tris.append((i, j, k))
    return verts, tris, owner


def merge_mesh(chunks: list[Chunk], tol: float) -> tuple[list[Vec], list[Tri]]:
    """chunks=[(verts[(x,y,z)], tris[(i,j,k)]), ...] を重複頂点を併合して連結する。

    空間ハッシュ (27 近傍) で tol 以内の頂点を同一視し、退化三角形は捨てる。
    """
    verts, tris, _ = _weld(chunks, tol)
    return verts, tris


def merge_bodies(
    meshes: list[Chunk], tol: float
) -> tuple[list[Vec], list[Tri], list[int]]:
    """複数ボディのメッシュを併合し、頂点の所有ボディ番号 (複数由来は -1) も返す。"""
    return _weld(meshes, tol)


def vertex_normals(verts: list[Vec], tris: list[Tri]) -> list[Vec]:
    """面積重み付き頂点法線 (外積の長さ = 2*面積 をそのまま重みにする)。"""
    acc = [[0.0, 0.0, 0.0] for _ in verts]
    for i, j, k in tris:
        n = v_cross(v_sub(verts[j], verts[i]), v_sub(verts[k], verts[i]))
        for idx in (i, j, k):
            a = acc[idx]
            a[0] += n[0]
            a[1] += n[1]
            a[2] += n[2]
    out = []
    for a in acc:
        n = v_norm((a[0], a[1], a[2]))
        out.append(n if n != (0.0, 0.0, 0.0) else UP)
    return out


def build_adjacency(n: int, tris: list[Tri]) -> list[list[int]]:
    """頂点ごとの隣接頂点 (昇順リスト) を作る。"""
    sets = [set() for _ in range(n)]
    for i, j, k in tris:
        sets[i].update((j, k))
        sets[j].update((i, k))
        sets[k].update((i, j))
    return [sorted(s) for s in sets]


def vertex_tris(n: int, tris: list[Tri]) -> list[list[int]]:
    """頂点ごとの所属三角形番号を作る。"""
    out = [[] for _ in range(n)]
    for t, (i, j, k) in enumerate(tris):
        out[i].append(t)
        out[j].append(t)
        out[k].append(t)
    return out


def stitch_boundaries(
    verts: list[Vec], tris: list[Tri], adj: list[list[int]], radius: float
) -> int:
    """境界辺 (1 三角形のみが使う辺) の頂点同士を radius 以内なら adj に連結する。

    T-junction 等で面間が切れたグラフを繋ぐ。三角形は追加しない。追加リンク数を返す。
    """
    count: dict = {}
    for i, j, k in tris:
        for a, b in ((i, j), (j, k), (k, i)):
            e = (a, b) if a < b else (b, a)
            count[e] = count.get(e, 0) + 1
    bverts = sorted({v for e, c in count.items() if c == 1 for v in e})
    if radius <= 0 or not bverts:
        return 0
    inv = 1.0 / radius
    r2 = radius * radius
    grid: dict = {}
    for v in bverts:
        p = verts[v]
        grid.setdefault(
            (math.floor(p[0] * inv), math.floor(p[1] * inv), math.floor(p[2] * inv)),
            [],
        ).append(v)
    added = 0
    for v in bverts:
        p = verts[v]
        kx, ky, kz = (
            math.floor(p[0] * inv),
            math.floor(p[1] * inv),
            math.floor(p[2] * inv),
        )
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for w in grid.get((kx + dx, ky + dy, kz + dz), ()):
                        if w <= v or w in adj[v]:
                            continue
                        q = verts[w]
                        if (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (
                            q[2] - p[2]
                        ) ** 2 <= r2:
                            adj[v].append(w)
                            adj[w].append(v)
                            added += 1
    return added


def stitch_bodies(
    verts: list[Vec], adj: list[list[int]], owner: list[int], radius: float
) -> int:
    """異なるボディ由来の頂点同士を radius 以内なら adj に連結し、追加リンク数を返す。"""
    if radius <= 0:
        return 0
    inv = 1.0 / radius
    r2 = radius * radius
    grid: dict = {}
    cand = [v for v in range(len(verts)) if owner[v] >= 0]
    for v in cand:
        p = verts[v]
        grid.setdefault(
            (math.floor(p[0] * inv), math.floor(p[1] * inv), math.floor(p[2] * inv)),
            [],
        ).append(v)
    added = 0
    for v in cand:
        p = verts[v]
        kx, ky, kz = (
            math.floor(p[0] * inv),
            math.floor(p[1] * inv),
            math.floor(p[2] * inv),
        )
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for w in grid.get((kx + dx, ky + dy, kz + dz), ()):
                        if w <= v or owner[w] == owner[v] or w in adj[v]:
                            continue
                        q = verts[w]
                        if (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (
                            q[2] - p[2]
                        ) ** 2 <= r2:
                            adj[v].append(w)
                            adj[w].append(v)
                            added += 1
    return added


def edge_stats(verts: list[Vec], tris: list[Tri]) -> tuple[float, float]:
    """(最大辺長, 平均辺長) を重複なしの辺で集計する。"""
    edges = set()
    for i, j, k in tris:
        edges.add((i, j) if i < j else (j, i))
        edges.add((j, k) if j < k else (k, j))
        edges.add((i, k) if i < k else (k, i))
    if not edges:
        return 0.0, 0.0
    ls = [v_len(v_sub(verts[a], verts[b])) for a, b in edges]
    return max(ls), sum(ls) / len(ls)


def orient_outward(verts: list[Vec], tris: list[Tri]) -> list[Tri]:
    """符号付き体積が負なら全三角形の向きを反転する。"""
    vol = 0.0
    for i, j, k in tris:
        vol += v_dot(verts[i], v_cross(verts[j], verts[k]))
    return [(i, k, j) for i, j, k in tris] if vol < 0 else tris


def choose_assembly_transform(
    verts: list[Vec], bb_lo: Vec, bb_hi: Vec, m16: list[float] | None
) -> tuple[list[Vec], str]:
    """メッシュ bbox 中心が body bbox 中心とずれていれば occurrence 変換を適用する。

    戻り値: (verts, branch) branch は実行した分岐名。
    """
    if not verts:
        return verts, "empty"
    bc = (
        (bb_lo[0] + bb_hi[0]) / 2,
        (bb_lo[1] + bb_hi[1]) / 2,
        (bb_lo[2] + bb_hi[2]) / 2,
    )
    diag = v_len(v_sub(bb_hi, bb_lo))
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    mc = tuple((lo[i] + hi[i]) / 2 for i in range(3))
    if v_len(v_sub(mc, bc)) <= 0.01 * diag:
        return verts, "none (mesh matches body bbox)"
    if m16 is None:
        return verts, "mismatch but no assemblyContext (unchanged)"
    m = list(m16)
    moved = [m_apply(m, v) for v in verts]
    lo = [min(v[i] for v in moved) for i in range(3)]
    hi = [max(v[i] for v in moved) for i in range(3)]
    mc2 = tuple((lo[i] + hi[i]) / 2 for i in range(3))
    if v_len(v_sub(mc2, bc)) < v_len(v_sub(mc, bc)):
        return moved, "applied assemblyContext.transform2"
    return verts, "transform2 did not improve (unchanged)"
