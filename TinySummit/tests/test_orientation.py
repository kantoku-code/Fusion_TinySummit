# Fusion360API Python module
"""orient / orient_to / climb_dirs の性質を検証する。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.animation.orientation import climb_dirs, orient
from TinySummit.config import UP
from TinySummit.core.vec import v_cross, v_dot, v_len, v_sub


class OrientTest(unittest.TestCase):
    """orient の縮退入力でも直交正規のフレームになることを検証する。"""

    def test_degenerate_inputs_stay_orthonormal(self) -> None:
        st = None
        cases = (
            ((0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 0.0),
            ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), 1.0),
            ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.5),
            ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0.5),
        )
        for tan, nrm, kk in cases:
            for _ in range(3):
                st = orient(st, tan, nrm, kk, 1.0 / 30)
                for v in st:
                    self.assertTrue(all(math.isfinite(c) for c in v))
                    self.assertAlmostEqual(v_len(v), 1.0, places=9)
                self.assertAlmostEqual(v_dot(st[0], st[1]), 0.0, places=9)
                self.assertAlmostEqual(v_dot(st[1], st[2]), 0.0, places=9)
                self.assertLess(v_len(v_sub(v_cross(st[0], st[1]), st[2])), 1e-9)


class ClimbDirsTest(unittest.TestCase):
    """climb_dirs のフレームの直交性を検証する。"""

    def test_frame_orthonormal(self) -> None:
        for nrm, tan in (
            ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0)),
        ):
            fc, uc = climb_dirs(nrm, tan, True)
            rg = v_cross(fc, uc)
            self.assertAlmostEqual(v_len(rg), 1.0, places=9)
            self.assertAlmostEqual(v_dot(fc, uc), 0.0, places=9)
            self.assertLess(v_len(v_sub(v_cross(rg, fc), uc)), 1e-9)

    def test_known_directions(self) -> None:
        self.assertEqual(climb_dirs((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), True)[0], UP)
        self.assertEqual(
            climb_dirs((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), False)[1], (0.0, 0.0, -1.0)
        )
        fc, uc = climb_dirs((0.0, 1.0, 0.0), (0.0, 0.0, -1.0), False)
        self.assertAlmostEqual(v_dot(fc, uc), 0.0, places=9)
        self.assertEqual(uc, (0.0, 0.0, 1.0))


if __name__ == "__main__":
    unittest.main()
