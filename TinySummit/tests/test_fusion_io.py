# Fusion360API Python module
"""fusion_io (fake adsk) のテスト。"""

from __future__ import annotations

import sys
import types
import unittest
from dataclasses import dataclass, field
from unittest import mock

import _support

_support.install_fake_adsk()

try:
    import TinySummit.core.route  # noqa: F401
except ImportError:  # route.py 未作成時のみ使うテスト内スタブ
    _stub = types.ModuleType("TinySummit.core.route")

    @dataclass
    class _StubMountainMesh:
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
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class _Mesh:
    def __init__(self, coords, idx):
        self.nodeCoordinatesAsDouble = coords
        self.nodeIndices = idx
        self.normalVectorsAsDouble = []


class _Calc:
    log: list = []

    def __init__(self, ent):
        self.ent = ent
        self.maxSideLength = 0.0
        self.quality = None

    def setQuality(self, q):
        self.quality = q

    def calculate(self):
        _Calc.log.append(self.maxSideLength)
        if self.ent.fail:
            raise RuntimeError("face failed")
        return self.ent.mesh


class _Ent:
    def __init__(self, mesh=None, fail=False):
        self.mesh = mesh
        self.fail = fail
        self.meshManager = types.SimpleNamespace(
            createMeshCalculator=lambda: _Calc(self)
        )


def _tetra(dx: float) -> list[_Ent]:
    pts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    coords = [c for p in pts for c in (p[0] + dx, p[1], p[2])]
    faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)]
    return [_Ent(_Mesh(coords, list(f))) for f in faces]


class _Occ:
    def __init__(self, path="occ", m=None):
        self.fullPathName = path
        self.transform2 = types.SimpleNamespace(asArray=lambda: m or [])


class _Body:
    def __init__(self, name="b", dx=0.0, faces=None, native=None, occ=None):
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


def _run(gen):
    n = 0
    while True:
        try:
            next(gen)
            n += 1
        except StopIteration as e:
            return n, e.value


class MeshJobTest(unittest.TestCase):
    def setUp(self) -> None:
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


class FixAssemblyTest(unittest.TestCase):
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
    def __init__(self, bodies, occ_bodies=()):
        self.bRepBodies = list(bodies)
        self.allOccurrences = [types.SimpleNamespace(bRepBodies=list(occ_bodies))]


class BodiesTest(unittest.TestCase):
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
            @property
            def isValid(self):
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
    @staticmethod
    def _app(language):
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

        def boom():
            raise RuntimeError("no app")

        with mock.patch.object(
            fusion_io.core,
            "Application",
            types.SimpleNamespace(get=boom),
            create=True,
        ):
            self.assertEqual(fusion_io.user_language_code(), "en")


if __name__ == "__main__":
    unittest.main()
