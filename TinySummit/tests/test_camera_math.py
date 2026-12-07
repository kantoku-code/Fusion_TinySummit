# Fusion360API Python module
"""カメラ純粋計算 (追従・周回・FollowCamState) を検証する。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.animation.camera_math import (
    CameraFrame,
    FollowCamState,
    follow_cam_pose,
    orbit_cam_pose,
    orbit_sweep,
)
from TinySummit.config import CAM_DIST_H
from TinySummit.core.vec import Vec, smoothstep, v_dot, v_len, v_sub


class FollowPoseTest(unittest.TestCase):
    """follow_cam_pose の姿勢の幾何を検証する。"""

    def test_pose_geometry(self) -> None:
        h = 1.5
        for r in ((1.0, 0.0, 0.3), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 0.0)):
            for sg in (1.0, -1.0):
                eye, tg = follow_cam_pose((1.0, 2.0, 3.0), r, sg, h)
                self.assertTrue(all(math.isfinite(c) for c in eye + tg))
                self.assertAlmostEqual(tg[2], 3.0 + 0.5 * h, places=9)
                self.assertGreater(eye[2], tg[2])
                off = v_sub(eye, tg)
                self.assertAlmostEqual(
                    math.hypot(off[0], off[1]), CAM_DIST_H * h, places=9
                )
        eye, tg = follow_cam_pose((0.0, 0.0, 0.0), (1.0, 0.0, 0.3), -1.0, h)
        self.assertLess(eye[0], tg[0])
        self.assertAlmostEqual(eye[1], tg[1], places=9)

    def test_wall_outside(self) -> None:
        e, _ = follow_cam_pose(
            (0.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            1.0,
            1.0,
            1.0,
            None,
            (1.0, 0.0, 0.0),
            1.0,
            0.35,
        )
        self.assertGreater(e[0], 0.0)
        self.assertTrue(all(math.isfinite(q) for q in e))


class OrbitTest(unittest.TestCase):
    """smoothstep と周回カメラの軌道を検証する。"""

    def test_smoothstep(self) -> None:
        self.assertEqual(smoothstep(0.0), 0.0)
        self.assertEqual(smoothstep(1.0), 1.0)
        self.assertAlmostEqual(smoothstep(0.5), 0.5, places=12)

    def test_orbit_circle(self) -> None:
        cen = (1.0, 2.0, 3.0)
        e0, t0 = orbit_cam_pose(cen, 0.7, 0.0, 5.0, 2.0)
        e1, _ = orbit_cam_pose(cen, 0.7, 1.0, 5.0, 2.0)
        self.assertLess(v_len(v_sub(e0, e1)), 1e-9)
        self.assertEqual(t0, cen)
        for u in (0.0, 0.3, 0.8, 1.0):
            ee, _ = orbit_cam_pose(cen, 0.7, u, 5.0, 2.0)
            self.assertAlmostEqual(
                math.hypot(ee[0] - cen[0], ee[1] - cen[1]), 5.0, places=9
            )
            self.assertAlmostEqual(ee[2], 5.0, places=9)
        em, _ = orbit_cam_pose((0.0, 0.0, 0.0), 0.0, 0.5, 1.0, 0.0)
        self.assertAlmostEqual(em[0], -1.0, places=9)

    def test_sweep_ends_in_front(self) -> None:
        for az0 in (0.0, 1.0, 3.0, -2.5):
            for azf in (0.0, 0.5, 2.0, -1.0, 3.1):
                sw = orbit_sweep(az0, azf)
                self.assertTrue(2.0 * math.pi <= sw < 4.0 * math.pi)
                ee, _ = orbit_cam_pose((0.0, 0.0, 0.0), az0, 1.0, 3.0, 1.0, sw)
                fh = (math.cos(azf), math.sin(azf), 0.0)
                self.assertGreater(v_dot((ee[0], ee[1], 0.0), fh), 0.0)
                d = abs(math.atan2(ee[1], ee[0]) - azf)
                self.assertTrue(d < 1e-6 or abs(d - 2 * math.pi) < 1e-6)


class FollowCamStateTest(unittest.TestCase):
    """FollowCamState の追従・遮蔽物回避・t_min を検証する。"""

    def test_follow_finite_and_converges(self) -> None:
        h = 1.0
        cam = FollowCamState(h, (10.0, -5.0, 4.0), (0.0, 0.0, 0.0))
        pos, right = (1.0, 2.0, 3.0), (1.0, 0.0, 0.0)
        frame = None
        for _ in range(200):
            frame = cam.follow(pos, right, 1.0 / 30)
            self.assertIsInstance(frame, CameraFrame)
            self.assertTrue(all(math.isfinite(c) for c in frame.eye + frame.target))
        goal_eye, goal_tgt = follow_cam_pose(pos, right, cam.sign, h, 1.0, cam.side)
        self.assertLess(v_len(v_sub(frame.eye, goal_eye)), 1e-6)
        self.assertLess(v_len(v_sub(frame.target, goal_tgt)), 1e-6)
        self.assertEqual((cam.eye, cam.tgt), (frame.eye, frame.target))

    def test_sign_picks_side_near_original_eye(self) -> None:
        cam = FollowCamState(1.0, (-10.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        cam.follow((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 1.0 / 30)
        self.assertEqual(cam.sign, -1.0)

    def _run(
        self, cam: FollowCamState, sec: float, pos: Vec = (0.0, 0.0, 0.0)
    ) -> CameraFrame:
        """cam を sec 秒 (30fps) 進め、有限性を確認して最後のフレームを返す。"""
        frame = None
        for _ in range(int(sec * 30)):
            frame = cam.follow(pos, (1.0, 0.0, 0.0), 1.0 / 30)
            self.assertTrue(all(math.isfinite(c) for c in frame.eye + frame.target))
        assert frame is not None
        return frame

    def test_avoid_goes_around_occluder(self) -> None:
        # +X 側 (既定側) と真横 (90°) を遮る壁
        state = {"wall": True}

        def ray_hit(a: Vec, b: Vec, t_min: float) -> float | None:
            """壁がある間、b の x が a の x - 0.5 より大きい視線を遮る代役。"""
            return 0.5 if state["wall"] and b[0] > a[0] - 0.5 else None

        cam = FollowCamState(1.0, (10.0, 0.0, 0.0), (0.0, 0.0, 0.0), ray_hit)
        frame = self._run(cam, 5.0)
        self.assertEqual(cam.sign, 1.0)
        self.assertNotEqual(cam.goal, (0.0, 0.0))
        self.assertLess(frame.eye[0], frame.target[0] - 0.5)
        self.assertIsNone(ray_hit(frame.target, frame.eye, 0.0))
        # 遮蔽が消えると CAM_RETURN_S 後に既定位置へ戻る
        state["wall"] = False
        self._run(cam, 0.5)
        self.assertNotEqual(cam.goal, (0.0, 0.0))
        frame = self._run(cam, 6.0)
        self.assertEqual(cam.goal, (0.0, 0.0))
        goal_eye, _ = follow_cam_pose((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 1.0, 1.0)
        self.assertLess(v_len(v_sub(frame.eye, goal_eye)), 1e-3)

    def test_avoid_raises_when_sides_blocked(self) -> None:
        # 水平方向はすべて遮られ、上からだけ見える
        def ray_hit(a: Vec, b: Vec, t_min: float) -> float | None:
            """急な上向きの視線だけ通し、他を遮る代役。"""
            return None if b[2] - a[2] > 0.5 * v_len(v_sub(b, a)) else 0.5

        cam = FollowCamState(1.0, (10.0, 0.0, 0.0), (0.0, 0.0, 0.0), ray_hit)
        frame = self._run(cam, 5.0)
        self.assertGreater(cam.goal[1], 0.0)
        self.assertIsNone(ray_hit(frame.target, frame.eye, 0.0))

    def test_avoid_closes_in_when_all_blocked(self) -> None:
        cam = FollowCamState(
            1.0, (10.0, 0.0, 0.0), (0.0, 0.0, 0.0), lambda a, b, t: 0.5
        )
        frame = self._run(cam, 5.0)
        self.assertAlmostEqual(cam.dist_goal, 0.425)
        off = v_sub(frame.eye, frame.target)
        self.assertLess(math.hypot(off[0], off[1]), 0.5 * CAM_DIST_H)
        self.assertGreater(math.hypot(off[0], off[1]), 0.4 * CAM_DIST_H)

    def test_t_min_skips_near_ground(self) -> None:
        seen: list[float] = []

        def ray_hit(a: Vec, b: Vec, t_min: float) -> float | None:
            """渡された t_min を記録して常に遮らない代役。"""
            seen.append(t_min)
            return None

        cam = FollowCamState(2.0, (10.0, 0.0, 0.0), (0.0, 0.0, 0.0), ray_hit)
        self._run(cam, 0.2)
        self.assertTrue(seen)
        self.assertTrue(all(0.0 < t < 0.5 for t in seen))

    def test_set_stores_pose(self) -> None:
        cam = FollowCamState(1.0, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0))
        f = cam.set((5.0, 5.0, 5.0), (1.0, 2.0, 3.0))
        self.assertEqual((f.eye, f.target), ((5.0, 5.0, 5.0), (1.0, 2.0, 3.0)))
        self.assertEqual((cam.eye, cam.tgt), ((5.0, 5.0, 5.0), (1.0, 2.0, 3.0)))


if __name__ == "__main__":
    unittest.main()
