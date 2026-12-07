# Fusion360API Python module
"""山頂選択と A* 経路探索を検証する。"""

from __future__ import annotations

import unittest

import _support

from TinySummit.core import mesh, pathfinder
from TinySummit.core.vec import v_len


class _Boom(Exception):
    """tick から送出するテスト用の例外。"""


def _build() -> tuple[list, list, list, list, list, int]:
    """合成の山の頂点・三角形・法線・隣接・空リスト・山頂 index を返す。"""
    verts, tris = mesh.merge_mesh(_support.synthetic_mountain(), 1e-6)
    normals = mesh.vertex_normals(verts, tris)
    adj = mesh.build_adjacency(len(verts), tris)
    summit = pathfinder.pick_summit(verts, v_len((7.0, 7.0, 4.0)))
    return verts, tris, normals, adj, [], summit


class PathfinderTest(unittest.TestCase):
    """pathfinder の山頂・開始点選択と探索を検証する。"""

    def test_summit_and_starts(self) -> None:
        verts, _, normals, adj, _, summit = _build()
        self.assertEqual(verts[summit], (4.0, 4.0, 4.0))
        comp = pathfinder.connected_component(adj, summit)
        self.assertEqual(len(comp), len(verts))
        starts = pathfinder.pick_starts(verts, normals, (20.0, -20.0, 10.0), comp, 5)
        self.assertTrue(starts)
        self.assertTrue(all(verts[s][2] <= 0.1 * 4.0 + 1e-9 for s in starts))
        self.assertEqual(
            pathfinder.pick_starts(verts, normals, (0.0, 0.0, 0.0), set()), []
        )

    def test_astar_path_and_tick(self) -> None:
        verts, _, normals, adj, _, summit = _build()
        comp = pathfinder.connected_component(adj, summit)
        start = pathfinder.pick_starts(verts, normals, (20.0, -20.0, 10.0), comp, 5)[0]
        path = pathfinder.astar(verts, normals, adj, start, summit, 5.0)
        self.assertTrue(path)
        assert path
        self.assertEqual((path[0], path[-1]), (start, summit))
        ticks: list[int] = []
        self.assertTrue(
            pathfinder.astar(
                verts, normals, adj, start, summit, 5.0, lambda: ticks.append(1)
            )
        )

    def test_unreachable_and_timeout(self) -> None:
        verts, tris, normals, adj, _, summit = _build()
        n = len(verts)
        v2 = verts + [(50.0, 50.0, 0.0), (51.0, 50.0, 0.0), (50.0, 51.0, 0.0)]
        t2 = tris + [(n, n + 1, n + 2)]
        n2 = mesh.vertex_normals(v2, t2)
        a2 = mesh.build_adjacency(len(v2), t2)
        self.assertIsNone(pathfinder.astar(v2, n2, a2, 0, n, 5.0))
        self.assertIsNone(pathfinder.astar(verts, normals, adj, 0, summit, 0.0))

    def test_tick_exception_propagates(self) -> None:
        calls: list[int] = []

        def boom() -> None:
            """呼び出しを記録して _Boom を送出する tick。"""
            calls.append(1)
            raise _Boom

        # tick は 2000 pop 毎に呼ばれるため、十分長い鎖状グラフを使う
        n = 5000
        cv = [(float(i), 0.0, 0.0) for i in range(n)]
        cn = [(0.0, 0.0, 1.0)] * n
        ca = [set() for _ in range(n)]
        for i in range(n - 1):
            ca[i].add(i + 1)
            ca[i + 1].add(i)
        with self.assertRaises(_Boom):
            pathfinder.astar(cv, cn, ca, 0, n - 1, 60.0, boom)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
