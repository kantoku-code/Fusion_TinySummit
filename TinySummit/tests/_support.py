# Fusion360API Python module
"""テスト共通の準備 (sys.path 設定、fake adsk、合成の山) を提供する。"""

from __future__ import annotations

import math
import sys
import types
from collections.abc import Callable
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


class _AdskModule(types.ModuleType):
    """未定義の属性を空クラスとして返す偽の adsk モジュール。"""

    def __getattr__(self, name: str) -> type:
        """未定義の属性名で空クラスを生成・登録して返す (ダンダー名は AttributeError)。"""
        if name.startswith("__"):
            raise AttributeError(name)
        value = type(name, (), {})
        setattr(self, name, value)
        return value


def install_fake_adsk() -> None:
    """adsk / adsk.core / adsk.fusion の偽モジュールを登録する。"""
    if "adsk" in sys.modules:
        return
    adsk = _AdskModule("adsk")
    adsk.core = _AdskModule("adsk.core")  # type: ignore[attr-defined]
    adsk.fusion = _AdskModule("adsk.fusion")  # type: ignore[attr-defined]
    sys.modules.update(
        {"adsk": adsk, "adsk.core": adsk.core, "adsk.fusion": adsk.fusion}
    )


def synthetic_mountain() -> list:
    """8x8 ハイトフィールド頂上 + 4 側面 + 底面。面ごとに頂点を複製した chunks。"""
    from TinySummit.core.vec import Tri, Vec, v_add, v_cross, v_dot, v_scale, v_sub

    n = 8
    zt = lambda i, j: 1.0 + 3.0 * max(0.0, 1.0 - math.hypot(i - 4, j - 4) / 6.0)  # noqa: E731
    center = (3.5, 3.5, 1.0)

    def grid_chunk(
        z_of: Callable[[int, int], float], flip: bool
    ) -> tuple[list[Vec], list[Tri]]:
        """高さ関数から n x n 格子の頂点と三角形を作る (flip で巻き順を反転)。"""
        vs = [(float(i), float(j), z_of(i, j)) for i in range(n) for j in range(n)]
        ts = []
        for i in range(n - 1):
            for j in range(n - 1):
                a, b, c, d = (
                    i * n + j,
                    (i + 1) * n + j,
                    (i + 1) * n + j + 1,
                    i * n + j + 1,
                )
                ts += [(a, c, b), (a, d, c)] if flip else [(a, b, c), (a, c, d)]
        return vs, ts

    chunks = [grid_chunk(zt, False), grid_chunk(lambda i, j: 0.0, True)]
    edges = [
        [(i, 0) for i in range(n)],
        [(i, n - 1) for i in range(n)],
        [(0, j) for j in range(n)],
        [(n - 1, j) for j in range(n)],
    ]
    for e in edges:
        vs = [(float(i), float(j), zt(i, j)) for i, j in e] + [
            (float(i), float(j), 0.0) for i, j in e
        ]
        ts = []
        for k in range(n - 1):
            for t in ((k, k + 1, n + k + 1), (k, n + k + 1, n + k)):
                nn = v_cross(v_sub(vs[t[1]], vs[t[0]]), v_sub(vs[t[2]], vs[t[0]]))
                mid = v_scale(v_add(v_add(vs[t[0]], vs[t[1]]), vs[t[2]]), 1 / 3)
                ts.append(
                    t if v_dot(nn, v_sub(mid, center)) > 0 else (t[0], t[2], t[1])
                )
        chunks.append((vs, ts))
    return chunks
