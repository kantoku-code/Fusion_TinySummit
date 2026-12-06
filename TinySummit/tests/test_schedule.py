# Fusion360API Python module
"""登攀スケジュールとロープ形状 (rope_shape) を検証する。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

from TinySummit.animation import schedule
from TinySummit.core.track import Track


def _wall() -> Track:
    return Track([(0.0, 0.0, i * 0.25) for i in range(24)], [(1.0, 0.0, 0.0)] * 24, 1.0)


class ScheduleTest(unittest.TestCase):
    def test_build_schedule(self) -> None:
        for ss in ([], [(2.0, 5.0, True)], [(1.0, 3.0, True), (6.0, 8.0, False)]):
            sc = schedule.build_schedule(10.0, ss, 15.0)
            self.assertAlmostEqual(sc[-1][2], 15.0, places=6)
            self.assertEqual(sc[0][1], 0.0)
            for q in range(len(sc) - 1):
                self.assertAlmostEqual(sc[q][2], sc[q + 1][1], places=9)
                self.assertLessEqual(sc[q][4], sc[q + 1][3] + 1e-9)
            self.assertTrue(all(seg[3] <= seg[4] + 1e-12 for seg in sc))
            self.assertEqual(sc[-1][4], 10.0)
            self.assertEqual(schedule.schedule_at(sc, 0.0)[1], 0.0)
            self.assertAlmostEqual(schedule.schedule_at(sc, 1e9)[1], 10.0, places=9)
            self.assertEqual([seg[0] for seg in sc].count("rope"), len(ss))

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


if __name__ == "__main__":
    unittest.main()
