# Fusion360API Python module
"""runtime の FrameTicker と BackgroundJob を検証する。"""

from __future__ import annotations

import threading
import time
import unittest
from collections.abc import Callable

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.runtime import BackgroundJob, FrameTicker, PlanCancelled

_INT = 0.01


def _wait_for(cond: Callable[[], bool], limit: float = 1.0) -> bool:
    """条件が成立するまで短くポーリングする。"""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return bool(cond())


class FrameTickerTest(unittest.TestCase):
    """FrameTicker の発火・停止・例外耐性を検証する。"""

    def test_one_fire_until_frame_done(self) -> None:
        count = [0]

        def fire() -> object:
            """呼び出し回数を数えて True を返す。"""
            count[0] += 1
            return True

        t = FrameTicker(fire, _INT)
        t.start()
        try:
            self.assertTrue(_wait_for(lambda: count[0] >= 1))
            time.sleep(_INT * 8)
            self.assertEqual(count[0], 1)
            t.frame_done()
            self.assertTrue(_wait_for(lambda: count[0] >= 2))
        finally:
            t.stop()

    def test_stop_is_fast_idempotent_and_final(self) -> None:
        count = [0]

        def fire() -> object:
            """呼び出し回数を数えて False を返す。"""
            count[0] += 1
            return False

        t = FrameTicker(fire, _INT)
        t.start()
        self.assertTrue(_wait_for(lambda: count[0] >= 2))
        t0 = time.monotonic()
        t.stop()
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertFalse(t.running)
        n = count[0]
        time.sleep(_INT * 5)
        self.assertEqual(count[0], n)
        t.stop()

    def test_stop_without_start(self) -> None:
        t = FrameTicker(lambda: True, _INT)
        t.stop()
        self.assertFalse(t.running)

    def test_false_clears_pending(self) -> None:
        count = [0]

        def fire() -> object:
            """呼び出し回数を数えて False を返す。"""
            count[0] += 1
            return False

        t = FrameTicker(fire, _INT)
        t.start()
        try:
            self.assertTrue(_wait_for(lambda: count[0] >= 3))
        finally:
            t.stop()

    def test_fire_exception_keeps_thread(self) -> None:
        count = [0]

        def fire() -> object:
            """呼び出し回数を数えて RuntimeError を送出する。"""
            count[0] += 1
            raise RuntimeError("boom")

        t = FrameTicker(fire, _INT)
        t.start()
        try:
            self.assertTrue(_wait_for(lambda: count[0] >= 3))
            self.assertTrue(t.running)
        finally:
            t.stop()

    def test_stop_from_fire_does_not_join_self(self) -> None:
        holder: list[FrameTicker] = []
        done = threading.Event()

        def fire() -> object:
            """自身の ticker を停止して完了を通知し、True を返す。"""
            holder[0].stop()
            done.set()
            return True

        t = FrameTicker(fire, _INT)
        holder.append(t)
        t.start()
        self.assertTrue(done.wait(1.0))
        self.assertTrue(_wait_for(lambda: not t.running))


class BackgroundJobTest(unittest.TestCase):
    """BackgroundJob の結果・例外・キャンセルを検証する。"""

    def test_result(self) -> None:
        job = BackgroundJob(lambda tick: (tick(), 42)[1])
        job.start()
        self.assertTrue(job.join(1.0))
        self.assertTrue(job.done)
        self.assertEqual(job.result, 42)
        self.assertIsNone(job.error)
        self.assertFalse(job.cancelled)

    def test_error_traceback(self) -> None:
        def fn(tick: Callable[[], None]) -> object:
            """ValueError を送出するジョブ。"""
            raise ValueError("bad value")

        job = BackgroundJob(fn)
        job.start()
        self.assertTrue(job.join(1.0))
        self.assertTrue(job.done)
        self.assertIsNotNone(job.error)
        self.assertIn("Traceback", job.error or "")
        self.assertIn("bad value", job.error or "")
        self.assertFalse(job.cancelled)

    def test_cancel(self) -> None:
        started = threading.Event()

        def fn(tick: Callable[[], None]) -> object:
            """開始を通知し、tick を呼びながら待ち続けるジョブ。"""
            started.set()
            while True:
                tick()
                time.sleep(0.005)

        job = BackgroundJob(fn)
        job.start()
        self.assertTrue(started.wait(1.0))
        job.cancel()
        self.assertTrue(job.join(1.0))
        self.assertTrue(job.cancelled)
        self.assertTrue(job.done)
        self.assertIsNone(job.error)

    def test_join_timeout(self) -> None:
        gate = threading.Event()
        job = BackgroundJob(lambda tick: gate.wait(5.0))
        job.start()
        try:
            self.assertFalse(job.join(0.05))
            self.assertFalse(job.done)
        finally:
            gate.set()
        self.assertTrue(job.join(1.0))

    def test_plan_cancelled_is_exception(self) -> None:
        self.assertTrue(issubclass(PlanCancelled, Exception))


if __name__ == "__main__":
    unittest.main()
