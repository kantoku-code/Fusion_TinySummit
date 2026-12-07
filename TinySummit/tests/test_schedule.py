# Fusion360API Python module
"""登攀スケジュールとロープ形状 (rope_shape) を検証する。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

from TinySummit.animation import schedule
from TinySummit.config import (
    BEAR_FLEE_SPEED,
    ROPE_SPEED,
    T_BEAR_FLEE,
    T_BEAR_SURPRISE,
    T_COFFEE,
    T_FLOWER,
    T_REST,
    T_ROPE_SETUP,
    T_ROPE_STOW,
    SNOW_SPEED,
    T_SNOW,
)
from TinySummit.core.track import Track

_ROPE_FIXED = T_ROPE_SETUP + T_ROPE_STOW + T_COFFEE  # 登り・空中
_DESC_FIXED = T_ROPE_SETUP + T_ROPE_STOW + T_REST  # 壁の降り


def _fixed(ss: list) -> float:
    """区間リストから固定時間 (ロープ・降下) の合計を返す。"""
    return sum(_ROPE_FIXED if sec[2] else _DESC_FIXED for sec in ss)


def _wall() -> Track:
    """x 向きの法線を持つ垂直な壁のトラックを返す。"""
    return Track([(0.0, 0.0, i * 0.25) for i in range(24)], [(1.0, 0.0, 0.0)] * 24, 1.0)


def _air_track() -> tuple[Track, tuple]:
    """物体 1 (平地) → 空中のたるみ放物線 → 物体 2 (低い平地) の経路と空中区間。"""
    pts = [(i * 0.25, 0.0, 0.0) for i in range(13)]  # x 0..3
    n = 12
    for j in range(1, n):
        f = j / n
        pts.append((3.0 + 3.0 * f, 0.0, -0.5 * f - 1.2 * f * (1.0 - f)))
    pts += [(6.0 + i * 0.25, 0.0, -0.5) for i in range(13)]
    tr = Track(pts, [(0.0, 0.0, 1.0)] * len(pts), 1.0)
    return tr, (tr.s[12], tr.s[12 + n], True, True)


class ScheduleTest(unittest.TestCase):
    """build_schedule の構成・イベント挿入・移動速度を検証する。"""

    def test_build_schedule(self) -> None:
        for ss in ([], [(2.0, 5.0, True)], [(1.0, 3.0, True), (6.0, 8.0, False)]):
            sc = schedule.build_schedule(10.0, ss, 15.0)
            self.assertAlmostEqual(sc[-1][2], 15.0 + _fixed(ss), places=6)
            self.assertEqual(sc[0][1], 0.0)
            for q in range(len(sc) - 1):
                self.assertAlmostEqual(sc[q][2], sc[q + 1][1], places=9)
                self.assertLessEqual(sc[q][4], sc[q + 1][3] + 1e-9)
            self.assertTrue(all(seg[3] <= seg[4] + 1e-12 for seg in sc))
            self.assertEqual(sc[-1][4], 10.0)
            self.assertEqual(schedule.schedule_at(sc, 0.0)[1], 0.0)
            self.assertAlmostEqual(schedule.schedule_at(sc, 1e9)[1], 10.0, places=9)
            self.assertEqual([seg[0] for seg in sc].count("rope"), len(ss))

    def test_build_schedule_air(self) -> None:
        tr, sec = _air_track()
        sc = schedule.build_schedule(tr.length, [sec], 15.0)
        kinds = [seg[0] for seg in sc]
        self.assertEqual(
            kinds, ["walk", "rope_setup", "rope", "rope_stow", "coffee", "walk"]
        )
        self.assertAlmostEqual(sc[-1][2], 15.0 + _ROPE_FIXED, places=6)
        self.assertEqual((sc[2][3], sc[2][4]), (sec[0], sec[1]))

    def test_break_after_each_stow(self) -> None:
        """登り・空中 (降りでも) の後はコーヒー、壁の降りの後は立って休む。"""
        ss = [(1.0, 3.0, True), (4.0, 5.0, False), (6.0, 8.0, False, True)]
        sc = schedule.build_schedule(10.0, ss, 30.0)
        idx = [i for i, g in enumerate(sc) if g[0] == "rope_stow"]
        self.assertEqual(len(idx), 3)
        for i, (want, dt) in zip(
            idx, [("coffee", T_COFFEE), ("rest", T_REST), ("coffee", T_COFFEE)]
        ):
            kind, t0, t1, s0, s1, sec = sc[i + 1]
            self.assertEqual((kind, sec), (want, -1))
            self.assertAlmostEqual(t1 - t0, dt)
            self.assertEqual((s0, s1), (sc[i][4], sc[i][4]))
        fixed = 2 * _ROPE_FIXED + _DESC_FIXED
        self.assertAlmostEqual(sc[-1][2], 30.0 + fixed, places=6)

    def test_snow_splits_walk(self) -> None:
        base = schedule.build_schedule(10.0, [], 20.0)
        sc = schedule.build_schedule(10.0, [], 20.0, events=[("snow", 3.0)])
        self.assertEqual([g[0] for g in sc], ["walk", "snow", "walk"])
        v = schedule.move_speed(10.0, [], 20.0)
        g = sc[1]
        self.assertAlmostEqual(g[2] - g[1], T_SNOW)
        self.assertEqual((g[3], g[5]), (3.0, -1))
        self.assertAlmostEqual(g[4], 3.0 + T_SNOW * SNOW_SPEED * v)
        self.assertAlmostEqual(
            sc[-1][2], base[-1][2] + T_SNOW * (1.0 - SNOW_SPEED), places=9
        )
        self.assertEqual((sc[0][4], sc[2][3], sc[2][4]), (3.0, g[4], 10.0))

    def test_snow_clipped_at_boundary(self) -> None:
        ss = [(6.0, 8.0, True)]
        v = schedule.move_speed(10.0, ss, 40.0)
        s = 6.0 - 0.5 * SNOW_SPEED * v * T_SNOW / 2  # 区間手前で短くなる
        sc = schedule.build_schedule(10.0, ss, 40.0, events=[("snow", s)])
        g = next(x for x in sc if x[0] == "snow")
        self.assertAlmostEqual(g[4], 6.0)
        self.assertAlmostEqual(g[2] - g[1], (6.0 - s) / (SNOW_SPEED * v))
        self.assertLess(g[2] - g[1], T_SNOW)
        base = schedule.build_schedule(10.0, ss, 40.0)
        extra = (6.0 - s) / v * (1.0 / SNOW_SPEED - 1.0)
        self.assertAlmostEqual(sc[-1][2], base[-1][2] + extra, places=9)

    def test_snow_splits_rope(self) -> None:
        ss = [(2.0, 8.0, True)]
        base = schedule.build_schedule(10.0, ss, 30.0)
        sc = schedule.build_schedule(10.0, ss, 30.0, events=[("snow", 3.0)])
        self.assertEqual(
            [g[0] for g in sc],
            [
                "walk",
                "rope_setup",
                "rope",
                "rope_snow",
                "rope",
                "rope_stow",
                "coffee",
                "walk",
            ],
        )
        vr = schedule.move_speed(10.0, ss, 30.0) * ROPE_SPEED
        g = sc[3]
        self.assertAlmostEqual(g[2] - g[1], T_SNOW)
        self.assertEqual((g[3], g[5]), (3.0, 0))
        self.assertAlmostEqual(g[4], 3.0 + T_SNOW * SNOW_SPEED * vr)
        self.assertEqual((sc[2][3], sc[2][4], sc[4][4]), (2.0, 3.0, 8.0))
        self.assertTrue(all(x[5] == 0 for x in sc[2:5]))
        self.assertAlmostEqual(
            sc[-1][2], base[-1][2] + T_SNOW * (1.0 - SNOW_SPEED), places=9
        )
        for q in range(len(sc) - 1):
            self.assertAlmostEqual(sc[q][2], sc[q + 1][1], places=9)

    def test_rope_snow_clipped_at_section_end(self) -> None:
        ss = [(2.0, 5.0, True)]
        sc = schedule.build_schedule(10.0, ss, 30.0, events=[("snow", 4.9)])
        kinds = [g[0] for g in sc]
        self.assertIn("rope_snow", kinds)
        g = sc[kinds.index("rope_snow")]
        self.assertAlmostEqual(g[4], 5.0)
        self.assertLess(g[2] - g[1], T_SNOW)
        self.assertEqual(kinds[kinds.index("rope_snow") + 1], "rope_stow")

    def test_bear_and_flower_fixed_duration(self) -> None:
        base = schedule.build_schedule(10.0, [], 20.0)
        for kind, dt in (
            ("bear", T_BEAR_SURPRISE + T_BEAR_FLEE * (1.0 + BEAR_FLEE_SPEED)),
            ("flower", T_FLOWER),
        ):
            sc = schedule.build_schedule(10.0, [], 20.0, events=[(kind, 4.0)])
            self.assertEqual([g[0] for g in sc], ["walk", kind, "walk"])
            g = sc[1]
            self.assertAlmostEqual(g[2] - g[1], dt)
            self.assertEqual((g[3], g[4], g[5]), (4.0, 4.0, -1))
            self.assertAlmostEqual(sc[-1][2], base[-1][2] + dt, places=6)

    def test_events_sorted_with_rope(self) -> None:
        ss = [(6.0, 8.0, True)]
        sc = schedule.build_schedule(
            10.0, ss, 40.0, events=[("flower", 9.0), ("bear", 2.0), ("flower", 4.0)]
        )
        self.assertEqual(
            [g[0] for g in sc if g[0] in ("bear", "flower")],
            ["bear", "flower", "flower"],
        )
        self.assertEqual(
            [g[3] for g in sc if g[0] in ("bear", "flower")], [2.0, 4.0, 9.0]
        )
        for q in range(len(sc) - 1):
            self.assertAlmostEqual(sc[q][2], sc[q + 1][1], places=9)

    def test_events_invalid_ignored(self) -> None:
        ss = [(2.0, 5.0, True)]
        base = schedule.build_schedule(10.0, ss, 30.0)
        for s in (3.0, 2.0, 5.0, 0.0, 10.0, -1.0, 11.0):
            for k in ("snow", "bear", "flower", "unknown"):
                if (k, s) == ("snow", 3.0):  # ロープ区間内部の雪は有効 (rope_snow)
                    continue
                got = schedule.build_schedule(10.0, ss, 30.0, events=[(k, s)])
                self.assertEqual(got, base, (k, s))

    def test_move_speed_matches_schedule(self) -> None:
        ss = [(2.0, 4.0, True)]
        self.assertAlmostEqual(schedule.move_speed(10.0, ss, 6.0, 1.0), 12.0 / 6.0)
        self.assertAlmostEqual(schedule.move_speed(10.0, ss, 60.0, 1.0), 1.0)
        self.assertAlmostEqual(schedule.move_speed(10.0, [], 20.0), 0.5)
        self.assertEqual(schedule.move_speed(0.0, [], 20.0), 1.0)
        sc = schedule.build_schedule(10.0, [], 20.0)
        v = schedule.move_speed(10.0, [], 20.0)
        self.assertAlmostEqual((sc[0][4] - sc[0][3]) / (sc[0][2] - sc[0][1]), v)

    def test_speed_natural_and_capped(self) -> None:
        ss = [(2.0, 4.0, True)]  # 歩行 8 + ロープ 2 (歩行換算 4) = 12
        sc = schedule.build_schedule(10.0, ss, 60.0, 1.0)
        move = sum(g[2] - g[1] for g in sc if g[0] in ("walk", "rope"))
        self.assertAlmostEqual(move, 12.0, places=6)  # 自然速度のまま
        self.assertAlmostEqual(sc[-1][2], 12.0 + _ROPE_FIXED, places=6)
        sc = schedule.build_schedule(10.0, ss, 6.0, 1.0)
        move = sum(g[2] - g[1] for g in sc if g[0] in ("walk", "rope"))
        self.assertAlmostEqual(move, 6.0, places=6)  # 上限で速める
        self.assertAlmostEqual(sc[-1][2], 6.0 + _ROPE_FIXED, places=6)

    def test_schedule_at_empty(self) -> None:
        self.assertEqual(schedule.schedule_at([], 3.0), ("walk", 0.0, 1.0))


class RopeShapeTest(unittest.TestCase):
    """rope_shape の地上ロープの形状を検証する。"""

    secs = [(1.0, 4.0, True)]
    hand = (0.1, 0.0, 2.0)

    def test_piton_only_for_rope(self) -> None:
        tr = _wall()
        for kind in ("rope_setup", "rope_stow", "walk"):
            f = schedule.rope_shape(tr, self.secs, kind, 0.7, 0, 2.0, self.hand, 1.0)
            self.assertIsNone(f.piton, kind)
        f = schedule.rope_shape(tr, self.secs, "rope", 0.5, 0, 2.0, self.hand, 1.0)
        self.assertIsNotNone(f.piton)
        pos, _, nrm, _ = tr.sample(4.0)
        assert f.piton
        self.assertAlmostEqual(f.piton[0], pos[0] + nrm[0] * (0.06 - tr.offset))
        self.assertAlmostEqual(f.piton[2], pos[2])

    def test_line_contains_hand_and_visibility(self) -> None:
        tr = _wall()
        f = schedule.rope_shape(tr, self.secs, "rope", 0.5, 0, 2.0, self.hand, 1.0)
        self.assertIn(self.hand, f.line)
        self.assertGreaterEqual(len(f.line), 2)
        # setup 序盤はロープ未展開
        f = schedule.rope_shape(
            tr, self.secs, "rope_setup", 0.2, 0, 1.0, self.hand, 1.0
        )
        self.assertEqual(f.line, [])
        # stow 完了で非表示
        f = schedule.rope_shape(tr, self.secs, "rope_stow", 1.0, 0, 4.0, self.hand, 1.0)
        self.assertEqual(f.line, [])
        self.assertIsNone(f.piton)

    def test_descending_anchor_is_low_end(self) -> None:
        tr = _wall()
        secs = [(1.0, 4.0, False)]
        f = schedule.rope_shape(tr, secs, "rope", 0.5, 0, 3.0, self.hand, 1.0)
        pos, _, nrm, _ = tr.sample(1.0)
        assert f.piton
        self.assertAlmostEqual(f.piton[2], pos[2])


class AirRopeShapeTest(unittest.TestCase):
    """rope_shape の空中ロープの形状を検証する。"""

    hand = (0.0, 0.0, 0.0)

    def setUp(self) -> None:
        """空中トラックと区間・端点を用意する。"""
        self.tr, self.sec = _air_track()
        self.secs = [self.sec]
        self.p0 = self.tr.sample(self.sec[0])[0]
        self.p1 = self.tr.sample(self.sec[1])[0]

    def _shape(self, kind: str, u: float) -> schedule.RopeFrame:
        """指定した種別と進行度 u のロープ形状を返す。"""
        return schedule.rope_shape(self.tr, self.secs, kind, u, 0, 0.0, self.hand, 1.0)

    def test_setup_grows_from_takeoff(self) -> None:
        self.assertEqual(self._shape("rope_setup", 0.0).line, [])
        a, b = self._shape("rope_setup", 0.4), self._shape("rope_setup", 0.9)
        for f in (a, b):
            self.assertIsNone(f.piton)
            self.assertGreaterEqual(len(f.line), 2)
            self.assertEqual(f.line[0], self.p0)
            self.assertNotIn(self.hand, f.line)
        self.assertLess(len(a.line), len(b.line))
        self.assertLess(a.line[-1][0], b.line[-1][0])

    def test_rope_full_with_piton(self) -> None:
        f = self._shape("rope", 0.5)
        self.assertEqual(f.line[0], self.p0)
        self.assertEqual(f.line[-1], self.p1)
        self.assertTrue(any(p[2] < self.p0[2] - 0.1 for p in f.line))  # たるみ
        pos, _, nrm, _ = self.tr.sample(self.sec[1])
        assert f.piton
        self.assertAlmostEqual(f.piton[2], pos[2] - self.tr.offset + 0.06)
        self.assertAlmostEqual(f.piton[0], pos[0])

    def test_stow_shrinks_to_landing(self) -> None:
        a, b = self._shape("rope_stow", 0.1), self._shape("rope_stow", 0.6)
        for f in (a, b):
            self.assertIsNone(f.piton)
            self.assertEqual(f.line[-1], self.p1)
        self.assertGreater(len(a.line), len(b.line))
        self.assertEqual(self._shape("rope_stow", 1.0).line, [])


if __name__ == "__main__":
    unittest.main()
