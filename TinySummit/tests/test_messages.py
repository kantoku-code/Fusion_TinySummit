# Fusion360API Python module
"""tr() の呼び出しキーと各テンプレートの書式化を検証する。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from string import Formatter

import _support  # noqa: F401  (sys.path を設定する)

from TinySummit import messages
from TinySummit.messages import MESSAGES, USER_LANGUAGE_CODES, tr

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
    """func が tr(...) 呼び出しの関数部かどうかを返す。"""
    return (isinstance(func, ast.Name) and func.id == "tr") or (
        isinstance(func, ast.Attribute) and func.attr == "tr"
    )


def _fields(template: str) -> list[tuple[str, str]]:
    """テンプレートの (フィールド名, 書式指定) を重複なしで返す。"""
    return sorted(
        {
            (field, spec or "")
            for _, field, spec, _ in Formatter().parse(template)
            if field
        }
    )


class MessagesTest(unittest.TestCase):
    """messages の翻訳キー・書式フィールド・言語切替を検証する。"""

    def setUp(self) -> None:
        """現在の言語を退避する。"""
        self._saved = messages.current_language()

    def tearDown(self) -> None:
        """退避した言語を復元する。"""
        messages.set_language(self._saved)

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
                        node.args[0].value, MESSAGES["en"], f"{path}:{node.lineno}"
                    )
        self.assertGreaterEqual(found, 0)

    def test_all_languages_have_same_keys(self) -> None:
        keys = set(MESSAGES["en"])
        for lang, table in MESSAGES.items():
            with self.subTest(lang=lang):
                self.assertEqual(set(table), keys)

    def test_all_languages_have_same_placeholders(self) -> None:
        for lang, table in MESSAGES.items():
            for key, template in table.items():
                with self.subTest(lang=lang, key=key):
                    self.assertEqual(_fields(template), _fields(MESSAGES["en"][key]))

    def test_templates_format(self) -> None:
        for lang in MESSAGES:
            messages.set_language(lang)
            for key, template in MESSAGES[lang].items():
                values: dict[str, object] = {}
                for field, spec in _fields(template):
                    values[field] = (
                        1.0 if spec and spec.endswith(("f", "e", "g")) else "x"
                    )
                with self.subTest(lang=lang, key=key):
                    self.assertIsInstance(tr(key, **values), str)

    def test_user_language_codes_covered(self) -> None:
        self.assertEqual(len(USER_LANGUAGE_CODES), 15)
        for code in USER_LANGUAGE_CODES.values():
            self.assertIn(code, MESSAGES)
        self.assertEqual(set(MESSAGES), set(USER_LANGUAGE_CODES.values()))

    def test_title_font(self) -> None:
        self.assertEqual(MESSAGES["ja"]["title_font"], "Meiryo")
        self.assertEqual(MESSAGES["ko"]["title_font"], "Malgun Gothic")
        self.assertEqual(MESSAGES["zh-CN"]["title_font"], "Microsoft YaHei")
        self.assertEqual(MESSAGES["zh-TW"]["title_font"], "Microsoft JhengHei")
        self.assertEqual(MESSAGES["de"]["title_font"], "Arial")

    def test_title_font_mac(self) -> None:
        self.assertEqual(MESSAGES["ja"]["title_font_mac"], "Hiragino Sans")
        self.assertEqual(MESSAGES["ko"]["title_font_mac"], "Apple SD Gothic Neo")
        self.assertEqual(MESSAGES["zh-CN"]["title_font_mac"], "PingFang SC")
        self.assertEqual(MESSAGES["zh-TW"]["title_font_mac"], "PingFang TC")
        self.assertEqual(MESSAGES["de"]["title_font_mac"], "Arial")

    def test_tr_without_values_is_raw(self) -> None:
        messages.set_language("en")
        self.assertEqual(tr("mountain_multi"), MESSAGES["en"]["mountain_multi"])

    def test_language_switch_and_fallback(self) -> None:
        messages.set_language("ja")
        self.assertEqual(tr("ok_button"), "登山開始")
        messages.set_language("xx")  # 未対応コードは無視する
        self.assertEqual(messages.current_language(), "ja")
        # 現在の言語に無いキーは en にフォールバックする
        saved = MESSAGES["ja"].pop("ok_button")
        try:
            self.assertEqual(tr("ok_button"), MESSAGES["en"]["ok_button"])
        finally:
            MESSAGES["ja"]["ok_button"] = saved
        with self.assertRaises(KeyError):
            tr("no_such_key")


if __name__ == "__main__":
    unittest.main()
