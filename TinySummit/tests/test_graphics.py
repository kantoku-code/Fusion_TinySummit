# Fusion360API Python module
"""graphics (primitives / scene / camera) の fake adsk テスト。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import _support

_support.install_fake_adsk()

from TinySummit import config, messages  # noqa: E402
from TinySummit.animation.camera_math import CameraFrame  # noqa: E402
from TinySummit.animation.schedule import RopeFrame  # noqa: E402
from TinySummit.character.model import build_climber  # noqa: E402
from TinySummit.graphics import camera as camera_mod  # noqa: E402
from TinySummit.graphics import primitives, scene  # noqa: E402


class _Ent:
    def __init__(self, fail_coords: bool = False) -> None:
        self.deleted = False
        self.transform = None
        self.fail_coords = fail_coords
        self._coords = None

    @property
    def coordinates(self):
        return self._coords

    @coordinates.setter
    def coordinates(self, v) -> None:
        if self.fail_coords:
            raise RuntimeError("refused")
        self._coords = v

    def deleteMe(self) -> None:
        self.deleted = True


class _Group:
    def __init__(self, gid: str = "") -> None:
        self.id = gid
        self.meshes: list[_Ent] = []
        self.lines: list[_Ent] = []
        self.texts: list[_Ent] = []
        self.deleted = False
        self.fail_coords = False

    def addMesh(self, *a) -> _Ent:
        e = _Ent(self.fail_coords)
        self.meshes.append(e)
        return e

    def addLines(self, *a) -> _Ent:
        e = _Ent()
        self.lines.append(e)
        return e

    def addText(self, *a) -> _Ent:
        e = _Ent()
        e.args = a
        e.width, e.height = 4.0, 1.0
        self.texts.append(e)
        return e

    def deleteMe(self) -> None:
        self.deleted = True


class _Groups:
    def __init__(self, items: list) -> None:
        self.items = items

    @property
    def count(self) -> int:
        return len(self.items)

    def item(self, i: int):
        return self.items[i]


class _Cam:
    def __init__(self) -> None:
        self.eye = SimpleNamespace(x=1.0, y=2.0, z=3.0)
        self.target = SimpleNamespace(x=0.0, y=0.0, z=0.0)


class _Viewport:
    def __init__(self) -> None:
        self._cam = _Cam()
        self.fail = False
        self.sets = 0

    @property
    def camera(self):
        return self._cam

    @camera.setter
    def camera(self, c) -> None:
        if self.fail:
            raise RuntimeError("camera")
        self._cam = c
        self.sets += 1


class _App:
    def __init__(self) -> None:
        self.activeViewport = _Viewport()
        self.activeDocument = object()


class _Pt:
    @staticmethod
    def create(*a):
        return a


class _Mat:
    def setWithArray(self, a) -> None:
        self.a = a


_NAMES = {
    "core": ("Color", "Matrix3D", "Point3D", "Vector3D"),
    "fusion": (
        "CustomGraphicsCoordinates",
        "CustomGraphicsSolidColorEffect",
        "CustomGraphicsBasicMaterialColorEffect",
        "CustomGraphicsBillBoard",
    ),
}
_patched: list = []


def setUpModule() -> None:
    """fake adsk の static create を差し替える。"""
    mods = {"core": primitives.core, "fusion": primitives.fusion}
    for key, names in _NAMES.items():
        for name in names:
            cls = getattr(mods[key], name)
            if name == "Matrix3D":
                cls.create = staticmethod(lambda *a: _Mat())
            else:
                cls.create = staticmethod(lambda *a: a)
            _patched.append(cls)


def tearDownModule() -> None:
    for cls in _patched:
        try:
            del cls.create
        except AttributeError:
            pass
    _patched.clear()


def _out(**kw):
    d = {"parts": {}, "rope": None, "flag": None, "camera": None}
    d.update(kw)
    return SimpleNamespace(**d)


class PrimitivesTest(unittest.TestCase):
    def test_clear_old_groups_only_own(self) -> None:
        mine1, other, mine2 = (
            _Group(config.GROUP_ID),
            _Group("other"),
            _Group(config.GROUP_ID),
        )
        root = SimpleNamespace(customGraphicsGroups=_Groups([mine1, other, mine2]))
        self.assertEqual(primitives.clear_old_groups(root), 2)
        self.assertTrue(mine1.deleted and mine2.deleted)
        self.assertFalse(other.deleted)


class SceneTest(unittest.TestCase):
    def test_climber_one_mesh_per_part(self) -> None:
        g = _Group()
        view = scene.ClimberView(g, 1.0)
        names = {b[0] for b in build_climber(1.0)}
        self.assertEqual(set(view.meshes), names)
        self.assertEqual(len(g.meshes), len(names))
        name = next(iter(names))
        m = [1.0] * 16
        view.set_parts({name: m})
        # fake Matrix3D は空クラスなので transform が設定されたことだけ確認
        self.assertIsNotNone(view.meshes[name].transform)

    def test_rope_line_and_piton(self) -> None:
        g = _Group()
        r = scene.RopeView(g, 1.0)
        pts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]
        r.apply(RopeFrame(line=pts, piton=(0.0, 0.0, 0.0)))
        self.assertIsNotNone(r.line)
        self.assertIsNotNone(r.piton)
        line, piton = r.line, r.piton
        r.apply(RopeFrame(line=pts[:1], piton=None))
        self.assertIsNone(r.line)
        self.assertIsNone(r.piton)
        self.assertTrue(line.deleted and piton.deleted)

    def test_scene_rope_none_clears(self) -> None:
        s = scene.Scene(_Group(), 1.0, config.DEFAULT_SETTINGS)
        s.apply(
            _out(rope=RopeFrame(line=[(0.0, 0, 0), (1.0, 0, 0)], piton=(0.0, 0, 0)))
        )
        self.assertIsNotNone(s.rope.line)
        s.apply(_out(rope=None))
        self.assertIsNone(s.rope.line)
        self.assertIsNone(s.rope.piton)

    def test_scene_rope_keep(self) -> None:
        s = scene.Scene(_Group(), 1.0, config.DEFAULT_SETTINGS)
        s.apply(_out(rope=RopeFrame(line=[(0.0, 0, 0), (1.0, 0, 0)], piton=None)))
        s.apply(_out(rope=None, rope_keep=True))
        self.assertIsNotNone(s.rope.line)

    def test_scene_rope_exception_counts(self) -> None:
        s = scene.Scene(_Group(), 1.0, config.DEFAULT_SETTINGS)
        s.apply(_out(rope=SimpleNamespace(line=None, piton=None)))  # len(None) で例外
        self.assertEqual(s.rope_fallbacks, 1)

    def test_flag_lazy_and_refit(self) -> None:
        g = _Group()
        s = scene.Scene(g, 1.0, config.DEFAULT_SETTINGS)
        self.assertIsNone(s.flag)
        self.assertEqual(s.cloth_refits, 0)
        n0 = len(g.meshes)
        s.apply(_out(flag=SimpleNamespace(t=0.0, matrix=[1.0] * 16)))
        self.assertIsNotNone(s.flag)
        self.assertEqual(len(g.meshes), n0 + 2)  # 旗竿 + 布
        self.assertEqual(s.cloth_refits, 0)
        s.flag.cloth.fail_coords = True
        old = s.flag.cloth
        s.apply(_out(flag=SimpleNamespace(t=0.1, matrix=[1.0] * 16)))
        self.assertEqual(s.cloth_refits, 1)
        self.assertTrue(old.deleted)
        self.assertIsNot(s.flag.cloth, old)

    def test_cup_lazy_create_and_visibility(self) -> None:
        g = _Group()
        v = scene.CupView(g, 1.0)
        n0 = len(g.meshes)
        v.apply(None)
        self.assertEqual(len(g.meshes), n0)
        v.apply([1.0] * 16)
        self.assertEqual(len(g.meshes), n0 + 1)
        mesh = v.mesh
        self.assertIsNotNone(mesh.transform)
        v.apply([1.0] * 16)
        self.assertEqual(len(g.meshes), n0 + 1)
        v.apply(None)
        self.assertFalse(mesh.isVisible)
        v.apply([1.0] * 16)
        self.assertTrue(mesh.isVisible)
        self.assertEqual(len(g.meshes), n0 + 1)
        self.assertIs(v.mesh, mesh)

    def test_snow_view(self) -> None:
        g = _Group()
        v = scene.SnowView(g, 1.0)
        pts = [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0)]
        v.apply(None)
        self.assertEqual(len(g.meshes), 0)
        v.apply(pts)
        self.assertEqual(len(g.meshes), 1)
        mesh = v.mesh
        v.apply([(0.5, 0.0, 0.0), (1.0, 1.0, 2.0)])
        self.assertEqual(len(g.meshes), 1)
        self.assertIsNotNone(mesh.coordinates)
        v.apply(None)
        self.assertFalse(mesh.isVisible)
        v.apply(pts)
        self.assertTrue(mesh.isVisible)
        self.assertEqual(len(g.meshes), 1)
        mesh.fail_coords = True
        v.apply(pts)
        self.assertTrue(mesh.deleted)
        self.assertEqual(len(g.meshes), 2)
        self.assertEqual(v.fallbacks, 1)
        self.assertIsNot(v.mesh, mesh)

    def test_bear_view(self) -> None:
        g = _Group()
        v = scene.BearView(g, 1.0)
        v.apply(None)
        self.assertEqual(len(g.meshes), 0)
        v.apply([1.0] * 16)
        self.assertEqual(len(g.meshes), 1)
        self.assertIsNotNone(v.mesh.transform)
        v.apply(None)
        self.assertFalse(v.mesh.isVisible)
        v.apply([1.0] * 16)
        self.assertTrue(v.mesh.isVisible)
        self.assertEqual(len(g.meshes), 1)

    def test_flower_view(self) -> None:
        g = _Group()
        v = scene.FlowerView(g, 1.0)
        v.apply(None)
        self.assertEqual(len(g.meshes), 0)
        v.apply([1.0] * 16)
        self.assertEqual(len(g.meshes), 3)
        self.assertTrue(all(m.transform is not None for m in g.meshes))
        v.apply(None)  # 触らない
        v.apply([1.0] * 16)
        self.assertEqual(len(g.meshes), 3)

    def test_scene_events(self) -> None:
        g = _Group()
        s = scene.Scene(g, 1.0, config.DEFAULT_SETTINGS)
        s.apply(_out())
        self.assertEqual(len(g.meshes), len(s.climber.meshes))
        s.apply(_out(snow=[(0.0, 0.0, 0.0)], bear=[1.0] * 16, flower=[1.0] * 16))
        self.assertIsNotNone(s.snow.mesh)
        self.assertIsNotNone(s.bear.mesh)
        self.assertEqual(len(s.flower.meshes), 3)
        s.apply(_out(snow=None, bear=None))
        self.assertFalse(s.snow.mesh.isVisible)
        self.assertFalse(s.bear.mesh.isVisible)

    def test_scene_cup_and_missing_attr(self) -> None:
        g = _Group()
        s = scene.Scene(g, 1.0, config.DEFAULT_SETTINGS)
        n0 = len(g.meshes)
        s.apply(_out())  # cup 属性なしでも動く
        self.assertEqual(len(g.meshes), n0)
        s.apply(_out(cup=[1.0] * 16))
        self.assertEqual(len(g.meshes), n0 + 1)
        s.apply(_out(cup=None))
        self.assertFalse(s.cup.mesh.isVisible)

    def test_title_origin_centers_on_screen(self) -> None:
        # +y 方向を見るカメラ: 画面右 = +x、画面上 = +z
        o = scene.title_origin(
            (0.0, 0.0, 0.0), 4.0, 1.0, (0.0, -10.0, 0.0), (0.0, 0.0, 0.0)
        )
        assert o is not None
        for got, want in zip(o, (-2.0, 0.0, 0.5)):
            self.assertAlmostEqual(got, want)
        # 真上から見下ろすと右方向が決まらない
        self.assertIsNone(
            scene.title_origin(
                (0.0, 0.0, 0.0), 4.0, 1.0, (0.0, 0.0, 10.0), (0.0, 0.0, 0.0)
            )
        )

    def test_title_view(self) -> None:
        g = _Group()
        v = scene.TitleView(g, 1.0)
        v.apply((0.0, 0.0, 0.0))  # 文字列が無ければ作らない
        self.assertEqual(g.texts, [])
        v.text = "登頂成功！ Rock 山"
        v.apply(None)
        self.assertEqual(g.texts, [])
        cam = CameraFrame(eye=(0.0, -10.0, 0.0), target=(0.0, 0.0, 0.0))
        v.apply((1.0, 0.0, 2.0), cam)
        self.assertEqual(len(g.texts), 1)
        ent = g.texts[0]
        self.assertEqual(
            ent.args[:3], (v.text, messages.tr("title_font"), config.TITLE_SIZE_H)
        )
        self.assertIsNotNone(ent.billBoarding)
        self.assertIsNotNone(ent.color)
        self.assertEqual(ent.transform.a[3], -1.0)  # 中心 x=1 から幅 4 の半分だけ左
        self.assertEqual(ent.transform.a[11], 2.5)
        v.apply((1.0, 0.0, 2.0))  # カメラ無しは直前のずれを使う
        self.assertEqual(ent.transform.a[3], -1.0)
        v.apply(None)
        self.assertFalse(ent.isVisible)
        v.apply((1.0, 0.0, 2.0))
        self.assertTrue(ent.isVisible)
        self.assertEqual(len(g.texts), 1)

    def test_title_view_failure_removes_text(self) -> None:
        g = _Group()
        v = scene.TitleView(g, 1.0)
        v.text = "x"
        orig = scene.apply_m
        scene.apply_m = lambda *a: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            v.apply((0.0, 0.0, 0.0))
        finally:
            scene.apply_m = orig
        self.assertTrue(v.failed)
        self.assertTrue(g.texts[0].deleted)
        v.apply((0.0, 0.0, 0.0))  # 以後は何もしない
        self.assertEqual(len(g.texts), 1)

    def test_scene_title(self) -> None:
        g = _Group()
        s = scene.Scene(g, 1.0, config.DEFAULT_SETTINGS)
        s.set_title("t")
        s.apply(_out())
        self.assertEqual(g.texts, [])
        s.apply(_out(title=(0.0, 0.0, 1.0)))
        self.assertEqual(len(g.texts), 1)


class CameraRigTest(unittest.TestCase):
    def test_start_pose(self) -> None:
        rig = camera_mod.CameraRig(_App())
        self.assertEqual(rig.start_pose(), ((1.0, 2.0, 3.0), (0.0, 0.0, 0.0)))

    def test_disable_after_three_failures_and_reset(self) -> None:
        app = _App()
        rig = camera_mod.CameraRig(app)
        f = CameraFrame(eye=(5.0, 0.0, 0.0), target=(0.0, 0.0, 0.0))
        app.activeViewport.fail = True
        rig.apply(f)
        rig.apply(f)
        self.assertTrue(rig.enabled)
        self.assertEqual(rig.failures, 2)
        app.activeViewport.fail = False
        rig.apply(f)
        self.assertEqual(rig.failures, 0)
        self.assertEqual(app.activeViewport.sets, 1)
        app.activeViewport.fail = True
        for _ in range(3):
            rig.apply(f)
        self.assertFalse(rig.enabled)

    def test_apply_skipped_when_disabled(self) -> None:
        app = _App()
        rig = camera_mod.CameraRig(app)
        rig.enabled = False
        rig.apply(CameraFrame(eye=(5.0, 0.0, 0.0), target=(0.0, 0.0, 0.0)))
        self.assertEqual(app.activeViewport.sets, 0)
        rig.enabled = True
        rig.apply(None)
        self.assertEqual(app.activeViewport.sets, 0)

    def test_restore_same_and_different_doc(self) -> None:
        app = _App()
        rig = camera_mod.CameraRig(app)
        orig = rig.orig_cam
        app.activeViewport._cam = _Cam()
        rig.restore()
        self.assertIs(app.activeViewport.camera, orig)
        app.activeViewport._cam = _Cam()
        cur = app.activeViewport.camera
        app.activeDocument = object()
        rig.restore()
        self.assertIs(app.activeViewport.camera, cur)


if __name__ == "__main__":
    unittest.main()
