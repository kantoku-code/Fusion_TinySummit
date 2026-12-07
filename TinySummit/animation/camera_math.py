# Fusion360API Python module
"""カメラ位置の純粋計算 (追従・周回・平滑状態) を定義する。"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from ..config import CAM_CHECK_S, CAM_DIST_H, CAM_MIN_DIST_H, CAM_RETURN_S, UP
from ..core.vec import (
    ZERO,
    Vec,
    orth,
    smoothstep,
    v_add,
    v_dot,
    v_len,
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
    *,
    az: float = 0.0,
    dist_k: float = 1.0,
) -> tuple:
    """(eye, target)。target = pos + UP*0.5H、eye は ±右方向へ CAM_DIST_H*H、少し上から。

    az: 視線方向を UP 周りに回す角 (遮蔽回避の回り込み)。dist_k: 距離の倍率。
    """
    target = v_add(pos, v_scale(tup, 0.5 * H))
    side = v_scale(side_dir(right, prev), sign)
    if out is not None and c > 0.0:  # ロープ区間: 壁の外側から斜めに見る
        sv = v_norm(v_add(side, v_scale((out[0], out[1], 0.0), c)))
        side = sv if sv != ZERO else side
    if az:
        ca, sa = math.cos(az), math.sin(az)
        side = (ca * side[0] - sa * side[1], sa * side[0] + ca * side[1], side[2])
    d = CAM_DIST_H * H * scale * dist_k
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


RayHit = Callable[[Vec, Vec, float], "float | None"]

# 遮蔽時に試す (回り込み角, 追加 lift)。横に回り込む → 上から見下ろす の順
_SIDE_DEG = (30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180)
_UP_DEG = (0, 45, -45, 90, -90)
_AVOID: tuple = (
    *((math.radians(a), 0.0) for a in _SIDE_DEG),
    *((math.radians(a), 0.8) for a in _UP_DEG),
    (0.0, 1.8),
)
_AVOID_RATE = 2.5  # 回避角・lift・距離の平滑速度 (1/s)
_HEAD_H = 0.4  # 可視判定の頭の点 = target + tup * この値 * H
_NEAR_H = 0.25  # 登山者の近く (足元の斜面) の交差は無視する距離 (H 単位)


def _wrap(a: float) -> float:
    """角度を [-pi, pi) へ。"""
    return (a + math.pi) % (2.0 * math.pi) - math.pi


class FollowCamState:
    """元カメラから指数平滑で側面カメラへ移行する追従状態 (a1 FollowCam の adsk 無し部分)。

    ray_hit(a, b, t_min) を渡すと、登山者が山に隠れたとき見える位置へ回り込む。
    ray_hit は線分 a→b の最初の交差の割合 (t_min より先) か None を返す。
    """

    def __init__(
        self, H: float, eye: Vec, tgt: Vec, ray_hit: RayHit | None = None
    ) -> None:
        """追従カメラの視点・注視点・平滑状態を初期化する。"""
        self.H = H
        self.orig_eye: Vec = eye
        self.eye: Vec = eye
        self.tgt: Vec = tgt
        self.sign: float | None = None
        self.side: Vec | None = None
        self.ray_hit = ray_hit
        self.goal: tuple[float, float] = (0.0, 0.0)  # 目標の (回り込み角, 追加 lift)
        self.dist_goal = 1.0  # 目標の距離倍率
        self.az = 0.0  # 平滑後の回り込み角
        self.dl = 0.0  # 平滑後の追加 lift
        self.dk = 1.0  # 平滑後の距離倍率
        self._chk = 0.0  # 次の可視判定までの時間
        self._since = 0.0  # 前回の可視判定からの経過時間
        self._clear = 0.0  # 回避中に既定位置が見え続けている時間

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
        sign, side = self.sign, self.side

        def pose(daz: float, dl: float, dk: float = 1.0) -> tuple:
            """回り込み角・lift・距離倍率を加えたカメラ姿勢 (eye, tgt) を求める。"""
            return follow_cam_pose(
                pos, right, sign, self.H, scale, side, nrm, c, lift + dl, tup,
                az=daz, dist_k=dk,
            )  # fmt: skip

        if self.ray_hit is not None:
            self._since += dt
            self._chk -= dt
            if self._chk <= 0.0:
                self._chk = CAM_CHECK_S
                self._choose(pose, tup, scale)
                self._since = 0.0
            a2 = min(1.0, _AVOID_RATE * dt)
            self.az = _wrap(self.az + _wrap(self.goal[0] - self.az) * a2)
            self.dl += (self.goal[1] - self.dl) * a2
            self.dk += (self.dist_goal - self.dk) * a2
        eye, tgt = pose(self.az, self.dl, self.dk)
        a = min(1.0, 3.0 * dt)
        eye = v_lerp(self.eye, eye, a)
        tgt = v_lerp(self.tgt, tgt, a)
        return self.set(eye, tgt)

    def _first_hit(self, eye: Vec, tgt: Vec, tup: Vec) -> float | None:
        """胸 (tgt) と頭から eye を見通す。どちらかが見えれば None、両方遮られたら胸の交差割合。"""
        ray_hit = self.ray_hit
        assert ray_hit is not None
        hit = None
        for i, p in enumerate((tgt, v_add(tgt, v_scale(tup, _HEAD_H * self.H)))):
            dist = v_len(v_sub(eye, p))
            if dist < 1e-12:
                return None
            f = ray_hit(p, eye, min(0.5, _NEAR_H * self.H / dist))
            if f is None:
                return None
            if i == 0:
                hit = f
        return hit

    def _choose(self, pose: Callable[..., tuple], tup: Vec, scale: float) -> None:
        """可視判定を行い、目標の (回り込み角, 追加 lift, 距離倍率) を決める。"""
        default = (0.0, 0.0)

        def visible(cand: tuple[float, float]) -> bool:
            """候補の姿勢から登山者が見えるか (遮蔽されないか) を返す。"""
            eye, tgt = pose(*cand)
            return self._first_hit(eye, tgt, tup) is None

        def_ok = visible(default)
        if self.goal == default:
            if def_ok:
                self.dist_goal = 1.0
                return
        else:
            if def_ok:
                self._clear += self._since
                if self._clear >= CAM_RETURN_S:
                    self.goal, self.dist_goal, self._clear = default, 1.0, 0.0
                    return
            else:
                self._clear = 0.0
            if visible(self.goal):
                self.dist_goal = 1.0
                return
            if def_ok:  # 回避先が隠れたが既定位置は見える
                self.goal, self.dist_goal, self._clear = default, 1.0, 0.0
                return
        # 目標が隠れた: 横に回り込む → 上から見下ろす
        for cand in _AVOID:
            if cand != self.goal and visible(cand):
                self.goal, self.dist_goal, self._clear = cand, 1.0, 0.0
                return
        # どこからも見えない: 遮る面の手前まで寄る
        eye, tgt = pose(*self.goal)
        f = self._first_hit(eye, tgt, tup)
        k_min = min(1.0, CAM_MIN_DIST_H / (CAM_DIST_H * max(scale, 1e-6)))
        self.dist_goal = 1.0 if f is None else max(k_min, 0.85 * f)

    def set(self, eye: Vec, tgt: Vec) -> CameraFrame:
        """平滑なしで姿勢を保持し、適用用の CameraFrame を返す。"""
        self.eye, self.tgt = eye, tgt
        return CameraFrame(eye, tgt)
