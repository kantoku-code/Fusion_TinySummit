# Fusion360API Python module
"""登攀スケジュールとロープ形状 (rope_shape) を検証する。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

from TinySummit.animation import schedule
from TinySummit.config import T_COFFEE, T_REST, T_ROPE_SETUP, T_ROPE_STOW
from TinySummit.core.track import Track

_ROPE_FIXED = T_ROPE_SETUP + T_ROPE_STOW + T_COFFEE  # 登り・空中
_DESC_FIXED = T_ROPE_SETUP + T_ROPE_STOW + T_REST  # 壁の降り


def _fixed(ss: list) -> float:
    return sum(_ROPE_FIXED if sec[2] else _DESC_FIXED for sec in ss)


def _wall() -> Track:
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

    def test_coffee_split(self) -> None:
        sc = schedule.build_schedule(10.0, [(6.0, 8.0, True)], 40.0, coffee_s=3.0)
        kinds = [g[0] for g in sc]
        self.assertEqual(
            kinds,
            ["walk", "coffee", "walk", "rope_setup", "rope", "rope_stow", "coffee", "walk"],
        )
        c = sc[1]
        self.assertAlmostEqual(c[2] - c[1], T_COFFEE)
        self.assertEqual((c[3], c[4], c[5]), (3.0, 3.0, -1))
        self.assertEqual((sc[0][4], sc[2][3], sc[2][4]), (3.0, 3.0, 6.0))
        self.assertAlmostEqual(sc[-1][2], 40.0 + T_COFFEE + _ROPE_FIXED, places=6)
        self.assertEqual(sc[-1][4], 10.0)

    def test_coffee_without_sections(self) -> None:
        sc = schedule.build_schedule(10.0, [], 20.0, coffee_s=5.0)
        self.assertEqual([g[0] for g in sc], ["walk", "coffee", "walk"])
        self.assertAlmostEqual(sc[-1][2], 20.0 + T_COFFEE, places=6)

    def test_coffee_invalid_ignored(self) -> None:
        ss = [(2.0, 5.0, True)]
        base = schedule.build_schedule(10.0, ss, 30.0)
        for cs in (3.0, 2.0, 5.0, 0.0, 10.0, -1.0, 11.0):
            self.assertEqual(schedule.build_schedule(10.0, ss, 30.0, cs), base, cs)

    def test_legacy_without_rope_coffee(self) -> None:
        sc = schedule.build_schedule(10.0, [], 15.0, coffee_s=None)
        self.assertEqual(sc, [("walk", 0.0, 15.0, 0.0, 10.0, -1)])

    def test_speed_natural_and_capped(self) -> None:
        ss = [(2.0, 4.0, True)]  # 歩行 8 + ロープ 2 (歩行換算 4) = 12
        sc = schedule.build_schedule(10.0, ss, 60.0, None, 1.0)
        move = sum(g[2] - g[1] for g in sc if g[0] in ("walk", "rope"))
        self.assertAlmostEqual(move, 12.0, places=6)  # 自然速度のまま
        self.assertAlmostEqual(sc[-1][2], 12.0 + _ROPE_FIXED, places=6)
        sc = schedule.build_schedule(10.0, ss, 6.0, None, 1.0)
        move = sum(g[2] - g[1] for g in sc if g[0] in ("walk", "rope"))
        self.assertAlmostEqual(move, 6.0, places=6)  # 上限で速める
        self.assertAlmostEqual(sc[-1][2], 6.0 + _ROPE_FIXED, places=6)

    def test_schedule_at_empty(self) -> None:
        self.assertEqual(schedule.schedule_at([], 3.0), ("walk", 0.0, 1.0))


class RopeShapeTest(unittest.TestCase):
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
    hand = (0.0, 0.0, 0.0)

    def setUp(self) -> None:
        self.tr, self.sec = _air_track()
        self.secs = [self.sec]
        self.p0 = self.tr.sample(self.sec[0])[0]
        self.p1 = self.tr.sample(self.sec[1])[0]

    def _shape(self, kind: str, u: float) -> schedule.RopeFrame:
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


def _flat(n: int = 30) -> Track:
    return Track([(i * 0.3, 0.0, 0.0) for i in range(n)], [(0.0, 0.0, 1.0)] * n, 1.0)


def _steep(n: int = 30) -> Track:
    return Track([(i * 0.3, 0.0, 0.0) for i in range(n)], [(1.0, 0.0, 0.0)] * n, 1.0)


class FindCoffeeSpotTest(unittest.TestCase):
    def test_flat_returns_center(self) -> None:
        tr = _flat()
        s = schedule.find_coffee_spot(tr, [], 1.0)
        assert s is not None
        self.assertAlmostEqual(s, tr.length / 2, places=6)

    def test_steep_none(self) -> None:
        self.assertIsNone(schedule.find_coffee_spot(_steep(), [], 1.0))

    def test_degenerate_none(self) -> None:
        tr = Track([(0.0, 0.0, 0.0)], [(0.0, 0.0, 1.0)], 1.0)
        self.assertIsNone(schedule.find_coffee_spot(tr, [], 1.0))

    def test_too_short_flat_none(self) -> None:
        # 平坦部 (弧長 3.0..4.2) は長さ 1.2 < 1.5H + 余白で足りない
        n = 30
        nrm = [(1.0, 0.0, 0.0)] * n
        for i in range(10, 15):
            nrm[i] = (0.0, 0.0, 1.0)
        tr = Track([(i * 0.3, 0.0, 0.0) for i in range(n)], nrm, 1.0)
        self.assertIsNone(schedule.find_coffee_spot(tr, [], 1.0))

    def test_avoids_rope_section(self) -> None:
        tr = _flat(60)  # 長さ 17.7
        L = tr.length
        sec = (L / 2 - 1.0, L / 2 + 1.0, True)
        s = schedule.find_coffee_spot(tr, [sec], 1.0)
        assert s is not None
        self.assertTrue(s <= sec[0] - 1.0 - 0.75 + 1e-9 or s >= sec[1] + 1.0 + 0.75 - 1e-9)
        self.assertTrue(0.25 * L - 1e-9 <= s <= 0.75 * L + 1e-9)


if __name__ == "__main__":
    unittest.main()
