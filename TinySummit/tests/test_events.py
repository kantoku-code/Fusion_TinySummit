# Fusion360API Python module
"""ランダムイベント (雪・熊・花) の選択と幾何配置 (animation/events) を検証する。"""

from __future__ import annotations

import math
import random
import unittest

import _support  # noqa: F401

from TinySummit.animation import events
from TinySummit.animation.schedule import build_schedule
from TinySummit.config import (
    BEAR_FLEE_SPEED,
    EVENT_GAP_H,
    ROPE_SPEED,
    SNOW_COUNT,
    SNOW_SPEED,
    T_BEAR_FLEE,
    T_SNOW,
)
from TinySummit.core.track import Track
from TinySummit.core.vec import Vec


def _flat(n: int = 100) -> Track:
    """傾斜のない (水平な) トラックを作る。"""
    return Track([(i * 0.3, 0.0, 0.0) for i in range(n)], [(0.0, 0.0, 1.0)] * n, 1.0)


def _steep(n: int = 100) -> Track:
    """法線が水平で急斜面扱いになるトラックを作る。"""
    return Track([(i * 0.3, 0.0, 0.0) for i in range(n)], [(1.0, 0.0, 0.0)] * n, 1.0)


def _floor_hit(a: Vec, b: Vec) -> float | None:
    """z=0 の水平面との交差 (鉛直線分用)。"""
    if (a[2] - 0.0) * (b[2] - 0.0) > 0 or a[2] == b[2]:
        return None
    return (a[2] - 0.0) / (a[2] - b[2])


class FreeRangesTest(unittest.TestCase):
    """free_ranges のイベント配置可能区間を検証する。"""

    def test_excludes_ends_and_ropes(self) -> None:
        tr = _flat()
        L = tr.length
        sec = (10.0, 12.0, True)
        rs = events.free_ranges(tr, [sec], 1.0)
        self.assertEqual(rs, [(2.0, 9.0), (13.0, L - 2.0)])

    def test_no_ropes(self) -> None:
        tr = _flat()
        self.assertEqual(events.free_ranges(tr, [], 1.0), [(2.0, tr.length - 2.0)])

    def test_too_short(self) -> None:
        tr = _flat(10)  # L = 2.7 < 4H
        self.assertEqual(events.free_ranges(tr, [], 1.0), [])


class PickEventsTest(unittest.TestCase):
    """pick_events のイベント選択 (確率・間隔・勾配) を検証する。"""

    def test_prob_zero_and_one(self) -> None:
        tr = _flat(300)
        for seed in range(5):
            r = random.Random(seed)
            self.assertEqual(events.pick_events(tr, [], 1.0, 1.0, r, False, 0.0), [])
            got = events.pick_events(tr, [], 1.0, 1.0, random.Random(seed), False, 1.0)
            self.assertEqual(sorted(k for k, _ in got), sorted(events.EVENT_KINDS))

    def test_force(self) -> None:
        tr = _flat(300)
        got = events.pick_events(tr, [], 1.0, 1.0, random.Random(1), True, 0.0)
        self.assertEqual(sorted(k for k, _ in got), sorted(events.EVENT_KINDS))
        self.assertEqual([s for _, s in got], sorted(s for _, s in got))

    def test_spacing_and_ranges(self) -> None:
        tr = _flat(300)
        secs = [(30.0, 32.0, True)]
        rs = events.free_ranges(tr, secs, 1.0)
        v = 1.0
        for seed in range(30):
            got = events.pick_events(tr, secs, 1.0, v, random.Random(seed), True)
            iv = []
            for k, s in got:
                on_rope = any(a < s < b for a, b, *_ in secs)
                span = T_SNOW * SNOW_SPEED * v * (ROPE_SPEED if on_rope else 1.0)
                e = s + (span if k == "snow" else 0.0)
                allowed = rs + ([(a, b) for a, b, *_ in secs] if k == "snow" else [])
                self.assertTrue(
                    any(a - 1e-9 <= s and e <= b + 1e-9 for a, b in allowed)
                )
                iv.append((s, e))
            iv.sort()
            for (_, e0), (s1, _) in zip(iv, iv[1:]):
                self.assertGreaterEqual(s1 - e0, EVENT_GAP_H - 1e-9)

    def test_skip_when_no_room(self) -> None:
        tr = _flat(30)  # free 長さ ~ 4.7、snow は v=10 で 20 必要
        got = events.pick_events(tr, [], 1.0, 10.0, random.Random(0), True)
        self.assertNotIn("snow", [k for k, _ in got])
        tr = _flat(10)
        self.assertEqual(
            events.pick_events(tr, [], 1.0, 1.0, random.Random(0), True), []
        )

    def test_snow_on_rope(self) -> None:
        tr = _flat(40)  # L = 11.7、歩行範囲は狭く雪 (v=1 で 2.5) は置けない
        secs = [(3.0, 9.0, True)]
        for seed in range(10):
            got = events.pick_events(tr, secs, 1.0, 1.0, random.Random(seed), True)
            snow = [s for k, s in got if k == "snow"]
            self.assertEqual(len(snow), 1)
            s = snow[0]
            self.assertTrue(
                3.0 < s and s + T_SNOW * SNOW_SPEED * ROPE_SPEED <= 9.0 + 1e-9
            )

    def test_prefers_gentle_slope(self) -> None:
        n = 200
        nrm = [(0.0, 0.0, 1.0) if 100 <= i < 140 else (1.0, 0.0, 0.0) for i in range(n)]
        tr = Track([(i * 0.3, 0.0, 0.0) for i in range(n)], nrm, 1.0)
        for seed in range(20):
            for k, s in events.pick_events(tr, [], 1.0, 0.1, random.Random(seed), True):
                if k != "snow":
                    self.assertLess(90.0 * tr.sample(s)[3], 40.0)
        # 全域が急でも置ける
        got = events.pick_events(_steep(), [], 1.0, 0.1, random.Random(0), True)
        self.assertEqual(len(got), 3)


class PlaceEventsTest(unittest.TestCase):
    """place_events のイベント配置 (熊の見通し判定含む) を検証する。"""

    def _sched(self, tr: Track) -> list:
        """snow・bear・flower を含むスケジュールを作る。"""
        return build_schedule(
            tr.length,
            [],
            30.0,
            events=[("snow", 5.0), ("bear", 12.0), ("flower", 20.0)],
        )

    def test_hit_none_returns_all(self) -> None:
        tr = _flat()
        sc = self._sched(tr)
        evs = events.place_events(tr, sc, 1.0)
        self.assertEqual([e.kind for e in evs], ["snow", "bear", "flower"])
        seg = {g[0]: g for g in sc}
        for e in evs:
            self.assertEqual(
                (e.t0, e.t1, e.s), (seg[e.kind][1], seg[e.kind][2], seg[e.kind][3])
            )
        snow, bear, flower = evs
        self.assertIsNone(snow.bear_pos)
        self.assertIsNotNone(bear.bear_pos)
        self.assertIsNotNone(bear.bear_fwd)
        self.assertEqual(len(bear.flee), 6)
        self.assertEqual(bear.flee[0], tr.sample(12.0)[0])
        self.assertIsNotNone(flower.flower_pos)

    def test_flee_length_and_start(self) -> None:
        tr = _flat()
        sc = self._sched(tr)
        for hit in (None, _floor_hit):
            for v in (1.0, 0.4):
                bear = events.place_events(tr, sc, 1.0, hit, v)[1]
                self.assertEqual(len(bear.flee), 6)
                self.assertEqual(bear.flee[0], tr.sample(12.0)[0])
                d = math.dist(bear.flee[0][:2], bear.flee[-1][:2])
                self.assertAlmostEqual(d, BEAR_FLEE_SPEED * v * T_BEAR_FLEE, places=6)

    def test_ground(self) -> None:
        self.assertIsNone(events.ground((0.0, 0.0, 0.0), 1.0, None))
        g = events.ground((1.0, 2.0, 1.0), 1.0, _floor_hit)
        assert g
        self.assertAlmostEqual(g[2], 0.0)
        self.assertEqual(g[:2], (1.0, 2.0))
        self.assertIsNone(events.ground((0.0, 0.0, 9.0), 1.0, lambda a, b: None))

    def test_bear_line_of_sight_picks_next(self) -> None:
        tr = _flat()
        sc = build_schedule(tr.length, [], 30.0, events=[("bear", 12.0)])
        pos = tr.sample(12.0)[0]

        # 鉛直 (地面) は通し、視線 (水平寄り) だけ最初の候補方向 (+y 側) を遮る
        def hit(a: Vec, b: Vec) -> float | None:
            """鉛直線分は床で、それ以外は pos より奥の線分だけ遮る代役。"""
            if abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9:
                return _floor_hit(a, b)
            return 0.5 if b[1] > pos[1] + 1.0 else None

        bear = events.place_events(tr, sc, 1.0, hit)[0]
        assert bear.bear_pos
        self.assertLess(bear.bear_pos[1], pos[1] + 1.0)
        self.assertAlmostEqual(bear.bear_pos[0], pos[0] + 3.0)  # 前方 3H の 2 番目候補
        self.assertAlmostEqual(bear.bear_pos[1], pos[1] - 1.5)
        fwd = bear.bear_fwd
        assert fwd
        self.assertAlmostEqual(math.hypot(fwd[0], fwd[1]), 1.0)
        self.assertEqual(fwd[2], 0.0)
        self.assertLess(fwd[0], 0.0)  # 熊は前方にいて登山者の方を向く

    def test_bear_fallback_to_track(self) -> None:
        tr = _flat()
        sc = build_schedule(tr.length, [], 30.0, events=[("bear", 12.0)])

        def blocked(a: Vec, b: Vec) -> float | None:
            """鉛直線分は床で、それ以外は常に遮る代役。"""
            return _floor_hit(a, b) if a[0] == b[0] and a[1] == b[1] else 0.1

        bear = events.place_events(tr, sc, 1.0, blocked)[0]
        self.assertEqual(bear.bear_pos, tr.sample(15.0)[0])


class SnowTest(unittest.TestCase):
    """snow_table の雪片テーブルを検証する。"""

    def test_table(self) -> None:
        t = events.snow_table(7)
        self.assertEqual(len(t), SNOW_COUNT)
        self.assertEqual(t, events.snow_table(7))
        self.assertNotEqual(t, events.snow_table(8))
        for ang, rr, ph, spd, sph in t:
            self.assertTrue(0.0 <= rr <= 1.0 and 0.0 <= ph <= 1.0)
            self.assertTrue(0.7 <= spd <= 1.3)
        self.assertEqual(len(events.snow_table(1, 5)), 5)

    def test_flakes_inside_cylinder(self) -> None:
        H, c = 2.0, (1.0, -3.0, 4.0)
        tbl = events.snow_table(3)
        for te in (0.0, 0.37, 1.0, 5.5, 123.4):
            fl = events.snow_flakes(tbl, c, H, te)
            self.assertEqual(len(fl), len(tbl))
            for x, y, z in fl:
                self.assertLessEqual(math.hypot(x - c[0], y - c[1]), 2.5 * H + 1e-9)
                self.assertTrue(c[2] - 0.5 * H - 1e-9 <= z <= c[2] + 2.5 * H + 1e-9)

    def test_flakes_fall_and_wrap(self) -> None:
        H = 1.0
        tbl = [(0.0, 0.0, 0.5, 1.0, 0.0)]
        z0 = events.snow_flakes(tbl, (0.0, 0.0, 0.0), H, 0.0)[0][2]
        z1 = events.snow_flakes(tbl, (0.0, 0.0, 0.0), H, 1.0)[0][2]
        self.assertAlmostEqual(z0 - z1, 0.8 * H)
        zw = events.snow_flakes(tbl, (0.0, 0.0, 0.0), H, 3.0)[0][
            2
        ]  # 下端を越えて上へ戻る
        self.assertGreater(zw, z1)


if __name__ == "__main__":
    unittest.main()
