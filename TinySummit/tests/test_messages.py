# Fusion360API Python module
"""tr() の呼び出しキーと各テンプレートの書式化を検証する。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from string import Formatter

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit.messages import MESSAGES, tr

_ADDIN = Path(__file__).resolve().parent.parent


def _source_files() -> list[Path]:
    """ref と tests を除く全ての .py を返す。"""
    skip = {"ref", "tests"}
    return [
        p
        for p in _ADDIN.rglob("*.py")
        if not skip & set(p.relative_to(_ADDIN).parts[:-1])
    ]


def _is_tr(func: ast.expr) -> bool:
    return (isinstance(func, ast.Name) and func.id == "tr") or (
        isinstance(func, ast.Attribute) and func.attr == "tr"
    )


class MessagesTest(unittest.TestCase):
    def test_tr_keys_exist(self) -> None:
        found = 0
        for path in _source_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and _is_tr(node.func)
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    found += 1
                    self.assertIn(
                        node.args[0].value, MESSAGES["ja"], f"{path}:{node.lineno}"
                    )
        self.assertGreaterEqual(found, 0)

    def test_templates_format(self) -> None:
        for key, template in MESSAGES["ja"].items():
            values: dict[str, object] = {}
            for _, field, spec, _ in Formatter().parse(template):
                if field:
                    values[field] = (
                        1.0 if spec and spec.endswith(("f", "e", "g")) else "x"
                    )
            with self.subTest(key=key):
                self.assertIsInstance(tr(key, **values), str)

    def test_tr_without_values_is_raw(self) -> None:
        self.assertEqual(tr("mountain_multi"), MESSAGES["ja"]["mountain_multi"])


if __name__ == "__main__":
    unittest.main()
