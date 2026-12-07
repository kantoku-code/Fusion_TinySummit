# Fusion360API Python module
"""登山 1 回分のライフサイクル (準備・経路探索・アニメーション・後始末) を管理する。"""

from __future__ import annotations

import random
import time
import traceback
import uuid
from collections.abc import Callable
from typing import Any

import adsk.fusion as fusion

from . import config
from .animation.camera_math import FollowCamState
from .animation.hooks import Hooks
from .animation.events import pick_events, place_events
from .animation.schedule import build_schedule, move_speed
from .animation.state_machine import (
    SUMMIT_SHOW,
    ClimbStateMachine,
    WaveStateMachine,
)
from .config import Settings
from .core.frame import to_internal, world_m16
from .core.route import (
    MountainMesh,
    RoutePlan,
    WaveSpot,
    plan_route,
    wave_spot,
)
from .core.vec import Vec, v_add, v_scale
from .fusion_io import hide_other_bodies, is_y_up, mesh_job, restore_bodies
from .graphics.camera import CameraRig
from .graphics.primitives import (
    add_marker,
    clear_old_groups,
    draw_trail,
    new_group,
)
from .graphics.scene import Scene
from .messages import tr
from .runtime import BackgroundJob, FrameTicker

# 拡張点: セットアップ完了時に Expedition を渡して呼ばれる関数のリスト。
EXTENSIONS: list[Callable[[Expedition], None]] = []


def _plan_or_wave(
    mesh: MountainMesh,
    eye: Vec,
    size_ratio: float,
    tick: Callable[[], None],
    start_point: Vec | None,
) -> RoutePlan | WaveSpot | None:
    """経路を探し、無ければ手を振る地点を返す (バックグラウンドスレッドで動く)。"""
    plan = plan_route(mesh, eye, size_ratio, tick, start_point)
    if plan is not None:
        return plan
    tick()
    return wave_spot(mesh, eye, size_ratio, start_point)


class Expedition:
    """1 回の登山を状態遷移 (idle→prepare→plan→animate→closed) で進める。"""

    def __init__(
        self,
        app: Any,
        bodies: list,
        settings: Settings,
        frame_event_id: str,
        on_end: Callable[[Expedition], None],
        start_point: Vec | None = None,
        ignore_command: str = "",
    ) -> None:
        """アプリ・対象ボディ・設定・終了コールバックを保持し idle 状態で初期化する。"""
        self.app = app
        self.ui = app.userInterface
        self.bodies = list(bodies)
        self.settings = settings
        self.frame_event_id = frame_event_id
        self.on_end = on_end
        self.start_point = start_point
        self.ignore_command = ignore_command
        self.run_id: str = uuid.uuid4().hex
        self.hooks = Hooks(on_error=self._log_cleanup)
        self.stage = "idle"
        self.doc: Any = None
        self.t_start = 0.0
        self.t_cap0 = 0.0
        self.cap = 0.0
        self.ticker: FrameTicker | None = None
        self.job: BackgroundJob | None = None
        self.root: Any = None
        self.group: Any = None
        self.hidden: list = []
        self.mesh: MountainMesh | None = None
        self.plan: RoutePlan | None = None
        self.rig: CameraRig | None = None
        self.scene: Scene | None = None
        self.sm: ClimbStateMachine | WaveStateMachine | None = None
        self.wave = False
        self._eye: Vec = (0.0, 0.0, 0.0)
        self.y_up = False
        self._start_internal: Vec | None = None
        self.t_mesh = 0.0
        self.t_plan0 = 0.0
        self.t_anim0 = 0.0
        self._gen: Any = None
        self._t_prepare0 = 0.0
        self._first_frame = True
        self._in_frame = False
        self.events: list = []

    # ------------------------------------------------------------------
    # 公開 API
    # ------------------------------------------------------------------

    @property
    def active(self) -> bool:
        """終了していなければ True を返す。"""
        return self.stage not in ("idle", "closed")

    def start(self) -> None:
        """ティッカーを開始して準備段階へ入る。"""
        self.doc = self.app.activeDocument
        self.t_start = time.perf_counter()
        self.ticker = FrameTicker(
            lambda: self.app.fireCustomEvent(self.frame_event_id, self.run_id),
            1.0 / config.FPS,
        )
        self.stage = "prepare"
        self.ticker.start()
        self._show_busy()

    def on_frame(self, now: float) -> None:
        """フレームイベントごとに 1 ステップ進める。例外は握りつぶさず後始末する。"""
        if self.stage in ("idle", "closed") or self._in_frame:
            return
        self._in_frame = True
        try:
            self._step(now)
        except Exception:
            details = traceback.format_exc()
            self._close("error")
            self._message(tr("failed", details=details))
        finally:
            self._in_frame = False
            if self.ticker is not None:
                self.ticker.frame_done()

    def on_document_activated(self, document: Any) -> None:
        """別のドキュメントがアクティブになったら中断する。"""
        if self.stage == "closed":
            return
        if not (document == self.doc):
            self.abort("document")

    def on_document_closing(self, document: Any) -> None:
        """対象ドキュメントが閉じられるなら中断する。"""
        if self.stage == "closed":
            return
        if document == self.doc:
            self.abort("closing")

    def on_command_starting(self, command_id: str) -> None:
        """猶予後に選択以外のコマンドが始まったら中断する。"""
        if self.stage in ("idle", "closed"):
            return
        if time.perf_counter() - self.t_start <= config.GRACE_S:
            return
        if command_id in ("SelectCommand", ""):
            return
        if self.ignore_command and command_id == self.ignore_command:
            return
        self.abort("command")

    def abort(self, reason: str) -> None:
        """登山を中断して後始末する。繰り返し呼んでも安全。"""
        self._close(reason)

    # ------------------------------------------------------------------
    # フレーム処理
    # ------------------------------------------------------------------

    def _step(self, now: float) -> None:
        """1 フレーム分の処理 (初回処理・中断判定・段階別処理) を行う。"""
        if self._first_frame:
            self._first_frame = False
            try:
                self.ui.activeSelections.clear()
            except Exception:
                pass
        reason = self._interrupt_reason(now)
        if reason:
            self.abort(reason)
            return
        if self.stage == "prepare":
            self._prepare()
        elif self.stage == "plan":
            self._plan()
        elif self.stage == "animate":
            self._animate(now)

    def _interrupt_reason(self, now: float) -> str | None:
        """中断理由を返す。各チェックは独立で、例外は無視する。"""
        try:
            if self.stage == "animate" and now - self.t_cap0 > self.cap:
                return "timeout"
        except Exception:
            pass
        try:
            if (
                now - self.t_start > config.GRACE_S
                and not self._in_own_command()
                and self.ui.activeSelections.count > 0
            ):
                return "selection"
        except Exception:
            pass
        try:
            if not (self.app.activeDocument == self.doc):
                return "document"
        except Exception:
            pass
        try:
            if any(not b.isValid for b in self.bodies):
                return "invalid"
            if self.group is not None and not self.group.isValid:
                return "invalid"
        except Exception:
            pass
        return None

    def _in_own_command(self) -> bool:
        """自コマンド (ignore_command) の実行中なら True を返す。取得失敗時は False。"""
        if not self.ignore_command:
            return False
        try:
            return self.ui.activeCommand == self.ignore_command
        except Exception:
            return False

    def _prepare(self) -> None:
        """時間予算の範囲でメッシュ化ジェネレータを進める。"""
        if self._gen is None:
            self._t_prepare0 = time.perf_counter()
            design = fusion.Design.cast(self.app.activeProduct)
            self.root = design.rootComponent
            clear_old_groups(self.root)
            if self.settings.hide_other_bodies:
                self.hidden = hide_other_bodies(self.root, self.bodies)
            self.y_up = is_y_up(self.app)
            self._gen = mesh_job(self.bodies, self.settings, self.y_up)
        t_end = time.perf_counter() + config.PREPARE_BUDGET_S
        while time.perf_counter() < t_end:
            try:
                next(self._gen)
            except StopIteration as stop:
                self.t_mesh = time.perf_counter() - self._t_prepare0
                self._on_mesh(stop.value)
                return

    def _on_mesh(self, mesh: MountainMesh | None) -> None:
        """メッシュ結果を受けて経路探索ジョブを開始する。"""
        if mesh is None:
            self._stop_ticker()
            self._message(tr("mesh_failed"))
            self._close("mesh_failed")
            return
        n_tris = len(mesh.tris)
        if n_tris > config.MAX_TRIS:
            # 粗くし直しても上限を超えた場合は、ログだけ出して続行する
            self._log_cleanup_text(
                tr("too_many_tris_log", n_tris=n_tris, max_tris=config.MAX_TRIS)
            )
        self.mesh = mesh
        cam_eye = self.app.activeViewport.camera.eye  # 読み取りのみ
        eye = to_internal((cam_eye.x, cam_eye.y, cam_eye.z), self.y_up)
        self._eye = eye
        size_ratio = self.settings.size_ratio
        start_point = (
            to_internal(self.start_point, self.y_up)
            if self.start_point is not None
            else None
        )
        self._start_internal = start_point
        self.job = BackgroundJob(
            lambda tick: _plan_or_wave(mesh, eye, size_ratio, tick, start_point),
            name="TinySummitPlan",
        )
        self.stage = "plan"
        self.t_plan0 = time.perf_counter()
        self.job.start()

    def _plan(self) -> None:
        """経路探索ジョブの完了を待ち、結果に応じて次へ進む。"""
        job = self.job
        if job is None:
            return
        if not job.done:
            if time.perf_counter() - self.t_plan0 > config.PLAN_TIMEOUT_S:
                self._plan_timeout()
            return
        if job.error:
            self._close("error")
            self._message(tr("failed", details=job.error))
        elif job.cancelled:
            self._close("cancelled")
        elif isinstance(job.result, WaveSpot):
            self._setup_wave(job.result)
        elif job.result is None:
            self._stop_ticker()
            self._message(tr("no_route"))
            self._close("no_route")
        else:
            self._setup(job.result)

    def _plan_timeout(self) -> None:
        """経路探索が上限時間を超えたとき、ジョブを中断して手を振る演出へ切り替える。"""
        if self.job is not None:
            self.job.cancel()
        spot = wave_spot(self.mesh, self._eye, self.settings.size_ratio, self._start_internal)
        if isinstance(spot, WaveSpot):
            self._setup_wave(spot)
        else:
            self._stop_ticker()
            self._message(tr("no_route"))
            self._close("no_route")

    def _show_busy(self) -> None:
        """進捗バーに待機表示を出す。失敗しても無視する。"""
        try:
            self.ui.progressBar.showBusy(tr("planning"))
        except Exception:
            pass

    def _hide_busy(self) -> None:
        """進捗バーを隠す。失敗しても無視する。"""
        try:
            self.ui.progressBar.hide()
        except Exception:
            pass

    def _setup_wave(self, spot: WaveSpot) -> None:
        """経路が無いとき、手を振るだけのアニメーション段階へ入る (カメラは触らない)。"""
        self.wave = True
        self.cap = config.T_SPAWN + config.T_WAVE + 8.0
        self.t_cap0 = time.perf_counter()
        self.group = new_group(self.root, world_m16(self.y_up))
        self.scene = Scene(self.group, spot.H, self.settings)
        self.sm = WaveStateMachine(spot.pos, spot.normal, spot.H, self._eye, self.hooks)
        self.t_anim0 = time.perf_counter()
        self._hide_busy()
        self.stage = "animate"

    def _setup(self, plan: RoutePlan) -> None:
        """描画物・カメラ・状態機械を作ってアニメーション段階へ入る。"""
        s = self.settings
        self.plan = plan
        speed = config.WALK_SPEED_H * plan.H
        v = move_speed(plan.track.length, plan.sections, s.duration, speed)
        picks = pick_events(
            plan.track, plan.sections, plan.H, v, random.Random(), s.debug
        )
        schedule = build_schedule(
            plan.track.length,
            plan.sections,
            s.duration,
            speed=speed,
            events=picks,
        )
        grid = getattr(plan, "occluder", None)
        self.events = place_events(
            plan.track,
            schedule,
            plan.H,
            grid.first_hit if grid is not None else None,
            v,
        )
        sched_total = schedule[-1][2] if schedule else 0.0
        # 周回は最大 2 周分
        self.cap = (
            sched_total
            + config.T_SPAWN
            + config.T_READY
            + config.T_ARRIVAL
            + max(SUMMIT_SHOW, 2.0 * config.ORBIT_SEC)
            + 8.0
        )
        self.t_cap0 = time.perf_counter()
        self.group = new_group(self.root, world_m16(self.y_up))
        if s.show_trail:
            lift = 0.02 * plan.H
            draw_trail(
                self.group,
                [v_add(p, v_scale(n, lift)) for p, n in zip(plan.pts, plan.pn)],
                config.COLORS["trail"],
            )
        if s.debug:
            self._draw_debug_markers(plan)
        if s.follow_camera:
            self.rig = CameraRig(self.app, self.y_up)
        cam_state = None
        if self.rig is not None:
            grid = getattr(plan, "occluder", None)
            ray_hit = grid.first_hit if grid is not None else None
            cam_state = FollowCamState(plan.H, *self.rig.start_pose(), ray_hit)
        self.scene = Scene(self.group, plan.H, s)
        self.scene.set_title(tr("summit_title"))
        self.sm = ClimbStateMachine(
            plan.track,
            plan.sections,
            schedule,
            plan.H,
            plan.snap,
            cam_state,
            self.hooks,
            events=self.events,
        )
        self._run_extensions()
        self.t_anim0 = time.perf_counter()
        self._hide_busy()
        self.stage = "animate"

    def _draw_debug_markers(self, plan: RoutePlan) -> None:
        """デバッグ用に start / summit マーカーを描く。"""
        half = plan.H / 4.0
        for idx, key in ((plan.start, "start"), (plan.summit, "summit")):
            pos = v_add(plan.verts[idx], v_scale(plan.normals[idx], half))
            add_marker(self.group, pos, plan.H / 2.0, config.COLORS[key])

    def _run_extensions(self) -> None:
        """登録済みの拡張を呼ぶ。失敗しても登山は続ける。"""
        for ext in list(EXTENSIONS):
            try:
                ext(self)
            except Exception:
                self._log_cleanup(traceback.format_exc())

    def _animate(self, now: float) -> None:
        """状態機械を 1 フレーム進めて描画する。"""
        sm, scene, rig = self.sm, self.scene, self.rig
        if sm is None or scene is None:
            return
        if rig is not None:
            sm.camera_enabled = sm.camera_enabled and rig.enabled
        out = sm.update(now)
        if not sm.finished:
            scene.apply(out)
            if rig is not None:
                rig.apply(out.camera)
            self.app.activeViewport.refresh()
        if sm.finished:
            self._complete()

    def _complete(self) -> None:
        """サマリーを表示して終了処理へ進む。"""
        self._stop_ticker()
        try:
            self.app.activeViewport.refresh()
        except Exception:
            pass
        if self.wave:
            self._message(tr("no_route"))
        else:
            self._message(self._summary_text())
        self._close("done")

    def _mountain_name(self) -> str:
        """山の名前 (「A 山」、複数ボディなら「A 山 ほか n つ」)。"""
        names = [b.name for b in self.bodies]
        return (
            tr("mountain", name=names[0])
            if len(names) == 1
            else tr("mountain_multi", name=names[0], others=len(names) - 1)
        )

    def _summary_text(self) -> str:
        """登頂サマリーの文字列を組み立てる。"""
        plan, sm, scene = self.plan, self.sm, self.scene
        assert plan is not None and sm is not None and scene is not None
        text = tr(
            "summary",
            name=self._mountain_name(),
            elevation=plan.elevation * 10,
            distance=plan.track.length * 10,
            seconds=sm.climb_time,
        )
        if self.settings.debug:
            st = plan.stats
            t_anim = time.perf_counter() - self.t_anim0
            text += tr(
                "summary_debug",
                n_verts=st.get("n_verts", 0),
                n_tris=st.get("n_tris", 0),
                max_e=float(st.get("max_e", 0.0)) * 10,  # type: ignore[arg-type]
                mean_e=float(st.get("mean_e", 0.0)) * 10,  # type: ignore[arg-type]
                n_pts=len(plan.pts),
                n_raw=st.get("n_raw", 0),
                t_astar=float(st.get("t_astar", 0.0)),  # type: ignore[arg-type]
                t_mesh=self.t_mesh,
                branch=st.get("branch", ""),
                stitched=st.get("stitched", 0),
                fps=sm.frames / max(t_anim, 1e-6),
                cloth_refits=scene.cloth_refits,
                rope_sections=len(plan.sections),
                rope_length=sum(b - a for a, b, *_ in plan.sections) * 10,
                rope_refits=scene.rope_fallbacks + sm.rope_errors,
                events=", ".join(e.kind for e in self.events) or "-",
            )
        return text

    # ------------------------------------------------------------------
    # 後始末
    # ------------------------------------------------------------------

    def _close(self, reason: str) -> None:
        """後始末を順に行う。冪等で、例外は送出しない。"""
        if self.stage == "closed":
            return
        self.stage = "closed"
        self._hide_busy()
        self._safe(self._stop_ticker)
        self._safe(lambda: self._stop_job(reason))
        self._safe(self._delete_group)
        self._safe(lambda: restore_bodies(self.hidden))
        if self.rig is not None and reason != "closing":
            self._safe(self.rig.restore)
        self._safe(lambda: self.app.activeViewport.refresh())
        self._safe(lambda: self.hooks.publish("end", reason=reason))
        if self.settings.debug and reason != "done":
            self._log_cleanup_text(tr("stopped_debug", reason=reason))
        self._safe(lambda: self.on_end(self))

    def _stop_ticker(self) -> None:
        """ティッカーを止める。"""
        if self.ticker is not None:
            self.ticker.stop()

    def _stop_job(self, reason: str) -> None:
        """経路探索ジョブを中断して終了を待つ。"""
        if self.job is not None:
            self.job.cancel()
            self.job.join(2.0 if reason == "stopped" else 0.5)

    def _delete_group(self) -> None:
        """描画グループを削除する。"""
        if self.group is not None and self.group.isValid:
            self.group.deleteMe()

    def _safe(self, fn: Callable[[], object]) -> None:
        """後始末の 1 ステップを実行し、失敗はログに残す。"""
        try:
            fn()
        except Exception:
            self._log_cleanup(traceback.format_exc())

    def _log_cleanup(self, details: str) -> None:
        """後始末の失敗をログへ出す。"""
        self._log_cleanup_text(tr("cleanup_failed_log", details=details))

    def _log_cleanup_text(self, text: str) -> None:
        """ログへ 1 行出す。失敗しても無視する。"""
        try:
            self.app.log(text)
        except Exception:
            pass

    def _message(self, text: str) -> None:
        """メッセージボックスを表示する。失敗しても無視する。"""
        try:
            self.ui.messageBox(text, tr("message_title"))
        except Exception:
            pass
