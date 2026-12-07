# Fusion360API Python module
"""ベクトル・行列・設定・メッセージが adsk 無しで読み込めることを検証する。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit import config, messages
from TinySummit.core import matrix, vec


class ImportWithoutAdskTest(unittest.TestCase):
    """adsk なしで純粋モジュールを import できることを検証する。"""

    def test_pure_modules_do_not_import_adsk(self) -> None:
        self.assertEqual(config.GROUP_ID, "TinySummit.v1")
        self.assertEqual(messages.tr("ok_button"), messages.MESSAGES["en"]["ok_button"])
        self.assertIsNotNone(vec.ZERO)
        self.assertIsNotNone(matrix.M16)


class VecTest(unittest.TestCase):
    """vec のベクトル演算を検証する。"""

    def test_basic_ops(self) -> None:
        self.assertEqual(vec.v_add((1, 2, 3), (4, 5, 6)), (5, 7, 9))
        self.assertEqual(vec.v_cross((1, 0, 0), (0, 1, 0)), (0, 0, 1))
        self.assertEqual(vec.v_norm((0.0, 0.0, 0.0)), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(vec.v_len(vec.v_norm((3.0, 4.0, 0.0))), 1.0)
        self.assertEqual(vec.v_lerp((0, 0, 0), (2, 4, 6), 0.5), (1, 2, 3))

    def test_orth_perp_smoothstep_clamp(self) -> None:
        up = config.UP
        w = vec.orth((1.0, 0.0, 5.0), up)
        self.assertAlmostEqual(vec.v_dot(w, up), 0.0)
        self.assertEqual(vec.orth(up, up), vec.ZERO)
        p = vec.perp(up)
        self.assertAlmostEqual(vec.v_len(p), 1.0)
        self.assertAlmostEqual(vec.v_dot(p, up), 0.0)
        self.assertTrue(vec.smoothstep(0.0) == 0.0 and vec.smoothstep(1.0) == 1.0)
        self.assertAlmostEqual(vec.smoothstep(0.5), 0.5)
        self.assertEqual(
            (vec.clamp01(-1.0), vec.clamp01(2.0), vec.clamp01(0.3)), (0.0, 1.0, 0.3)
        )


class MatrixTest(unittest.TestCase):
    """matrix の行列演算を検証する。"""

    def test_frame_is_rigid_right_handed(self) -> None:
        f = vec.v_norm((1.0, 2.0, 0.5))
        x = vec.v_norm(vec.v_cross(f, (0.0, 0.0, 1.0)))
        z = vec.v_cross(x, f)
        m = matrix.m_mul(
            matrix.m_frame((1.0, 2.0, 3.0), x, f, z),
            matrix.m_mul(matrix.m_trans((0.1, 0.0, 0.2)), matrix.m_rot_x(0.7)),
        )
        cols = [(m[0], m[4], m[8]), (m[1], m[5], m[9]), (m[2], m[6], m[10])]
        for i in range(3):
            self.assertAlmostEqual(vec.v_len(cols[i]), 1.0, places=9)
            for j in range(i + 1, 3):
                self.assertAlmostEqual(vec.v_dot(cols[i], cols[j]), 0.0, places=9)
        diff = vec.v_sub(cols[0], vec.v_cross(cols[1], cols[2]))
        self.assertLess(vec.v_len(diff), 1e-9)

    def test_rot_x_apply(self) -> None:
        r = matrix.m_apply(matrix.m_rot_x(0.3), (0.0, 0.0, -1.0))
        self.assertAlmostEqual(r[1], math.sin(0.3), places=9)
        self.assertAlmostEqual(r[2], -math.cos(0.3), places=9)

    def test_rot_y_apply(self) -> None:
        r = matrix.m_apply(matrix.m_rot_y(math.pi / 2), (0.0, 0.0, 1.0))
        self.assertAlmostEqual(r[0], 1.0, places=9)
        self.assertAlmostEqual(r[2], 0.0, places=9)

    def test_rot_z_apply(self) -> None:
        r = matrix.m_apply(matrix.m_rot_z(math.pi / 2), (1.0, 0.0, 0.0))
        self.assertAlmostEqual(r[0], 0.0, places=9)
        self.assertAlmostEqual(r[1], 1.0, places=9)

    def test_scale_apply(self) -> None:
        r = matrix.m_apply(matrix.m_scale(2.5), (1.0, -2.0, 3.0))
        self.assertEqual(r, (2.5, -5.0, 7.5))

    def test_identity_mul(self) -> None:
        m = matrix.m_trans((1.0, 2.0, 3.0))
        self.assertEqual(matrix.m_mul(matrix.m_identity(), m), m)


class SyntheticMountainTest(unittest.TestCase):
    """合成の山のチャンク構成を検証する。"""

    def test_chunks(self) -> None:
        chunks = _support.synthetic_mountain()
        self.assertEqual(sum(len(c[0]) for c in chunks), 64 * 2 + 16 * 4)


if __name__ == "__main__":
    unittest.main()
