# Fusion360API Python module
"""character パッケージ (モデル・ポーズ・旗) の単体テスト。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401
from TinySummit import config
from TinySummit.character.model import (
    ARM_TIP,
    CLIMBER,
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
    bear,
    cloth_coords,
    cloth_indices,
    cloth_normal_indices,
    coffee_cup,
    flag_pole,
    flower,
    snow_coords,
    snow_mesh,
)
from TinySummit.core.matrix import (
    m_apply,
    m_frame,
    m_identity,
    m_mul,
    m_rot_x,
    m_trans,
)
from TinySummit.core.vec import v_cross, v_dot, v_len, v_norm, v_scale, v_sub


def _root() -> list[float]:
    """斜めの前方向を持つ 4x4 フレーム行列 (16 要素) を返す。"""
    f = v_norm((1.0, 2.0, 0.5))
    x = v_norm(v_cross(f, (0.0, 0.0, 1.0)))
    z = v_cross(x, f)
    return m_frame((1.0, 2.0, 3.0), x, f, z)


class TestBox(unittest.TestCase):
    """box の頂点・法線・index を検証する。"""

    def test_box(self) -> None:
        c, nm, ix = box(0.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        self.assertEqual((len(c), len(nm), len(ix)), (72, 72, 36))
        for t in range(0, 36, 3):
            a, b, d = (tuple(c[3 * ix[t + q] : 3 * ix[t + q] + 3]) for q in range(3))
            nn = v_cross(v_sub(b, a), v_sub(d, a))
            want = tuple(nm[3 * ix[t] : 3 * ix[t] + 3])
            self.assertGreater(v_dot(nn, want), 0)


class TestClimber(unittest.TestCase):
    """build_climber のモデル構成と関節・ポーズの姿勢を検証する。"""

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
    """pose の基本ポーズと pose_lerp を検証する。"""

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
    """旗の布とポールの形状を検証する。"""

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


class TestExtendedPoseAndMatrices(unittest.TestCase):
    """拡張ポーズと部品行列 (スケール・傾き・向き) を検証する。"""

    NEW_MODES = (
        "hike", "scramble", "rest", "sit", "drink", "draw_flag", "idle", "wave"
    )  # fmt: skip

    def test_default_kwargs_identical(self) -> None:
        root = m_frame((1.0, 2.0, 3.0), (0, 1, 0), (-1, 0, 0), (0, 0, 1))
        ang = pose("walk", 0.3, 0.7, 1.0)
        a = part_matrices(root, ang, 0.05, 2.0)
        b = part_matrices(root, ang, 0.05, 2.0, scale=1.0, lean=0.0, yaw=0.0)
        self.assertEqual(a, b)
        # 旧式の組み立てと直接比較
        H, bob = 2.0, 0.05
        for name, joint, _, _ in CLIMBER:
            px, py, pz = JOINTS[joint]
            m = m_mul(
                m_mul(root, m_trans((0.0, 0.0, bob))), m_trans((px * H, py * H, pz * H))
            )
            th = ang.get(joint, 0.0)
            if th:
                m = m_mul(m, m_rot_x(th))
            for x, y in zip(a[name], m):
                self.assertAlmostEqual(x, y, places=12)

    def test_scale_lean_yaw_side_change_matrices(self) -> None:
        root = m_identity()
        base = part_matrices(root, {}, 0.0, 1.0)
        for kw in ({"scale": 2.0}, {"lean": 0.3}, {"yaw": 0.5}):
            m = part_matrices(root, {}, 0.0, 1.0, **kw)
            self.assertNotEqual(m["head"], base["head"], kw)
            self.assertTrue(all(math.isfinite(x) for x in m["head"]))
        m = part_matrices(root, {}, 0.0, 1.0, scale=2.0)
        self.assertAlmostEqual(m["head"][3], 0.0)
        self.assertAlmostEqual(m["head"][11], 2.0 * base["head"][11])
        m = part_matrices(root, {"shR_side": 0.4}, 0.0, 1.0)
        self.assertNotEqual(m["armR"], base["armR"])
        self.assertEqual(m["armL"], base["armL"])
        # 向き・順序の検証
        m = part_matrices(root, {}, 0.0, 1.0, lean=0.3)
        self.assertGreater(m["head"][7], 0.0)  # 前傾: 頭が +Y へ
        m = part_matrices(root, {}, 0.0, 1.0, yaw=math.pi / 2)
        self.assertAlmostEqual(m["head"][3], 0.0)
        self.assertAlmostEqual(m["head"][7], 0.0)
        self.assertAlmostEqual(m["head"][11], 0.68)
        self.assertAlmostEqual(m["armR"][3], 0.0)
        self.assertAlmostEqual(m["armR"][7], 0.19)
        self.assertAlmostEqual(m["armR"][11], 0.64)
        m = part_matrices(root, {}, 0.1, 1.5, scale=2.0)
        self.assertAlmostEqual(m["head"][11], 2.0 * (0.1 + 0.68 * 1.5))
        m = part_matrices(root, {"shR_side": 0.4}, 0.0, 1.0)
        # 腕先端 (-Z 方向) は Ry(+) で -X 側 (体の内側) へ振れる
        tip = (0.0, 0.0, -0.28)
        self.assertLess(m_apply(m["armR"], tip)[0], m_apply(base["armR"], tip)[0])

    def test_new_poses_have_keys_and_finite(self) -> None:
        for mode in self.NEW_MODES:
            for t, ph in ((0.0, 0.0), (0.7, 1.3), (2.0, 0.6)):
                a = pose(mode, t, ph, 1.0)
                for k in ("hipL", "hipR", "shL", "shR", "neck"):
                    self.assertIn(k, a, mode)
                self.assertTrue(all(math.isfinite(v) for v in a.values()), mode)
        self.assertIn("shR_side", pose("wave", 0.0, 0.0, 0.0))

    def test_draw_flag_end_matches_plant(self) -> None:
        a = pose("draw_flag", 0.0, 1.0, 0.0)
        p = pose("plant", 0.0, 0.0, 0.0)
        for k in p:
            self.assertAlmostEqual(a[k], p[k], places=9)

    def test_pose_lerp_union_keys(self) -> None:
        a = {"x": 1.0}
        b = {"x": 3.0, "y": 2.0}
        r = pose_lerp(a, b, 0.5)
        self.assertEqual(r, {"x": 2.0, "y": 1.0})
        self.assertEqual(pose_lerp(b, a, 0.5), {"x": 2.0, "y": 1.0})

    def test_coffee_cup(self) -> None:
        c, n, idx = coffee_cup(1.0)
        self.assertEqual(len(c), 48 * 3)
        self.assertEqual(len(n), len(c))
        self.assertEqual(len(idx), 24 * 3)
        self.assertTrue(0 <= min(idx) and max(idx) < len(c) // 3)
        self.assertAlmostEqual(min(c[2::3]), 0.0, places=9)

    def test_surprise_run(self) -> None:
        for mode in ("surprise", "run"):
            a = pose(mode, 0.3, 1.0, 0.0)
            for k in ("hipL", "hipR", "shL", "shR", "neck"):
                self.assertIn(k, a, mode)
        s = pose("surprise", 0.0, 0.0, 0.0)
        self.assertAlmostEqual(s["shL"], 2.5)
        self.assertAlmostEqual(s["neck"], 0.4)
        r0 = pose("run", 0.0, 0.0, 0.0)
        r1 = pose("run", 0.0, math.pi / 2, 0.0)
        self.assertAlmostEqual(r0["hipL"], 0.0)
        self.assertAlmostEqual(r1["hipL"], 0.8)
        self.assertAlmostEqual(r1["hipR"], -0.8)
        self.assertAlmostEqual(r1["shL"], -0.8)
        self.assertAlmostEqual(r1["shR"], 0.8)


def _check_mesh(tc: unittest.TestCase, c: list, n: list, idx: list) -> None:
    """メッシュの座標・法線・index の長さと範囲の整合を検証する。"""
    tc.assertEqual(len(n), len(c))
    tc.assertEqual(len(idx) % 3, 0)
    tc.assertTrue(0 <= min(idx) and max(idx) < len(c) // 3)


class TestProps(unittest.TestCase):
    """熊・花・雪のメッシュ形状を検証する。"""

    def test_bear(self) -> None:
        c, n, idx = bear(2.0)
        _check_mesh(self, c, n, idx)
        self.assertAlmostEqual(min(c[2::3]), 0.0, places=9)
        ext = max(c[1::3]) - min(c[1::3])
        self.assertAlmostEqual(ext / 2.0, 1.1, delta=0.15)

    def test_flower(self) -> None:
        fl = flower(2.0)
        self.assertEqual({k for k, *_ in fl}, {"stem", "petal", "flower_center"})
        zs = []
        for _k, c, n, idx in fl:
            _check_mesh(self, c, n, idx)
            zs += c[2::3]
        self.assertAlmostEqual(min(zs), 0.0, places=9)
        self.assertAlmostEqual(max(zs) / 2.0, 0.35, delta=0.05)

    def test_snow_mesh(self) -> None:
        pts = [(0.0, 0.0, 0.0), (1.0, 2.0, 3.0), (-1.0, 0.5, 2.0)]
        c, n, idx = snow_mesh(pts, 0.2)
        self.assertEqual((len(c), len(n), len(idx)), (18 * 3, 18 * 3, 24 * 3))
        _check_mesh(self, c, n, idx)
        for q in range(0, len(n), 3):
            self.assertAlmostEqual(v_len(tuple(n[q : q + 3])), 1.0, places=9)
        self.assertEqual(snow_coords(pts, 0.2), c)
        for t in range(0, len(idx), 3):
            a, b, d = (tuple(c[3 * idx[t + q] : 3 * idx[t + q] + 3]) for q in range(3))
            nn = v_cross(v_sub(b, a), v_sub(d, a))
            want = tuple(n[3 * idx[t] : 3 * idx[t] + 3])
            self.assertGreater(v_dot(nn, want), 0)


if __name__ == "__main__":
    unittest.main()
