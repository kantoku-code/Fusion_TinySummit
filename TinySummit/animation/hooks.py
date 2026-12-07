# Fusion360API Python module
"""拡張用のイベント購読・発行 (Hooks) を定義する。"""

from __future__ import annotations

import traceback
from collections.abc import Callable


class Hooks:
    """トピックごとに購読関数を登録し、例外を隔離して順に呼び出す。"""

    def __init__(self, on_error: Callable[[str], None] | None = None) -> None:
        """購読表とエラー通知関数を初期化する。"""
        self._subs: dict[str, list[Callable[..., None]]] = {}
        self._on_error = on_error

    def subscribe(self, topic: str, fn: Callable[..., None]) -> Callable[[], None]:
        """購読を追加し、解除関数を返す。"""
        self._subs.setdefault(topic, []).append(fn)

        def _unsubscribe() -> None:
            """登録した購読関数を取り除く。"""
            subs = self._subs.get(topic)
            if subs and fn in subs:
                subs.remove(fn)

        return _unsubscribe

    def publish(self, topic: str, **payload: object) -> None:
        """購読関数を登録順に呼ぶ。例外は on_error へ渡して続行する。"""
        for fn in list(self._subs.get(topic, ())):
            try:
                fn(**payload)
            except Exception:
                if self._on_error is not None:
                    try:
                        self._on_error(traceback.format_exc())
                    except Exception:
                        pass
