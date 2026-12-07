# Fusion360API Python module
"""Fusion を起動せずにアドインのライフサイクルを検証する。"""

from __future__ import annotations

import importlib
import sys
import types
import unittest
from collections.abc import Callable
from typing import Any
from unittest import mock

import _support

_support.install_fake_adsk()

try:
    importlib.import_module("TinySummit.expedition")
except Exception:  # expedition.py が未実装・未完成でもテストできるようにする
    _stub = types.ModuleType("TinySummit.expedition")
    _stub.Expedition = type("Expedition", (), {})  # type: ignore[attr-defined]
    sys.modules["TinySummit.expedition"] = _stub

addin = importlib.import_module("TinySummit.TinySummit")

from TinySummit import messages  # noqa: E402
from TinySummit.messages import tr  # noqa: E402


class _Event:
    """ハンドラーを保持する Fusion イベントの代役。"""

    def __init__(self) -> None:
        """ハンドラー一覧を初期化する。"""
        self.handlers: list = []

    def add(self, handler: Any) -> None:
        """ハンドラーを追加する。"""
        self.handlers.append(handler)

    def remove(self, handler: Any) -> None:
        """ハンドラーを取り除く。"""
        self.handlers.remove(handler)


class _Item:
    """所有者から削除できる UI 項目の代役。"""

    def __init__(self, owner: Any) -> None:
        """所有者を保持する。"""
        self.owner = owner
        self.deleted = False

    def deleteMe(self) -> None:
        """削除済みにして所有者の項目を外す。"""
        self.deleted = True
        self.owner.item = None


class _Control(_Item):
    """昇格フラグを持つコントロールの代役。"""

    isPromoted = False
    isPromotedByDefault = False


class _Controls:
    """項目を 1 つ持つ ToolbarControls の代役。"""

    def __init__(self) -> None:
        """項目を空にする。"""
        self.item = None

    def itemById(self, _id: str) -> Any:
        """現在の項目を返す。"""
        return self.item

    def addCommand(self, _definition: Any) -> _Control:
        """コントロールを作って保持し、返す。"""
        self.item = _Control(self)
        return self.item


class _Definitions:
    """項目を 1 つ持つ CommandDefinitions の代役。"""

    def __init__(self) -> None:
        """項目を空にする。"""
        self.item = None

    def itemById(self, _id: str) -> Any:
        """現在の項目を返す。"""
        return self.item

    def addButtonDefinition(
        self, _id: str, name: str, tooltip: str, resources: str
    ) -> _Item:
        """名前・ツールチップ・リソースを持つ定義を作って保持し、返す。"""
        self.item = _Item(self)
        self.item.name = name
        self.item.tooltip = tooltip
        self.item.resources = resources
        self.item.commandCreated = _Event()
        return self.item


class _SelectionInput:
    """フィルターと選択数の上下限を記録する SelectionCommandInput の代役。"""

    def __init__(self) -> None:
        """記録用の状態を初期化する。"""
        self.filters: list = []
        self.limits = None

    def addSelectionFilter(self, name: str) -> None:
        """選択フィルターを記録する。"""
        self.filters.append(name)

    def setSelectionLimits(self, *limits: int) -> None:
        """選択数の上下限を記録する。"""
        self.limits = limits


class _CommandInputs:
    """addSelectionInput の呼び出しを記録する CommandInputs の代役。"""

    def __init__(self) -> None:
        """呼び出し履歴と選択入力を用意する。"""
        self.calls: list = []
        self.selection = _SelectionInput()

    def addSelectionInput(self, *args: Any) -> _SelectionInput:
        """引数を記録して選択入力を返す。"""
        self.calls.append(args)
        return self.selection


def _command() -> types.SimpleNamespace:
    """各イベントを持つ Command の代役を返す。"""
    command = types.SimpleNamespace(commandInputs=_CommandInputs(), okButtonText="")
    for name in ("preSelect", "inputChanged", "validateInputs", "execute", "destroy"):
        setattr(command, name, _Event())
    return command


class _FakeExpedition:
    """Expedition の代役 (呼び出しを記録する)。"""

    instances: list = []

    def __init__(
        self,
        app: Any,
        bodies: Any,
        settings: Any,
        frame_event_id: str,
        on_end: Callable[[Any], None],
        start_point: Any = None,
        ignore_command: str = "",
    ) -> None:
        """引数を保持し、インスタンスを記録する。"""
        self.ignore_command = ignore_command
        self.start_point = start_point
        self.app = app
        self.bodies = bodies
        self.settings = settings
        self.frame_event_id = frame_event_id
        self.on_end = on_end
        self.run_id = f"run{len(_FakeExpedition.instances)}"
        self.active = True
        self.calls: list = []
        _FakeExpedition.instances.append(self)

    def start(self) -> None:
        """開始を記録する。"""
        self.calls.append(("start",))

    def on_frame(self, now: float) -> None:
        """フレーム通知を記録する。"""
        self.calls.append(("frame", now))

    def on_document_activated(self, document: Any) -> None:
        """ドキュメント有効化の通知を記録する。"""
        self.calls.append(("activated", document))

    def on_document_closing(self, document: Any) -> None:
        """ドキュメントを閉じる通知を記録する。"""
        self.calls.append(("closing", document))

    def on_command_starting(self, command_id: str) -> None:
        """コマンド開始の通知を記録する。"""
        self.calls.append(("command", command_id))

    def abort(self, reason: str) -> None:
        """中断を記録し、有効なら終了コールバックを呼ぶ。"""
        self.calls.append(("abort", reason))
        if self.active:
            self.active = False
            self.on_end(self)


class TinySummitLifecycleTest(unittest.TestCase):
    """アドインの run / stop とイベント登録・実行処理を検証する。"""

    def setUp(self) -> None:
        """各種の代役とパッチを準備する。"""
        self._language = messages.current_language()
        addin._handlers.clear()
        addin._sessions.clear()
        addin._custom_event_ids.clear()
        addin._expedition = None
        _FakeExpedition.instances.clear()
        self.controls = _Controls()
        self.definitions = _Definitions()
        self.registered: list = []
        self.unregistered: list = []
        self.custom_events: dict = {}
        panel = types.SimpleNamespace(controls=self.controls)
        self.ui = types.SimpleNamespace(
            allToolbarPanels=types.SimpleNamespace(itemById=lambda _id: panel),
            commandDefinitions=self.definitions,
            messageBox=mock.Mock(),
            commandStarting=_Event(),
        )
        self.app = types.SimpleNamespace(
            userInterface=self.ui,
            activeProduct=object(),
            documentActivated=_Event(),
            documentClosing=_Event(),
            log=mock.Mock(),
            registerCustomEvent=self._register,
            unregisterCustomEvent=self._unregister,
        )
        self.patches = [
            mock.patch.object(
                addin.adsk.core.Application, "get", return_value=self.app, create=True
            ),
            mock.patch.object(addin, "Expedition", _FakeExpedition),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        """パッチと登録状態を元に戻す。"""
        messages.set_language(self._language)
        for patch in reversed(self.patches):
            patch.stop()
        addin._handlers.clear()
        addin._sessions.clear()
        addin._custom_event_ids.clear()
        addin._expedition = None

    def _register(self, event_id: str) -> _Event:
        """登録されたカスタムイベントを記録して返す。"""
        self.registered.append(event_id)
        event = _Event()
        self.custom_events[event_id] = event
        return event

    def _unregister(self, event_id: str) -> bool:
        """登録解除を記録して True を返す。"""
        self.unregistered.append(event_id)
        return True

    def _app_events(self) -> list[_Event]:
        """アドインが購読するアプリのイベントを返す。"""
        return [
            self.app.documentActivated,
            self.app.documentClosing,
            self.ui.commandStarting,
            self.custom_events[addin._FRAME_EVENT_ID],
        ]

    def _create_command(self) -> types.SimpleNamespace:
        """commandCreated を通知し、作られた Command の代役を返す。"""
        command = _command()
        with mock.patch.object(
            addin.adsk.fusion.Design, "cast", return_value=object(), create=True
        ):
            self.definitions.item.commandCreated.handlers[0].notify(
                types.SimpleNamespace(command=command)
            )
        return command

    def test_run_is_idempotent_and_registers_everything(self) -> None:
        addin.run(None)
        definition = self.definitions.item
        self.assertEqual("TinySummit", definition.name)
        self.assertTrue(self.controls.item.isPromoted)
        self.assertEqual([addin._FRAME_EVENT_ID], self.registered)
        count = len(addin._handlers)
        self.assertEqual(5, count)
        addin.run(None)
        self.assertIs(definition, self.definitions.item)
        self.assertEqual(count, len(addin._handlers))
        self.assertEqual([addin._FRAME_EVENT_ID], self.registered)
        addin.stop(None)

    def test_stop_releases_everything_and_run_works_again(self) -> None:
        addin.run(None)
        definition = self.definitions.item
        control = self.controls.item
        events = self._app_events()
        addin.stop(None)
        self.assertTrue(control.deleted)
        self.assertTrue(definition.deleted)
        self.assertFalse(addin._handlers)
        self.assertEqual(addin._FRAME_EVENT_ID, self.unregistered[-1])
        for event in events:
            self.assertFalse(event.handlers)
        self.assertFalse(definition.commandCreated.handlers)
        addin.run(None)
        self.assertIsNot(definition, self.definitions.item)
        self.assertEqual(5, len(addin._handlers))
        addin.stop(None)

    def test_start_expedition_passes_own_command_id(self) -> None:
        addin.run(None)
        addin._start_expedition([object()])
        exp = _FakeExpedition.instances[0]
        self.assertEqual(exp.ignore_command, addin._COMMAND_ID)

    def test_stop_aborts_active_expedition(self) -> None:
        addin.run(None)
        addin._start_expedition([object()])
        exp = _FakeExpedition.instances[0]
        addin.stop(None)
        self.assertIn(("abort", "stopped"), exp.calls)
        self.assertIsNone(addin._expedition)

    def test_dialog_inputs_and_open_design_check(self) -> None:
        addin.run(None)
        command = self._create_command()
        self.assertEqual(
            (
                addin._BODY_ID,
                tr("bodies_label"),
                tr("bodies_prompt"),
            ),
            command.commandInputs.calls[0],
        )
        selection = command.commandInputs.selection
        self.assertEqual(["SolidBodies"], selection.filters)
        self.assertEqual((1, 0), selection.limits)
        self.assertEqual(1, len(command.commandInputs.calls))
        self.assertEqual(tr("ok_button"), command.okButtonText)
        self.assertEqual(1, len(addin._sessions))
        self.assertEqual(5, len(addin._sessions[0]["handlers"]))
        # デザインが無いときはメッセージのみでセッションを作らない。
        with mock.patch.object(
            addin.adsk.fusion.Design, "cast", return_value=None, create=True
        ):
            addin._CreatedHandler().notify(types.SimpleNamespace(command=_command()))
        self.assertEqual(1, len(addin._sessions))
        self.ui.messageBox.assert_called_once()
        addin.stop(None)

    def test_destroy_releases_only_its_session(self) -> None:
        addin.run(None)
        persistent = list(addin._handlers)
        first_command = self._create_command()
        second_command = self._create_command()
        first, second = addin._sessions
        first_command.destroy.handlers[0].notify(None)
        self.assertEqual([second], addin._sessions)
        self.assertFalse(first["handlers"])
        self.assertTrue(second["handlers"])
        self.assertEqual(persistent, addin._handlers)
        self.assertIsNotNone(self.controls.item)
        second_command.destroy.handlers[0].notify(None)
        self.assertFalse(addin._sessions)
        addin.stop(None)

    def test_execute_starts_expedition_and_aborts_previous(self) -> None:
        addin.run(None)
        bodies = [object(), object()]
        command = self._create_command()
        args = types.SimpleNamespace(
            command=types.SimpleNamespace(
                commandInputs=types.SimpleNamespace(
                    itemById=lambda i: "input" if i == addin._BODY_ID else None
                )
            )
        )
        with mock.patch.object(addin.fusion_io, "unique_bodies", return_value=bodies):
            command.execute.handlers[0].notify(args)
            first = _FakeExpedition.instances[0]
            self.assertEqual(bodies, first.bodies)
            self.assertIsNone(first.start_point)
            self.assertEqual(addin._FRAME_EVENT_ID, first.frame_event_id)
            self.assertEqual([("start",)], first.calls)
            command.execute.handlers[0].notify(args)
        second = _FakeExpedition.instances[1]
        self.assertEqual([("start",), ("abort", "rerun")], first.calls)
        self.assertEqual([("start",)], second.calls)
        self.assertIs(second, addin._expedition)
        second.abort("done")
        self.assertIsNone(addin._expedition)
        addin.stop(None)

    def _execute_with_selection(self, selections: list[Any]) -> _FakeExpedition:
        """選択を与えて実行ハンドラーを呼び、作られた Expedition の代役を返す。"""
        body_input = types.SimpleNamespace(
            selectionCount=len(selections), selection=lambda i: selections[i]
        )
        args = types.SimpleNamespace(
            command=types.SimpleNamespace(
                commandInputs=types.SimpleNamespace(itemById=lambda _i: body_input)
            )
        )
        with mock.patch.object(
            addin.fusion_io, "unique_bodies", return_value=[object()]
        ):
            addin._on_execute(args)
        return _FakeExpedition.instances[-1]

    @staticmethod
    def _picked(x: float, y: float, z: float, containment: int) -> Any:
        """pointContainment の結果を固定した選択の代役を返す。"""
        return types.SimpleNamespace(
            point=types.SimpleNamespace(x=x, y=y, z=z),
            entity=types.SimpleNamespace(pointContainment=lambda _p: containment),
        )

    def _execute_with_enum(self, selections: list[Any]) -> _FakeExpedition:
        """PointContainment の定数を差し替えて実行ハンドラーを呼ぶ。"""
        enum = types.SimpleNamespace(PointOnPointContainment=0)
        with mock.patch.object(
            addin.fusion_io.fusion, "PointContainment", enum, create=True
        ):
            return self._execute_with_selection(selections)

    def test_execute_start_point_is_first_selection_point(self) -> None:
        addin.run(None)
        first = self._picked(1.0, 2.0, 3.0, 0)
        second = self._picked(9.0, 9.0, 9.0, 0)
        exp = self._execute_with_enum([first, second])
        self.assertEqual((1.0, 2.0, 3.0), exp.start_point)
        addin.stop(None)

    def test_execute_start_point_none_when_off_surface(self) -> None:
        addin.run(None)
        exp = self._execute_with_enum([self._picked(1.0, 2.0, 3.0, 1)])
        self.assertIsNone(exp.start_point)
        addin.stop(None)

    def test_execute_start_point_none_when_point_unusable(self) -> None:
        addin.run(None)
        exp = self._execute_with_enum([types.SimpleNamespace(point=None)])
        self.assertIsNone(exp.start_point)

        class _Broken:
            """point の参照で例外を送出する選択の代役。"""

            @property
            def point(self) -> Any:
                """参照すると RuntimeError を送出する。"""
                raise RuntimeError("no point")

        exp = self._execute_with_selection([_Broken()])
        self.assertIsNone(exp.start_point)
        addin.stop(None)

    def test_frame_filters_run_id(self) -> None:
        addin.run(None)
        addin._start_expedition([object()])
        exp = addin._expedition
        handler = self.custom_events[addin._FRAME_EVENT_ID].handlers[0]
        handler.notify(types.SimpleNamespace(additionalInfo="other"))
        self.assertEqual([("start",)], exp.calls)
        handler.notify(types.SimpleNamespace(additionalInfo=exp.run_id))
        self.assertEqual("frame", exp.calls[-1][0])
        addin.stop(None)

    def test_frame_without_expedition_is_ignored(self) -> None:
        addin.run(None)
        handler = self.custom_events[addin._FRAME_EVENT_ID].handlers[0]
        handler.notify(types.SimpleNamespace(additionalInfo="x"))
        self.app.log.assert_not_called()
        addin.stop(None)

    def test_document_and_command_events_forwarded(self) -> None:
        addin.run(None)
        document = object()
        activated = self.app.documentActivated.handlers[0]
        closing = self.app.documentClosing.handlers[0]
        starting = self.ui.commandStarting.handlers[0]
        # 登山が無いときは何も起きない。
        activated.notify(types.SimpleNamespace(document=document))
        closing.notify(types.SimpleNamespace(document=document))
        starting.notify(types.SimpleNamespace(commandId="Foo"))
        self.app.log.assert_not_called()
        addin._start_expedition([object()])
        exp = addin._expedition
        activated.notify(types.SimpleNamespace(document=document))
        closing.notify(types.SimpleNamespace(document=document))
        starting.notify(types.SimpleNamespace(commandId="Foo"))
        self.assertEqual(
            [
                ("start",),
                ("activated", document),
                ("closing", document),
                ("command", "Foo"),
            ],
            exp.calls,
        )
        addin.stop(None)

    def test_run_failure_stops_and_reports(self) -> None:
        self.app.registerCustomEvent = mock.Mock(side_effect=RuntimeError("boom"))
        addin.run(None)
        self.ui.messageBox.assert_called_once()
        self.assertIn("boom", self.ui.messageBox.call_args.args[0])
        self.assertFalse(addin._handlers)
        self.assertFalse(addin._custom_event_ids)
        self.assertIsNone(self.controls.item)
        self.assertIsNone(self.definitions.item)

    def test_handler_errors_are_reported(self) -> None:
        addin.run(None)
        addin._start_expedition([object()])
        addin._expedition.on_frame = mock.Mock(side_effect=RuntimeError("bad"))
        handler = self.custom_events[addin._FRAME_EVENT_ID].handlers[0]
        handler.notify(types.SimpleNamespace(additionalInfo=addin._expedition.run_id))
        self.app.log.assert_called_once()
        self.assertIn("bad", self.app.log.call_args.args[0])
        self.ui.messageBox.assert_not_called()
        addin.stop(None)


class SubpackageShadowTest(unittest.TestCase):
    """入口がサブパッケージ名のグローバルを参照しないことを検証する。"""

    def test_entry_does_not_use_subpackage_names(self) -> None:
        """入口がサブパッケージと同名のグローバル (core 等) を参照しないことを確認する。"""
        import ast
        from pathlib import Path

        addin_dir = Path(addin.__file__).resolve().parent
        subpackages = {p.parent.name for p in addin_dir.glob("*/__init__.py")}
        tree = ast.parse((addin_dir / "TinySummit.py").read_text(encoding="utf-8"))
        used = {
            n.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        }
        self.assertTrue(subpackages)
        self.assertEqual(used & subpackages, set())


if __name__ == "__main__":
    unittest.main()
