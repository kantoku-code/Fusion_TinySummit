# Fusion360API Python module
"""core.air の空中リンク関連の純粋関数をテストする。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401
from TinySummit import config
from TinySummit.core.air import (
    air_links,
    components,
    merge_air_sections,
    nearest_pair,
    sag_curve,
    split_path,
)
from TinySummit.core.mesh import build_adjacency, merge_bodies, vertex_normals
from TinySummit.core.track import Track, is_air
from TinySummit.core.vec import Tri, Vec, v_len, v_sub
from test_route import _box


def _two_boxes() -> tuple[list[Vec], list[Tri], list[int], list[int]]:
    """離れた 2 つのボックス (頂点、三角形、A の index、B の index) を返す。"""
    a = _box(0, 0, 0, 2, 2, 2, 3)
    b = _box(6, 1, 0, 8, 3, 2, 3)
    verts, tris, owner = merge_bodies([a, b], 1e-6)
    ia = [i for i, o in enumerate(owner) if o == 0]
    ib = [i for i, o in enumerate(owner) if o == 1]
    return verts, tris, ia, ib


class ComponentsTest(unittest.TestCase):
    """components の連結成分分解を検証する。"""

    def test_components(self) -> None:
        adj = [[1], [0], [3], [2], []]
        comps = sorted(sorted(c) for c in components(adj))
        self.assertEqual(comps, [[0, 1], [2, 3], [4]])


class NearestPairTest(unittest.TestCase):
    """nearest_pair の最近接頂点対を検証する。"""

    def test_matches_brute_force(self) -> None:
        verts, _, ia, ib = _two_boxes()
        a, b, d = nearest_pair(ia, ib, verts)
        best = min(v_len(v_sub(verts[i], verts[j])) for i in ia for j in ib)
        self.assertAlmostEqual(d, v_len(v_sub(verts[a], verts[b])))
        self.assertAlmostEqual(d, best, delta=0.5)
        self.assertIn(a, ia)
        self.assertIn(b, ib)


class AirLinksTest(unittest.TestCase):
    """air_links による分離成分間の空中リンク生成を検証する。"""

    def test_links_two_components(self) -> None:
        verts, tris, ia, ib = _two_boxes()
        adj = build_adjacency(len(verts), tris)
        air = air_links(verts, vertex_normals(verts, tris), tris, adj)
        self.assertEqual(len(air), 2)
        ((a, b),) = [e for e in air if e[0] in ia]
        self.assertIn(b, ib)
        self.assertIn(a, adj[b])
        self.assertIn(b, adj[a])
        self.assertEqual(len(components(adj)), 1)

    def _three_boxes(self):
        """一直線上に近接して並ぶ 3 ボックス (頂点、三角形、各 index 群) を返す。"""
        bodies = [
            _box(0, 0, 0, 2, 2, 2, 3),
            _box(6, 0, 0, 8, 2, 2, 3),
            _box(3, 4, 0, 5, 6, 2, 3),
        ]
        verts, tris, owner = merge_bodies(bodies, 1e-6)
        groups = [[i for i, o in enumerate(owner) if o == k] for k in range(3)]
        return verts, tris, groups

    def test_blocked_link_skipped_when_alternative(self) -> None:
        verts, tris, g = self._three_boxes()
        adj = build_adjacency(len(verts), tris)
        ga, gb = set(g[0]), set(g[1])

        def blocked(p: Vec, q: Vec) -> bool:
            ia, ib = verts.index(p), verts.index(q)
            return (ia in ga and ib in gb) or (ia in gb and ib in ga)

        air = air_links(verts, vertex_normals(verts, tris), tris, adj, None, blocked)
        self.assertFalse(any(a in ga and b in gb for a, b in air))
        self.assertTrue(any(a in ga and b in g[2] for a, b in air))
        self.assertTrue(any(a in gb and b in g[2] for a, b in air))
        self.assertEqual(len(components(adj)), 1)

    def test_blocked_sole_link_kept(self) -> None:
        verts, tris, ia, ib = _two_boxes()
        adj = build_adjacency(len(verts), tris)
        air = air_links(
            verts, vertex_normals(verts, tris), tris, adj, None, lambda p, q: True
        )
        self.assertEqual(len(air), 2)
        self.assertEqual(len(components(adj)), 1)


class SagCurveTest(unittest.TestCase):
    """sag_curve のたるんだ曲線の点列を検証する。"""

    def test_sag(self) -> None:
        a, b, H = (0.0, 0.0, 0.0), (6.0, 0.0, 0.0), 1.0
        pts = sag_curve(a, b, H)
        self.assertEqual(len(pts), math.ceil(6.0 / (H / 3.0)) - 1)
        low = min(pts, key=lambda p: p[2])
        self.assertAlmostEqual(low[0], 3.0)
        self.assertAlmostEqual(low[2], -config.AIR_SAG_RATIO * 6.0)

    def test_minimum_count(self) -> None:
        self.assertEqual(len(sag_curve((0, 0, 0), (0.1, 0, 0), 1.0)), 1)


class SplitPathTest(unittest.TestCase):
    """split_path の空中リンクでの経路分割を検証する。"""

    def test_split(self) -> None:
        verts = [(0, 0, 0), (1, 0, 0), (5, 0, 0), (6, 0, 0), (6.1, 0, 0)]
        air = {(1, 2), (2, 1), (3, 4), (4, 3)}
        chunks = split_path([0, 1, 2, 3, 4], air, verts, 0.5)
        self.assertEqual(chunks, [[0, 1], [2, 3, 4]])

    def test_no_air(self) -> None:
        verts = [(0, 0, 0), (1, 0, 0)]
        self.assertEqual(split_path([0, 1], set(), verts, 0.5), [[0, 1]])


class MergeAirSectionsTest(unittest.TestCase):
    """merge_air_sections の区間トリムと並べ替えを検証する。"""

    def test_trim_and_sort(self) -> None:
        pts = [(float(i), 0.0, float(i)) for i in range(11)]
        track = Track(pts, [(0.0, 0.0, 1.0)] * 11, 1.0)
        spans = [(4, 6)]
        s = track.s
        steep = [(s[0], s[10], True)]
        out = merge_air_sections(track, steep, spans, 0.1)
        self.assertEqual([sec[0] for sec in out], sorted(sec[0] for sec in out))
        air = [sec for sec in out if is_air(sec)]
        self.assertEqual(len(air), 1)
        self.assertEqual(len(air[0]), 4)
        self.assertAlmostEqual(air[0][0], s[4])
        self.assertAlmostEqual(air[0][1], s[6])
        self.assertTrue(air[0][2])
        self.assertEqual(len(out), 3)
        for x, y in zip(out, out[1:]):
            self.assertLessEqual(x[1], y[0] + 1e-9)

    def test_short_pieces_dropped(self) -> None:
        pts = [(float(i), 0.0, 0.0) for i in range(11)]
        track = Track(pts, [(0.0, 0.0, 1.0)] * 11, 1.0)
        steep = [(0.0, track.s[5], True)]
        out = merge_air_sections(track, steep, [(4, 6)], 10.0)
        self.assertEqual(len(out), 1)
        self.assertTrue(is_air(out[0]))


if __name__ == "__main__":
    unittest.main()
