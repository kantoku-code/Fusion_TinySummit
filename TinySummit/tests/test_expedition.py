# Fusion360API Python module
"""Expedition (fake adsk) のライフサイクルテスト。"""

from __future__ import annotations

import time
import unittest
from collections.abc import Callable, Generator
from types import SimpleNamespace
from typing import Any
from unittest import mock

import _support

_support.install_fake_adsk()

from TinySummit import config, expedition  # noqa: E402
from TinySummit.core.route import MountainMesh, WaveSpot  # noqa: E402
from TinySummit.core.vec import Vec  # noqa: E402
from TinySummit import messages  # noqa: E402
from TinySummit.messages import tr  # noqa: E402

CALLS: list[str] = []


class _Entity:
    """名前と有効フラグを持つ Fusion エンティティの代役。"""

    def __init__(self, name: str = "Body1") -> None:
        """名前を設定し、有効状態にする。"""
        self.name = name
        self.isValid = True


class _Group(_Entity):
    """deleteMe で無効化される Fusion グループの代役。"""

    def deleteMe(self) -> None:
        """削除呼び出しを記録して無効化する。"""
        CALLS.append("group.deleteMe")
        self.isValid = False


class _Ticker:
    """FrameTicker の代役。"""

    def __init__(self, fire: Callable[[], Any], interval: float) -> None:
        """コールバックと間隔を保持する。"""
        self.fire = fire
        self.interval = interval
        self.frame_done_count = 0

    def start(self) -> None:
        """開始呼び出しを記録する。"""
        CALLS.append("ticker.start")

    def stop(self, timeout: float = 1.0) -> None:
        """停止呼び出しを記録する。"""
        CALLS.append("ticker.stop")

    def frame_done(self) -> None:
        """frame_done の呼び出し回数を数える。"""
        self.frame_done_count += 1


class _Job:
    """開始時に同期実行する BackgroundJob の代役。"""

    def __init__(self, fn: Callable[[Callable[[], None]], Any], name: str = "") -> None:
        """実行関数を保持し、未完了状態にする。"""
        self.fn = fn
        self.done = False
        self.result = None
        self.error = None
        self.cancelled = False

    def start(self) -> None:
        """fn を同期実行し、結果または例外を記録して完了にする。"""
        try:
            self.result = self.fn(lambda: None)
        except Exception as e:
            self.error = repr(e)
        self.done = True

    def cancel(self) -> None:
        """キャンセル呼び出しを記録する。"""
        CALLS.append("job.cancel")

    def join(self, timeout: float) -> bool:
        """完了済みかどうかを返す。"""
        return self.done


class _Camera:
    """eye だけを持つカメラの代役。"""

    eye = SimpleNamespace(x=1.0, y=2.0, z=3.0)


class _Viewport:
    """camera を持つ Viewport の代役。"""

    camera = _Camera()

    def refresh(self) -> None:
        """何もしない。"""
        pass


class _UI:
    """messageBox と選択を記録する UserInterface の代役。"""

    def __init__(self) -> None:
        """メッセージボックスの記録と選択のクリア呼び出しを用意する。"""
        self.boxes: list[tuple] = []
        self.activeSelections = SimpleNamespace(
            count=0, clear=lambda: CALLS.append("sel.clear")
        )

    def messageBox(self, *args: object) -> None:
        """メッセージボックスの呼び出しと引数を記録する。"""
        CALLS.append("messageBox")
        self.boxes.append(args)


class _App:
    """ログとカスタムイベントを記録する Application の代役。"""

    def __init__(self) -> None:
        """ドキュメント・ビューポート・UI と記録用リストを用意する。"""
        self.activeDocument = object()
        self.activeViewport = _Viewport()
        self.activeProduct = object()
        self.userInterface = _UI()
        self.logs: list[str] = []
        self.fired: list[tuple] = []

    def log(self, text: str) -> None:
        """ログを記録する。"""
        self.logs.append(text)

    def fireCustomEvent(self, event_id: str, info: Any) -> bool:
        """発火したカスタムイベントを記録して True を返す。"""
        self.fired.append((event_id, info))
        return True


class _Rig:
    """CameraRig の代役。"""

    instances: list = []

    def __init__(self, app: Any, y_up: bool = False) -> None:
        """状態を初期化し、インスタンスを記録する。"""
        self.y_up = y_up
        self.enabled = True
        self.restored = 0
        self.applied: list = []
        _Rig.instances.append(self)

    def start_pose(self) -> tuple[Vec, Vec]:
        """開始姿勢 (eye, target) を返す。"""
        return (0.0, 0.0, 1.0), (0.0, 0.0, 0.0)

    def apply(self, frame: Any) -> None:
        """適用されたフレームを記録する。"""
        self.applied.append(frame)

    def restore(self) -> None:
        """復元回数と呼び出しを記録する。"""
        self.restored += 1
        CALLS.append("rig.restore")


class _Scene:
    """Scene の代役 (適用された出力を記録する)。"""

    rope_fallbacks = 1
    cloth_refits = 2

    def __init__(self, group: Any, H: float, settings: Any) -> None:
        """適用履歴とタイトルを初期化する。"""
        self.applied: list = []
        self.title = ""

    def set_title(self, text: str) -> None:
        """タイトルを保持する。"""
        self.title = text

    def apply(self, out: Any) -> None:
        """適用された出力を記録する。"""
        self.applied.append(out)


class _SM:
    """3 フレーム目で完了する状態機械の代役。"""

    instances: list = []

    def __init__(
        self,
        track: Any,
        sections: list,
        schedule: list,
        H: float,
        snap: Callable[[Vec], Vec],
        cam: Any,
        hooks: Any,
        events: list | None = None,
    ) -> None:
        """引数を保持し、インスタンスを記録する。"""
        self.hooks = hooks
        self.events = events
        _SM.instances.append(self)
        self.finished = False
        self.frames = 0
        self.climb_time = 4.2
        self.rope_errors = 1
        self.camera_enabled = True

    def update(self, now: float) -> SimpleNamespace:
        """フレーム数を進め、3 フレーム目で完了にする。"""
        self.frames += 1
        if self.frames >= 3:
            self.finished = True
        return SimpleNamespace(camera=None)


class _WaveSM:
    """3 フレーム目で完了する WaveStateMachine の代役。"""

    instances: list = []

    def __init__(
        self, pos: Vec, normal: Vec, H: float, eye: Vec, hooks: Any = None
    ) -> None:
        """引数を保持し、インスタンスを記録する。"""
        self.args = (pos, normal, H, eye)
        self.finished = False
        self.frames = 0
        self.camera_enabled = False
        _WaveSM.instances.append(self)

    def update(self, now: float) -> SimpleNamespace:
        """フレーム数を進め、3 フレーム目で完了にする。"""
        self.frames += 1
        if self.frames >= 3:
            self.finished = True
        return SimpleNamespace(camera=None)


def _plan() -> SimpleNamespace:
    """ダミーの経路計画 (トラック・区間・統計) を返す。"""
    return SimpleNamespace(
        track=SimpleNamespace(length=5.0),
        sections=[(0.0, 1.0, True), (1.0, 1.5, True, True)],
        H=1.0,
        snap=lambda p: p,
        pts=[(0.0, 0.0, 0.0), (0.0, 0.0, 1.0)],
        pn=[(0.0, 0.0, 1.0)] * 2,
        verts=[(0.0, 0.0, 0.0)] * 2,
        normals=[(0.0, 0.0, 1.0)] * 2,
        start=0,
        summit=1,
        elevation=3.0,
        stats={
            "n_verts": 10,
            "n_tris": 20,
            "max_e": 0.2,
            "mean_e": 0.1,
            "n_raw": 7,
            "t_astar": 0.1,
            "branch": "b",
            "stitched": 0,
        },
    )


def _mesh() -> MountainMesh:
    """頂点 1 つだけの MountainMesh を返す。"""
    return MountainMesh(verts=[(0.0, 0.0, 0.0)], tris=[], owner=[0], diag=1.0)


class ExpeditionTest(unittest.TestCase):
    """Expedition のステージ遷移・終了処理・拡張を検証する。"""

    def setUp(self) -> None:
        """Expedition の依存物をすべて代役に差し替える。"""
        CALLS.clear()
        _Rig.instances.clear()
        _WaveSM.instances.clear()
        _SM.instances.clear()
        self.pick_calls: list = []
        self.place_calls: list = []
        self.fake_events = [SimpleNamespace(kind="snow"), SimpleNamespace(kind="bear")]
        self.schedule_args: tuple = ()
        self.spot = WaveSpot((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0)
        self.app = _App()
        self.bodies = [_Entity("Rock")]
        self.ended: list = []
        self.mesh_result: MountainMesh | None = _mesh()
        self.plan_result = _plan()
        self.tickers: list[_Ticker] = []
        self.hidden = ["h"]
        self.new_group_args: list = []
        self.mesh_y_up = None

        def mk_ticker(fire: Callable[[], Any], interval: float) -> _Ticker:
            """ticker を作って記録する。"""
            t = _Ticker(fire, interval)
            self.tickers.append(t)
            return t

        def mesh_job(
            bodies: list[Any], settings: Any, y_up: bool = False
        ) -> Generator[None, None, MountainMesh | None]:
            """2 回 yield してから mesh_result を返すジェネレータ。"""
            self.mesh_y_up = y_up
            yield
            yield
            return self.mesh_result

        def plan_route(
            mesh: MountainMesh,
            eye: Vec,
            size_ratio: float,
            tick: Callable[[], None],
            start_point: Vec | None = None,
        ) -> Any:
            """引数を記録し、plan_result を返す (例外なら送出する)。"""
            self.plan_args = (mesh, eye, size_ratio)
            self.plan_start = start_point
            if isinstance(self.plan_result, Exception):
                raise self.plan_result
            return self.plan_result

        def mk_schedule(*a: object, **k: object) -> list[tuple]:
            """引数を記録して固定のスケジュールを返す。"""
            self.schedule_args = a
            self.schedule_kwargs = k
            return [("walk", 0.0, 1.0, 0.0, 1.0, -1)]

        def mk_move_speed(*a: object, **k: object) -> float:
            """引数を記録して固定の移動速度を返す。"""
            self.move_args = (a, k)
            return 1.5

        def mk_pick(*a: object, **k: object) -> list[tuple[str, float]]:
            """呼び出しを記録して固定のイベント選択を返す。"""
            self.pick_calls.append((a, k))
            return [("snow", 1.0)]

        def mk_place(*a: object, **k: object) -> list:
            """呼び出しを記録して fake_events を返す。"""
            self.place_calls.append((a, k))
            return self.fake_events

        self.group = _Group()
        patches = {
            "FrameTicker": mk_ticker,
            "BackgroundJob": _Job,
            "mesh_job": mesh_job,
            "plan_route": plan_route,
            "Scene": _Scene,
            "CameraRig": _Rig,
            "ClimbStateMachine": _SM,
            "FollowCamState": lambda *a: object(),
            "build_schedule": mk_schedule,
            "move_speed": mk_move_speed,
            "pick_events": mk_pick,
            "place_events": mk_place,
            "WaveStateMachine": _WaveSM,
            "wave_spot": lambda *a: self.spot,
            "new_group": lambda root, m16=None: self.new_group_args.append(m16) or self.group,
            "clear_old_groups": lambda root: 0,
            "draw_trail": lambda *a, **k: None,
            "add_marker": lambda *a, **k: self.markers.append(a),
            "hide_other_bodies": lambda root, bodies: self.hidden,
            "restore_bodies": lambda hidden: CALLS.append(f"restore:{hidden}"),
        }
        self.markers: list = []
        self.cast = mock.patch.object(
            expedition.fusion.Design,
            "cast",
            create=True,
            side_effect=lambda p: SimpleNamespace(rootComponent=object()),
        )
        self.cast.start()
        self.addCleanup(self.cast.stop)
        for name, value in patches.items():
            p = mock.patch.object(expedition, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: expedition.EXTENSIONS.clear())

    def make(
        self, start_point: Vec | None = None, ignore_command: str = "", **kw: Any
    ) -> expedition.Expedition:
        """設定を作って Expedition を開始して返す。"""
        settings = config.Settings(**{"debug": False, **kw})
        exp = expedition.Expedition(
            self.app,
            self.bodies,
            settings,
            "evt",
            self.ended.append,
            start_point=start_point,
            ignore_command=ignore_command,
        )
        exp.start()
        return exp

    def run_until_animate(self, exp: expedition.Expedition) -> None:
        """animate ステージになるまでフレームを進める。"""
        for i in range(5):
            exp.on_frame(exp.t_start + 1.0 + i)
            if exp.stage == "animate":
                return
        self.fail(f"stage={exp.stage}")

    def box_texts(self) -> list[str]:
        """表示されたメッセージボックスの本文を返す。"""
        return [b[0] for b in self.app.userInterface.boxes]

    def test_start_ticker_fires_event(self) -> None:
        exp = self.make()
        self.assertTrue(exp.active)
        self.assertEqual(exp.stage, "prepare")
        self.assertAlmostEqual(self.tickers[0].interval, 1.0 / config.FPS)
        self.tickers[0].fire()
        self.assertEqual(self.app.fired, [("evt", exp.run_id)])

    def test_happy_path(self) -> None:
        exp = self.make(follow_camera=True)
        self.run_until_animate(exp)
        self.assertEqual(self.plan_args[1], (1.0, 2.0, 3.0))
        for i in range(10):
            exp.on_frame(exp.t_start + 2.0 + i)
        self.assertEqual(exp.stage, "closed")
        self.assertEqual(len(self.ended), 1)
        text = self.box_texts()[0]
        self.assertEqual(
            text,
            tr(
                "summary",
                name=tr("mountain", name="Rock"),
                elevation=30.0,
                distance=50.0,
                seconds=4.2,
            ),
        )
        self.assertEqual(self.app.userInterface.boxes[0][1], tr("message_title"))
        stop_i = CALLS.index("ticker.stop")
        self.assertLess(stop_i, CALLS.index("group.deleteMe"))
        self.assertIn("restore:['h']", CALLS)
        self.assertEqual(_Rig.instances[0].restored, 1)
        self.assertGreaterEqual(self.tickers[0].frame_done_count, 5)

    def test_debug_summary_and_multi_name(self) -> None:
        self.use_japanese()
        self.bodies = [_Entity("A"), _Entity("B"), _Entity("C")]
        exp = self.make(debug=True, show_trail=True)
        self.run_until_animate(exp)
        self.assertEqual(len(self.markers), 2)
        for i in range(5):
            exp.on_frame(exp.t_start + 2.0 + i)
        text = self.box_texts()[0]
        self.assertIn(tr("mountain_multi", name="A", others=2), text)
        self.assertIn("[DEBUG]", text)
        self.assertIn("ロープ線の再フィット: 2", text)
        self.assertIn("旗の再フィット: 2", text)
        self.assertIn("ロープ区間数: 2", text)
        self.assertIn("ロープ長: 15.0 mm", text)
        self.assertIn("A 山 ほか 2 つ", text)
        self.assertEqual(exp.scene.title, tr("summit_title"))

    def use_japanese(self) -> None:
        """日本語の固定文字列を検証するテスト用に言語を切り替える。"""
        saved = messages.current_language()
        messages.set_language("ja")
        self.addCleanup(messages.set_language, saved)

    def test_events_passed_to_state_machine(self) -> None:
        exp = self.make()
        self.assertEqual(exp.events, [])
        self.run_until_animate(exp)
        self.assertEqual(self.schedule_kwargs["events"], [("snow", 1.0)])
        self.assertAlmostEqual(self.schedule_kwargs["speed"], config.WALK_SPEED_H)
        self.assertEqual(_SM.instances[0].events, self.fake_events)
        self.assertEqual(exp.events, self.fake_events)
        ((pa, pk),) = self.place_calls
        self.assertEqual(pa[-1], 1.5)  # v
        self.assertIsNone(pa[3])  # occluder なし

    def test_debug_forces_events(self) -> None:
        exp = self.make(debug=False)
        self.run_until_animate(exp)
        self.assertFalse(self.pick_calls[0][0][5])
        exp = self.make(debug=True)
        self.run_until_animate(exp)
        self.assertTrue(self.pick_calls[1][0][5])

    def test_debug_summary_lists_events(self) -> None:
        exp = self.make(debug=True)
        self.run_until_animate(exp)
        for i in range(5):
            exp.on_frame(exp.t_start + 2.0 + i)
        self.assertIn("snow, bear", self.box_texts()[0])

    def test_debug_summary_no_events(self) -> None:
        self.use_japanese()
        self.fake_events = []
        exp = self.make(debug=True)
        self.run_until_animate(exp)
        for i in range(5):
            exp.on_frame(exp.t_start + 2.0 + i)
        self.assertIn("イベント: -", self.box_texts()[0])

    def test_start_point_passed_to_plan_route(self) -> None:
        exp = self.make(start_point=(1.0, 2.0, 3.0))
        self.assertEqual(exp.start_point, (1.0, 2.0, 3.0))
        self.run_until_animate(exp)
        self.assertEqual(self.plan_start, (1.0, 2.0, 3.0))

    def test_zup_default_when_is_y_up_unavailable(self) -> None:
        exp = self.make()
        self.run_until_animate(exp)
        self.assertFalse(exp.y_up)
        self.assertFalse(self.mesh_y_up)
        self.assertEqual(self.new_group_args, [None])
        self.assertEqual(self.plan_args[1], (1.0, 2.0, 3.0))

    def test_y_up_converts_start_point_and_eye(self) -> None:
        with mock.patch.object(expedition, "is_y_up", lambda app: True):
            exp = self.make(start_point=(1.0, 2.0, 3.0))
            self.run_until_animate(exp)
        self.assertTrue(exp.y_up)
        self.assertTrue(self.mesh_y_up)
        self.assertEqual(exp.start_point, (1.0, 2.0, 3.0))
        self.assertEqual(self.plan_start, (1.0, -3.0, 2.0))
        self.assertEqual(self.plan_args[1], (1.0, -3.0, 2.0))
        self.assertEqual(exp._eye, (1.0, -3.0, 2.0))
        self.assertEqual(exp._start_internal, (1.0, -3.0, 2.0))
        self.assertEqual(self.new_group_args, [expedition.world_m16(True)])
        self.assertTrue(_Rig.instances[0].y_up)

    def test_start_point_defaults_to_none(self) -> None:
        exp = self.make()
        self.assertIsNone(exp.start_point)
        self.run_until_animate(exp)
        self.assertIsNone(self.plan_start)

    def test_abort_idempotent_and_on_end_once(self) -> None:
        exp = self.make()
        exp.abort("stopped")
        exp.abort("stopped")
        exp.abort("command")
        self.assertEqual(len(self.ended), 1)
        self.assertFalse(exp.active)
        self.assertEqual(CALLS.count("ticker.stop"), 1)

    def test_end_hook_receives_reason(self) -> None:
        exp = self.make()
        seen: list[str] = []
        exp.hooks.subscribe("end", lambda reason: seen.append(reason))
        exp.abort("command")
        self.assertEqual(seen, ["command"])

    def test_debug_logs_stopped_reason_not_done(self) -> None:
        exp = self.make(debug=True)
        exp.abort("command")
        self.assertIn(tr("stopped_debug", reason="command"), self.app.logs)

    def test_document_switch_aborts(self) -> None:
        exp = self.make(follow_camera=True)
        self.run_until_animate(exp)
        exp.on_document_activated(exp.doc)
        self.assertTrue(exp.active)
        exp.on_document_activated(object())
        self.assertFalse(exp.active)

    def test_document_closing_skips_rig_restore(self) -> None:
        exp = self.make(follow_camera=True)
        self.run_until_animate(exp)
        exp.on_document_closing(object())
        self.assertTrue(exp.active)
        exp.on_document_closing(exp.doc)
        self.assertFalse(exp.active)
        self.assertEqual(_Rig.instances[0].restored, 0)

    def test_document_change_polled(self) -> None:
        exp = self.make()
        self.app.activeDocument = object()
        exp.on_frame(exp.t_start + 1.0)
        self.assertFalse(exp.active)

    def test_command_grace_and_select(self) -> None:
        exp = self.make()
        exp.on_command_starting("SomeCommand")
        self.assertTrue(exp.active)
        exp.t_start = time.perf_counter() - 10.0
        exp.on_command_starting("SelectCommand")
        exp.on_command_starting("")
        self.assertTrue(exp.active)
        exp.on_command_starting("SomeCommand")
        self.assertFalse(exp.active)

    def test_selection_after_grace_aborts(self) -> None:
        exp = self.make()
        self.app.userInterface.activeSelections.count = 1
        exp.on_frame(exp.t_start + 0.1)
        self.assertTrue(exp.active)
        exp.on_frame(exp.t_start + 1.0)
        self.assertFalse(exp.active)
        self.assertEqual(CALLS.count("sel.clear"), 1)

    def test_ignore_command_does_not_abort(self) -> None:
        exp = self.make(ignore_command="my_cmd")
        exp.t_start = time.perf_counter() - 10.0
        exp.on_command_starting("my_cmd")
        self.assertTrue(exp.active)
        exp.on_command_starting("other_cmd")
        self.assertFalse(exp.active)

    def test_selection_ignored_while_own_command_active(self) -> None:
        exp = self.make(ignore_command="my_cmd")
        ui = self.app.userInterface
        ui.activeSelections.count = 1
        ui.activeCommand = "my_cmd"
        exp.on_frame(exp.t_start + 1.0)
        self.assertTrue(exp.active)
        ui.activeCommand = "SelectCommand"
        exp.on_frame(exp.t_start + 2.0)
        self.assertFalse(exp.active)

    def test_invalid_body_aborts(self) -> None:
        exp = self.make()
        self.bodies[0].isValid = False
        exp.on_frame(exp.t_start + 0.1)
        self.assertFalse(exp.active)

    def test_invalid_group_aborts(self) -> None:
        exp = self.make()
        self.run_until_animate(exp)
        self.group.isValid = False
        exp.on_frame(exp.t_start + 5.0)
        self.assertFalse(exp.active)
        self.assertNotIn("group.deleteMe", CALLS)

    def test_timeout_only_in_animate(self) -> None:
        exp = self.make()
        self.assertIsNone(exp._interrupt_reason(exp.t_start + 1e6))
        self.run_until_animate(exp)
        self.assertEqual(exp._interrupt_reason(exp.t_cap0 + exp.cap + 1.0), "timeout")

    def test_no_route(self) -> None:
        self.plan_result = None
        self.spot = None
        exp = self.make()
        for i in range(4):
            exp.on_frame(exp.t_start + 1.0 + i)
        self.assertEqual(self.box_texts(), [tr("no_route")])
        self.assertLess(CALLS.index("ticker.stop"), CALLS.index("messageBox"))
        self.assertIn("restore:['h']", CALLS)
        self.assertEqual(len(self.ended), 1)

    def test_wave_when_no_route(self) -> None:
        self.plan_result = None
        exp = self.make(follow_camera=True)
        self.run_until_animate(exp)
        self.assertTrue(exp.wave)
        self.assertIsInstance(exp.sm, _WaveSM)
        self.assertEqual(exp.sm.args[3], (1.0, 2.0, 3.0))
        self.assertIsNone(exp.rig)
        self.assertEqual(_Rig.instances, [])
        self.assertAlmostEqual(exp.cap, config.T_SPAWN + config.T_WAVE + 8.0)
        for i in range(10):
            exp.on_frame(exp.t_start + 2.0 + i)
        self.assertEqual(exp.stage, "closed")
        self.assertEqual(self.box_texts(), [tr("no_route")])
        self.assertIn("group.deleteMe", CALLS)
        self.assertLess(CALLS.index("messageBox"), CALLS.index("group.deleteMe"))
        self.assertIn("restore:['h']", CALLS)
        self.assertGreaterEqual(len(exp.scene.applied), 1)
        self.assertEqual(len(self.ended), 1)
        exp.on_frame(exp.t_start + 100.0)
        self.assertEqual(len(self.box_texts()), 1)
        self.assertEqual(CALLS.count("group.deleteMe"), 1)
        self.assertEqual(len(self.ended), 1)

    def test_wave_timeout_aborts_silently(self) -> None:
        self.plan_result = None
        exp = self.make()
        self.run_until_animate(exp)
        self.assertTrue(exp.wave)
        exp.on_frame(exp.t_cap0 + exp.cap + 1.0)
        self.assertEqual(exp.stage, "closed")
        self.assertIn("group.deleteMe", CALLS)
        self.assertEqual(self.box_texts(), [])
        self.assertEqual(len(self.ended), 1)

    def _make_stuck_plan(self) -> expedition.Expedition:
        """経路探索ジョブが終わらないまま plan 段階に入った Expedition を返す。"""

        class _StuckJob(_Job):
            def start(self) -> None:
                """完了しないまま開始だけ行う。"""

        p = mock.patch.object(expedition, "BackgroundJob", _StuckJob)
        p.start()
        self.addCleanup(p.stop)
        exp = self.make()
        for i in range(5):
            exp.on_frame(exp.t_start + 1.0 + i)
            if exp.stage == "plan":
                return exp
        self.fail(f"stage={exp.stage}")

    def test_plan_timeout_goes_to_wave(self) -> None:
        exp = self._make_stuck_plan()
        with mock.patch.object(config, "PLAN_TIMEOUT_S", 0.0):
            exp.on_frame(exp.t_start + 10.0)
        self.assertIn("job.cancel", CALLS)
        self.assertEqual(exp.stage, "animate")
        self.assertTrue(exp.wave)

    def test_plan_within_limit_keeps_waiting(self) -> None:
        exp = self._make_stuck_plan()
        with mock.patch.object(config, "PLAN_TIMEOUT_S", 1000.0):
            exp.on_frame(exp.t_start + 10.0)
        self.assertEqual(exp.stage, "plan")
        self.assertNotIn("job.cancel", CALLS)

    def test_plan_timeout_without_spot_is_no_route(self) -> None:
        self.spot = None
        exp = self._make_stuck_plan()
        with mock.patch.object(config, "PLAN_TIMEOUT_S", 0.0):
            exp.on_frame(exp.t_start + 10.0)
        self.assertEqual(exp.stage, "closed")
        self.assertEqual(self.box_texts(), [tr("no_route")])

    def test_progress_bar_shown_and_hidden(self) -> None:
        bar_calls: list = []
        self.app.userInterface.progressBar = SimpleNamespace(
            showBusy=lambda text: bar_calls.append(("busy", text)),
            hide=lambda: bar_calls.append(("hide",)),
        )
        exp = self.make()
        self.assertEqual(bar_calls, [("busy", tr("planning"))])
        self.run_until_animate(exp)
        self.assertEqual(bar_calls[-1], ("hide",))
        exp.abort("stopped")
        self.assertEqual(bar_calls.count(("hide",)), 2)

    def test_without_progress_bar_does_not_raise(self) -> None:
        exp = self.make()
        self.run_until_animate(exp)
        exp.abort("stopped")
        self.assertEqual(exp.stage, "closed")

    def test_no_route_none_creates_no_group(self) -> None:
        self.plan_result = None
        self.spot = None
        exp = self.make()
        for i in range(4):
            exp.on_frame(exp.t_start + 1.0 + i)
        self.assertEqual(self.box_texts(), [tr("no_route")])
        self.assertFalse(exp.wave)
        self.assertIsNone(exp.group)
        self.assertNotIn("group.deleteMe", CALLS)

    def test_cap_formula_and_speed_passed(self) -> None:
        exp = self.make()
        self.run_until_animate(exp)
        self.assertEqual(len(self.schedule_args), 3)
        self.assertAlmostEqual(
            self.schedule_kwargs["speed"], config.WALK_SPEED_H * self.plan_result.H
        )
        sm_mod = expedition.SUMMIT_SHOW
        expected = (
            1.0
            + config.T_SPAWN
            + config.T_READY
            + config.T_ARRIVAL
            + max(sm_mod, 2.0 * config.ORBIT_SEC)
            + 8.0
        )
        self.assertAlmostEqual(exp.cap, expected)

    def test_plan_or_wave_function(self) -> None:
        mesh = _mesh()
        with mock.patch.object(expedition, "plan_route", return_value="PLAN"):
            self.assertEqual(
                expedition._plan_or_wave(mesh, (0, 0, 0), 1.0, lambda: None, None),
                "PLAN",
            )
        ticks: list[int] = []
        with (
            mock.patch.object(expedition, "plan_route", return_value=None),
            mock.patch.object(expedition, "wave_spot", return_value="SPOT") as ws,
        ):
            r = expedition._plan_or_wave(
                mesh, (0, 0, 0), 0.5, lambda: ticks.append(1), (1, 1, 1)
            )
        self.assertEqual(r, "SPOT")
        self.assertEqual(ticks, [1])
        ws.assert_called_once_with(mesh, (0, 0, 0), 0.5, (1, 1, 1))

    def test_mesh_failed(self) -> None:
        self.mesh_result = None
        exp = self.make()
        for i in range(3):
            exp.on_frame(exp.t_start + 1.0 + i)
        self.assertEqual(self.box_texts(), [tr("mesh_failed")])
        self.assertIn("restore:['h']", CALLS)
        self.assertFalse(exp.active)

    def _mesh_with_tris(self, n: int) -> MountainMesh:
        """三角形が n 個の MountainMesh を返す。"""
        return MountainMesh(
            verts=[(0.0, 0.0, 0.0)], tris=[(0, 0, 0)] * n, owner=[0], diag=1.0
        )

    def test_on_mesh_logs_when_over_max_tris(self) -> None:
        exp = self.make()
        with mock.patch.object(config, "MAX_TRIS", 2):
            exp._on_mesh(self._mesh_with_tris(3))
        self.assertEqual(self.app.logs, [tr("too_many_tris_log", n_tris=3, max_tris=2)])
        self.assertEqual(exp.stage, "plan")

    def test_on_mesh_no_log_within_max_tris(self) -> None:
        exp = self.make()
        with mock.patch.object(config, "MAX_TRIS", 2):
            exp._on_mesh(self._mesh_with_tris(2))
        self.assertEqual(self.app.logs, [])
        self.assertEqual(exp.stage, "plan")

    def test_plan_error(self) -> None:
        self.plan_result = RuntimeError("boom")
        exp = self.make()
        for i in range(4):
            exp.on_frame(exp.t_start + 1.0 + i)
        self.assertEqual(len(self.box_texts()), 1)
        self.assertIn("boom", self.box_texts()[0])
        self.assertEqual(len(self.ended), 1)

    def test_frame_exception_closes_and_calls_frame_done(self) -> None:
        exp = self.make()
        with mock.patch.object(exp, "_prepare", side_effect=ValueError("bad")):
            exp.on_frame(exp.t_start + 1.0)
        self.assertFalse(exp.active)
        self.assertIn("bad", self.box_texts()[0])
        self.assertEqual(self.tickers[0].frame_done_count, 1)
        self.assertEqual(len(self.ended), 1)

    def test_frame_done_on_normal_and_closed_frames(self) -> None:
        exp = self.make()
        exp.on_frame(exp.t_start + 1.0)
        self.assertEqual(self.tickers[0].frame_done_count, 1)

    def test_extensions_called_and_failure_isolated(self) -> None:
        got: list = []

        def bad(e: Any) -> None:
            """常に RuntimeError を送出する拡張。"""
            raise RuntimeError("ext")

        expedition.EXTENSIONS.extend([bad, got.append])
        exp = self.make()
        self.run_until_animate(exp)
        self.assertEqual(got, [exp])
        self.assertEqual(exp.stage, "animate")
        self.assertTrue(any("ext" in log for log in self.app.logs))

    def test_cleanup_step_failure_does_not_stop_close(self) -> None:
        exp = self.make()
        self.run_until_animate(exp)
        self.group.deleteMe = mock.Mock(side_effect=RuntimeError("x"))
        exp.abort("command")
        self.assertIn("restore:['h']", CALLS)
        self.assertEqual(len(self.ended), 1)
        self.assertTrue(any("cleanup error" in log for log in self.app.logs))


if __name__ == "__main__":
    unittest.main()
