# Fusion360API Python module
"""ユーザーに見える文字列とその取得関数を定義する。"""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_LANGUAGE = "en"

# Fusion の adsk.core.UserLanguages のメンバー名 → 言語コード
USER_LANGUAGE_CODES: dict[str, str] = {
    "ChinesePRCLanguage": "zh-CN",
    "ChineseTaiwanLanguage": "zh-TW",
    "CzechLanguage": "cs",
    "EnglishLanguage": "en",
    "FrenchLanguage": "fr",
    "GermanLanguage": "de",
    "HungarianLanguage": "hu",
    "ItalianLanguage": "it",
    "JapaneseLanguage": "ja",
    "KoreanLanguage": "ko",
    "PolishLanguage": "pl",
    "PortugueseBrazilianLanguage": "pt-BR",
    "RussianLanguage": "ru",
    "SpanishLanguage": "es",
    "TurkishLanguage": "tr",
}


def _load_messages() -> dict[str, dict[str, str]]:
    """messages.json を読み込んで言語コード別の辞書を返す。"""
    path = Path(__file__).resolve().parent / "messages.json"
    with path.open(encoding="utf-8") as f:
        return json.load(f)


MESSAGES: dict[str, dict[str, str]] = _load_messages()

_language = DEFAULT_LANGUAGE


def set_language(code: str) -> None:
    """表示言語を切り替える。未対応の言語は無視する。"""
    global _language
    if code in MESSAGES:
        _language = code


def current_language() -> str:
    """現在の表示言語コードを返す。"""
    return _language


def tr(key: str, /, **values: object) -> str:
    """キーに対応する文字列を返す。値があれば書式化する。"""
    template = MESSAGES.get(_language, {}).get(key)
    if template is None:
        template = MESSAGES[DEFAULT_LANGUAGE][key]
    return template.format(**values) if values else template
