# Fusion360API Python module
"""カメラ位置の純粋計算 (追従・周回・平滑状態) を定義する。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..config import CAM_DIST_H, UP
from ..core.vec import (
    ZERO,
    Vec,
    orth,
    smoothstep,
    v_add,
    v_dot,
    v_lerp,
    v_norm,
    v_scale,
    v_sub,
)


@dataclass
class CameraFrame:
    """カメラへ適用する視点と注視点。"""

    eye: Vec
    target: Vec


def side_dir(right: Vec, prev: Vec | None = None) -> Vec:
    """right の水平成分 (正規化)。退化なら prev、無ければ X 軸。"""
    h = orth(right, UP)
    if h != ZERO:
        return h
    return prev if prev is not None else (1.0, 0.0, 0.0)


def follow_cam_pose(
    pos: Vec,
    right: Vec,
    sign: float,
    H: float,
    scale: float = 1.0,
    prev: Vec | None = None,
    out: Vec | None = None,
    c: float = 0.0,
    lift: float = 0.35,
    tup: Vec = UP,
) -> tuple:
    """(eye, target)。target = pos + UP*0.5H、eye は ±右方向へ CAM_DIST_H*H、少し上から。"""
    target = v_add(pos, v_scale(tup, 0.5 * H))
    side = v_scale(side_dir(right, prev), sign)
    if out is not None and c > 0.0:  # ロープ区間: 壁の外側から斜めに見る
        sv = v_norm(v_add(side, v_scale((out[0], out[1], 0.0), c)))
        side = sv if sv != ZERO else side
    d = CAM_DIST_H * H * scale
    eye = v_add(v_add(target, v_scale(side, d)), v_scale(UP, lift * d))
    return eye, target


def orbit_sweep(start_az: float, az_front: float) -> float:
    """1 周 + 終点方位 az_front までの反時計回りの余り。[2pi, 4pi)。"""
    return 2.0 * math.pi + ((az_front - start_az) % (2.0 * math.pi))


def orbit_cam_pose(
    center: Vec,
    start_az: float,
    u: float,
    radius: float,
    height: float,
    sweep: float = 2.0 * math.pi,
) -> tuple:
    """center 周りを上から見て反時計回りに 1 周 (smoothstep)。(eye, target) を返す。"""
    ang = start_az + sweep * smoothstep(u)
    eye = (
        center[0] + radius * math.cos(ang),
        center[1] + radius * math.sin(ang),
        center[2] + height,
    )
    return eye, center


class FollowCamState:
    """元カメラから指数平滑で側面カメラへ移行する追従状態 (a1 FollowCam の adsk 無し部分)。"""

    def __init__(self, H: float, eye: Vec, tgt: Vec) -> None:
        self.H = H
        self.orig_eye: Vec = eye
        self.eye: Vec = eye
        self.tgt: Vec = tgt
        self.sign: float | None = None
        self.side: Vec | None = None

    def follow(
        self,
        pos: Vec,
        right: Vec,
        dt: float,
        scale: float = 1.0,
        nrm: Vec | None = None,
        c: float = 0.0,
        tup: Vec = UP,
    ) -> CameraFrame:
        """a1 FollowCam.update と同じ平滑計算。eye/tgt は返却前に更新する。"""
        self.side = side_dir(right, self.side)
        if self.sign is None:  # 開始時に一度だけ、元カメラに近い側を選ぶ
            self.sign = (
                1.0 if v_dot(self.side, v_sub(self.orig_eye, pos)) >= 0 else -1.0
            )
        lift = (
            0.35 if nrm is None else 0.35 - 0.7 * c * max(0.0, -nrm[2])
        )  # 天井では下から見上げる
        eye, tgt = follow_cam_pose(
            pos, right, self.sign, self.H, scale, self.side, nrm, c, lift, tup
        )
        a = min(1.0, 3.0 * dt)
        eye = v_lerp(self.eye, eye, a)
        tgt = v_lerp(self.tgt, tgt, a)
        return self.set(eye, tgt)

    def set(self, eye: Vec, tgt: Vec) -> CameraFrame:
        """平滑なしで姿勢を保持し、適用用の CameraFrame を返す。"""
        self.eye, self.tgt = eye, tgt
        return CameraFrame(eye, tgt)
