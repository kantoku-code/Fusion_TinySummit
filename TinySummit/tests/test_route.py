# Fusion360API Python module
"""core.route の経路計画をテストする。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401
from TinySummit import runtime
from TinySummit.core.mesh import merge_bodies
from TinySummit.core.route import MountainMesh, plan_route, wave_spot
from TinySummit.core.track import is_air
from TinySummit.core.vec import Tri, Vec


def _box(
    x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, n: int = 1
) -> tuple[list[Vec], list[Tri]]:
    """n 分割の直方体 (外向き三角形) を返す。"""
    vs = []
    ts = []

    def face(o: Vec, u: Vec, v: Vec, flip: bool) -> None:
        """o を原点に u, v で張る面の頂点と三角形を vs, ts に追加する。"""
        base = len(vs)
        for i in range(n + 1):
            for j in range(n + 1):
                vs.append(
                    (
                        o[0] + u[0] * i / n + v[0] * j / n,
                        o[1] + u[1] * i / n + v[1] * j / n,
                        o[2] + u[2] * i / n + v[2] * j / n,
                    )
                )
        for i in range(n):
            for j in range(n):
                a = base + i * (n + 1) + j
                b = a + (n + 1)
                c = b + 1
                d = a + 1
                ts.extend([(a, c, b), (a, d, c)] if flip else [(a, b, c), (a, c, d)])

    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    face((x0, y0, z0), (dx, 0, 0), (0, dy, 0), True)
    face((x0, y0, z1), (dx, 0, 0), (0, dy, 0), False)
    face((x0, y0, z0), (dx, 0, 0), (0, 0, dz), False)
    face((x0, y1, z0), (dx, 0, 0), (0, 0, dz), True)
    face((x0, y0, z0), (0, dy, 0), (0, 0, dz), True)
    face((x1, y0, z0), (0, dy, 0), (0, 0, dz), False)
    return vs, ts


def _mesh(bodies: list, diag: float) -> MountainMesh:
    """ボディを結合して MountainMesh を作る。"""
    verts, tris, owner = merge_bodies(bodies, 1e-6)
    return MountainMesh(verts, tris, owner, diag)


class PlanRouteTest(unittest.TestCase):
    """plan_route の経路計画 (合成の山・ボディ跨ぎ・キャンセル) を検証する。"""

    def test_synthetic_mountain(self) -> None:
        mesh = _mesh(_support.synthetic_mountain(), 10.0)
        calls = []
        plan = plan_route(mesh, (4.0, -20.0, 5.0), 0.1, lambda: calls.append(1))
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertTrue(calls)
        self.assertEqual(plan.verts[plan.summit][2], max(v[2] for v in plan.verts))
        self.assertEqual(plan.path[-1], plan.summit)
        self.assertGreater(plan.track.length, 0.0)
        self.assertIsInstance(plan.sections, list)
        self.assertAlmostEqual(plan.elevation, 4.0)
        self.assertAlmostEqual(plan.H, 1.0)
        for key in ("n_verts", "n_tris", "stitched", "cross_links", "t_astar", "n_raw"):
            self.assertIn(key, plan.stats)
        p = plan.snap(plan.verts[plan.summit])
        self.assertTrue(all(math.isfinite(c) for c in p))
        # 遮蔽判定用グリッド: 山頂を上下に貫く線分は山に当たる
        assert plan.occluder is not None
        sx, sy, sz = plan.verts[plan.summit]
        self.assertIsNotNone(
            plan.occluder.first_hit((sx, sy, sz + 10.0), (sx, sy, sz - 10.0))
        )
        self.assertIsNone(
            plan.occluder.first_hit((sx, sy, sz + 10.0), (sx + 5.0, sy, sz + 20.0))
        )

    def test_floating_summit_routes_within_its_component(self) -> None:
        # a1 の意味論: start は山頂の連結成分から選ぶため、浮遊ボックス内だけの経路になる
        low = _box(0, 0, 0, 4, 4, 1, 2)
        high = _box(20, 0, 10, 24, 4, 14, 2)
        mesh = _mesh([low, high], 30.0)
        plan = plan_route(mesh, (0.0, -30.0, 5.0), 0.1, lambda: None)
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(mesh.owner[plan.summit], 1)
        self.assertEqual({mesh.owner[i] for i in plan.path}, {1})

    def test_empty_mesh_returns_none(self) -> None:
        mesh = MountainMesh([], [], [], 1.0)
        self.assertIsNone(plan_route(mesh, (0.0, 0.0, 0.0), 0.1, lambda: None))

    def test_cancel_propagates(self) -> None:
        mesh = _mesh(_support.synthetic_mountain(), 10.0)

        def tick() -> None:
            """PlanCancelled を送出する tick。"""
            raise runtime.PlanCancelled()

        with self.assertRaises(runtime.PlanCancelled):
            plan_route(mesh, (4.0, -20.0, 5.0), 0.1, tick)

    def test_cross_body(self) -> None:
        bottom = _box(0, 0, 0, 8, 8, 4, 8)
        top = _box(2, 2, 4, 6, 6, 6, 1)  # 粗い上ボックス
        mesh = _mesh([bottom, top], 12.0)
        plan = plan_route(mesh, (4.0, -30.0, 2.0), 0.1, lambda: None)
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan.verts[plan.summit][2], 6.0)
        self.assertEqual(mesh.owner[plan.summit], 1)
        owners = {mesh.owner[i] for i in plan.path}
        self.assertTrue({0, 1} <= owners)


class AirRouteTest(unittest.TestCase):
    """plan_route の空中リンクを含む経路を検証する。"""

    def test_two_separated_boxes(self) -> None:
        low = _box(0, 0, 0, 4, 4, 1, 2)
        high = _box(8, 0, 0, 12, 4, 6, 2)
        mesh = _mesh([low, high], 15.0)
        start_point = (2.0, 2.0, 1.0)
        plan = plan_route(
            mesh, (0.0, -30.0, 5.0), 0.1, lambda: None, start_point=start_point
        )
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertLess(math.dist(plan.verts[plan.path[0]], start_point), 1.5)
        self.assertEqual(plan.path[-1], plan.summit)
        self.assertEqual(mesh.owner[plan.summit], 1)
        air = [s for s in plan.sections if is_air(s)]
        self.assertEqual(len(air), 1)
        s0, s1 = air[0][0], air[0][1]
        self.assertTrue(4.0 <= s1 - s0 <= 5.0)  # 隙間 4 (頂点が粗いので斜めになる)
        inside = [p for p, s in zip(plan.track.pts, plan.track.s) if s0 <= s <= s1]
        self.assertTrue(inside)
        for p in inside:
            self.assertTrue(4.0 - 1e-6 <= p[0] <= 8.0 + 1e-6)
        secs = plan.sections
        self.assertEqual(secs, sorted(secs, key=lambda s: s[0]))
        for x, y in zip(secs, secs[1:]):
            self.assertLessEqual(x[1], y[0] + 1e-9)
        self.assertEqual(plan.stats["air_links"], 1)
        self.assertEqual(plan.stats["air_sections"], 1)

    def test_start_equals_summit_returns_none(self) -> None:
        mesh = _mesh([_box(0, 0, 0, 4, 4, 1, 2)], 6.0)
        plan = plan_route(mesh, (0, -9, 3), 0.1, lambda: None, start_point=(2, 2, 1))
        self.assertIsNone(plan)

    def test_no_start_point_has_no_air(self) -> None:
        mesh = _mesh(_support.synthetic_mountain(), 10.0)
        plan = plan_route(mesh, (4.0, -20.0, 5.0), 0.1, lambda: None)
        assert plan is not None
        self.assertEqual(plan.stats["air_links"], 0)
        self.assertFalse(any(is_air(s) for s in plan.sections))


class WaveSpotTest(unittest.TestCase):
    """wave_spot の手振りの位置選択を検証する。"""

    def test_empty_mesh_returns_none(self) -> None:
        mesh = MountainMesh([], [], [], 1.0)
        self.assertIsNone(wave_spot(mesh, (0.0, 0.0, 0.0), 0.1))

    def test_start_point_picks_nearest_vertex(self) -> None:
        mesh = _mesh([_box(0, 0, 0, 4, 4, 1, 2)], 6.0)
        sp = wave_spot(mesh, (0.0, -30.0, 5.0), 0.1, start_point=(3.9, 0.1, 1.2))
        assert sp is not None
        self.assertEqual(sp.pos, (4.0, 0.0, 1.0))

    def test_auto_picks_low_upward_vertex(self) -> None:
        mesh = _mesh(_support.synthetic_mountain(), 10.0)
        sp = wave_spot(mesh, (4.0, -20.0, 5.0), 0.1)
        assert sp is not None
        self.assertIn(sp.pos, mesh.verts)
        self.assertGreater(sp.normal[2], 0.3)
        top = max(v[2] for v in mesh.verts)
        self.assertLess(sp.pos[2], top)

    def test_height_and_unit_normal(self) -> None:
        mesh = _mesh(_support.synthetic_mountain(), 10.0)
        sp = wave_spot(mesh, (4.0, -20.0, 5.0), 0.25)
        assert sp is not None
        self.assertAlmostEqual(sp.H, 2.5)
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in sp.normal)), 1.0)


if __name__ == "__main__":
    unittest.main()
