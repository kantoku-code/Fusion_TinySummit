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
    HIKE_DEG,
    MOTION_HYST_DEG,
    ORBIT_SEC,
    SCRAMBLE_DEG,
    T_ARRIVAL,
    T_BEAR_FLEE,
    T_BEAR_SURPRISE,
    T_CELEBRATE,
    T_COFFEE,
    T_FLAG_DRAW,
    T_IDLE,
    T_PLANT,
    T_READY,
    T_SPAWN,
    T_WAVE,
    TITLE_HEIGHT_H,
    UP,
)
from ..core.matrix import M16, m_apply, m_frame, m_mul, m_rot_x, m_scale, m_trans
from ..core.track import Track, is_air
from ..core.vec import (
    ZERO,
    Vec,
    clamp01,
    orth,
    smoothstep,
    v_add,
    v_cross,
    v_dot,
    v_lerp,
    v_norm,
    v_scale,
    v_sub,
)
from .camera_math import CameraFrame, FollowCamState, orbit_cam_pose, orbit_sweep
from .events import snow_flakes, snow_table
from .hooks import Hooks
from .orientation import climb_dirs, orient_to
from .schedule import RopeFrame, Seg, rope_shape, sched_find, seg_state

__all__ = [
    "CameraFrame",
    "ClimbStateMachine",
    "FlagFrame",
    "FrameOutput",
    "Motion",
    "Phase",
    "RopeFrame",
    "SUMMIT_SHOW",
    "WaveStateMachine",
    "classify_motion",
]

_CAM_MAX_FAILS = 3  # カメラ計算の連続失敗でカメラを無効にする回数

SUMMIT_SHOW = T_FLAG_DRAW + T_PLANT + T_CELEBRATE + T_IDLE  # 登頂後の演出時間 (到着を除く)

_GAIT_TAU = 0.15  # 歩行モード重みと lean 目標の平滑化時定数 (s)
_LEAN_COMP = 0.5  # up_w による後傾の打ち消し率
_LEAN_DESC = 0.5  # 下りでの前傾目標の倍率 (負方向)
_LEAN_DIR = 0.15  # 登り下り判定の飽和幅 (rad)
_LEAN_MIN, _LEAN_MAX = -0.6, 0.9  # lean クランプ (rad)
_SPAWN_MIN_SCALE = 0.05  # SPAWN のスケール下限
_EV_EPS = 1e-9  # イベント区間の t0 一致判定
_BEAR_POP = 0.3  # 熊の出現・退場の拡縮時間 (s)
_BEAR_BLEND = 0.15  # 熊イベント中のポーズ切替時間 (s)
_BEAR_JUMP_H = 0.35  # 驚いて跳ぶ高さ (H 単位)
_BEAR_TURN = 0.5  # 逃げた後に振り向く時間 (s)
_RUN_STRIDE_H = 0.8  # 逃げるときの歩幅 (H 単位)
_FLOWER_POP = 0.5  # 花の出現・しゃがみの時間 (s)
_SNOW_SEED = 7
_HOLD_RAMP = 0.25  # rest の入り・出ブレンド (s)
_SIT_DROP_H = 0.28  # 座るとき root を下げる量 (H 単位)
_CUP_TILT = 0.7  # 飲むときのカップの最大傾き (rad)
_CUP_GRIP_H = 0.045  # 手からカップ底面までの距離 (H 単位)
_CUP_FWD_H = 0.03  # カップを拳の少し前に出す量 (H 単位)
_FLAG_APPEAR_U = 0.45  # 取り出し進行度がこれ以上で旗を出す
_FLAG_HAND_SCALE = 0.6  # 手持ち中の旗の縮尺
_FLAG_GRIP_H = 0.3  # 旗竿ローカル (縮尺前) の握り高さ (H 単位)
_DRAW_BLEND_U = 0.15  # stand -> draw_flag ブレンド幅 (u)
_CEL_BLEND = 0.25  # plant -> celebrate ブレンド (s)
_IDLE_BLEND = 0.4  # celebrate -> idle ブレンド (s)
_IDLE_YAW_AMP = 0.4  # IDLE の見回し振幅 (rad)
_IDLE_YAW_PERIOD = 3.0  # IDLE の見回し周期 (s)
_START_BLEND = 0.25  # CLIMB 開始時に ready ポーズから歩行ポーズへ移る時間 (s)
_WAVE_BLEND = 0.3  # 手振りの入り・出ブレンド (s)

_T_DRAW0 = T_ARRIVAL
_T_PLANT0 = T_ARRIVAL + T_FLAG_DRAW
_T_CEL0 = _T_PLANT0 + T_PLANT
_T_IDLE0 = _T_CEL0 + T_CELEBRATE


class Phase(Enum):
    """演出の段階。"""

    SPAWN = "spawn"
    READY = "ready"
    CLIMB = "climb"
    ARRIVAL = "arrival"
    PLANT = "plant"
    CELEBRATE = "celebrate"
    IDLE = "idle"
    WAVE = "wave"
    DONE = "done"


class Motion(Enum):
    """CLIMB 中の動作の種類 (Phase.CLIMB の意味は変えず、これで区別する)。"""

    WALK = "walk"
    HIKE = "hike"
    SCRAMBLE = "scramble"
    ROPE = "rope"
    REST = "rest"
    COFFEE = "coffee"
    BEAR = "bear"
    FLOWER = "flower"


_GAITS = (Motion.WALK, Motion.HIKE, Motion.SCRAMBLE)
_GAIT_POSE = {Motion.WALK: "walk", Motion.HIKE: "hike", Motion.SCRAMBLE: "scramble"}
_LEAN = {Motion.WALK: 0.0, Motion.HIKE: 0.25, Motion.SCRAMBLE: 0.6}  # 重力基準の前傾目標 (rad)
_STRIDE_H = {Motion.WALK: 0.6, Motion.HIKE: 0.55, Motion.SCRAMBLE: 0.5}  # 歩幅 (H 単位)
_BOB_H = {Motion.WALK: 0.03, Motion.HIKE: 0.025, Motion.SCRAMBLE: 0.015}  # 上下動 (H 単位)


def classify_motion(prev: Motion | None, deg: float) -> Motion:
    """斜面角 deg (度) から歩行モードを決める。上へは閾値+h 以上、下へは閾値-h 未満で切り替える。"""
    lo, hi, h = HIKE_DEG, SCRAMBLE_DEG, MOTION_HYST_DEG
    if not math.isfinite(deg):
        return prev if prev in _GAITS else Motion.WALK
    if prev not in _GAITS:
        if deg < lo:
            return Motion.WALK
        return Motion.HIKE if deg < hi else Motion.SCRAMBLE
    if prev is Motion.WALK:
        if deg >= hi + h:
            return Motion.SCRAMBLE
        return Motion.HIKE if deg >= lo + h else Motion.WALK
    if prev is Motion.HIKE:
        if deg < lo - h:
            return Motion.WALK
        return Motion.SCRAMBLE if deg >= hi + h else Motion.HIKE
    if deg < lo - h:
        return Motion.WALK
    return Motion.HIKE if deg < hi - h else Motion.SCRAMBLE


def _one_hot(m: Motion) -> dict:
    """目標の歩行モードだけ 1 の重み辞書を返す。"""
    return {g: (1.0 if g is m else 0.0) for g in _GAITS}


def _ease(dt: float, tau: float = _GAIT_TAU) -> float:
    """時間差 dt に対する指数平滑の係数 (0 から 1) を返す。"""
    return 1.0 - math.exp(-dt / tau) if dt > 0.0 else 0.0


def _smooth_weights(w: dict, target: Motion, dt: float) -> dict:
    """歩行モード重みを目標へ指数平滑し、合計 1 に正規化する。"""
    a = _ease(dt)
    out = {g: w[g] + ((1.0 if g is target else 0.0) - w[g]) * a for g in _GAITS}
    tot = sum(out.values())
    if tot < 1e-9:
        return _one_hot(target)
    return {g: v / tot for g, v in out.items()}


def _mix(w: dict, table: dict) -> float:
    """歩行モード重み w でテーブルの値を加重和する。"""
    return sum(w[g] * table[g] for g in _GAITS)


def _blend_poses(pairs: list) -> dict:
    """(重み, ポーズ辞書) の組を重み付きで混ぜたポーズ辞書を返す。"""
    keys: set = set().union(*(d.keys() for _, d in pairs))
    return {k: sum(wt * d.get(k, 0.0) for wt, d in pairs) for k in keys}


def _hold_blend(u: float, d: float, ramp: float = _HOLD_RAMP) -> float:
    """区間 (長さ d, 進行 u) の入り・出で滑らかに 0 -> 1 -> 0 になる係数。"""
    if d <= 0.0:
        return 0.0
    el = u * d
    return min(smoothstep(el / ramp), smoothstep((d - el) / ramp))


def _hand(parts: dict, H: float) -> Vec:
    """右腕先端 (手) のワールド座標を返す。"""
    return m_apply(parts["armR"], (ARM_TIP[0] * H, ARM_TIP[1] * H, ARM_TIP[2] * H))


def _cup_matrix(parts: dict, H: float, tilt: float) -> M16:
    """右手の少し前にカップを置く。tilt でカップ上端が口側 (カップから見て -Y) へ倒れる。"""
    m = parts["torso"]
    x = v_norm((m[0], m[4], m[8]))
    y = v_norm((m[1], m[5], m[9]))
    z = v_norm((m[2], m[6], m[10]))
    base = v_add(_hand(parts, H), v_scale(y, _CUP_FWD_H * H))
    # カップは手より前 (+Y) にあり口は -Y 側。m_rot_x(+a) は +Z を -Y へ倒す
    return m_mul(
        m_frame(base, x, y, z),
        m_mul(m_rot_x(tilt), m_trans((0.0, 0.0, -_CUP_GRIP_H * H))),
    )


def _poly_at(pts: list, d: float) -> tuple[Vec, Vec]:
    """折れ線上の弧長 d の (位置, 進行方向)。方向は零になり得る。"""
    d = max(0.0, d)
    last: Vec = ZERO
    for a, b in zip(pts, pts[1:]):
        seg = v_sub(b, a)
        n = math.sqrt(v_dot(seg, seg))
        if n < 1e-9:
            continue
        last = v_scale(seg, 1.0 / n)
        if d <= n:
            return v_add(a, v_scale(last, d)), last
        d -= n
    return pts[-1], last


def _poly_len(pts: list) -> float:
    """折れ線の全長を返す。"""
    return sum(math.sqrt(v_dot(v_sub(b, a), v_sub(b, a))) for a, b in zip(pts, pts[1:]))


def _coffee_pose(te: float, gait: dict) -> tuple:
    """(angles, sit_b, tilt, cup_on)。te = コーヒー区間内の経過秒。"""
    sit_b = smoothstep(te / 0.5) * (1.0 - smoothstep((te - 2.5) / 0.5))
    arm_b = smoothstep((te - 0.5) / 0.3) * (1.0 - smoothstep((te - 2.2) / 0.3))
    seated = pose_lerp(pose("sit", te, 0.0, 0.0), pose("drink", te, 0.0, 0.0), arm_b)
    angles = pose_lerp(gait, seated, sit_b)
    tilt = _CUP_TILT * math.sin(math.pi * clamp01((te - 0.9) / 1.2)) ** 2
    return angles, sit_b, tilt, 0.5 <= te < 2.5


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
    motion: CLIMB 中は常に非 None、SPAWN / READY / 登頂 / 手振りでは None。
    cup: コーヒーカップの行列 (None は非表示)。
    snow: 雪片の位置リスト (None は非表示)。
    bear: 熊の行列 (None は非表示)。
    flower: 花の行列 (None は触れない = 描画済みの花はそのまま残る)。
    title: 登頂記念テキストの中心位置 (None は非表示)。
    """

    phase: Phase
    parts: dict[str, M16]
    rope: RopeFrame | None
    flag: FlagFrame | None
    camera: CameraFrame | None
    rope_keep: bool = False
    motion: Motion | None = None
    cup: M16 | None = None
    snow: list[Vec] | None = None
    bear: M16 | None = None
    flower: M16 | None = None
    title: Vec | None = None


class _MachineBase:
    """ClimbStateMachine / WaveStateMachine の共通部 (段階遷移と出力記録)。"""

    def __init__(self, H: float, hooks: Hooks | None) -> None:
        """段階・フレーム数・カメラ状態などの共通状態を初期化する。"""
        self.H = H
        self.hooks = hooks
        self.phase = Phase.SPAWN
        self.finished = False
        self.frames = 0
        self.climb_time = 0.0
        self.camera_enabled = True
        self.camera_math_failures = 0
        self.rope_errors = 0
        self.end_pos: Vec | None = None
        self._started = False
        self._out: FrameOutput | None = None
        self._t_start = 0.0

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

    def _emit(self, out: FrameOutput, now: float) -> FrameOutput:
        """出力を記録し、frame を hooks へ通知して出力を返す。"""
        self._out = out
        self.frames += 1
        if self.hooks is not None:
            self.hooks.publish("frame", output=out, now=now)
        return out


class ClimbStateMachine(_MachineBase):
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
        events: list | None = None,
    ) -> None:
        """経路・スケジュール・カメラなど登攀演出に必要な状態を初期化する。"""
        super().__init__(H, hooks)
        self.track = track
        self.events = list(events or [])
        self._snow_table = snow_table(_SNOW_SEED)
        self._bpos: Vec | None = None
        self.sections = sections
        self.sched = schedule
        self.snap = snap
        self.camera = camera
        self.end_state: tuple | None = None
        self._part = "climb"  # "climb" / "summit"
        self._total = schedule[-1][2] if schedule else 0.0
        self._last = 0.0
        self._state: tuple | None = None
        self._walk_t0: float | None = None
        self._ph = 0.0
        self._s_prev: float | None = None
        self._pos: Vec = (0.0, 0.0, 0.0)
        self._rope_shown = False
        self._gait: Motion | None = None
        self._gait_w: dict | None = None
        self._lean_tgt = 0.0
        self._end_lean = 0.0
        self._end_angles: dict = pose("ready", 0.0, 0.0, 0.0)
        self._end_bob = 0.0
        self._fbase: Vec = ZERO
        self._flag_x: Vec = ZERO
        self._flag_y: Vec = ZERO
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
        """登攀段階を 1 フレーム進めて FrameOutput を返す。"""
        track, H, sched = self.track, self.H, self.sched
        total = self._total
        if not self._started:
            self._t_start = self._last = now
            self._enter(Phase.SPAWN, now)
        t = now - self._t_start
        dt = max(0.0, now - self._last) if self._state is not None else 1.0 / FPS
        self._last = now
        t_walk0 = T_SPAWN + T_READY
        tw = max(0.0, t - t_walk0)
        done = t >= t_walk0 and tw >= total
        sec, seg_d = -1, 0.0
        ev = None
        snowing = False
        if t < T_SPAWN:
            kind, s, u = "spawn", 0.0, 0.0
        elif t < t_walk0:
            self._enter(Phase.READY, now)
            kind, s, u = "ready", 0.0, 0.0
        else:
            if self._walk_t0 is None:
                self._walk_t0 = now
                self._enter(Phase.CLIMB, now)
            if sched:
                seg = sched_find(sched, tw)
                kind, s, u = seg_state(seg, tw)
                sec = seg[5]
                seg_d = seg[2] - seg[1]
                snowing = kind in ("snow", "rope_snow")
                if kind == "rope_snow":  # ロープ登攀中の雪: 動きはロープと同じ
                    kind = "rope"
                if kind in ("snow", "bear", "flower"):
                    ev = next(
                        (
                            e
                            for e in self.events
                            if e.kind == kind and abs(e.t0 - seg[1]) < _EV_EPS
                        ),
                        None,
                    )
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
        bear_pos: Vec | None = None
        bear_run = False
        te = u * seg_d
        t_f0, t_f1 = T_BEAR_SURPRISE, T_BEAR_SURPRISE + T_BEAR_FLEE
        if kind == "bear" and ev is not None and len(ev.flee) >= 1:
            fl = ev.flee
            total_l = _poly_len(fl)
            if te < t_f0:
                bear_pos = fl[0]
                tb = orth(v_sub(ev.bear_pos or fl[0], fl[0]), UP)
                heading = tb if tb != ZERO else tan
            elif te < t_f1:
                bear_run = True
                bear_pos, heading = _poly_at(fl, total_l * (te - t_f0) / T_BEAR_FLEE)
            else:
                span = max(seg_d - t_f1, 1e-9)
                bear_pos, hd = _poly_at(
                    fl, total_l * (1.0 - clamp01((te - t_f1) / span))
                )
                # 真逆への補間は回らないので、横向き経由で振り向く (進行方向側へ回る)
                r = smoothstep((te - t_f1) / _BEAR_TURN)
                sd = v_cross(UP, hd)
                if v_dot(sd, tan) < 0.0:
                    sd = v_scale(sd, -1.0)
                heading = v_add(
                    v_scale(hd, math.cos(math.pi * r)),
                    v_scale(sd, math.sin(math.pi * r)),
                )
            if orth(heading, UP) == ZERO:
                heading = tan
            state = orient_to(self._state, UP, heading, dt)
            self._state = state
            pos = bear_pos
        elif air:  # 空中: ロープにぶら下がり、頭は上、進行方向は接線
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

        # 歩行モード (先頭が rest / coffee でも遅延初期化)
        if self._gait_w is None:
            self._gait = classify_motion(None, 90.0 * k)
            self._gait_w = _one_hot(self._gait)
        if kind in ("walk", "snow"):
            self._gait = classify_motion(self._gait, 90.0 * k)
            self._gait_w = _smooth_weights(self._gait_w, self._gait, dt)
        w = self._gait_w
        # 位相 (s が動かなければ止まる)
        if self._s_prev is not None:
            stride = (0.4 if kind == "rope" else _mix(w, _STRIDE_H)) * H
            ds = abs(s - self._s_prev)
            if bear_pos is not None:  # s は動かないので水平移動量で進める
                if self._bpos is not None:
                    ds = math.hypot(
                        bear_pos[0] - self._bpos[0], bear_pos[1] - self._bpos[1]
                    )
                stride = (_RUN_STRIDE_H if bear_run else 0.6) * H
            self._ph += 2.0 * math.pi * ds / stride
        self._bpos = bear_pos
        self._s_prev = s
        ph = self._ph
        # 姿勢
        gait = _blend_poses([(w[g], pose(_GAIT_POSE[g], t, ph, k)) for g in _GAITS])
        bob_amp = _mix(w, _BOB_H) * H
        pitch_w = math.atan2(v_dot(state[1], UP), v_dot(state[2], UP))  # 正 = 体が後ろへ傾く
        dirf = max(-1.0, min(1.0, pitch_w / _LEAN_DIR))
        dir_gain = dirf if dirf >= 0.0 else _LEAN_DESC * dirf
        lean_goal = _mix(w, _LEAN) * dir_gain
        scale, bob, drop = 1.0, 0.0, 0.0
        cup: M16 | None = None
        motion: Motion | None = None
        cup_on, tilt = False, 0.0
        snow_out: list[Vec] | None = None
        bear_m: M16 | None = None
        flower_m: M16 | None = None
        if kind == "spawn":
            angles = pose("ready", t, 0.0, 0.0)
            lean_goal = 0.0
            scale = max(_SPAWN_MIN_SCALE, smoothstep(t / T_SPAWN))
        elif kind == "ready":
            angles = pose("ready", t, 0.0, 0.0)
            lean_goal = 0.0
        elif kind in ("walk", "snow"):
            angles = gait
            bob = bob_amp * abs(math.sin(ph))
            motion = self._gait
        elif kind == "bear":
            motion = Motion.BEAR
            angles = gait
            bob = bob_amp * abs(math.sin(ph))
            if ev is not None and bear_pos is not None:
                if te < t_f0:
                    angles = pose_lerp(
                        gait,
                        pose("surprise", te, ph, k),
                        smoothstep(te / _BEAR_BLEND),
                    )
                    bob = (
                        _BEAR_JUMP_H
                        * H
                        * math.sin(math.pi * clamp01((te - _BEAR_BLEND) / 0.45))
                    )
                elif te < t_f1:
                    angles = pose_lerp(
                        pose("surprise", te, ph, k),
                        pose("run", te, ph, k),
                        smoothstep((te - t_f0) / _BEAR_BLEND),
                    )
                else:
                    angles = pose_lerp(
                        pose("run", te, ph, k),
                        pose("walk", te, ph, k),
                        smoothstep((te - t_f1) / _BEAR_BLEND),
                    )
                    angles = pose_lerp(
                        angles,
                        gait,
                        smoothstep((te - (seg_d - _BEAR_BLEND)) / _BEAR_BLEND),
                    )
                if ev.bear_pos is not None and ev.bear_fwd is not None:
                    sc = smoothstep(te / _BEAR_POP)
                    if te >= t_f1:
                        sc = 1.0 - smoothstep((te - t_f1) / _BEAR_POP)
                    if sc > 0.01:
                        bf = ev.bear_fwd
                        bear_m = m_mul(
                            m_frame(ev.bear_pos, v_norm(v_cross(bf, UP)), bf, UP),
                            m_scale(sc),
                        )
        elif kind == "flower":
            motion = Motion.FLOWER
            sit_b = smoothstep(te / _FLOWER_POP) * (
                1.0 - smoothstep((te - (seg_d - _FLOWER_POP)) / _FLOWER_POP)
            )
            seated = pose("sit", te, 0.0, 0.0)
            seated["neck"] = -0.4
            angles = pose_lerp(gait, seated, sit_b)
            bob = bob_amp * abs(math.sin(ph)) * (1.0 - sit_b)
            lean_goal *= 1.0 - sit_b
            drop = _SIT_DROP_H * H * sit_b
            if ev is not None and ev.flower_pos is not None:
                fy = orth(state[1], UP)
                if fy == ZERO:
                    fy = (0.0, 1.0, 0.0)
                fx = v_norm(v_cross(fy, UP))
                flower_m = m_mul(
                    m_frame(ev.flower_pos, fx, fy, UP),
                    m_scale(max(0.05, smoothstep(te / _FLOWER_POP))),
                )
        elif kind == "rope":
            angles = pose("climb", t, ph, k)
            lean_goal = 0.0
            motion = Motion.ROPE
        elif kind in ("rope_setup", "rope_stow"):
            pc = pose("climb", t, ph, k)
            angles = pose_lerp(gait, pc, c)
            if kind == "rope_setup":
                angles["shR"] = (
                    gait["shR"] + (-0.8 - gait["shR"]) * smoothstep(2.0 * u)
                    if u < 0.5
                    else -0.8 + (pc["shR"] + 0.8) * smoothstep(2.0 * u - 1.0)
                )
            motion = Motion.ROPE
        elif kind == "rest":
            b = _hold_blend(u, seg_d)
            angles = pose_lerp(gait, pose("rest", t, 0.0, k), b)
            bob = bob_amp * abs(math.sin(ph)) * (1.0 - b)
            lean_goal *= 1.0 - b
            motion = Motion.REST
        elif kind == "coffee":
            te = u * T_COFFEE
            angles, sit_b, tilt, cup_on = _coffee_pose(te, gait)
            bob = bob_amp * abs(math.sin(ph)) * (1.0 - sit_b)
            lean_goal *= 1.0 - sit_b
            drop = _SIT_DROP_H * H * sit_b
            motion = Motion.COFFEE
        else:
            angles = gait
            motion = self._gait
        if snowing:
            snow_out = snow_flakes(self._snow_table, pos, H, te)
        if kind not in ("spawn", "ready"):  # 歩き出しは ready ポーズから滑らかに移る
            bw = smoothstep(tw / _START_BLEND)
            if bw < 1.0:
                angles = pose_lerp(pose("ready", t, 0.0, 0.0), angles, bw)
                bob *= bw
                lean_goal *= bw
        if done:
            cup_on = False
        self._lean_tgt += (lean_goal - self._lean_tgt) * _ease(dt)
        # 実際の前傾 = lean - pitch_w。後傾の半分を打ち消す (ロープ姿勢は lean=0)
        lean = (1.0 - c) * (self._lean_tgt + _LEAN_COMP * pitch_w)
        lean = max(_LEAN_MIN, min(_LEAN_MAX, lean))
        foot = v_sub(pos, v_scale(state[2], drop)) if drop > 0.0 else pos
        root = m_frame(foot, state[0], state[1], state[2])
        parts = part_matrices(root, angles, bob, H, scale=scale, lean=lean)
        if kind == "coffee" and cup_on and not done:
            cup = _cup_matrix(parts, H, tilt)
        rope: RopeFrame | None = None
        rope_keep = False
        if sec >= 0 and not done:
            hand = _hand(parts, H)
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
        out = FrameOutput(
            self.phase,
            parts,
            rope,
            None,
            camera,
            rope_keep,
            motion=motion,
            cup=cup,
            snow=snow_out,
            bear=bear_m,
            flower=flower_m,
        )
        self._emit(out, now)
        self._pos = pos
        if done:
            self.climb_time = now - (self._walk_t0 or self._t_start)
            self.end_pos, self.end_state = pos, state
            self._end_lean = lean
            self._end_angles, self._end_bob = angles, bob
            self._begin_summit()
        return out

    # --- 登頂 (a1 animate_summit の準備) ---
    def _begin_summit(self) -> None:
        """登頂演出に必要な姿勢・旗・カメラ位置などを準備する。"""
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
        self._fbase = fbase
        # 登頂記念テキストは登山家と旗の中間の上に置く
        self._title_pos = v_add(
            v_lerp(pos, fbase, 0.5), v_scale(UP, TITLE_HEIGHT_H * H)
        )
        self._flag_y = fh
        self._flag_x = v_norm(v_cross(fh, UP))
        self._flag_frame = m_frame(fbase, self._flag_x, fh, UP)
        self._orbit = bool(self.camera is not None and self.camera_enabled)
        self._t_total = T_ARRIVAL + (
            max(SUMMIT_SHOW, ORBIT_SEC) if self._orbit else SUMMIT_SHOW
        )
        self._center = v_add(pos, v_scale(UP, 0.5 * H))
        self._orb = None
        self._orb_done = False
        self._az_front = math.atan2(fh[1], fh[0])
        self._part = "summit"
        self._summit_started = False

    def _flag_at(self, t: float, parts: dict) -> FlagFrame | None:
        """旗の行列。取り出し中は手に持ち、PLANT で足元へ移し、以降は設置位置に固定する。"""
        if t < _T_DRAW0 + _FLAG_APPEAR_U * T_FLAG_DRAW:
            return None
        if t >= _T_CEL0:
            return FlagFrame(t, self._flag_frame)
        hand = _hand(parts, self.H)
        o_hand = v_sub(hand, v_scale(UP, _FLAG_GRIP_H * self.H * _FLAG_HAND_SCALE))
        e = 0.0 if t < _T_PLANT0 else smoothstep((t - _T_PLANT0) / T_PLANT)
        o = v_lerp(o_hand, self._fbase, e)
        sc = _FLAG_HAND_SCALE + (1.0 - _FLAG_HAND_SCALE) * e
        return FlagFrame(
            t, m_mul(m_frame(o, self._flag_x, self._flag_y, UP), m_scale(sc))
        )

    def _update_summit(self, now: float) -> FrameOutput:
        """登頂演出を 1 フレーム進めて FrameOutput を返す。"""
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
        bob = lean = yaw = 0.0
        if t < T_ARRIVAL:
            self._enter(Phase.ARRIVAL, now)
            e = smoothstep(t / T_ARRIVAL)
            angles = pose_lerp(self._end_angles, pose("stand", t, 0.0, 0.0), e)
            bob = self._end_bob * (1.0 - e)
            lean = self._end_lean * (1.0 - e)
        elif t < _T_CEL0:
            self._enter(Phase.PLANT, now)
            if t < _T_PLANT0:
                ud = clamp01((t - _T_DRAW0) / T_FLAG_DRAW)
                angles = pose_lerp(
                    pose("stand", t, 0.0, 0.0),
                    pose("draw_flag", t, ud, 0.0),
                    smoothstep(ud / _DRAW_BLEND_U),
                )
            else:
                angles = pose("plant", t, 0.0, 0.0)
        elif t < _T_IDLE0:
            self._enter(Phase.CELEBRATE, now)
            tc = t - _T_CEL0
            angles = pose_lerp(
                pose("plant", t, 0.0, 0.0),
                pose("celebrate", tc, 0.0, 0.0),
                smoothstep(tc / _CEL_BLEND),
            )
            bob = 0.1 * H * abs(math.sin(6.0 * tc))
        else:
            self._enter(Phase.IDLE, now)
            ti = t - _T_IDLE0
            e = smoothstep(ti / _IDLE_BLEND)
            angles = pose_lerp(
                pose("celebrate", T_CELEBRATE, 0.0, 0.0), pose("idle", ti, 0.0, 0.0), e
            )
            bob = 0.1 * H * abs(math.sin(6.0 * T_CELEBRATE)) * (1.0 - e)
            yaw = _IDLE_YAW_AMP * math.sin(2.0 * math.pi * ti / _IDLE_YAW_PERIOD) * e
        parts = part_matrices(self._root, angles, bob, H, lean=lean, yaw=yaw)
        flag = self._flag_at(t, parts)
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
                    self._t_total = T_ARRIVAL + max(SUMMIT_SHOW, orb_sec)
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
                tc = clamp01((t - _T_CEL0) / T_CELEBRATE)
                camera = self._cam(
                    cam.follow,
                    self._pos,
                    self._right,
                    max(dt, 1.0 / FPS),
                    1.0 + 0.4 * tc * tc * (3.0 - 2.0 * tc),
                )
        title = self._title_pos if t >= _T_CEL0 else None  # 旗を立てた後から表示
        out = FrameOutput(self.phase, parts, None, flag, camera, title=title)
        return self._emit(out, now)


class WaveStateMachine(_MachineBase):
    """経路が無いとき、その場で手を振る状態機械 (SPAWN -> WAVE -> DONE)。"""

    def __init__(
        self,
        pos: Vec,
        normal: Vec,
        H: float,
        eye: Vec,
        hooks: Hooks | None = None,
    ) -> None:
        """手を振る位置・向き・カメラを初期化する。"""
        super().__init__(H, hooks)
        n = v_norm(normal)
        if n == ZERO:
            n = UP
        off = n if n[2] > 0.0 else UP
        self.foot = v_add(pos, v_scale(off, 0.04 * H))
        fh = orth(v_sub(eye, self.foot), UP)  # 水平成分を取り出して視点側を向く
        if fh == ZERO:
            fh = orth(n, UP)
        if fh == ZERO:
            fh = (0.0, 1.0, 0.0)
        self._root = m_frame(self.foot, v_norm(v_cross(fh, UP)), fh, UP)
        self.camera = None
        self.end_pos = self.foot
        self.sections: list = []
        self.sched: list = []

    def update(self, now: float) -> FrameOutput:
        """now (秒) 時点のフレームを計算して返す。"""
        if self.finished and self._out is not None:
            return self._out
        if not self._started:
            self._t_start = now
            self._enter(Phase.SPAWN, now)
        t = max(0.0, now - self._t_start)
        if t >= T_SPAWN + T_WAVE and self._out is not None:
            self._enter(Phase.DONE, now)
            self.finished = True
            self._out = replace(self._out, phase=Phase.DONE)
            return self._out
        scale = 1.0
        if t < T_SPAWN:
            angles = pose("ready", t, 0.0, 0.0)
            scale = max(_SPAWN_MIN_SCALE, smoothstep(t / T_SPAWN))
        else:
            self._enter(Phase.WAVE, now)
            tw = min(t - T_SPAWN, T_WAVE)
            b = min(smoothstep(tw / _WAVE_BLEND), smoothstep((T_WAVE - tw) / _WAVE_BLEND))
            angles = pose_lerp(pose("ready", t, 0.0, 0.0), pose("wave", tw, 0.0, 0.0), b)
        parts = part_matrices(self._root, angles, 0.0, self.H, scale=scale)
        return self._emit(FrameOutput(self.phase, parts, None, None, None), now)
