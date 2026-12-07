# Fusion360API Python module
"""フレーム駆動用のティッカーとバックグラウンドジョブを提供する。"""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable


class PlanCancelled(Exception):
    """経路探索の中断を表す。"""


class FrameTicker:
    """一定間隔でメインスレッドへフレームイベントを送るスレッド。"""

    def __init__(self, fire: Callable[[], object], interval: float) -> None:
        """発火関数と間隔を保持し、停止・保留フラグを初期化する。"""
        self._fire = fire
        self._interval = interval
        self._stop = threading.Event()
        self._pending = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """ティッカースレッドを開始する。"""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="TinySummitTicker"
        )
        self._thread.start()

    def frame_done(self) -> None:
        """フレーム処理の完了を通知して保留状態を解除する。"""
        self._pending.clear()

    def stop(self, timeout: float = 1.0) -> None:
        """ティッカーを停止する。"""
        self._stop.set()
        th = self._thread
        if th is not None and th is not threading.current_thread() and th.is_alive():
            th.join(timeout)

    @property
    def running(self) -> bool:
        """スレッドが動作中かどうかを返す。"""
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        """停止されるまで間隔ごとにイベントを発火する。"""
        while not self._stop.wait(self._interval):
            if self._pending.is_set():
                continue
            self._pending.set()
            try:
                ok = self._fire()
            except Exception:
                ok = False
            if ok is False:
                self._pending.clear()


class BackgroundJob:
    """バックグラウンドで関数を実行し、結果とエラーを保持する。"""

    def __init__(
        self, fn: Callable[[Callable[[], None]], object], name: str = "TinySummitJob"
    ) -> None:
        """実行する関数と名前を保持し、状態を初期化する。"""
        self._fn = fn
        self._name = name
        self._cancel = threading.Event()
        self._finished = threading.Event()
        self._thread: threading.Thread | None = None
        self.done = False
        self.result: object = None
        self.error: str | None = None
        self.cancelled = False

    def start(self) -> None:
        """ジョブを開始する。"""
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name=self._name)
        self._thread.start()

    def cancel(self) -> None:
        """ジョブの中断を要求する。"""
        self._cancel.set()

    def join(self, timeout: float) -> bool:
        """終了を待ち、終了していれば True を返す。"""
        th = self._thread
        if th is None or th is threading.current_thread():
            return self.done
        th.join(timeout)
        return self.done

    def _tick(self) -> None:
        """中断要求があれば PlanCancelled を送出する。"""
        if self._cancel.is_set():
            raise PlanCancelled()

    def _run(self) -> None:
        """関数を実行して結果を記録する。"""
        try:
            self.result = self._fn(self._tick)
        except PlanCancelled:
            self.cancelled = True
        except Exception:
            self.error = traceback.format_exc()
        finally:
            self.done = True
            self._finished.set()
