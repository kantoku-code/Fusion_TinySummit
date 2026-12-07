# Fusion360API Python module
"""ビューポートカメラの書き込みと復元を行う CameraRig を提供する。"""

from __future__ import annotations

from typing import Any

import adsk.core as core

from ..animation.camera_math import CameraFrame
from ..core.frame import to_internal, to_world
from ..core.vec import Vec, v_len, v_sub

_MAX_FAILS = 3


class CameraRig:
    """元カメラを保存し、フレームごとにカメラへ書き込む。失敗が続けば無効化する。"""

    def __init__(self, app: Any, y_up: bool = False) -> None:
        """アクティブなビューポートと元カメラを保存する。"""
        self.app = app
        self.y_up = y_up
        self.vp = app.activeViewport
        self.doc = app.activeDocument
        self.orig_cam = self.vp.camera  # コピー。restore で復元
        self.enabled = True
        self.failures = 0

    def start_pose(self) -> tuple[Vec, Vec]:
        """現在のカメラの (eye, target) を内部座標で返す。"""
        cam = self.vp.camera
        eye = (cam.eye.x, cam.eye.y, cam.eye.z)
        tgt = (cam.target.x, cam.target.y, cam.target.z)
        return to_internal(eye, self.y_up), to_internal(tgt, self.y_up)

    def apply(self, frame: CameraFrame | None) -> None:
        """カメラへ直接適用する (平滑なし)。失敗が 3 回続いたら無効化する。"""
        if frame is None or not self.enabled:
            return
        try:
            eye = to_world(frame.eye, self.y_up)
            tgt = to_world(frame.target, self.y_up)
            up = to_world((0.0, 0.0, 1.0), self.y_up)
            cam = self.vp.camera
            cam.isSmoothTransition = False
            cam.eye = core.Point3D.create(*eye)
            cam.target = core.Point3D.create(*tgt)
            cam.upVector = core.Vector3D.create(*up)
            try:
                if cam.cameraType == core.CameraTypes.OrthographicCameraType:
                    cam.viewExtents = v_len(v_sub(eye, tgt)) * 0.6
            except Exception:
                pass
            self.vp.camera = cam
            self.failures = 0
        except Exception:
            self.failures += 1
            if self.failures >= _MAX_FAILS:
                self.enabled = False

    def restore(self) -> None:
        """同じドキュメントがアクティブなときだけ元のカメラへ戻す。例外は出さない。"""
        try:
            if self.orig_cam is None or not (self.app.activeDocument == self.doc):
                return
            self.orig_cam.isSmoothTransition = False
            self.vp.camera = self.orig_cam
        except Exception:
            pass
