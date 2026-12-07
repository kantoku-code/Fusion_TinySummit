# Fusion360API Python module
"""core.mesh のテスト。"""

from __future__ import annotations

import unittest

import _support
from TinySummit.core import mesh
from TinySummit.core.matrix import m_trans
from TinySummit.core.vec import Tri, Vec, v_cross, v_len, v_sub

_ = _support


def _component(adj: list, start: int) -> set[int]:
    """adj をたどって start と連結な頂点の集合を返す。"""
    seen = {start}
    stack = [start]
    while stack:
        v = stack.pop()
        for w in adj[v]:
            if w not in seen:
                seen.add(w)
                stack.append(w)
    return seen


def _quad_grid(
    x: float, n: int, flip: bool = False, off: float = 0.0
) -> tuple[list[Vec], list[Tri]]:
    """x 平面上の (y,z) 0..1 の n 分割グリッド。"""
    verts = [
        (
            x,
            (j + off) / n if 0 < j < n else j / n,
            (k + off) / n if 0 < k < n else k / n,
        )
        for j in range(n + 1)
        for k in range(n + 1)
    ]
    tris = []
    for j in range(n):
        for k in range(n):
            a = j * (n + 1) + k
            b = (j + 1) * (n + 1) + k
            c = (j + 1) * (n + 1) + k + 1
            d = j * (n + 1) + k + 1
            tris += [(a, c, b), (a, d, c)] if flip else [(a, b, c), (a, c, d)]
    return verts, tris


class MergeTest(unittest.TestCase):
    """merge_mesh の頂点溶接と法線を検証する。"""

    def test_merge_counts_and_normals(self) -> None:
        chunks = _support.synthetic_mountain()
        raw = sum(len(c[0]) for c in chunks)
        self.assertEqual(raw, 64 * 2 + 16 * 4)
        verts, tris = mesh.merge_mesh(chunks, 1e-6)
        self.assertEqual(len(verts), 128)
        for i, j, k in tris:
            self.assertEqual(len({i, j, k}), 3)
            self.assertGreater(
                v_len(v_cross(v_sub(verts[j], verts[i]), v_sub(verts[k], verts[i]))),
                1e-9,
            )
        for n in mesh.vertex_normals(verts, tris):
            self.assertAlmostEqual(v_len(n), 1.0, places=9)
        max_e, mean_e = mesh.edge_stats(verts, tris)
        self.assertGreaterEqual(max_e, mean_e)
        self.assertGreater(mean_e, 0)
        self.assertEqual(mesh.edge_stats([], []), (0.0, 0.0))

    def test_adjacency_and_vertex_tris(self) -> None:
        verts, tris = mesh.merge_mesh(_support.synthetic_mountain(), 1e-6)
        adj = mesh.build_adjacency(len(verts), tris)
        self.assertEqual(len(_component(adj, 0)), len(verts))
        vt = mesh.vertex_tris(len(verts), tris)
        self.assertEqual(sum(len(x) for x in vt), 3 * len(tris))
        self.assertEqual(adj[0], sorted(adj[0]))

    def test_stitch_boundaries_t_junction(self) -> None:
        gv = [
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0),
            (1.02, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.0, 0.0), (1.02, 1.0, 0.0),
            (1.02, 0.5, 0.0),
        ]  # fmt: skip
        gt = [(0, 1, 2), (0, 2, 3), (4, 5, 8), (5, 6, 8), (6, 7, 8), (4, 8, 7)]
        adj = mesh.build_adjacency(len(gv), gt)
        self.assertNotIn(5, _component(adj, 0))
        self.assertGreater(mesh.stitch_boundaries(gv, gt, adj, 0.1), 0)
        self.assertIn(5, _component(adj, 0))
        self.assertEqual(mesh.stitch_boundaries(gv, gt, adj, 0.0), 0)

    def test_orient_outward(self) -> None:
        verts, tris = mesh.merge_mesh(_support.synthetic_mountain(), 1e-6)
        flipped = [(i, k, j) for i, j, k in tris]
        self.assertEqual(mesh.orient_outward(verts, flipped), tris)
        self.assertEqual(mesh.orient_outward(verts, tris), tris)


class BodiesTest(unittest.TestCase):
    """merge_bodies の複数ボディ結合と連結性を検証する。"""

    def test_single_body_equals_merge_mesh(self) -> None:
        chunks = _support.synthetic_mountain()
        v1, t1 = mesh.merge_mesh(chunks, 1e-6)
        verts_all, tris_all = _join(chunks)
        v3, t3, owner = mesh.merge_bodies([(verts_all, tris_all)], 1e-6)
        self.assertEqual(v3, v1)
        self.assertEqual(t3, t1)
        self.assertTrue(all(o == 0 for o in owner))

    def test_welded_bodies_connected(self) -> None:
        # 2 つの箱の共有面を同じ頂点で作る (box A: x 0..1, box B: x 1..2)
        qa = _quad_grid(0.0, 1)
        qs = _quad_grid(1.0, 1)
        qb = _quad_grid(2.0, 1)

        def wall(x0: float, x1: float) -> tuple[list[Vec], list[Tri]]:
            """y=0 平面上の x0..x1 の壁 (四角形 1 枚) を返す。"""
            vs = [(x0, 0.0, 0.0), (x1, 0.0, 0.0), (x0, 0.0, 1.0), (x1, 0.0, 1.0)]
            return vs, [(0, 1, 3), (0, 3, 2)]

        body_a = _join([qa, qs, wall(0.0, 1.0)])
        body_b = _join([qs, qb, wall(1.0, 2.0)])
        v, t, owner = mesh.merge_bodies([body_a, body_b], 1e-6)
        adj = mesh.build_adjacency(len(v), t)
        self.assertEqual(len(_component(adj, 0)), len(v))
        shared = [i for i, p in enumerate(v) if p[0] == 1.0]
        self.assertTrue(shared)
        self.assertTrue(all(owner[i] == -1 for i in shared))
        self.assertEqual(mesh.stitch_bodies(v, adj, owner, 0.1), 0)

    def test_stitch_bodies_offset_tessellation(self) -> None:
        wall_a = _join([_quad_grid(0.0, 1), _quad_grid(1.0, 1)])
        wall_b = _join([_quad_grid(1.05, 3), _quad_grid(2.0, 3)])
        v, t, owner = mesh.merge_bodies([wall_a, wall_b], 1e-9)
        adj = mesh.build_adjacency(len(v), t)
        start = next(i for i, p in enumerate(v) if p[0] == 1.0)
        comp = _component(adj, start)
        other = next(i for i, o in enumerate(owner) if o == 1)
        self.assertNotIn(other, comp)
        added = mesh.stitch_bodies(v, adj, owner, 0.1)
        self.assertGreater(added, 0)
        self.assertIn(other, _component(adj, start))
        for a in range(len(v)):
            for b in adj[a]:
                self.assertIn(a, adj[b])
        self.assertEqual(mesh.stitch_bodies(v, adj, owner, 0.1), 0)  # 再実行で増えない

    def test_separated_bodies_stay_disconnected(self) -> None:
        a = _quad_grid(0.0, 2)
        b = _quad_grid(10.0, 2)
        v, t, owner = mesh.merge_bodies([a, b], 1e-6)
        adj = mesh.build_adjacency(len(v), t)
        self.assertEqual(mesh.stitch_bodies(v, adj, owner, 0.5), 0)
        self.assertNotIn(len(v) - 1, _component(adj, 0))


def _join(chunks: list) -> tuple[list, list]:
    """チャンクの頂点と三角形を 1 つのメッシュに連結する。"""
    verts: list = []
    tris: list = []
    for cv, ct in chunks:
        base = len(verts)
        verts += cv
        tris += [(a + base, b + base, c + base) for a, b, c in ct]
    return verts, tris


class AssemblyTest(unittest.TestCase):
    """choose_assembly_transform のアセンブリ変換の選択を検証する。"""

    VERTS = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 1.0)]

    def test_empty(self) -> None:
        self.assertEqual(
            mesh.choose_assembly_transform([], (0, 0, 0), (1, 1, 1), None),
            ([], "empty"),
        )

    def test_matching_bbox_unchanged(self) -> None:
        v, tag = mesh.choose_assembly_transform(
            self.VERTS, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), m_trans((5.0, 0.0, 0.0))
        )
        self.assertIs(v, self.VERTS)
        self.assertEqual(tag, "none (mesh matches body bbox)")

    def test_mismatch_without_context(self) -> None:
        v, tag = mesh.choose_assembly_transform(
            self.VERTS, (5.0, 0.0, 0.0), (6.0, 1.0, 1.0), None
        )
        self.assertIs(v, self.VERTS)
        self.assertEqual(tag, "mismatch but no assemblyContext (unchanged)")

    def test_transform_applied_when_improves(self) -> None:
        v, tag = mesh.choose_assembly_transform(
            self.VERTS, (5.0, 0.0, 0.0), (6.0, 1.0, 1.0), m_trans((5.0, 0.0, 0.0))
        )
        self.assertEqual(tag, "applied assemblyContext.transform2")
        self.assertEqual(v[0], (5.0, 0.0, 0.0))

    def test_transform_not_applied_when_worse(self) -> None:
        v, tag = mesh.choose_assembly_transform(
            self.VERTS, (5.0, 0.0, 0.0), (6.0, 1.0, 1.0), m_trans((-5.0, 0.0, 0.0))
        )
        self.assertIs(v, self.VERTS)
        self.assertEqual(tag, "transform2 did not improve (unchanged)")


if __name__ == "__main__":
    unittest.main()
