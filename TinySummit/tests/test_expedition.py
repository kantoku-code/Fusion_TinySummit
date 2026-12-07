# Fusion360API Python module
"""Expedition (fake adsk) のライフサイクルテスト。"""

from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from unittest import mock

import _support

_support.install_fake_adsk()

from TinySummit import config, expedition  # noqa: E402
from TinySummit.core.route import MountainMesh, WaveSpot  # noqa: E402
from TinySummit import messages  # noqa: E402
from TinySummit.messages import tr  # noqa: E402

CALLS: list[str] = []


class _Entity:
    def __init__(self, name: str = "Body1") -> None:
        self.name = name
        self.isValid = True


class _Group(_Entity):
    def deleteMe(self) -> None:
        CALLS.append("group.deleteMe")
        self.isValid = False


class _Ticker:
    def __init__(self, fire, interval) -> None:
        self.fire = fire
        self.interval = interval
        self.frame_done_count = 0

    def start(self) -> None:
        CALLS.append("ticker.start")

    def stop(self, timeout: float = 1.0) -> None:
        CALLS.append("ticker.stop")

    def frame_done(self) -> None:
        self.frame_done_count += 1


class _Job:
    """開始時に同期実行する BackgroundJob の代役。"""

    def __init__(self, fn, name: str = "") -> None:
        self.fn = fn
        self.done = False
        self.result = None
        self.error = None
        self.cancelled = False

    def start(self) -> None:
        try:
            self.result = self.fn(lambda: None)
        except Exception as e:
            self.error = repr(e)
        self.done = True

    def cancel(self) -> None:
        CALLS.append("job.cancel")

    def join(self, timeout: float) -> bool:
        return self.done


class _Camera:
    eye = SimpleNamespace(x=1.0, y=2.0, z=3.0)


class _Viewport:
    camera = _Camera()

    def refresh(self) -> None:
        pass


class _UI:
    def __init__(self) -> None:
        self.boxes: list[tuple] = []
        self.activeSelections = SimpleNamespace(
            count=0, clear=lambda: CALLS.append("sel.clear")
        )

    def messageBox(self, *args) -> None:
        CALLS.append("messageBox")
        self.boxes.append(args)


class _App:
    def __init__(self) -> None:
        self.activeDocument = object()
        self.activeViewport = _Viewport()
        self.activeProduct = object()
        self.userInterface = _UI()
        self.logs: list[str] = []
        self.fired: list[tuple] = []

    def log(self, text: str) -> None:
        self.logs.append(text)

    def fireCustomEvent(self, event_id, info) -> bool:
        self.fired.append((event_id, info))
        return True


class _Rig:
    instances: list = []

    def __init__(self, app) -> None:
        self.enabled = True
        self.restored = 0
        self.applied: list = []
        _Rig.instances.append(self)

    def start_pose(self):
        return (0.0, 0.0, 1.0), (0.0, 0.0, 0.0)

    def apply(self, frame) -> None:
        self.applied.append(frame)

    def restore(self) -> None:
        self.restored += 1
        CALLS.append("rig.restore")


class _Scene:
    rope_fallbacks = 1
    cloth_refits = 2

    def __init__(self, group, H, settings) -> None:
        self.applied: list = []
        self.title = ""

    def set_title(self, text: str) -> None:
        self.title = text

    def apply(self, out) -> None:
        self.applied.append(out)


class _SM:
    """3 フレーム目で完了する状態機械の代役。"""

    instances: list = []

    def __init__(
        self, track, sections, schedule, H, snap, cam, hooks, events=None
    ) -> None:
        self.hooks = hooks
        self.events = events
        _SM.instances.append(self)
        self.finished = False
        self.frames = 0
        self.climb_time = 4.2
        self.rope_errors = 1
        self.camera_enabled = True

    def update(self, now: float):
        self.frames += 1
        if self.frames >= 3:
            self.finished = True
        return SimpleNamespace(camera=None)


class _WaveSM:
    """3 フレーム目で完了する WaveStateMachine の代役。"""

    instances: list = []

    def __init__(self, pos, normal, H, eye, hooks=None) -> None:
        self.args = (pos, normal, H, eye)
        self.finished = False
        self.frames = 0
        self.camera_enabled = False
        _WaveSM.instances.append(self)

    def update(self, now: float):
        self.frames += 1
        if self.frames >= 3:
            self.finished = True
        return SimpleNamespace(camera=None)


def _plan() -> SimpleNamespace:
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
    return MountainMesh(verts=[(0.0, 0.0, 0.0)], tris=[], owner=[0], diag=1.0)


class ExpeditionTest(unittest.TestCase):
    def setUp(self) -> None:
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

        def mk_ticker(fire, interval):
            t = _Ticker(fire, interval)
            self.tickers.append(t)
            return t

        def mesh_job(bodies, settings):
            yield
            yield
            return self.mesh_result

        def plan_route(mesh, eye, size_ratio, tick, start_point=None):
            self.plan_args = (mesh, eye, size_ratio)
            self.plan_start = start_point
            if isinstance(self.plan_result, Exception):
                raise self.plan_result
            return self.plan_result

        def mk_schedule(*a, **k):
            self.schedule_args = a
            self.schedule_kwargs = k
            return [("walk", 0.0, 1.0, 0.0, 1.0, -1)]

        def mk_move_speed(*a, **k):
            self.move_args = (a, k)
            return 1.5

        def mk_pick(*a, **k):
            self.pick_calls.append((a, k))
            return [("snow", 1.0)]

        def mk_place(*a, **k):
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
            "new_group": lambda root: self.group,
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

    def make(self, start_point=None, **kw) -> expedition.Expedition:
        settings = config.Settings(**{"debug": False, **kw})
        exp = expedition.Expedition(
            self.app,
            self.bodies,
            settings,
            "evt",
            self.ended.append,
            start_point=start_point,
        )
        exp.start()
        return exp

    def run_until_animate(self, exp) -> None:
        for i in range(5):
            exp.on_frame(exp.t_start + 1.0 + i)
            if exp.stage == "animate":
                return
        self.fail(f"stage={exp.stage}")

    def box_texts(self) -> list[str]:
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

        def bad(e) -> None:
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
