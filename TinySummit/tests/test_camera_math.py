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
from TinySummit.core.vec import smoothstep, v_dot, v_len, v_sub


class FollowPoseTest(unittest.TestCase):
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

    def test_set_stores_pose(self) -> None:
        cam = FollowCamState(1.0, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0))
        f = cam.set((5.0, 5.0, 5.0), (1.0, 2.0, 3.0))
        self.assertEqual((f.eye, f.target), ((5.0, 5.0, 5.0), (1.0, 2.0, 3.0)))
        self.assertEqual((cam.eye, cam.tgt), ((5.0, 5.0, 5.0), (1.0, 2.0, 3.0)))


if __name__ == "__main__":
    unittest.main()
