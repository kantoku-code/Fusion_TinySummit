# Fusion360API Python module
"""Hooks の購読順・解除・例外隔離を検証する。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.animation.hooks import Hooks


class HooksTest(unittest.TestCase):
    """Hooks の購読・発行・例外隔離を検証する。"""

    def test_order_and_payload(self) -> None:
        log: list = []
        h = Hooks()
        h.subscribe("t", lambda **p: log.append(("a", p)))
        h.subscribe("t", lambda **p: log.append(("b", p)))
        h.publish("t", x=1)
        h.publish("other", x=2)
        self.assertEqual(log, [("a", {"x": 1}), ("b", {"x": 1})])

    def test_unsubscribe(self) -> None:
        log: list = []
        h = Hooks()
        off = h.subscribe("t", lambda **p: log.append(1))
        h.publish("t")
        off()
        off()
        h.publish("t")
        self.assertEqual(log, [1])

    def test_raising_subscriber_isolated(self) -> None:
        log: list = []
        errors: list[str] = []

        def bad(**p: object) -> None:
            """常に ValueError を送出する購読関数。"""
            raise ValueError("boom")

        h = Hooks(errors.append)
        h.subscribe("t", bad)
        h.subscribe("t", lambda **p: log.append("ok"))
        h.publish("t")
        self.assertEqual(log, ["ok"])
        self.assertEqual(len(errors), 1)
        self.assertIn("ValueError: boom", errors[0])
        self.assertIn("Traceback", errors[0])

    def test_no_on_error_does_not_raise(self) -> None:
        h = Hooks()
        h.subscribe("t", lambda **p: 1 / 0)
        h.publish("t")


if __name__ == "__main__":
    unittest.main()
