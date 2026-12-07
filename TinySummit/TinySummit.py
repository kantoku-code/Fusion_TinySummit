# Fusion360API Python addin
"""選択したボディを山に見立てて、小さな登山家が山頂を目指すアドインの入口。"""

from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Any

# Fusion はこのファイル自体をパッケージとして読み込むため、サブパッケージ (core/ 等) の
# import でこのモジュールの同名グローバルが上書きされる。adsk は必ず完全修飾名で参照する。
import adsk.core
import adsk.fusion

from . import config, fusion_io
from .expedition import Expedition
from .messages import tr

# Fusion に登録するコマンドの一意な ID。
_COMMAND_ID = "kantoku_TinySummit"
# コマンドボタンを配置する Fusion のアドイン用パネル ID。
_PANEL_ID = "SolidScriptsAddinsPanel"
# フレーム駆動用カスタムイベントの ID。
_FRAME_EVENT_ID = "kantoku_TinySummit_frame"
# 山にするボディを選択する入力の ID。
_BODY_ID = "tiny_summit_bodies"
# 出発点にするボディ (クリック位置から出発) を選択する入力の ID。
_START_ID = "tiny_summit_start"

# Fusion に登録したハンドラを保持し、GC による解除を防ぐ。
_handlers: list = []
# 実行中のコマンドごとのハンドラを保持し、終了時に解放する。
_sessions: list[dict] = []
# 登録済みのカスタムイベント ID。
_custom_event_ids: list[str] = []
# 実行中の登山。
_expedition: Expedition | None = None


def _report_error() -> None:
    """現在の例外を Fusion のメッセージボックスへ表示する。"""
    adsk.core.Application.get().userInterface.messageBox(
        tr("failed", details=traceback.format_exc()), tr("message_title")
    )


def _log_error() -> None:
    """現在の例外を Fusion のログへ出力する。"""
    adsk.core.Application.get().log(
        tr("frame_failed_log", details=traceback.format_exc())
    )


class _EventRegistry:
    """アプリ全体のイベントとハンドラの対応を保持し、まとめて解除する。"""

    def __init__(self) -> None:
        """登録リストを初期化する。"""
        self._items: list[tuple[Any, Any]] = []

    def connect(self, event: Any, handler: Any) -> Any:
        """イベントへハンドラを登録して保持する。"""
        event.add(handler)
        self._items.append((event, handler))
        _handlers.append(handler)
        return handler

    def disconnect_all(self) -> None:
        """登録した全ハンドラを逆順で解除する。"""
        while self._items:
            event, handler = self._items.pop()
            try:
                event.remove(handler)
            except Exception:
                pass


_app_events = _EventRegistry()


class _CreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args: Any) -> None:
        """コマンド作成時にダイアログとセッションを構築する。"""
        try:
            _on_command_created(args)
        except Exception:
            _report_error()


class _CommandHandler(adsk.core.CommandEventHandler):
    def __init__(self, callback: Any, session: dict | None = None) -> None:
        """コールバックと所属セッションを保持する。"""
        super().__init__()
        self._callback = callback
        self._session = session

    def notify(self, args: Any) -> None:
        """コマンドイベントをコールバックへ中継する。"""
        try:
            self._callback(args)
        except Exception:
            _report_error()


class _InputChangedHandler(adsk.core.InputChangedEventHandler):
    def __init__(self) -> None:
        """再入防止フラグを初期化する。"""
        super().__init__()
        self._updating = False

    def notify(self, args: Any) -> None:
        """選択ボディの重複を取り除く。"""
        if self._updating:
            return
        self._updating = True
        try:
            if args.input.id == _BODY_ID:
                body_input = args.inputs.itemById(_BODY_ID)
                unique = fusion_io.unique_bodies(body_input)
                if len(unique) != body_input.selectionCount:
                    body_input.clearSelection()
                    for body in unique:
                        body_input.addSelection(body)
        except Exception:
            _report_error()
        finally:
            self._updating = False


class _ValidateHandler(adsk.core.ValidateInputsEventHandler):
    def notify(self, args: Any) -> None:
        """ボディが 1 つ以上選ばれているときだけ OK を有効にする。"""
        try:
            args.areInputsValid = bool(
                fusion_io.unique_bodies(args.inputs.itemById(_BODY_ID))
            )
        except Exception:
            args.areInputsValid = False


class _PreSelectHandler(adsk.core.SelectionEventHandler):
    def notify(self, args: Any) -> None:
        """使えるソリッドボディだけを選択可能にする。"""
        try:
            if args.activeInput.id in (_BODY_ID, _START_ID):
                args.isSelectable = fusion_io.usable_body(args.selection.entity)
        except Exception:
            args.isSelectable = False


class _DocumentHandler(adsk.core.DocumentEventHandler):
    def __init__(self, callback: Any) -> None:
        """コールバックを保持する。"""
        super().__init__()
        self._callback = callback

    def notify(self, args: Any) -> None:
        """ドキュメントイベントをコールバックへ中継する。"""
        try:
            self._callback(args.document)
        except Exception:
            _log_error()


class _AppCommandHandler(adsk.core.ApplicationCommandEventHandler):
    def notify(self, args: Any) -> None:
        """他コマンドの開始を実行中の登山へ伝える。"""
        try:
            exp = _expedition
            if exp is not None and exp.active:
                exp.on_command_starting(args.commandId)
        except Exception:
            _log_error()


class _CustomHandler(adsk.core.CustomEventHandler):
    def __init__(self, callback: Any) -> None:
        """コールバックを保持する。"""
        super().__init__()
        self._callback = callback

    def notify(self, args: Any) -> None:
        """カスタムイベントをコールバックへ中継する。"""
        try:
            self._callback(args)
        except Exception:
            _log_error()


def _register_custom_event(event_id: str, callback: Any) -> None:
    """カスタムイベントを登録し、ハンドラを接続する。"""
    app = adsk.core.Application.get()
    try:
        app.unregisterCustomEvent(event_id)
    except Exception:
        pass
    event = app.registerCustomEvent(event_id)
    _app_events.connect(event, _CustomHandler(callback))
    _custom_event_ids.append(event_id)


def _on_command_created(args: Any) -> None:
    """ダイアログの入力とセッション用ハンドラを作る。"""
    command = args.command
    app = adsk.core.Application.get()
    if adsk.fusion.Design.cast(app.activeProduct) is None:
        app.userInterface.messageBox(tr("open_design"), tr("message_title"))
        return
    selection = command.commandInputs.addSelectionInput(
        _BODY_ID, tr("bodies_label"), tr("bodies_prompt")
    )
    selection.addSelectionFilter("SolidBodies")
    selection.setSelectionLimits(1, 0)
    start = command.commandInputs.addSelectionInput(
        _START_ID, tr("start_label"), tr("start_prompt")
    )
    start.addSelectionFilter("SolidBodies")
    start.setSelectionLimits(0, 1)
    command.okButtonText = tr("ok_button")

    session: dict = {"handlers": []}
    _sessions.append(session)
    for event, handler in (
        (command.preSelect, _PreSelectHandler()),
        (command.inputChanged, _InputChangedHandler()),
        (command.validateInputs, _ValidateHandler()),
        (command.execute, _CommandHandler(_on_execute)),
        (command.destroy, _CommandHandler(lambda _a: _on_destroy(session))),
    ):
        event.add(handler)
        session["handlers"].append(handler)


def _on_execute(args: Any) -> None:
    """選択したボディで登山を開始する。"""
    inputs = args.command.commandInputs
    bodies = fusion_io.unique_bodies(inputs.itemById(_BODY_ID))
    if not bodies:
        return
    start_point = None
    start_input = inputs.itemById(_START_ID)
    if start_input is not None and start_input.selectionCount > 0:
        sel = start_input.selection(0)
        body, p = sel.entity, sel.point
        start_point = (p.x, p.y, p.z)
        if fusion_io.usable_body(body) and not any(
            fusion_io.same_proxy(body, old) for old in bodies
        ):
            bodies.append(body)
    _start_expedition(bodies, start_point)


def _on_destroy(session: dict) -> None:
    """コマンド終了時に自分のセッションのハンドラだけを解放する。"""
    session["handlers"].clear()
    if session in _sessions:
        _sessions.remove(session)


def _start_expedition(bodies: list, start_point: Any = None) -> None:
    """実行中の登山を中断して、新しい登山を始める。"""
    global _expedition
    if _expedition is not None:
        _expedition.abort("rerun")
    _expedition = None
    exp = Expedition(
        adsk.core.Application.get(),
        bodies,
        config.DEFAULT_SETTINGS,
        _FRAME_EVENT_ID,
        _on_expedition_end,
        start_point=start_point,
    )
    _expedition = exp
    exp.start()


def _on_expedition_end(exp: Expedition) -> None:
    """登山の終了時に、自分自身ならグローバル参照を外す。"""
    global _expedition
    if _expedition is exp:
        _expedition = None


def _on_frame(args: Any) -> None:
    """フレームイベントを、run_id が一致する登山へ渡す。"""
    exp = _expedition
    if exp is not None and args.additionalInfo == exp.run_id:
        exp.on_frame(time.perf_counter())


def _on_document_activated(document: Any) -> None:
    """ドキュメント切替を実行中の登山へ伝える。"""
    exp = _expedition
    if exp is not None:
        exp.on_document_activated(document)


def _on_document_closing(document: Any) -> None:
    """ドキュメントを閉じる通知を実行中の登山へ伝える。"""
    exp = _expedition
    if exp is not None:
        exp.on_document_closing(document)


def run(context: dict) -> None:
    """TinySummit コマンドを Fusion のツールバーへ登録する。"""
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        if _handlers:
            return
        panel = ui.allToolbarPanels.itemById(_PANEL_ID)
        if panel is None:
            raise RuntimeError(tr("panel_missing"))
        control = panel.controls.itemById(_COMMAND_ID)
        if control is not None:
            control.deleteMe()
        command_def = ui.commandDefinitions.itemById(_COMMAND_ID)
        if command_def is not None:
            command_def.deleteMe()
        command_def = ui.commandDefinitions.addButtonDefinition(
            _COMMAND_ID,
            tr("button_name"),
            tr("button_tooltip"),
            str(Path(__file__).resolve().parent / "resources"),
        )
        _app_events.connect(command_def.commandCreated, _CreatedHandler())
        _register_custom_event(_FRAME_EVENT_ID, _on_frame)
        _app_events.connect(
            app.documentActivated, _DocumentHandler(_on_document_activated)
        )
        _app_events.connect(app.documentClosing, _DocumentHandler(_on_document_closing))
        _app_events.connect(ui.commandStarting, _AppCommandHandler())
        control = panel.controls.addCommand(command_def)
        control.isPromotedByDefault = True
        control.isPromoted = True
    except Exception:
        _report_error()
        stop(context)


def stop(context: dict) -> None:
    """登録したコマンド・イベント・実行中の登山を解放する。"""
    global _expedition
    try:
        app = adsk.core.Application.get()
        try:
            if _expedition is not None:
                _expedition.abort("stopped")
        except Exception:
            app.log(tr("cleanup_failed_log", details=traceback.format_exc()))
        _expedition = None
        for session in list(_sessions):
            session["handlers"].clear()
        _sessions.clear()
        _app_events.disconnect_all()
        for event_id in _custom_event_ids:
            try:
                app.unregisterCustomEvent(event_id)
            except Exception:
                pass
        _custom_event_ids.clear()
        ui = app.userInterface
        panel = ui.allToolbarPanels.itemById(_PANEL_ID)
        if panel is not None:
            control = panel.controls.itemById(_COMMAND_ID)
            if control is not None:
                control.deleteMe()
        command_def = ui.commandDefinitions.itemById(_COMMAND_ID)
        if command_def is not None:
            command_def.deleteMe()
    except Exception:
        try:
            _report_error()
        except Exception:
            pass
    finally:
        _handlers.clear()
