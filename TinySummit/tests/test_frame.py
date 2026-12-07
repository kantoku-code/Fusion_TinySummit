# Fusion360API Python module
"""core.frame (ワールドと内部座標の変換) のテスト。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.core.frame import to_internal, to_world, world_m16
from TinySummit.core.matrix import m_apply

_PTS = [(1.0, 2.0, 3.0), (-4.0, 0.5, 7.0), (0.0, 0.0, 0.0)]


class FrameTest(unittest.TestCase):
    """座標変換の性質を検証する。"""

    def test_roundtrip(self) -> None:
        for p in _PTS:
            self.assertEqual(to_world(to_internal(p, True), True), p)
            self.assertEqual(to_internal(to_world(p, True), True), p)

    def test_world_y_becomes_internal_z(self) -> None:
        self.assertEqual(to_internal((0.0, 1.0, 0.0), True), (0.0, 0.0, 1.0))
        self.assertEqual(to_world((0.0, 0.0, 1.0), True), (0.0, 1.0, 0.0))

    def test_rotation_is_right_handed(self) -> None:
        m = world_m16(True)
        assert m is not None
        a, b, c = m[0:3], m[4:7], m[8:11]
        det = (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - a[1] * (b[0] * c[2] - b[2] * c[0])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        )
        self.assertAlmostEqual(det, 1.0)

    def test_m16_matches_to_world(self) -> None:
        m = world_m16(True)
        assert m is not None
        for p in _PTS:
            self.assertEqual(m_apply(m, p), to_world(p, True))

    def test_z_up_is_identity(self) -> None:
        for p in _PTS:
            self.assertEqual(to_internal(p, False), p)
            self.assertEqual(to_world(p, False), p)
        self.assertIsNone(world_m16(False))


if __name__ == "__main__":
    unittest.main()
