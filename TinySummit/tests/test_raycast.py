# Fusion360API Python module
"""core.raycast (一様グリッドの線分交差) を検証する。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.core.raycast import TriGrid


def _quad(z: float, lo: float, hi: float) -> tuple[list, list]:
    """高さ z の正方形 (2 三角形)。"""
    vs = [(lo, lo, z), (hi, lo, z), (hi, hi, z), (lo, hi, z)]
    return vs, [(0, 1, 2), (0, 2, 3)]


class TriGridTest(unittest.TestCase):
    """TriGrid の線分と三角形の交差判定を検証する。"""

    def test_hit_fraction(self) -> None:
        vs, ts = _quad(0.0, -1.0, 1.0)
        g = TriGrid(vs, ts, 0.5)
        f = g.first_hit((0.2, 0.3, 1.0), (0.2, 0.3, -3.0))
        assert f is not None
        self.assertAlmostEqual(f, 0.25, places=9)
        # 逆向き (裏面) も当たる
        f = g.first_hit((0.2, 0.3, -3.0), (0.2, 0.3, 1.0))
        assert f is not None
        self.assertAlmostEqual(f, 0.75, places=9)

    def test_miss(self) -> None:
        vs, ts = _quad(0.0, -1.0, 1.0)
        g = TriGrid(vs, ts, 0.5)
        self.assertIsNone(g.first_hit((2.0, 0.0, 1.0), (2.0, 0.0, -1.0)))  # 外側
        self.assertIsNone(g.first_hit((0.0, 0.0, 2.0), (0.0, 0.0, 0.5)))  # 届かない
        self.assertIsNone(g.first_hit((-3.0, 0.0, 1.0), (3.0, 0.5, 1.0)))  # 平行

    def test_t_min_ignores_near_hits(self) -> None:
        vs, ts = _quad(0.0, -1.0, 1.0)
        g = TriGrid(vs, ts, 0.5)
        a, b = (0.0, 0.0, 0.1), (0.0, 0.0, -1.9)
        self.assertIsNotNone(g.first_hit(a, b))
        self.assertIsNone(g.first_hit(a, b, 0.1))

    def test_nearest_of_two_and_large_triangles(self) -> None:
        v1, t1 = _quad(0.0, -10.0, 10.0)  # セルより遥かに大きい三角形
        v2, t2 = _quad(2.0, -10.0, 10.0)
        vs = v1 + v2
        ts = t1 + [(i + 4, j + 4, k + 4) for i, j, k in t2]
        g = TriGrid(vs, ts, 0.5)
        f = g.first_hit((7.3, -6.1, 5.0), (7.3, -6.1, -5.0))
        assert f is not None
        self.assertAlmostEqual(f, 0.3, places=9)
        # 斜めの線分でも最初の面を返す
        f = g.first_hit((-8.0, -8.0, 3.0), (8.0, 8.0, -1.0))
        assert f is not None
        self.assertAlmostEqual(f, 0.25, places=9)

    def test_tick_called(self) -> None:
        vs, ts = _quad(0.0, -1.0, 1.0)
        calls: list[int] = []
        TriGrid(vs, ts, 0.5, lambda: calls.append(1))
        self.assertTrue(calls)


if __name__ == "__main__":
    unittest.main()
