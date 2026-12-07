# Fusion360API Python module
"""登攀から登頂演出までのフレーム単位の状態機械 (a1 animate_climb / animate_summit の移植) を定義する。"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum

from ..character.model import ARM_TIP, part_matrices
from ..character.poses import pose, pose_lerp
from ..config import (
    AIR_HANG_H,
    CAM_DIST_H,
    FPS,
    ORBIT_SEC,
    T_ARRIVAL,
    T_CELEBRATE,
    T_PLANT,
    T_READY,
    UP,
)
from ..core.matrix import M16, m_apply, m_frame, m_mul, m_trans
from ..core.track import Track, is_air
from ..core.vec import (
    ZERO,
    Vec,
    clamp01,
    orth,
    smoothstep,
    v_add,
    v_cross,
    v_lerp,
    v_norm,
    v_scale,
    v_sub,
)
from .camera_math import CameraFrame, FollowCamState, orbit_cam_pose, orbit_sweep
from .hooks import Hooks
from .orientation import climb_dirs, orient_to
from .schedule import RopeFrame, Seg, rope_shape, sched_find, seg_state

__all__ = [
    "CameraFrame",
    "ClimbStateMachine",
    "FlagFrame",
    "FrameOutput",
    "Phase",
    "RopeFrame",
]

_CAM_MAX_FAILS = 3  # カメラ計算の連続失敗でカメラを無効にする回数


class Phase(Enum):
    """演出の段階。"""

    READY = "ready"
    CLIMB = "climb"
    ARRIVAL = "arrival"
    PLANT = "plant"
    CELEBRATE = "celebrate"
    DONE = "done"


@dataclass
class FlagFrame:
    """旗の 1 フレーム (a1 Flag.update(t, m16) の引数)。"""

    t: float
    matrix: M16


@dataclass
class FrameOutput:
    """1 フレームの描画指示。

    rope: None はロープを消す。rope_keep が True のとき rope は None だが、
    直前のロープ表示をそのまま保持する (a1 は update_rope 例外時に前の表示を残した)。
    flag: None は旗に触れない。camera: None はカメラに触れない。
    """

    phase: Phase
    parts: dict[str, M16]
    rope: RopeFrame | None
    flag: FlagFrame | None
    camera: CameraFrame | None
    rope_keep: bool = False


class ClimbStateMachine:
    """update(now) を毎フレーム呼ぶと FrameOutput を返す、登攀から登頂演出までの状態機械。"""

    def __init__(
        self,
        track: Track,
        sections: list,
        schedule: list[Seg],
        H: float,
        snap: Callable[[Vec], Vec] | None,
        camera: FollowCamState | None,
        hooks: Hooks | None = None,
    ) -> None:
        self.track = track
        self.sections = sections
        self.sched = schedule
        self.H = H
        self.snap = snap
        self.camera = camera
        self.hooks = hooks
        self.phase = Phase.READY
        self.finished = False
        self.frames = 0
        self.climb_time = 0.0
        self.camera_enabled = True
        self.camera_math_failures = 0
        self.rope_errors = 0
        self.end_pos: Vec | None = None
        self.end_state: tuple | None = None
        self._started = False
        self._part = "climb"  # "climb" / "summit"
        self._total = schedule[-1][2] if schedule else 0.0
        self._t_start = 0.0
        self._last = 0.0
        self._state: tuple | None = None
        self._walk_t0: float | None = None
        self._ph = 0.0
        self._s_prev: float | None = None
        self._pos: Vec = (0.0, 0.0, 0.0)
        self._out: FrameOutput | None = None
        self._rope_shown = False
        # summit 用
        self._root: M16 = []
        self._right: Vec = ZERO
        self._flag_frame: M16 = []
        self._orbit = False
        self._t_total = 0.0
        self._center: Vec = ZERO
        self._orb: tuple | None = None
        self._orb_done = False
        self._az_front = 0.0
        self._cam_cons_fail = 0
        self._summit_started = False

    # --- 内部補助 ---
    def _enter(self, phase: Phase, now: float) -> None:
        """段階を切り替え、hooks へ phase_exit / phase_enter を通知する。"""
        if self._started and phase == self.phase:
            return
        old = self.phase
        first = not self._started
        self._started = True
        self.phase = phase
        if self.hooks is not None:
            if not first:
                self.hooks.publish("phase_exit", phase=old, now=now)
            self.hooks.publish("phase_enter", phase=phase, now=now)

    def _cam(self, fn: Callable[..., CameraFrame], *args: object) -> CameraFrame | None:
        """カメラ計算を呼び、例外は連続 3 回でカメラを無効にして None を返す。"""
        try:
            frame = fn(*args)
        except Exception:
            self._cam_cons_fail += 1
            self.camera_math_failures += 1
            if self._cam_cons_fail >= _CAM_MAX_FAILS:
                self.camera_enabled = False
            return None
        self._cam_cons_fail = 0
        return frame

    def _emit(self, out: FrameOutput, now: float) -> FrameOutput:
        self._out = out
        self.frames += 1
        if self.hooks is not None:
            self.hooks.publish("frame", output=out, now=now)
        return out

    # --- 公開 ---
    def update(self, now: float) -> FrameOutput:
        """now (秒) 時点のフレームを計算して返す。"""
        if self.finished and self._out is not None:
            return self._out
        if self._part == "climb":
            return self._update_climb(now)
        return self._update_summit(now)

    # --- 登攀 (a1 animate_climb のループ 1 反復) ---
    def _update_climb(self, now: float) -> FrameOutput:
        track, H, sched = self.track, self.H, self.sched
        total = self._total
        if not self._started:
            self._t_start = self._last = now
            self._enter(Phase.READY, now)
        t = now - self._t_start
        dt = (now - self._last) if self._state is not None else 1.0 / FPS
        self._last = now
        tw = max(0.0, t - T_READY)
        done = tw >= total
        sec = -1
        if t < T_READY:
            kind, s, u = "ready", 0.0, 0.0
        else:
            if self._walk_t0 is None:
                self._walk_t0 = now
                self._enter(Phase.CLIMB, now)
            if sched:
                seg = sched_find(sched, tw)
                kind, s, u = seg_state(seg, tw)
                sec = seg[5]
            else:
                kind, s, u = "walk", 0.0, 1.0
        c = {
            "rope_setup": smoothstep(u),
            "rope": 1.0,
            "rope_stow": 1.0 - smoothstep(u),
        }.get(kind, 0.0)
        pos, tan, nrm, k = track.sample(s)
        asc = self.sections[sec][2] if sec >= 0 else True
        air = sec >= 0 and is_air(self.sections[sec])
        up_w = v_norm(v_lerp(UP, nrm, k))
        if air:  # 空中: ロープにぶら下がり、頭は上、進行方向は接線
            up_t = v_norm(v_lerp(up_w, UP, c))
            if up_t == ZERO:
                up_t = UP
            state = orient_to(self._state, up_t, tan, dt)
            self._state = state
            pos = v_sub(pos, v_scale(UP, AIR_HANG_H * H * c))
        else:
            fwd_c, up_c = climb_dirs(nrm, tan, asc)
            up_t = v_norm(v_lerp(up_w, up_c, c)) if c > 0.0 else up_w
            tan_w = tan
            if (
                not asc and c > 0.0
            ):  # 降り区間: 歩行側の接線を 180 度回して、登攀側へ縮退なく移行する
                r = min(1.0, 2.0 * c)
                sd = v_cross(up_w, tan)
                tan_w = v_add(
                    v_scale(tan, math.cos(math.pi * r)),
                    v_scale(sd, math.sin(math.pi * r)),
                )
            state = orient_to(self._state, up_t, v_lerp(tan_w, fwd_c, c), dt)
            self._state = state
            pos = v_add(pos, v_scale(nrm, 0.18 * H * c))
        root = m_frame(pos, state[0], state[1], state[2])
        if self._s_prev is not None:
            stride = (0.4 if kind == "rope" else 0.6) * H
            self._ph += 2.0 * math.pi * abs(s - self._s_prev) / stride
        self._s_prev = s
        ph = self._ph
        bob = 0.0
        if kind == "ready" or done:
            angles = pose("ready", t, 0.0, 0.0)
        elif kind == "walk":
            angles = pose("walk", t, ph, k)
            bob = 0.03 * H * abs(math.sin(ph))
        elif kind == "rope":
            angles = pose("climb", t, ph, k)
        else:
            pw, pc = pose("walk", t, ph, k), pose("climb", t, ph, k)
            angles = pose_lerp(pw, pc, c)
            if kind == "rope_setup":
                angles["shR"] = (
                    pw["shR"] + (-0.8 - pw["shR"]) * smoothstep(2.0 * u)
                    if u < 0.5
                    else -0.8 + (pc["shR"] + 0.8) * smoothstep(2.0 * u - 1.0)
                )
        parts = part_matrices(root, angles, bob, H)
        rope: RopeFrame | None = None
        rope_keep = False
        if sec >= 0 and not done:
            hand = m_apply(
                parts["armR"], (ARM_TIP[0] * H, ARM_TIP[1] * H, ARM_TIP[2] * H)
            )
            try:
                rope = rope_shape(track, self.sections, kind, u, sec, s, hand, H)
                self._rope_shown = True
            except Exception:
                self.rope_errors += 1
                rope_keep = True
        else:
            self._rope_shown = False
        camera: CameraFrame | None = None
        if self.camera is not None and self.camera_enabled:
            cam_r = v_norm(v_cross(tan, up_w)) if sec >= 0 else state[0]
            if cam_r == ZERO:
                cam_r = state[0]
            camera = self._cam(
                self.camera.follow,
                pos,
                cam_r,
                dt,
                1.0,
                nrm,
                c,
                v_norm(v_lerp(UP, state[2], c)),
            )
        out = FrameOutput(self.phase, parts, rope, None, camera, rope_keep)
        self._emit(out, now)
        self._pos = pos
        if done:
            self.climb_time = now - (self._walk_t0 or self._t_start)
            self.end_pos, self.end_state = pos, state
            self._begin_summit()
        return out

    # --- 登頂 (a1 animate_summit の準備) ---
    def _begin_summit(self) -> None:
        H = self.H
        pos = self.end_pos
        assert pos is not None and self.end_state is not None
        right, fwd, up = self.end_state
        self._right = right
        self._root = m_frame(pos, right, fwd, up)
        fh = orth(fwd, UP)
        if fh == ZERO:
            fh = (0.0, 1.0, 0.0)
        fbase = v_add(pos, v_scale(right, 0.35 * H))
        if self.snap is not None:
            try:
                fbase = self.snap(fbase)
            except Exception:
                pass
        self._flag_frame = m_frame(fbase, v_norm(v_cross(fh, UP)), fh, UP)
        self._orbit = bool(self.camera is not None and self.camera_enabled)
        self._t_total = T_ARRIVAL + (
            max(T_PLANT + T_CELEBRATE, ORBIT_SEC)
            if self._orbit
            else T_PLANT + T_CELEBRATE
        )
        self._center = v_add(pos, v_scale(UP, 0.5 * H))
        self._orb = None
        self._orb_done = False
        self._az_front = math.atan2(fh[1], fh[0])
        self._part = "summit"
        self._summit_started = False

    def _update_summit(self, now: float) -> FrameOutput:
        H = self.H
        if not self._summit_started:
            self._t_start = self._last = now
            self._summit_started = True
        t = now - self._t_start
        dt, self._last = now - self._last, now
        if t >= self._t_total:
            self._enter(Phase.DONE, now)
            self.finished = True
            prev = self._out
            assert prev is not None
            self._out = replace(prev, phase=Phase.DONE)
            return self._out
        bob = 0.0
        if t < T_ARRIVAL:
            self._enter(Phase.ARRIVAL, now)
            angles = pose("stand", t, 0.0, 0.0)
        elif t < T_ARRIVAL + T_PLANT:
            self._enter(Phase.PLANT, now)
            angles = pose("plant", t, 0.0, 0.0)
        else:
            self._enter(Phase.CELEBRATE, now)
            tc = t - T_ARRIVAL - T_PLANT
            angles = pose("celebrate", tc, 0.0, 0.0)
            bob = 0.1 * H * abs(math.sin(6.0 * tc))
        parts = part_matrices(self._root, angles, bob, H)
        flag: FlagFrame | None = None
        if t >= T_ARRIVAL:
            u = clamp01((t - T_ARRIVAL) / T_PLANT)
            u = u * u * (3.0 - 2.0 * u)
            flag = FlagFrame(
                t, m_mul(self._flag_frame, m_trans((0.0, 0.0, -1.3 * H * (1.0 - u))))
            )
        camera: CameraFrame | None = None
        cam = self.camera
        if cam is not None:
            if self._orbit and t >= T_ARRIVAL and self.camera_enabled:
                el = t - T_ARRIVAL
                center = self._center
                if self._orb is None:  # 現在の視点から滑らかに開始。終点は顔の正面側
                    off = v_sub(cam.eye, center)
                    az0 = math.atan2(off[1], off[0])
                    sweep = orbit_sweep(az0, self._az_front)
                    orb_sec = ORBIT_SEC * sweep / (2.0 * math.pi)
                    self._orb = (
                        az0,
                        math.hypot(off[0], off[1]),
                        off[2],
                        cam.tgt,
                        sweep,
                        orb_sec,
                    )
                    self._t_total = T_ARRIVAL + max(T_PLANT + T_CELEBRATE, orb_sec)
                orb = self._orb
                if el < orb[5] or not self._orb_done:
                    uo = clamp01(el / orb[5])
                    e = smoothstep(el / 0.8)
                    R = CAM_DIST_H * H * 1.4
                    fin = smoothstep((uo - 0.7) / 0.3)
                    r = orb[1] + (R - orb[1]) * e
                    hgt = orb[2] + ((0.35 - 0.15 * fin) * R - orb[2]) * e
                    eye, tgt = orbit_cam_pose(center, orb[0], uo, r, hgt, orb[4])
                    tgt = v_add(tgt, v_scale(UP, 0.3 * H * fin))
                    camera = self._cam(cam.set, eye, v_lerp(orb[3], tgt, e))
                    if uo >= 1.0:
                        self._orb_done = True
            elif self.camera_enabled:
                tc = clamp01((t - T_ARRIVAL - T_PLANT) / T_CELEBRATE)
                camera = self._cam(
                    cam.follow,
                    self._pos,
                    self._right,
                    max(dt, 1.0 / FPS),
                    1.0 + 0.4 * tc * tc * (3.0 - 2.0 * tc),
                )
        out = FrameOutput(self.phase, parts, None, flag, camera)
        return self._emit(out, now)
