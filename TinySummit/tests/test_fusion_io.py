# Fusion360API Python module
"""fusion_io (fake adsk) のテスト。"""

from __future__ import annotations

import sys
import types
import unittest
from collections.abc import Generator, Iterable
from dataclasses import dataclass, field
from typing import Any
from unittest import mock

import _support

_support.install_fake_adsk()

try:
    import TinySummit.core.route  # noqa: F401
except ImportError:  # route.py 未作成時のみ使うテスト内スタブ
    _stub = types.ModuleType("TinySummit.core.route")

    @dataclass
    class _StubMountainMesh:
        """core.route 未作成時に使う MountainMesh のスタブ。"""

        verts: list
        tris: list
        owner: list
        diag: float
        branches: list = field(default_factory=list)
        names: list = field(default_factory=list)

    _stub.MountainMesh = _StubMountainMesh  # type: ignore[attr-defined]
    sys.modules["TinySummit.core.route"] = _stub

from TinySummit import config, fusion_io  # noqa: E402

fusion_io.fusion.TriangleMeshQualityOptions.NormalQualityTriangleMesh = 1


class _P:
    """x, y, z を持つ点の代役。"""

    def __init__(self, x: float, y: float, z: float) -> None:
        """座標を保持する。"""
        self.x, self.y, self.z = x, y, z


class _Mesh:
    """座標と index を持つ三角形メッシュの代役。"""

    def __init__(self, coords: list[float], idx: list[int]) -> None:
        """座標と index を保持する。"""
        self.nodeCoordinatesAsDouble = coords
        self.nodeIndices = idx
        self.normalVectorsAsDouble = []


class _Calc:
    """meshManager が返す MeshCalculator の代役。"""

    log: list = []

    def __init__(self, ent: _Ent) -> None:
        """対象エンティティを保持する。"""
        self.ent = ent
        self.maxSideLength = 0.0
        self.quality = None

    def setQuality(self, q: int) -> None:
        """品質設定を保持する。"""
        self.quality = q

    def calculate(self) -> Any:
        """最大辺長を記録し、失敗指定なら例外、そうでなければメッシュを返す。"""
        _Calc.log.append(self.maxSideLength)
        if self.ent.fail:
            raise RuntimeError("face failed")
        return self.ent.mesh


class _Ent:
    """メッシュを返す (または失敗する) 面の代役。"""

    def __init__(self, mesh: _Mesh | None = None, fail: bool = False) -> None:
        """メッシュと失敗フラグを保持する。"""
        self.mesh = mesh
        self.fail = fail
        self.meshManager = types.SimpleNamespace(
            createMeshCalculator=lambda: _Calc(self)
        )


def _tetra(dx: float) -> list[_Ent]:
    """x 方向に dx ずらした四面体の 4 面を返す。"""
    pts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    coords = [c for p in pts for c in (p[0] + dx, p[1], p[2])]
    faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)]
    return [_Ent(_Mesh(coords, list(f))) for f in faces]


class _Occ:
    """パスと変換行列を持つ Occurrence の代役。"""

    def __init__(self, path: str = "occ", m: list[float] | None = None) -> None:
        """パスと変換行列を保持する。"""
        self.fullPathName = path
        self.transform2 = types.SimpleNamespace(asArray=lambda: m or [])


class _Body:
    """面・バウンディングボックス・assemblyContext を持つ BRepBody の代役。"""

    def __init__(
        self,
        name: str = "b",
        dx: float = 0.0,
        faces: list[_Ent] | None = None,
        native: _Body | None = None,
        occ: _Occ | None = None,
    ) -> None:
        """名前・面・バウンディングボックス・参照元を設定する。"""
        self.name = name
        self.faces = _tetra(dx) if faces is None else faces
        self.boundingBox = types.SimpleNamespace(
            minPoint=_P(dx, 0, 0), maxPoint=_P(dx + 1, 1, 1)
        )
        self.assemblyContext = occ
        self.nativeObject = native
        self.isLightBulbOn = True
        self.isValid = True
        self.meshManager = types.SimpleNamespace(
            createMeshCalculator=lambda: _Calc(self)
        )
        self.mesh = _Mesh([0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2])
        self.fail = False


def _run(gen: Generator[None, None, Any]) -> tuple[int, Any]:
    """ジェネレータを最後まで進め、yield 回数と戻り値を返す。"""
    n = 0
    while True:
        try:
            next(gen)
            n += 1
        except StopIteration as e:
            return n, e.value


class MeshJobTest(unittest.TestCase):
    """mesh_job によるメッシュ生成と結合を検証する。"""

    def setUp(self) -> None:
        """計算履歴をクリアする。"""
        _Calc.log = []

    def test_two_bodies_merged(self) -> None:
        a, b = _Body("A", 0.0), _Body("B", 3.0)
        n, mm = _run(fusion_io.mesh_job([a, b], None))
        self.assertGreaterEqual(n, 1)
        self.assertEqual(mm.names, ["A", "B"])
        self.assertEqual(len(mm.branches), 2)
        self.assertEqual(len(mm.tris), 8)
        self.assertEqual(set(mm.owner), {0, 1})
        self.assertAlmostEqual(mm.diag, (4.0**2 + 1 + 1) ** 0.5)

    def test_face_yield(self) -> None:
        with mock.patch.object(config, "FACE_YIELD_EVERY", 1):
            n, _ = _run(fusion_io.mesh_job([_Body()], None))
        self.assertGreaterEqual(n, 4)

    def test_max_tris_coarsens(self) -> None:
        with mock.patch.object(config, "MAX_TRIS", 1):
            _, mm = _run(fusion_io.mesh_job([_Body()], None))
        self.assertIsNotNone(mm)
        per_attempt = _Calc.log[::4]
        e0 = per_attempt[0]
        self.assertEqual(len(per_attempt), 4)
        self.assertEqual(per_attempt, [e0, e0 * 2, e0 * 4, e0 * 8])
        self.assertAlmostEqual(e0, (3.0) ** 0.5 * config.EDGE_RATIO)

    def test_face_failure_falls_back_to_body(self) -> None:
        body = _Body(faces=[_Ent(fail=True), _Ent(mesh=None)])
        _, mm = _run(fusion_io.mesh_job([body], None))
        self.assertEqual(len(mm.tris), 1)

    def test_empty_returns_none(self) -> None:
        body = _Body(faces=[_Ent(mesh=None)])
        body.mesh = None
        _, mm = _run(fusion_io.mesh_job([body], None))
        self.assertIsNone(mm)


class MeshJobYUpTest(unittest.TestCase):
    """mesh_job の y_up 変換を検証する。"""

    def test_y_up_converts_verts(self) -> None:
        _, base = _run(fusion_io.mesh_job([_Body()], None))
        _, mm = _run(fusion_io.mesh_job([_Body()], None, True))
        self.assertEqual(len(mm.verts), len(base.verts))
        for (x, y, z), (a, b, c) in zip(base.verts, mm.verts):
            self.assertEqual((a, b, c), (x, -z, y))
        self.assertAlmostEqual(mm.diag, base.diag)


class IsYUpTest(unittest.TestCase):
    """is_y_up の判定を検証する。"""

    ENUM = types.SimpleNamespace(YUpModelingOrientation=1, ZUpModelingOrientation=0)

    @staticmethod
    def _app(value: int) -> types.SimpleNamespace:
        """defaultModelingOrientation を持つ Application の代役を返す。"""
        prefs = types.SimpleNamespace(
            generalPreferences=types.SimpleNamespace(defaultModelingOrientation=value)
        )
        return types.SimpleNamespace(preferences=prefs)

    def _check(self, app: Any) -> bool:
        """列挙体を差し替えて is_y_up を呼ぶ。"""
        with mock.patch.object(
            fusion_io.core, "DefaultModelingOrientations", self.ENUM, create=True
        ):
            return fusion_io.is_y_up(app)

    def test_y_up(self) -> None:
        self.assertTrue(self._check(self._app(1)))

    def test_z_up(self) -> None:
        self.assertFalse(self._check(self._app(0)))

    def test_exception_is_false(self) -> None:
        self.assertFalse(self._check(types.SimpleNamespace()))


class FixAssemblyTest(unittest.TestCase):
    """fix_assembly の変換適用の判定を検証する。"""

    def test_empty(self) -> None:
        self.assertEqual(fusion_io.fix_assembly([], _Body())[1], "empty")

    def test_applied_only_when_chosen(self) -> None:
        body = _Body(occ=_Occ(m=[1.0] * 16))
        verts = [(0.0, 0.0, 0.0)]
        moved = [(5.0, 5.0, 5.0)]
        with mock.patch.object(
            fusion_io, "choose_assembly_transform", return_value=(moved, "x")
        ) as f:
            out = fusion_io.fix_assembly(verts, body)
        self.assertEqual(out, (moved, "x"))
        args = f.call_args.args
        self.assertEqual(args[1], (0, 0, 0))
        self.assertEqual(args[2], (1, 1, 1))
        self.assertEqual(args[3], [1.0] * 16)

    def test_no_occurrence_passes_none(self) -> None:
        verts = [(9.0, 9.0, 9.0)]
        out, tag = fusion_io.fix_assembly(verts, _Body())
        self.assertEqual(out, verts)
        self.assertIn("no assemblyContext", tag)

    def test_matching_bbox_unchanged(self) -> None:
        verts = [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0)]
        out, tag = fusion_io.fix_assembly(verts, _Body(occ=_Occ(m=[1.0] * 16)))
        self.assertEqual(out, verts)
        self.assertTrue(tag.startswith("none"))


class _Root:
    """bRepBodies と allOccurrences を持つ rootComponent の代役。"""

    def __init__(
        self, bodies: Iterable[_Body], occ_bodies: Iterable[_Body] = ()
    ) -> None:
        """直下とオカレンス内のボディを保持する。"""
        self.bRepBodies = list(bodies)
        self.allOccurrences = [types.SimpleNamespace(bRepBodies=list(occ_bodies))]


class BodiesTest(unittest.TestCase):
    """ボディの表示切替・復元・重複排除・利用可否を検証する。"""

    def test_hide_and_restore(self) -> None:
        native = _Body("native")
        sel = _Body("sel")
        proxy = _Body("proxy", native=native)
        sel2 = _Body("sel2", native=native)
        other = _Body("other")
        off = _Body("off")
        off.isLightBulbOn = False
        root = _Root([sel, other, off], [proxy])
        hidden = fusion_io.hide_other_bodies(root, [sel2, sel])
        self.assertEqual(hidden, [other])
        self.assertFalse(other.isLightBulbOn)
        self.assertTrue(sel.isLightBulbOn)
        self.assertTrue(proxy.isLightBulbOn)
        self.assertFalse(off.isLightBulbOn)
        fusion_io.restore_bodies(hidden)
        self.assertTrue(other.isLightBulbOn)

    def test_restore_tolerates_invalid(self) -> None:
        bad = _Body()
        bad.isValid = False
        bad.isLightBulbOn = False

        class _Raising:
            """isValid の参照で例外を送出するボディの代役。"""

            @property
            def isValid(self) -> Any:
                """参照すると RuntimeError を送出する。"""
                raise RuntimeError("gone")

        good = _Body()
        good.isLightBulbOn = False
        fusion_io.restore_bodies([bad, _Raising(), good])
        self.assertFalse(bad.isLightBulbOn)
        self.assertTrue(good.isLightBulbOn)

    def test_unique_bodies(self) -> None:
        a = _Body("a")
        dup = _Body("dup", native=a)
        a2 = _Body("a2", native=a, occ=_Occ("other"))
        entities = [a, a, a2, dup, None]
        sel = types.SimpleNamespace(
            selectionCount=len(entities),
            selection=lambda i: types.SimpleNamespace(entity=entities[i]),
        )
        with mock.patch.object(fusion_io, "usable_body", lambda e: e is not None):
            out = fusion_io.unique_bodies(sel)
        self.assertEqual(out, [a, a2])

    def test_union_diag(self) -> None:
        a, b = _Body(dx=0.0), _Body(dx=3.0)
        self.assertAlmostEqual(fusion_io.union_diag([a, b]), 18**0.5)
        self.assertEqual(fusion_io.union_diag([]), 0.0)

    def test_usable_body(self) -> None:
        self.assertFalse(fusion_io.usable_body(None))
        self.assertFalse(fusion_io.usable_body(_Body()))


class UserLanguageCodeTest(unittest.TestCase):
    """ユーザー言語コードの取得とフォールバックを検証する。"""

    @staticmethod
    def _app(language: int) -> types.SimpleNamespace:
        """userLanguage を持つ Application の代役を返す。"""
        prefs = types.SimpleNamespace(
            generalPreferences=types.SimpleNamespace(userLanguage=language)
        )
        return types.SimpleNamespace(
            get=lambda: types.SimpleNamespace(preferences=prefs)
        )

    def test_matching_enum(self) -> None:
        enum = types.SimpleNamespace(EnglishLanguage=0, JapaneseLanguage=1)
        with (
            mock.patch.object(fusion_io.core, "UserLanguages", enum, create=True),
            mock.patch.object(fusion_io.core, "Application", self._app(1), create=True),
        ):
            self.assertEqual(fusion_io.user_language_code(), "ja")

    def test_missing_enum_name_is_skipped(self) -> None:
        # 先頭付近の名前が enum に無くても後続の名前で判定できる
        enum = types.SimpleNamespace(KoreanLanguage=7)
        with (
            mock.patch.object(fusion_io.core, "UserLanguages", enum, create=True),
            mock.patch.object(fusion_io.core, "Application", self._app(7), create=True),
        ):
            self.assertEqual(fusion_io.user_language_code(), "ko")

    def test_no_match_and_exception_fall_back_to_en(self) -> None:
        enum = types.SimpleNamespace(JapaneseLanguage=1)
        with (
            mock.patch.object(fusion_io.core, "UserLanguages", enum, create=True),
            mock.patch.object(
                fusion_io.core, "Application", self._app(99), create=True
            ),
        ):
            self.assertEqual(fusion_io.user_language_code(), "en")

        def boom() -> None:
            """常に RuntimeError を送出する Application.get の代役。"""
            raise RuntimeError("no app")

        with mock.patch.object(
            fusion_io.core,
            "Application",
            types.SimpleNamespace(get=boom),
            create=True,
        ):
            self.assertEqual(fusion_io.user_language_code(), "en")


class PickedPointTest(unittest.TestCase):
    """picked_point が表面上の点だけを返すことを検証する。"""

    _ENUM = types.SimpleNamespace(
        PointOnPointContainment=0, PointInsidePointContainment=1
    )

    def _check(self, containment: Any) -> Any:
        """pointContainment の結果を指定して picked_point を呼ぶ。"""
        point = _P(1.0, 2.0, 3.0)

        def contain(_p: Any) -> Any:
            """指定された結果を返す (例外なら送出する) 代役。"""
            if isinstance(containment, Exception):
                raise containment
            return containment

        sel = types.SimpleNamespace(
            point=point, entity=types.SimpleNamespace(pointContainment=contain)
        )
        with mock.patch.object(
            fusion_io.fusion, "PointContainment", self._ENUM, create=True
        ):
            return fusion_io.picked_point(sel)

    def test_on_surface_returns_coordinates(self) -> None:
        self.assertEqual((1.0, 2.0, 3.0), self._check(0))

    def test_off_surface_returns_none(self) -> None:
        self.assertIsNone(self._check(1))

    def test_exception_returns_none(self) -> None:
        self.assertIsNone(self._check(RuntimeError("boom")))


if __name__ == "__main__":
    unittest.main()
