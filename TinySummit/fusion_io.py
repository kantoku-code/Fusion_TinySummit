# Fusion360API Python module
"""Fusion のボディをメッシュ化・表示切替する I/O 層。"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import adsk.core as core
import adsk.fusion as fusion

from . import config, messages
from .core.mesh import (
    choose_assembly_transform,
    merge_bodies,
    merge_mesh,
    orient_outward,
)
from .core.frame import to_internal
from .core.route import MountainMesh
from .core.vec import Tri, Vec, v_cross, v_dot, v_sub

_ATTEMPTS = 4  # a1 get_mesh の粗くして再試行する最大回数


def user_language_code() -> str:
    """Fusion の UI 言語に対応する言語コードを返す。判定できなければ "en"。"""
    try:
        current = core.Application.get().preferences.generalPreferences.userLanguage
        for name, code in messages.USER_LANGUAGE_CODES.items():
            member = getattr(core.UserLanguages, name, None)
            if member is not None and member == current:
                return code
    except Exception:
        pass
    return messages.DEFAULT_LANGUAGE


def is_y_up(app: Any) -> bool:
    """Fusion のモデリング方向が Y-up か判定する。取得できなければ False。"""
    try:
        current = app.preferences.generalPreferences.defaultModelingOrientation
        return bool(current == core.DefaultModelingOrientations.YUpModelingOrientation)
    except Exception:
        return False


def usable_body(entity: Any) -> bool:
    """解析対象にできるソリッドボディか判定する。"""
    try:
        return (
            entity is not None
            and isinstance(entity, fusion.BRepBody)
            and bool(entity.isValid)
            and bool(entity.isSolid)
        )
    except Exception:
        return False


def same_proxy(a: Any, b: Any) -> bool:
    """同じボディの同じ occurrence だけを同一視する。"""
    try:
        a_occ = a.assemblyContext
        b_occ = b.assemblyContext
        a_path = a_occ.fullPathName if a_occ else None
        b_path = b_occ.fullPathName if b_occ else None
        if a_path != b_path:
            return False
        return (a.nativeObject or a) == (b.nativeObject or b)
    except Exception:
        return False


def shares_native(a: Any, b: Any) -> bool:
    """同じ native ボディを共有するか判定する (別 occurrence も含む)。"""
    try:
        return a == b or (a.nativeObject or a) == (b.nativeObject or b)
    except Exception:
        return False


def unique_bodies(sel_input: Any) -> list:
    """選択入力から重複のない解析対象ボディを取得する。"""
    bodies: list = []
    for index in range(sel_input.selectionCount):
        body = sel_input.selection(index).entity
        if usable_body(body) and not any(same_proxy(body, old) for old in bodies):
            bodies.append(body)
    return bodies


def picked_point(selection: Any) -> Vec | None:
    """選択の点がボディ表面上にあるときだけ、その座標を返す。

    ブラウザからの選択などで point が実際のピック位置でない場合は None を返す。
    """
    try:
        p = selection.point
        body = selection.entity
        if body.pointContainment(p) == fusion.PointContainment.PointOnPointContainment:
            return (p.x, p.y, p.z)
    except Exception:
        pass
    return None


def union_diag(bodies: list) -> float:
    """全ボディの bounding box を合成した対角線長を返す。"""
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for body in bodies:
        bb = body.boundingBox
        p, q = bb.minPoint, bb.maxPoint
        for i, (a, b) in enumerate(((p.x, q.x), (p.y, q.y), (p.z, q.z))):
            lo[i] = min(lo[i], a)
            hi[i] = max(hi[i], b)
    if lo[0] > hi[0]:
        return 0.0
    return sum((hi[i] - lo[i]) ** 2 for i in range(3)) ** 0.5


def calc_chunk(ent: Any, edge_len: float) -> tuple[list[Vec], list[Tri]] | None:
    """face / body を三角形化し (verts, tris) を返す。三角形の向きは Fusion 法線に揃える。"""
    calc = ent.meshManager.createMeshCalculator()
    calc.setQuality(fusion.TriangleMeshQualityOptions.NormalQualityTriangleMesh)
    calc.maxSideLength = edge_len  # setQuality の後に設定する
    mesh = calc.calculate()
    if mesh is None:
        return None
    c = mesh.nodeCoordinatesAsDouble
    idx = mesh.nodeIndices
    nv = mesh.normalVectorsAsDouble
    if len(idx) < 3:
        return None
    verts = [(c[i], c[i + 1], c[i + 2]) for i in range(0, len(c) - 2, 3)]
    tris = []
    for t in range(0, len(idx) - 2, 3):
        a, b, d = idx[t], idx[t + 1], idx[t + 2]
        if len(nv) >= 3 * (max(a, b, d) + 1):
            hint = (
                nv[3 * a] + nv[3 * b] + nv[3 * d],
                nv[3 * a + 1] + nv[3 * b + 1] + nv[3 * d + 1],
                nv[3 * a + 2] + nv[3 * b + 2] + nv[3 * d + 2],
            )
            n = v_cross(v_sub(verts[b], verts[a]), v_sub(verts[d], verts[a]))
            if v_dot(n, hint) < 0:
                b, d = d, b
        tris.append((a, b, d))
    return verts, tris


def fix_assembly(verts: list[Vec], body: Any) -> tuple[list[Vec], str]:
    """メッシュ bbox 中心が body bbox 中心とずれていれば occurrence 変換を適用する。"""
    if not verts:
        return verts, "empty"
    bb = body.boundingBox
    lo = (bb.minPoint.x, bb.minPoint.y, bb.minPoint.z)
    hi = (bb.maxPoint.x, bb.maxPoint.y, bb.maxPoint.z)
    occ = body.assemblyContext
    m16 = list(occ.transform2.asArray()) if occ is not None else None
    return choose_assembly_transform(verts, lo, hi, m16)


def mesh_job(
    bodies: list, settings: Any = None, y_up: bool = False
) -> Generator[None, None, MountainMesh | None]:
    """複数ボディをメッシュ化して統合する。FACE_YIELD_EVERY 面ごとに制御を返す。"""
    diag = union_diag(bodies)
    edge_len = diag * config.EDGE_RATIO
    tol = max(diag * config.MESH_TOL_RATIO, config.MESH_TOL_MIN)
    verts: list[Vec] = []
    tris: list[Tri] = []
    owner: list[int] = []
    branches: list[str] = []
    names: list[str] = []
    for _ in range(_ATTEMPTS):
        meshes: list[tuple[list[Vec], list[Tri]]] = []
        branches, names = [], []
        count = 0
        for body in bodies:
            chunks = []
            for face in body.faces:
                count += 1
                if count % config.FACE_YIELD_EVERY == 0:
                    yield
                try:
                    ch = calc_chunk(face, edge_len)
                except Exception:
                    ch = None
                if ch:
                    chunks.append(ch)
            if not chunks:  # 面単位が使えない場合のフォールバック
                try:
                    ch = calc_chunk(body, edge_len)
                except Exception:
                    ch = None
                if ch:
                    chunks.append(ch)
            bv, bt = merge_mesh(chunks, tol)
            bt = orient_outward(bv, bt)
            bv, branch = fix_assembly(bv, body)
            yield
            if not bt:
                continue
            meshes.append((bv, bt))
            branches.append(branch)
            names.append(str(body.name))
        if not meshes:
            return None
        verts, tris, owner = merge_bodies(meshes, tol)
        if len(tris) <= config.MAX_TRIS:
            break
        edge_len *= 2.0
    if not tris:
        return None
    if y_up:
        verts = [to_internal(v, True) for v in verts]
    return MountainMesh(verts, tris, owner, diag, branches, names)


def hide_other_bodies(root: Any, bodies: list) -> list:
    """選択ボディ以外の表示中ボディの電球を消し、消したものを返す。

    選択ボディと同じ native を共有する別 occurrence は、選択側まで消えるので触れない。
    """
    cands = list(root.bRepBodies)
    try:
        for occ in root.allOccurrences:
            cands.extend(occ.bRepBodies)
    except Exception:
        pass
    hidden = []
    for b in cands:
        try:
            if any(shares_native(b, s) for s in bodies) or not b.isLightBulbOn:
                continue
            b.isLightBulbOn = False
            hidden.append(b)
        except Exception:
            pass
    return hidden


def restore_bodies(hidden: list) -> None:
    """hide_other_bodies で消したボディの電球を戻す。無効なボディは無視する。"""
    for b in hidden:
        try:
            if b.isValid:
                b.isLightBulbOn = True
        except Exception:
            pass
