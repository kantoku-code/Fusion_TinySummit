# Fusion360API Python module
"""character パッケージ (モデル・ポーズ・旗) の単体テスト。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401
from TinySummit import config
from TinySummit.character.model import (
    ARM_TIP,
    JOINTS,
    box,
    build_climber,
    part_matrices,
)
from TinySummit.character.poses import pose, pose_lerp
from TinySummit.character.props import (
    FLAG_NORMALS,
    FLAG_NX,
    FLAG_NY,
    cloth_coords,
    cloth_indices,
    cloth_normal_indices,
    flag_pole,
)
from TinySummit.core.matrix import m_apply, m_frame, m_identity
from TinySummit.core.vec import v_cross, v_dot, v_len, v_norm, v_scale, v_sub


def _root() -> list[float]:
    f = v_norm((1.0, 2.0, 0.5))
    x = v_norm(v_cross(f, (0.0, 0.0, 1.0)))
    z = v_cross(x, f)
    return m_frame((1.0, 2.0, 3.0), x, f, z)


class TestBox(unittest.TestCase):
    def test_box(self) -> None:
        c, nm, ix = box(0.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        self.assertEqual((len(c), len(nm), len(ix)), (72, 72, 36))
        for t in range(0, 36, 3):
            a, b, d = (tuple(c[3 * ix[t + q] : 3 * ix[t + q] + 3]) for q in range(3))
            nn = v_cross(v_sub(b, a), v_sub(d, a))
            want = tuple(nm[3 * ix[t] : 3 * ix[t] + 3])
            self.assertGreater(v_dot(nn, want), 0)


class TestClimber(unittest.TestCase):
    def test_build(self) -> None:
        parts = build_climber(2.0)
        self.assertLess(sum(len(p[5]) // 3 for p in parts), 2000)
        for _name, joint, ckey, c, n, ix in parts:
            self.assertEqual(len(n), len(c))
            self.assertIn(ckey, config.COLORS)
            self.assertIn(joint, JOINTS)
            self.assertTrue(ix)
            self.assertLess(max(ix), len(c) // 3)
            self.assertGreaterEqual(min(ix), 0)

    def test_orthonormal(self) -> None:
        root = _root()
        for mode in ("ready", "walk", "plant", "climb", "celebrate", "stand"):
            for ph in (0.0, 1.0, 2.5):
                ang = pose(mode, 0.3, ph, 0.7)
                for pm in part_matrices(root, ang, 0.05, 2.0).values():
                    cs = [
                        (pm[0], pm[4], pm[8]),
                        (pm[1], pm[5], pm[9]),
                        (pm[2], pm[6], pm[10]),
                    ]
                    for i in range(3):
                        self.assertAlmostEqual(v_len(cs[i]), 1.0, places=9)
                        for j in range(i + 1, 3):
                            self.assertAlmostEqual(v_dot(cs[i], cs[j]), 0.0, places=9)

    def test_hip_forward(self) -> None:
        H = 2.0
        foot = v_scale(v_sub((-0.09, 0.0, 0.035), JOINTS["hipL"]), H)
        q = m_apply(part_matrices(m_identity(), {"hipL": 0.5}, 0.0, H)["legL"], foot)
        q0 = m_apply(part_matrices(m_identity(), {}, 0.0, H)["legL"], foot)
        self.assertGreater(q[1], q0[1] + 0.1)

    def test_neck_ready(self) -> None:
        H = 2.0
        face = v_scale(v_sub((0.0, 0.16, 0.83), JOINTS["neck"]), H)
        angs = pose("ready", 0.0, 0.0, 0.0)
        self.assertGreater(angs["neck"], 0)
        q = m_apply(part_matrices(m_identity(), angs, 0.0, H)["face"], face)
        q0 = m_apply(part_matrices(m_identity(), {}, 0.0, H)["face"], face)
        self.assertGreater(q[2], q0[2] + 0.05)

    def test_climb_hands_above_shoulder(self) -> None:
        for sn in (-1.0, 0.0, 1.0):
            mt = part_matrices(
                m_identity(), pose("climb", 0.0, math.asin(sn), 0.0), 0.0, 1.0
            )
            for nm, jn in (("armL", "shL"), ("armR", "shR")):
                self.assertGreater(m_apply(mt[nm], ARM_TIP)[2], JOINTS[jn][2], (nm, sn))

    def test_reach_limit(self) -> None:
        H = 2.0
        for phs in (0.0, 0.8, math.pi / 2, 2.0, 3.5, 4.712):
            mt = part_matrices(m_identity(), pose("climb", 0.0, phs, 0.0), 0.0, H)
            for nm, _jn, _ck, cs, _ns, _ix in build_climber(H):
                for q in range(0, len(cs), 3):
                    yy = m_apply(mt[nm], (cs[q], cs[q + 1], cs[q + 2]))[1]
                    self.assertLess(yy, 0.22 * H, (nm, phs, yy / H))


class TestPoses(unittest.TestCase):
    def test_stand_is_zero(self) -> None:
        zero = {"hipL": 0.0, "hipR": 0.0, "shL": 0.0, "shR": 0.0, "neck": 0.0}
        self.assertEqual(pose("stand", 0.3, 1.0, 0.7), zero)
        self.assertEqual(pose("unknown", 0.0, 0.0, 0.0), zero)

    def test_lerp(self) -> None:
        a, b = pose("stand", 0.0, 0.0, 0.0), pose("ready", 0.0, 0.0, 0.0)
        self.assertEqual(pose_lerp(a, b, 0.0), a)
        self.assertEqual(pose_lerp(a, b, 1.0), b)
        self.assertAlmostEqual(pose_lerp(a, b, 0.5)["neck"], 0.175)


class TestFlag(unittest.TestCase):
    def test_cloth(self) -> None:
        H = 2.0
        nx, ny = FLAG_NX, FLAG_NY
        c0, c1 = cloth_coords(H, 0.0), cloth_coords(H, 0.7)
        self.assertEqual(len(c0), 3 * (nx + 1) * (ny + 1))
        for j in range(ny + 1):
            a = 3 * j * (nx + 1)
            self.assertEqual(c0[a : a + 3], c1[a : a + 3])
        self.assertNotEqual(c0, c1)
        ci = cloth_indices()
        self.assertEqual(len(ci) % 3, 0)
        self.assertLess(max(ci), len(c0) // 3)
        self.assertGreaterEqual(min(ci), 0)
        ni = cloth_normal_indices()
        self.assertEqual(len(ni), len(ci))
        cc = [tuple(c0[3 * q : 3 * q + 3]) for q in range(len(c0) // 3)]
        for t in range(0, len(ci), 3):
            a_, b_, c_ = (cc[ci[t + q]] for q in range(3))
            nn = v_cross(v_sub(b_, a_), v_sub(c_, a_))
            want = tuple(FLAG_NORMALS[3 * ni[t] : 3 * ni[t] + 3])
            self.assertGreater(v_dot(nn, want), 0, t)

    def test_pole(self) -> None:
        H = 2.0
        pc, _pn, _pi = flag_pole(H)
        self.assertAlmostEqual(min(pc[2::3]), 0.0, places=9)
        self.assertAlmostEqual(max(pc[2::3]), 1.3 * H, places=9)


if __name__ == "__main__":
    unittest.main()
