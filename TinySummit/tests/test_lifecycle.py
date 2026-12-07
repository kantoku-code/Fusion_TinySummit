# Fusion360API Python module
"""Fusion を起動せずにアドインのライフサイクルを検証する。"""

from __future__ import annotations

import importlib
import sys
import types
import unittest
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


class _Event:
    def __init__(self) -> None:
        self.handlers: list = []

    def add(self, handler) -> None:
        self.handlers.append(handler)

    def remove(self, handler) -> None:
        self.handlers.remove(handler)


class _Item:
    def __init__(self, owner) -> None:
        self.owner = owner
        self.deleted = False

    def deleteMe(self) -> None:
        self.deleted = True
        self.owner.item = None


class _Control(_Item):
    isPromoted = False
    isPromotedByDefault = False


class _Controls:
    def __init__(self) -> None:
        self.item = None

    def itemById(self, _id):
        return self.item

    def addCommand(self, _definition):
        self.item = _Control(self)
        return self.item


class _Definitions:
    def __init__(self) -> None:
        self.item = None

    def itemById(self, _id):
        return self.item

    def addButtonDefinition(self, _id, name, tooltip, resources):
        self.item = _Item(self)
        self.item.name = name
        self.item.tooltip = tooltip
        self.item.resources = resources
        self.item.commandCreated = _Event()
        return self.item


class _SelectionInput:
    def __init__(self) -> None:
        self.filters: list = []
        self.limits = None

    def addSelectionFilter(self, name) -> None:
        self.filters.append(name)

    def setSelectionLimits(self, *limits) -> None:
        self.limits = limits


class _CommandInputs:
    def __init__(self) -> None:
        self.calls: list = []
        self.selection = _SelectionInput()
        self.start = _SelectionInput()

    def addSelectionInput(self, *args):
        self.calls.append(args)
        return self.selection if len(self.calls) == 1 else self.start


def _command():
    command = types.SimpleNamespace(commandInputs=_CommandInputs(), okButtonText="")
    for name in ("preSelect", "inputChanged", "validateInputs", "execute", "destroy"):
        setattr(command, name, _Event())
    return command


class _FakeExpedition:
    instances: list = []

    def __init__(
        self, app, bodies, settings, frame_event_id, on_end, start_point=None
    ) -> None:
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
        self.calls.append(("start",))

    def on_frame(self, now) -> None:
        self.calls.append(("frame", now))

    def on_document_activated(self, document) -> None:
        self.calls.append(("activated", document))

    def on_document_closing(self, document) -> None:
        self.calls.append(("closing", document))

    def on_command_starting(self, command_id) -> None:
        self.calls.append(("command", command_id))

    def abort(self, reason) -> None:
        self.calls.append(("abort", reason))
        if self.active:
            self.active = False
            self.on_end(self)


class TinySummitLifecycleTest(unittest.TestCase):
    def setUp(self) -> None:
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
        for patch in reversed(self.patches):
            patch.stop()
        addin._handlers.clear()
        addin._sessions.clear()
        addin._custom_event_ids.clear()
        addin._expedition = None

    def _register(self, event_id):
        self.registered.append(event_id)
        event = _Event()
        self.custom_events[event_id] = event
        return event

    def _unregister(self, event_id):
        self.unregistered.append(event_id)
        return True

    def _app_events(self):
        return [
            self.app.documentActivated,
            self.app.documentClosing,
            self.ui.commandStarting,
            self.custom_events[addin._FRAME_EVENT_ID],
        ]

    def _create_command(self):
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
            (addin._BODY_ID, "山", "山にするソリッドボディを選択 (複数可)"),
            command.commandInputs.calls[0],
        )
        selection = command.commandInputs.selection
        self.assertEqual(["SolidBodies"], selection.filters)
        self.assertEqual((1, 0), selection.limits)
        self.assertEqual(
            (
                addin._START_ID,
                "出発点",
                "出発するボディをクリック (クリック位置から出発・省略可)",
            ),
            command.commandInputs.calls[1],
        )
        self.assertEqual(["SolidBodies"], command.commandInputs.start.filters)
        self.assertEqual((0, 1), command.commandInputs.start.limits)
        self.assertEqual("登山開始", command.okButtonText)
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

    def _execute_with_start(self, start_body, mountain):
        point = types.SimpleNamespace(x=1.0, y=2.0, z=3.0)
        sel = types.SimpleNamespace(entity=start_body, point=point)
        start_input = types.SimpleNamespace(selectionCount=1, selection=lambda i: sel)
        inputs = types.SimpleNamespace(
            itemById=lambda i: "input" if i == addin._BODY_ID else start_input
        )
        args = types.SimpleNamespace(
            command=types.SimpleNamespace(commandInputs=inputs)
        )
        with (
            mock.patch.object(addin.fusion_io, "unique_bodies", return_value=mountain),
            mock.patch.object(addin.fusion_io, "usable_body", return_value=True),
            mock.patch.object(
                addin.fusion_io, "same_proxy", side_effect=lambda x, y: x is y
            ),
        ):
            addin._on_execute(args)
        return _FakeExpedition.instances[-1]

    def test_execute_with_start_appends_body_at_end(self) -> None:
        addin.run(None)
        a, start = object(), object()
        exp = self._execute_with_start(start, [a])
        self.assertEqual([a, start], exp.bodies)
        self.assertEqual((1.0, 2.0, 3.0), exp.start_point)
        addin.stop(None)

    def test_execute_with_start_already_in_bodies_not_duplicated(self) -> None:
        addin.run(None)
        a = object()
        exp = self._execute_with_start(a, [a])
        self.assertEqual([a], exp.bodies)
        self.assertEqual((1.0, 2.0, 3.0), exp.start_point)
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
