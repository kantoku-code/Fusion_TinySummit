# Fusion360API Python module
"""ClimbStateMachine の段階遷移・出力・hooks を検証する。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401

from TinySummit import config
from TinySummit.animation.camera_math import FollowCamState
from TinySummit.animation.events import place_events
from TinySummit.animation.hooks import Hooks
from TinySummit.animation.schedule import build_schedule, schedule_at
from TinySummit.animation import state_machine as sm_mod
from TinySummit.animation.state_machine import (
    SUMMIT_SHOW,
    ClimbStateMachine,
    FrameOutput,
    Motion,
    Phase,
    WaveStateMachine,
    classify_motion,
)
from TinySummit.core.matrix import m_apply
from TinySummit.core.track import Track, rope_sections
from TinySummit.core.vec import Vec

H = 1.0
BASE = 1000.0


def _flat() -> Track:
    """平らなトラック (法線は上向き) を返す。"""
    n = 30
    return Track([(i * 0.3, 0.0, 0.0) for i in range(n)], [(0.0, 0.0, 1.0)] * n, H)


def _wall() -> Track:
    """水平な道から垂直な壁へ続くトラックを返す。"""
    pts = [(i * 0.3, 0.0, 0.0) for i in range(10)]
    pts += [(2.7, 0.0, j * 0.3) for j in range(1, 14)]
    nrm = [(0.0, 0.0, 1.0)] * 10 + [(-1.0, 0.0, 0.0)] * 13
    return Track(pts, nrm, H)


def _air() -> Track:
    """平地 → 空中のたるみ放物線 → 低い平地 (法線は常に UP)。"""
    pts = [(i * 0.25, 0.0, 0.0) for i in range(13)]
    n = 12
    for j in range(1, n):
        f = j / n
        pts.append((3.0 + 3.0 * f, 0.0, -0.5 * f - 1.2 * f * (1.0 - f)))
    pts += [(6.0 + i * 0.25, 0.0, -0.5) for i in range(13)]
    return Track(pts, [(0.0, 0.0, 1.0)] * len(pts), H)


def _ramp(deg: float, down: bool = False) -> Track:
    """+x 方向へ進む一定勾配の斜面 (登り / 下り)。"""
    th = math.radians(deg)
    sg = -1.0 if down else 1.0
    pts = [(i * 0.3, 0.0, sg * i * 0.3 * math.tan(th)) for i in range(30)]
    n = (math.sin(th) if down else -math.sin(th), 0.0, math.cos(th))
    return Track(pts, [n] * len(pts), H)


def _make(
    track: Track,
    cam: bool = False,
    hooks: Hooks | None = None,
    duration: float = 6.0,
) -> ClimbStateMachine:
    """トラックから ClimbStateMachine を作る (cam でカメラ追従を有効にする)。"""
    secs = rope_sections(track, H)
    sched = build_schedule(track.length, secs, duration)
    fc = FollowCamState(H, (10.0, 10.0, 5.0), (0.0, 0.0, 0.0)) if cam else None
    return ClimbStateMachine(track, secs, sched, H, None, fc, hooks)


def _run(
    sm: ClimbStateMachine, steps: list[float] | None = None, limit: int = 5000
) -> list:
    """now を進めて finished まで回し、(now, out) を返す。"""
    now = BASE
    res = []
    i = 0
    while not sm.finished and i < limit:
        res.append((now, sm.update(now)))
        step = steps[i % len(steps)] if steps else 1.0 / 30.0
        now += step
        i += 1
    return res


def _finite_orthonormal(m: list) -> bool:
    """行列 m の回転部が有限かつ直交正規かどうかを返す。"""
    if not all(math.isfinite(x) for x in m):
        return False
    r = [[m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]]
    for a in range(3):
        for b in range(3):
            d = sum(r[a][k] * r[b][k] for k in range(3))
            if abs(d - (1.0 if a == b else 0.0)) > 1e-6:
                return False
    return True


def _similarity_scale(m: list) -> float | None:
    """回転部 3 列が直交・等ノルムならそのノルム、そうでなければ None。"""
    if not all(math.isfinite(x) for x in m):
        return None
    cols = [(m[0], m[4], m[8]), (m[1], m[5], m[9]), (m[2], m[6], m[10])]
    n0 = math.sqrt(sum(x * x for x in cols[0]))
    if n0 < 1e-9:
        return None
    for a in range(3):
        if abs(math.sqrt(sum(x * x for x in cols[a])) - n0) > 1e-6 * max(1.0, n0):
            return None
        for b in range(a + 1, 3):
            if abs(sum(cols[a][k] * cols[b][k] for k in range(3))) > 1e-6 * n0 * n0:
                return None
    return n0


def _col(m: list, i: int) -> tuple:
    """行列 m の回転部の i 列目を返す。"""
    return (m[i], m[4 + i], m[8 + i])


class StateMachineTest(unittest.TestCase):
    """ClimbStateMachine のフェーズ遷移・ロープ・カメラ・例外耐性を検証する。"""

    def test_phase_order_and_timing_flat(self) -> None:
        sm = _make(_flat())
        self.assertEqual(sm.sections, [])
        res = _run(sm)
        self.assertTrue(sm.finished)
        order: list[Phase] = []
        for _, o in res:
            if not order or order[-1] != o.phase:
                order.append(o.phase)
        self.assertEqual(
            order,
            [
                Phase.SPAWN,
                Phase.READY,
                Phase.CLIMB,
                Phase.ARRIVAL,
                Phase.PLANT,
                Phase.CELEBRATE,
                Phase.IDLE,
                Phase.DONE,
            ],
        )
        total = res[-1][0] - BASE
        sched_total = sm.sched[-1][2]
        summit = config.T_ARRIVAL + SUMMIT_SHOW
        expect = config.T_SPAWN + config.T_READY + sched_total + summit
        self.assertAlmostEqual(sm.climb_time, sched_total, delta=2.0 / 30.0)
        self.assertAlmostEqual(total, expect, delta=3.0 / 30.0)
        self.assertEqual(sm.phase, Phase.DONE)
        self.assertEqual(sm.frames, len(res) - 1)
        self.assertIsNotNone(sm.end_pos)

    def test_outputs_valid_and_flag(self) -> None:
        sm = _make(_flat())
        for now, o in _run(sm):
            self.assertIsInstance(o, FrameOutput)
            self.assertTrue(o.parts)
            for m in o.parts.values():
                if o.phase == Phase.SPAWN:
                    sc = _similarity_scale(m)
                    self.assertIsNotNone(sc)
                    assert sc is not None
                    self.assertTrue(0.05 - 1e-9 <= sc <= 1.0 + 1e-9)
                else:
                    self.assertTrue(_finite_orthonormal(m))
            self.assertIsNone(o.camera)
            self.assertIsNone(o.rope)
            if o.phase != Phase.CLIMB:
                self.assertIsNone(o.cup)
            if o.flag is not None:
                lim = config.T_ARRIVAL + 0.45 * config.T_FLAG_DRAW - 1.0 / 30.0
                self.assertGreaterEqual(o.flag.t, lim)
            if o.phase in (Phase.SPAWN, Phase.READY, Phase.CLIMB, Phase.ARRIVAL):
                self.assertIsNone(o.flag)
            if o.phase in (Phase.CELEBRATE, Phase.IDLE):
                self.assertIsNotNone(o.flag)

    def test_rope_section(self) -> None:
        sm = _make(_wall())
        self.assertGreaterEqual(len(sm.sections), 1)
        saw_rope = False
        for _, o in _run(sm):
            if o.rope is not None:
                saw_rope = True
                self.assertEqual(o.phase, Phase.CLIMB)
                for p in o.rope.line:
                    self.assertTrue(all(math.isfinite(x) for x in p))
            if o.phase in (Phase.ARRIVAL, Phase.PLANT, Phase.CELEBRATE):
                self.assertIsNone(o.rope)
            self.assertFalse(o.rope_keep)
        self.assertTrue(saw_rope)
        self.assertEqual(sm.rope_errors, 0)
        self.assertAlmostEqual(sm.climb_time, sm.sched[-1][2], delta=2.0 / 30.0)

    def test_air_section(self) -> None:
        tr = _air()
        sm = ClimbStateMachine(
            tr, [(tr.s[12], tr.s[23], True, True)], [], H, None, None
        )
        sm.sched = build_schedule(tr.length, sm.sections, 8.0)
        sm._total = sm.sched[-1][2]
        rope = next(sg for sg in sm.sched if sg[0] == "rope")
        now = BASE
        checked = 0
        while not sm.finished and now < BASE + 100.0:
            o = sm.update(now)
            tw = now - BASE - config.T_SPAWN - config.T_READY
            if rope[1] + 0.3 < tw < rope[2] - 0.3 and o.phase == Phase.CLIMB:
                self.assertIsNotNone(o.rope)
                assert o.rope
                self.assertGreaterEqual(len(o.rope.line), 2)
                _, s, _ = schedule_at(sm.sched, tw)
                p = tr.sample(s)[0]
                self.assertAlmostEqual(p[2] - sm._pos[2], config.AIR_HANG_H * H, 6)
                self.assertAlmostEqual(p[0], sm._pos[0], places=6)
                m = o.parts["torso"]
                self.assertGreater(m[10], 0.9)  # 体の up は ほぼ UP
                checked += 1
            now += 1.0 / 30.0
        self.assertTrue(sm.finished)
        self.assertEqual(sm.rope_errors, 0)
        self.assertGreater(checked, 5)

    def test_rope_exception_keeps(self) -> None:
        from TinySummit.animation import state_machine as mod

        sm = _make(_wall())
        orig = mod.rope_shape

        def boom(*a: object, **k: object) -> None:
            """常に RuntimeError を送出する。"""
            raise RuntimeError("x")

        mod.rope_shape = boom
        try:
            res = _run(sm)
        finally:
            mod.rope_shape = orig
        self.assertGreater(sm.rope_errors, 0)
        self.assertTrue(any(o.rope_keep for _, o in res))

    def test_camera(self) -> None:
        sm = _make(_wall(), cam=True)
        res = _run(sm)
        self.assertTrue(sm.finished)
        n = 0
        for _, o in res[:-1]:
            self.assertIsNotNone(o.camera)
            assert o.camera
            for v in (*o.camera.eye, *o.camera.target):
                self.assertTrue(math.isfinite(v))
            n += 1
        self.assertGreater(n, 10)
        # orbit 付きなので登頂演出は T_ARRIVAL+max(SUMMIT_SHOW, ORBIT_SEC) 以上
        self.assertGreaterEqual(
            res[-1][0] - BASE,
            config.T_SPAWN
            + config.T_READY
            + sm.sched[-1][2]
            + config.T_ARRIVAL
            + max(SUMMIT_SHOW, config.ORBIT_SEC),
        )

    def test_camera_disabled(self) -> None:
        sm = _make(_flat(), cam=True)
        sm.camera_enabled = False
        res = _run(sm)
        self.assertTrue(all(o.camera is None for _, o in res))
        self.assertTrue(sm.finished)

    def test_camera_failures_disable(self) -> None:
        sm = _make(_flat(), cam=True)
        assert sm.camera

        def boom(*a: object, **k: object) -> None:
            """常に ValueError を送出する。"""
            raise ValueError("x")

        sm.camera.follow = boom  # type: ignore[method-assign]
        _run(sm, limit=10)
        self.assertFalse(sm.camera_enabled)
        self.assertEqual(sm.camera_math_failures, 3)

    def test_irregular_steps_finish(self) -> None:
        sm = _make(_wall(), cam=True)
        res = _run(sm, steps=[0.3, 0.01, 0.01, 0.2, 0.05])
        self.assertTrue(sm.finished)
        for _, o in res:
            for m in o.parts.values():
                self.assertIsNotNone(_similarity_scale(m))

    def test_hooks(self) -> None:
        events: list[tuple] = []
        hooks = Hooks()
        hooks.subscribe("phase_enter", lambda phase, now: events.append(("in", phase)))
        hooks.subscribe("phase_exit", lambda phase, now: events.append(("out", phase)))
        frames: list[FrameOutput] = []
        hooks.subscribe("frame", lambda output, now: frames.append(output))
        sm = _make(_flat(), hooks=hooks)
        _run(sm)
        ins = [p for k, p in events if k == "in"]
        self.assertEqual(
            ins,
            [
                Phase.SPAWN,
                Phase.READY,
                Phase.CLIMB,
                Phase.ARRIVAL,
                Phase.PLANT,
                Phase.CELEBRATE,
                Phase.IDLE,
                Phase.DONE,
            ],
        )
        outs = [p for k, p in events if k == "out"]
        self.assertEqual(outs, ins[:-1])
        self.assertEqual(len(frames), sm.frames)

    def test_update_after_finish_is_stable(self) -> None:
        sm = _make(_flat())
        _run(sm)
        f = sm.frames
        o = sm.update(BASE + 999.0)
        self.assertEqual(o.phase, Phase.DONE)
        self.assertEqual(sm.frames, f)


class MotionTest(unittest.TestCase):
    """classify_motion の分類と登りの姿勢・傾き・手の動きを検証する。"""

    def test_classify_table(self) -> None:
        W, Hk, S, R = Motion.WALK, Motion.HIKE, Motion.SCRAMBLE, Motion.ROPE
        nan = float("nan")
        cases = [
            (None, 10, W), (None, 15, Hk), (None, 39.9, Hk), (None, 40, S),
            (W, 18.9, W), (W, 19, Hk), (W, 44, S),
            (Hk, 11.0, Hk), (Hk, 10.9, W), (Hk, 43.9, Hk), (Hk, 44, S),
            (S, 36, S), (S, 35.9, Hk), (S, 10, W),
            (R, 20, Hk), (Hk, nan, Hk),
        ]  # fmt: skip
        for prev, deg, exp in cases:
            self.assertIs(classify_motion(prev, deg), exp, (prev, deg))

    def test_classify_hysteresis_stable(self) -> None:
        m = Motion.WALK
        for d in (14, 16, 18, 16, 14):
            m = classify_motion(m, d)
            self.assertIs(m, Motion.WALK)

    def test_smooth_weights(self) -> None:
        w0 = sm_mod._one_hot(Motion.WALK)
        w = sm_mod._smooth_weights(w0, Motion.HIKE, 0.0)
        self.assertEqual(w, w0)
        w = sm_mod._smooth_weights(w0, Motion.HIKE, 1.0 / 30.0)
        self.assertAlmostEqual(w[Motion.HIKE], 1.0 - math.exp(-1.0 / 4.5), 6)
        self.assertAlmostEqual(sum(w.values()), 1.0, 9)
        w = sm_mod._smooth_weights(w0, Motion.SCRAMBLE, 1e6)
        self.assertEqual(w, sm_mod._one_hot(Motion.SCRAMBLE))

    def test_flat_motions(self) -> None:
        for _, o in _run(_make(_flat())):
            if o.phase == Phase.CLIMB:
                self.assertIs(o.motion, Motion.WALK)
            else:
                self.assertIsNone(o.motion)

    def test_ramp_motions(self) -> None:
        for deg, exp in ((30.0, Motion.HIKE), (50.0, Motion.SCRAMBLE)):
            sm = _make(_ramp(deg))
            self.assertEqual(sm.sections, [])
            ms = {o.motion for _, o in _run(sm) if o.phase == Phase.CLIMB}
            self.assertIn(exp, ms)

    def _lean_mid(self, down: bool) -> float:
        """登りの中間での進行方向 (+x) への胴体の傾きを返す。"""
        sm = _make(_ramp(30.0, down))
        res = [o for _, o in _run(sm) if o.phase == Phase.CLIMB]
        m = res[len(res) // 2].parts["torso"]
        z = _col(m, 2)
        return math.atan2(z[0], z[2])  # +x (進行方向) への傾き

    def test_lean_direction(self) -> None:
        up = self._lean_mid(False)
        dn = self._lean_mid(True)
        self.assertGreater(up, 0.05)
        self.assertLess(up, 0.3)
        self.assertGreater(dn, -0.15)
        self.assertLess(dn, 0.05)

    def test_rope_motion_and_coffee(self) -> None:
        res = _run(_make(_wall()))
        for _, o in res:
            if o.rope is not None:
                self.assertIs(o.motion, Motion.ROPE)
        ms = [o.motion for _, o in res if o.phase == Phase.CLIMB]
        i = max(i for i, m in enumerate(ms) if m is Motion.ROPE)
        self.assertIn(Motion.COFFEE, ms[i:])

    def _hand(self, sched: list, track: Track | None = None) -> ClimbStateMachine:
        """スケジュールを与えた ClimbStateMachine (カメラなし) を作る。"""
        return ClimbStateMachine(track or _flat(), [], sched, H, None, None)

    def test_rest_hold(self) -> None:
        sched = [
            ("walk", 0, 2, 0, 4, -1),
            ("rest", 2, 3, 4, 4, -1),
            ("walk", 3, 5, 4, 8.7, -1),
        ]
        sm = self._hand(sched)
        n = 0
        t0 = config.T_SPAWN + config.T_READY
        poses_ph = set()
        for now, o in _run(sm):
            tw = now - BASE - t0
            if 2.05 < tw < 2.95 and o.phase == Phase.CLIMB:
                self.assertIs(o.motion, Motion.REST)
                self.assertIsNone(o.rope)
                self.assertIsNone(o.cup)
                poses_ph.add((round(sm._pos[0], 9), round(sm._ph, 9)))
                n += 1
        self.assertGreater(n, 10)
        self.assertEqual(len(poses_ph), 1)

    def test_coffee_cup(self) -> None:
        sched = [
            ("walk", 0, 2, 0, 4, -1),
            ("coffee", 2, 5, 4, 4, -1),
            ("walk", 5, 7, 4, 8.7, -1),
        ]
        sm = self._hand(sched)
        t0 = config.T_SPAWN + config.T_READY
        walk_h = None
        pos_set = set()
        checked = {"none_lo": 0, "none_hi": 0, "cup": 0}
        for now, o in _run(sm):
            tw = now - BASE - t0
            if o.phase != Phase.CLIMB:
                self.assertIsNone(o.cup)
                continue
            if 1.5 < tw < 1.9 and walk_h is None:
                walk_h = o.parts["torso"][11]
            if not (2.0 <= tw < 5.0):
                self.assertIsNone(o.cup)
                continue
            self.assertIs(o.motion, Motion.COFFEE)
            pos_set.add(round(sm._pos[0], 9))
            te = tw - 2.0
            if te < 0.45:
                self.assertIsNone(o.cup)
                checked["none_lo"] += 1
            elif te > 2.55:
                self.assertIsNone(o.cup)
                checked["none_hi"] += 1
            elif 1.4 < te < 1.6:
                assert o.cup is not None
                checked["cup"] += 1
                self.assertTrue(all(math.isfinite(x) for x in o.cup))
                self.assertTrue(_finite_orthonormal(o.cup))
                tor = o.parts["torso"]
                ctr = m_apply(tor, (0.0, 0.0, 0.465 * H))  # 胴体中心
                d = [o.cup[3 + 4 * i] - ctr[i] for i in range(3)]
                self.assertLess(math.sqrt(sum(x * x for x in d)), 0.6 * H)
                assert walk_h is not None
                self.assertLess(tor[11], walk_h - 0.2 * H)
        self.assertEqual(len(pos_set), 1)
        for v in checked.values():
            self.assertGreater(v, 0)

    def test_cup_tilts_toward_face(self) -> None:
        sm = self._hand([("walk", 0, 1, 0, 1, -1), ("coffee", 1, 4, 1, 1, -1)])
        res = _run(sm)
        best = None
        for now, o in res:
            if o.cup is not None:
                te = now - BASE - config.T_SPAWN - config.T_READY - 1.0
                if abs(te - 1.5) < 0.04:
                    best = o
        assert best is not None and best.cup is not None
        y = _col(best.parts["torso"], 1)
        zc = _col(best.cup, 2)
        self.assertLess(sum(a * b for a, b in zip(y, zc)), -0.1)  # 上端が口側 (-Y)
        # 上端と口 (頭中心付近) の距離が、傾け無しより小さい
        head = m_apply(best.parts["head"], (0.0, 0.0, 0.0))
        m0 = sm_mod._cup_matrix(best.parts, H, 0.0)
        top0 = m_apply(m0, (0.0, 0.0, 0.09 * H))
        top1 = m_apply(best.cup, (0.0, 0.0, 0.09 * H))
        d = lambda a, b: math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))  # noqa: E731
        self.assertLess(d(top1, head), d(top0, head))

    def test_build_schedule_with_event(self) -> None:
        tr = _flat()
        sched = build_schedule(tr.length, [], 8.0, events=[("flower", tr.length / 2)])
        self.assertIn("flower", [g[0] for g in sched])
        sm = ClimbStateMachine(tr, [], sched, H, None, None)
        _run(sm)
        self.assertTrue(sm.finished)

    def test_spawn_scale(self) -> None:
        res = _run(_make(_flat()))
        sc = [
            _similarity_scale(o.parts["torso"]) for _, o in res if o.phase == Phase.SPAWN
        ]
        self.assertAlmostEqual(sc[0] or 0.0, 0.05, 6)
        for a, b in zip(sc, sc[1:]):
            assert a is not None and b is not None
            self.assertGreaterEqual(b, a - 1e-12)
        ready = next(o for _, o in res if o.phase == Phase.READY)
        self.assertAlmostEqual(_similarity_scale(ready.parts["torso"]) or 0.0, 1.0, 6)

    def test_flag_hand_and_plant(self) -> None:
        sm = _make(_flat())
        res = _run(sm)
        fl = [(o, o.flag) for _, o in res if o.flag is not None]
        self.assertTrue(fl)
        first = fl[0][1]
        self.assertAlmostEqual(_similarity_scale(first.matrix) or 0.0, 0.6, 3)
        t_draw = config.T_ARRIVAL + 0.45 * config.T_FLAG_DRAW
        self.assertGreaterEqual(first.t, t_draw)
        self.assertLess(first.t, t_draw + 2.0 / 30.0)
        n = 0
        for o, f in fl:
            if f.t < config.T_ARRIVAL + config.T_FLAG_DRAW:
                hand = sm_mod._hand(o.parts, H)
                p = m_apply(f.matrix, (0.0, 0.0, 0.3 * H))
                for a, b in zip(p, hand):
                    self.assertAlmostEqual(a, b, 6)
                n += 1
            if o.phase in (Phase.CELEBRATE, Phase.IDLE):
                self.assertEqual(f.matrix, sm._flag_frame)
        self.assertGreater(n, 3)
        ts = [f.t for _, f in fl]
        self.assertEqual(ts, sorted(ts))

    def test_idle(self) -> None:
        res = _run(_make(_flat()))
        idle = [o for _, o in res if o.phase == Phase.IDLE]
        self.assertAlmostEqual(len(idle) / 30.0, config.T_IDLE, delta=2.0 / 30.0)
        xs = {round(_col(o.parts["torso"], 0)[1], 6) for o in idle}
        self.assertGreater(len(xs), 5)

    def test_orbit_total(self) -> None:
        sm = _make(_wall(), cam=True)
        _run(sm)
        assert sm._orb is not None
        self.assertAlmostEqual(
            sm._t_total, config.T_ARRIVAL + max(SUMMIT_SHOW, sm._orb[5]), 9
        )

    def test_empty_schedule(self) -> None:
        sm = ClimbStateMachine(_flat(), [], [], H, None, None)
        res = _run(sm)
        self.assertTrue(sm.finished)
        phs = {o.phase for _, o in res}
        self.assertTrue({Phase.SPAWN, Phase.READY, Phase.CLIMB} <= phs)

    def test_zero_dt(self) -> None:
        pts = [(i * 0.3, 0.0, 0.0) for i in range(15)]
        pts += [(4.2 + i * 0.3, 0.0, i * 0.3 * 0.58) for i in range(1, 15)]
        nrm = [(0.0, 0.0, 1.0)] * 15 + [(-0.5, 0.0, 0.866)] * 14
        sm = ClimbStateMachine(Track(pts, nrm, H), [], [("walk", 0, 8, 0, 8.4, -1)], H, None, None)
        now = BASE
        w = None
        for _ in range(400):
            o = sm.update(now)
            gw = sm._gait_w
            if (
                o.phase == Phase.CLIMB
                and gw
                and all(0.01 < v < 0.99 for v in gw.values() if v > 0.0)
                and max(gw.values()) < 0.99
            ):
                w = dict(gw)
                break
            now += 1.0 / 30.0
        self.assertIsNotNone(w, "遷移中の重みに到達しなかった")
        assert w is not None
        self.assertTrue(all(v not in (0.0, 1.0) for v in w.values() if v > 0.0))
        o1 = sm.update(now)
        self.assertEqual(sm._gait_w, w)
        o2 = sm.update(now)
        self.assertEqual(sm._gait_w, w)
        for o in (o1, o2):
            for m in o.parts.values():
                self.assertTrue(all(math.isfinite(x) for x in m))

    def test_joint_continuity(self) -> None:
        """READY->CLIMB / CLIMB->ARRIVAL 境界で、胴体基準の関節角変化がフレーム間で小さい。"""

        def unit(v: tuple) -> tuple:
            """ベクトルを正規化する (零ベクトルは 1 で割る)。"""
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            return tuple(x / n for x in v)

        def rel(parts: dict, k: str) -> tuple:
            """胴体の座標系から見た部品 k の前方軸の向きを返す。"""
            t = [unit(_col(parts["torso"], i)) for i in range(3)]
            v = unit(_col(parts[k], 1))  # 腕・脚の前方軸
            return unit(tuple(sum(a * b for a, b in zip(v, c)) for c in t))

        for tr in (_flat(), _ramp(50.0), _wall()):
            res = [o for _, o in _run(_make(tr))]
            idx = [
                i
                for i in range(1, len(res))
                if (res[i - 1].phase, res[i].phase)
                in ((Phase.READY, Phase.CLIMB), (Phase.CLIMB, Phase.ARRIVAL))
            ]
            self.assertEqual(len(idx), 2)
            for b in idx:
                for i in range(max(1, b - 5), min(len(res), b + 6)):
                    for k in ("armR", "armL", "legL", "legR"):
                        c0, c1 = rel(res[i - 1].parts, k), rel(res[i].parts, k)
                        dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(c0, c1))))
                        # 急斜面の SCRAMBLE は歩容そのものの振りが約 0.45 rad/フレームあるため 0.5 を上限にする
                        self.assertLess(math.acos(dot), 0.5, (i, k))

    def test_large_step(self) -> None:
        sm = _make(_flat())
        res = _run(sm, steps=[2.0])
        self.assertTrue(sm.finished)
        for _, o in res:
            for m in o.parts.values():
                self.assertTrue(all(math.isfinite(x) for x in m))

    def test_frameoutput_defaults(self) -> None:
        o = FrameOutput(Phase.READY, {}, None, None, None)
        self.assertIsNone(o.motion)
        self.assertIsNone(o.cup)
        self.assertIsNone(o.snow)
        self.assertIsNone(o.bear)
        self.assertIsNone(o.flower)
        self.assertIsNone(o.title)

    def test_title_after_plant(self) -> None:
        sm = _make(_flat())
        titles = []
        for _, o in _run(sm):
            if o.phase in (Phase.SPAWN, Phase.READY, Phase.CLIMB, Phase.ARRIVAL):
                self.assertIsNone(o.title)
            if o.phase in (Phase.CELEBRATE, Phase.IDLE, Phase.DONE):
                self.assertIsNotNone(o.title)
                titles.append(o.title)
        self.assertTrue(titles)
        self.assertTrue(all(t == titles[0] for t in titles))
        assert sm.end_pos is not None
        self.assertAlmostEqual(
            titles[0][2], sm.end_pos[2] + config.TITLE_HEIGHT_H * H, places=6
        )


T_BEAR = config.T_BEAR_SURPRISE + config.T_BEAR_FLEE + 1.5


def _event_sm(seg: tuple) -> tuple:
    """イベント区間 seg を挟んだスケジュールの (状態機械, イベント) を返す。"""
    tr = _flat()
    sched = [
        ("walk", 0, 2, 0, 2.0, -1),
        seg,
        ("walk", seg[2], seg[2] + 2, 2.0, 4.0, -1),
    ]
    if seg[0] == "snow":
        sched[1] = ("snow", 2, 4, 2.0, 3.0, -1)
        sched[2] = ("walk", 4, 6, 3.0, 5.0, -1)
    evs = place_events(tr, sched, H, None)
    return ClimbStateMachine(tr, [], sched, H, None, None, None, events=evs), evs


def _run_pos(sm: ClimbStateMachine) -> list:
    """(now, out, その時点の位置) を返す。"""
    res = []
    now = BASE
    while not sm.finished and len(res) < 5000:
        o = sm.update(now)
        res.append((now, o, sm._pos))
        now += 1.0 / 30.0
    return res


class EventMotionTest(unittest.TestCase):
    """雪・熊・花などのイベント中の動きを検証する。"""

    T0 = config.T_SPAWN + config.T_READY

    def _during(self, sm: ClimbStateMachine, a: float, b: float) -> list:
        """区間 [a, b) 秒の登りフレームを (経過時間, 出力) の組で返す。"""
        return [
            (now - BASE - self.T0, o)
            for now, o in _run(sm)
            if o.phase == Phase.CLIMB and a <= now - BASE - self.T0 < b
        ]

    def test_snow(self) -> None:
        sm, evs = _event_sm(("snow", 2, 4, 2.0, 3.0, -1))
        self.assertEqual([e.kind for e in evs], ["snow"])
        res = _run(sm)
        self.assertTrue(sm.finished)
        for now, o in res:
            tw = now - BASE - self.T0
            if o.phase == Phase.CLIMB and 2.0 <= tw < 4.0:
                self.assertIn(o.motion, (Motion.WALK, Motion.HIKE, Motion.SCRAMBLE))
                self.assertIsInstance(o.snow, list)
                self.assertEqual(len(o.snow), config.SNOW_COUNT)
            elif o.phase == Phase.CLIMB and (tw < 1.9 or tw > 4.1):
                self.assertIsNone(o.snow)

    def test_snow_on_rope(self) -> None:
        tr = _wall()
        secs = rope_sections(tr, H)
        a, b = secs[0][:2]
        s = a + 0.3 * (b - a)
        sched = build_schedule(tr.length, secs, 6.0, events=[("snow", s)])
        kinds = [g[0] for g in sched]
        self.assertIn("rope_snow", kinds)
        g = sched[kinds.index("rope_snow")]
        evs = place_events(tr, sched, H, None)
        self.assertEqual([(e.kind, e.t0, e.t1) for e in evs], [("snow", g[1], g[2])])
        sm = ClimbStateMachine(tr, secs, sched, H, None, None, None, events=evs)
        saw = 0
        for now, o in _run(sm):
            tw = now - BASE - self.T0
            if o.phase != Phase.CLIMB:
                continue
            if g[1] + 0.05 <= tw < g[2] - 0.05:
                saw += 1
                self.assertEqual(o.motion, Motion.ROPE)
                self.assertIsNotNone(o.rope)
                self.assertIsInstance(o.snow, list)
                self.assertEqual(len(o.snow), config.SNOW_COUNT)
            elif tw < g[1] - 0.1 or tw > g[2] + 0.1:
                self.assertIsNone(o.snow)
        self.assertGreater(saw, 0)
        self.assertEqual(sm.rope_errors, 0)

    def test_bear(self) -> None:
        sm, evs = _event_sm(("bear", 2, 2 + T_BEAR, 2.0, 2.0, -1))
        ev = evs[0]
        far = 0.0
        seen_bear = False
        seen_none_after = False
        last_pos = None
        for now, o, spos in _run_pos(sm):
            tw = now - BASE - self.T0
            if o.phase != Phase.CLIMB:
                continue
            if 2.0 <= tw < 2.0 + T_BEAR:
                self.assertIs(o.motion, Motion.BEAR)
                if o.bear is not None:
                    seen_bear = True
                    self.assertTrue(_finite_orthonormal_scaled(o.bear))
                elif (
                    seen_bear and tw > 2.0 + config.T_BEAR_SURPRISE + config.T_BEAR_FLEE
                ):
                    seen_none_after = True
                far = max(far, math.dist(spos, ev.flee[0]))
                last_pos = spos
            else:
                self.assertIsNone(o.bear)
        self.assertTrue(sm.finished)
        self.assertTrue(seen_bear and seen_none_after)
        self.assertGreater(far, 1.0)
        assert last_pos is not None
        self.assertLess(math.dist(last_pos, ev.flee[0]), 0.3)

    def test_bear_poses_and_bob(self) -> None:
        sm, evs = _event_sm(("bear", 2, 2 + T_BEAR, 2.0, 2.0, -1))
        self.assertTrue(evs[0].flee)
        res = self._during(sm, 2.0, 2.0 + T_BEAR)
        zs = [o.parts["torso"][11] for _, o in res if _ < 2.0 + 0.8]
        self.assertGreater(max(zs) - min(zs), 0.1 * H)

    def test_flower(self) -> None:
        sm, evs = _event_sm(("flower", 2, 2 + config.T_FLOWER, 2.0, 2.0, -1))
        pos_set = set()
        shown = 0
        for now, o, spos in _run_pos(sm):
            tw = now - BASE - self.T0
            if o.phase != Phase.CLIMB:
                continue
            if 2.0 <= tw < 2.0 + config.T_FLOWER:
                self.assertIs(o.motion, Motion.FLOWER)
                assert o.flower is not None
                shown += 1
                self.assertTrue(all(math.isfinite(x) for x in o.flower))
                pos_set.add(round(spos[0], 9))
            else:
                self.assertIsNone(o.flower)
        self.assertGreater(shown, 10)
        self.assertEqual(len(pos_set), 1)
        self.assertTrue(sm.finished)

    def test_flower_sits(self) -> None:
        sm, _ = _event_sm(("flower", 2, 2 + config.T_FLOWER, 2.0, 2.0, -1))
        res = self._during(sm, 1.5, 2.0 + config.T_FLOWER)
        z0 = res[0][1].parts["torso"][11]
        mid = min(res, key=lambda r: abs(r[0] - (2.0 + config.T_FLOWER / 2)))
        self.assertLess(mid[1].parts["torso"][11], z0 - 0.15 * H)

    def test_events_default_empty(self) -> None:
        sm = ClimbStateMachine(_flat(), [], [("walk", 0, 2, 0, 4, -1)], H, None, None)
        self.assertEqual(sm.events, [])


def _finite_orthonormal_scaled(m: list) -> bool:
    """行列 m が有限で、スケール付きの直交系かどうかを返す。"""
    return all(math.isfinite(x) for x in m) and (_similarity_scale(m) or 0.0) > 0.0


def _run_wave(sm: WaveStateMachine) -> list:
    """WaveStateMachine を finished まで回し、(now, out) を返す。"""
    res = []
    now = BASE
    while not sm.finished and len(res) < 1000:
        res.append((now, sm.update(now)))
        now += 1.0 / 30.0
    return res


class WaveTest(unittest.TestCase):
    """WaveStateMachine の手振りのフェーズと出力を検証する。"""

    EYE = (10.0, 0.0, 5.0)
    UPV = (0.0, 0.0, 1.0)

    def _sm(
        self, n: Vec = UPV, eye: Vec = EYE, hooks: Hooks | None = None
    ) -> WaveStateMachine:
        """山頂の原点で手を振る WaveStateMachine を作る。"""
        return WaveStateMachine((0.0, 0.0, 0.0), n, H, eye, hooks)

    def test_phases_and_outputs(self) -> None:
        sm = self._sm()
        res = _run_wave(sm)
        order: list[Phase] = []
        for _, o in res:
            if not order or order[-1] != o.phase:
                order.append(o.phase)
        self.assertEqual(order, [Phase.SPAWN, Phase.WAVE, Phase.DONE])
        self.assertAlmostEqual(
            res[-1][0] - BASE, config.T_SPAWN + config.T_WAVE, delta=2.0 / 30.0
        )
        for _, o in res:
            self.assertIsNone(o.rope)
            self.assertIsNone(o.flag)
            self.assertIsNone(o.camera)
            self.assertIsNone(o.cup)
            self.assertIsNone(o.motion)
        self.assertEqual(sm.climb_time, 0.0)
        self.assertEqual(sm.frames, len(res) - 1)

    def test_orientation(self) -> None:
        sm = self._sm()
        res = _run_wave(sm)
        m = res[len(res) // 2][1].parts["torso"]
        for a, b in zip(_col(m, 1), (1.0, 0.0, 0.0)):
            self.assertAlmostEqual(a, b, 6)
        for a, b in zip(_col(m, 2), self.UPV):
            self.assertAlmostEqual(a, b, 6)
        self.assertEqual(sm.foot, (0.0, 0.0, 0.04 * H))
        for a, b in zip((m[3], m[7], m[11]), sm.foot):
            self.assertAlmostEqual(a, b, 6)

    def test_degenerate_orientation(self) -> None:
        sm = self._sm(eye=(0.0, 0.0, 10.0))
        m = sm._root
        for a, b in zip(_col(m, 1), (0.0, 1.0, 0.0)):
            self.assertAlmostEqual(a, b, 6)
        # eye を足元の真上に置く (足元は pos + n * 0.04H)
        sm = self._sm(n=(0.6, 0.0, 0.8), eye=(0.6 * 0.04 * H, 0.0, 10.0))
        for a, b in zip(_col(sm._root, 1), (1.0, 0.0, 0.0)):
            self.assertAlmostEqual(a, b, 6)

    def test_matrices_and_arm(self) -> None:
        sm = self._sm()
        res = _run_wave(sm)
        for _, o in res:
            for m in o.parts.values():
                if o.phase == Phase.SPAWN:
                    self.assertIsNotNone(_similarity_scale(m))
                else:
                    self.assertTrue(_finite_orthonormal(m))
        mid = res[len(res) // 2][1]
        tip = sm_mod._hand(mid.parts, H)
        shoulder_z = mid.parts["armR"][11]
        self.assertGreater(tip[2], shoulder_z)

    def test_hooks_and_finish(self) -> None:
        events: list[tuple] = []
        hooks = Hooks()
        hooks.subscribe("phase_enter", lambda phase, now: events.append(("in", phase)))
        hooks.subscribe("phase_exit", lambda phase, now: events.append(("out", phase)))
        sm = self._sm(hooks=hooks)
        _run_wave(sm)
        ins = [p for k, p in events if k == "in"]
        outs = [p for k, p in events if k == "out"]
        self.assertEqual(ins, [Phase.SPAWN, Phase.WAVE, Phase.DONE])
        self.assertEqual(outs, ins[:-1])
        f = sm.frames
        sm.update(BASE + 999.0)
        self.assertEqual(sm.frames, f)

    def test_back_facing_normal(self) -> None:
        sm = self._sm(n=(0.0, 0.0, -1.0))
        self.assertEqual(sm.foot, (0.0, 0.0, 0.04 * H))
        for _, o in _run_wave(sm):
            for m in o.parts.values():
                self.assertTrue(all(math.isfinite(x) for x in m))


if __name__ == "__main__":
    unittest.main()
