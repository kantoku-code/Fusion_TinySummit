# Fusion360API Python module
"""純粋モジュールが adsk を読み込まないことを別プロセスで検証する。"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

import _support  # noqa: F401  (sys.path を設定する)

_ADDIN = Path(__file__).resolve().parent.parent
_ROOT = _ADDIN.parent
_PURE_DIRS = ("core", "character", "animation")
_CODE = (
    "import sys, importlib\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "importlib.import_module(sys.argv[2])\n"
    "assert 'adsk' not in sys.modules, 'adsk was imported'\n"
)


def _pure_modules() -> list[str]:
    """検証対象の純粋モジュール名を列挙する。"""
    names = ["TinySummit.config", "TinySummit.messages", "TinySummit.runtime"]
    for d in _PURE_DIRS:
        for p in sorted((_ADDIN / d).glob("*.py")):
            if p.stem != "__init__":
                names.append(f"TinySummit.{d}.{p.stem}")
    return names


class PurityTest(unittest.TestCase):
    """純粋モジュールが adsk を import しないことを検証する。"""

    def test_pure_modules_do_not_import_adsk(self) -> None:
        for name in _pure_modules():
            with self.subTest(module=name):
                r = subprocess.run(
                    [sys.executable, "-I", "-c", _CODE, str(_ROOT), name],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
