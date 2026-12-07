# Fusion360API Python module
"""ClimbStateMachine の段階遷移・出力・hooks を検証する。"""

from __future__ import annotations

import math
import unittest

import _support  # noqa: F401

from TinySummit import config
from TinySummit.animation.camera_math import FollowCamState
from TinySummit.animation.hooks import Hooks
from TinySummit.animation.schedule import build_schedule, schedule_at
from TinySummit.animation.state_machine import (
    ClimbStateMachine,
    FrameOutput,
    Phase,
)
from TinySummit.core.track import Track, rope_sections

H = 1.0
BASE = 1000.0


def _flat() -> Track:
    n = 30
    return Track([(i * 0.3, 0.0, 0.0) for i in range(n)], [(0.0, 0.0, 1.0)] * n, H)


def _wall() -> Track:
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


def _make(
    track: Track,
    cam: bool = False,
    hooks: Hooks | None = None,
    duration: float = 6.0,
) -> ClimbStateMachine:
    secs = rope_sections(track, H)
    sched = build_schedule(track.length, secs, duration)
    fc = FollowCamState(H, (10.0, 10.0, 5.0), (0.0, 0.0, 0.0)) if cam else None
    return ClimbStateMachine(track, secs, sched, H, None, fc, hooks)


def _run(sm: ClimbStateMachine, steps=None, limit: int = 5000) -> list:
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
    if not all(math.isfinite(x) for x in m):
        return False
    r = [[m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]]
    for a in range(3):
        for b in range(3):
            d = sum(r[a][k] * r[b][k] for k in range(3))
            if abs(d - (1.0 if a == b else 0.0)) > 1e-6:
                return False
    return True


class StateMachineTest(unittest.TestCase):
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
                Phase.READY,
                Phase.CLIMB,
                Phase.ARRIVAL,
                Phase.PLANT,
                Phase.CELEBRATE,
                Phase.DONE,
            ],
        )
        total = res[-1][0] - BASE
        sched_total = sm.sched[-1][2]
        summit = config.T_ARRIVAL + config.T_PLANT + config.T_CELEBRATE
        expect = config.T_READY + sched_total + summit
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
                self.assertTrue(_finite_orthonormal(m))
            self.assertIsNone(o.camera)
            self.assertIsNone(o.rope)
            if o.phase in (Phase.READY, Phase.CLIMB, Phase.ARRIVAL):
                if o.flag is not None:
                    self.assertGreaterEqual(o.flag.t, config.T_ARRIVAL)
            if o.phase in (Phase.READY, Phase.CLIMB):
                self.assertIsNone(o.flag)
            if o.phase in (Phase.PLANT, Phase.CELEBRATE):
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
            tw = now - BASE - config.T_READY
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

        def boom(*a, **k):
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
        # orbit 付きなので登頂演出は T_ARRIVAL+ORBIT_SEC 以上
        self.assertGreaterEqual(
            res[-1][0] - BASE,
            config.T_READY + sm.sched[-1][2] + config.T_ARRIVAL + config.ORBIT_SEC,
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

        def boom(*a, **k):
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
                self.assertTrue(_finite_orthonormal(m))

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
                Phase.READY,
                Phase.CLIMB,
                Phase.ARRIVAL,
                Phase.PLANT,
                Phase.CELEBRATE,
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


if __name__ == "__main__":
    unittest.main()
