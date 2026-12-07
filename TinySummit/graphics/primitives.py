# Fusion360API Python module
"""CustomGraphics の基本部品 (グループ・メッシュ・線・マーカー) を提供する。"""

from __future__ import annotations

from typing import Any

import adsk.core as core
import adsk.fusion as fusion

from .. import config
from ..character.model import box
from ..core.vec import Vec


def new_group(root: Any, m16: list | None = None) -> Any:
    """TinySummit 用の CustomGraphicsGroup を作成する。m16 があれば group.transform に設定する。"""
    group = root.customGraphicsGroups.add()
    if m16 is not None:
        apply_m(group, m16)
    try:
        group.id = config.GROUP_ID
    except Exception:
        pass  # id 設定に失敗しても group は返す (呼び出し側 finally で削除)
    return group


def clear_old_groups(root: Any) -> int:
    """id == GROUP_ID のグループだけを削除する (他スクリプトのものには触れない)。"""
    groups = root.customGraphicsGroups
    n = 0
    for i in range(groups.count - 1, -1, -1):
        try:
            g = groups.item(i)
            if g.id == config.GROUP_ID:
                g.deleteMe()
                n += 1
        except Exception:
            pass
    return n


def effect(rgb: tuple, shaded: bool = True) -> Any:
    """陰影付き BasicMaterialColorEffect を作る。失敗時は SolidColorEffect を返す。"""
    col = core.Color.create(rgb[0], rgb[1], rgb[2], 255)
    if shaded:
        try:
            amb = core.Color.create(rgb[0] // 3, rgb[1] // 3, rgb[2] // 3, 255)
            spec = core.Color.create(60, 60, 60, 255)
            emis = core.Color.create(0, 0, 0, 255)
            return fusion.CustomGraphicsBasicMaterialColorEffect.create(
                col, amb, spec, emis, 20.0, 1.0
            )
        except Exception:
            pass
    return fusion.CustomGraphicsSolidColorEffect.create(col)


def add_part(group: Any, coords: list, normals: list, idx: list, eff: Any) -> Any:
    """メッシュをグループへ追加する。"""
    cg = fusion.CustomGraphicsCoordinates.create(coords)
    mesh = group.addMesh(cg, idx, normals, idx)
    mesh.color = eff
    return mesh


def apply_m(ent: Any, m16: list) -> None:
    """エンティティへ 4x4 行列を適用する。"""
    m = core.Matrix3D.create()
    m.setWithArray(m16)
    ent.transform = m


def draw_trail(group: Any, pts: list, rgb: tuple, weight: int = 3) -> Any:
    """折れ線の軌跡を描く。"""
    flat = [c for p in pts for c in p]
    cg = fusion.CustomGraphicsCoordinates.create(flat)
    line = group.addLines(cg, list(range(len(pts))), True)
    line.color = fusion.CustomGraphicsSolidColorEffect.create(
        core.Color.create(rgb[0], rgb[1], rgb[2], 255)
    )
    line.weight = weight
    return line


def add_marker(group: Any, center: Vec, size: float, rgb: tuple) -> Any:
    """デバッグ用の小さな箱マーカーを追加する。"""
    coords, normals, idx = box(center[0], center[1], center[2], size, size, size)
    return add_part(group, coords, normals, idx, effect(rgb))
