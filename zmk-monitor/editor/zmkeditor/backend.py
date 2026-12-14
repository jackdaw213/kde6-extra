"""EditorBackend: the editor state and the daemon calls. QML uses it as the object "backend".

Every daemon call is asynchronous. A reply or an error changes the properties and emits a
signal. Writes go only through the daemon methods (SetBinding, AddLayer, ...). After a write
the backend reads the keymap again, so the view always shows what the daemon holds.

The bus is any object with call(), close(), and the signals stateChanged(str) and
ownerChanged(bool). DaemonBus (dbus_bus.py) is the real one. Tests use a fake.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from . import backup, binding, geometry, hid_picker, labels, layers, model
from .binding import Draft
from .texts import (
    DAEMON_MISSING,
    ERROR,
    LOADING,
    NOT_CONNECTED,
    READY,
    BusError,
    Problem,
    classify,
    daemon_missing_text,
    not_connected_text,
    status_title,
)

if TYPE_CHECKING:
    from .dbus_bus import DaemonBus

UNREADY_TEXT = "The keyboard data is not loaded. Press Reload."


class EditorBackend(QObject):
    stateChanged = Signal()  # status, statusTitle, statusText, errorText, connected, unsaved, busy, canWrite
    layersChanged = Signal()  # layers, currentLayer, availableLayers, canAddLayer, maxLayerNameLength
    keysChanged = Signal()  # keyLabels, keyCount, behaviorChoices
    draftChanged = Signal()  # selectedKey, draft
    operationDone = Signal(str, bool, str)  # operation name, ok, message

    def __init__(self, bus: "DaemonBus", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._bus = bus
        self._generation = 0
        self._status = LOADING
        self._status_text = ""
        self._error = ""
        self._connected = False
        self._unsaved = False
        self._busy = False
        self._device_name = ""
        self._device_address = ""
        self._locked: bool | None = None
        self._layouts_raw: dict[str, Any] = {}
        self._keymap_raw: dict[str, Any] = {}
        self._behaviors_raw: dict[str, Any] = {}
        self._layouts: model.PhysicalLayouts | None = None
        self._keymap: model.Keymap | None = None
        self._behaviors: dict[int, model.Behavior] = {}
        self._behavior_choices: list[dict[str, Any]] = []
        self._key_labels: list[dict[str, str]] = []
        self._layer_index = 0
        self._selected = -1
        self._draft: Draft | None = None
        self._pending: dict[str, Any] = {}
        self._failures: list[BusError] = []
        self._remaining = 0
        bus.stateChanged.connect(self._on_state_changed)
        bus.ownerChanged.connect(self._on_owner_changed)

    # --- properties --------------------------------------------------------

    @Property(str, notify=stateChanged)
    def status(self) -> str:
        return self._status

    @Property(str, notify=stateChanged)
    def statusTitle(self) -> str:
        return status_title(self._status)

    @Property(str, notify=stateChanged)
    def statusText(self) -> str:
        return self._status_text

    @Property(str, notify=stateChanged)
    def errorText(self) -> str:
        return self._error

    @Property(str, notify=stateChanged)
    def deviceName(self) -> str:
        return self._device_name

    @Property(bool, notify=stateChanged)
    def connected(self) -> bool:
        return self._connected

    @Property(bool, notify=stateChanged)
    def unsaved(self) -> bool:
        return self._unsaved

    @Property(bool, notify=stateChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=stateChanged)
    def canWrite(self) -> bool:
        return self._can_write()

    @Property(list, notify=layersChanged)
    def layers(self) -> list[dict[str, Any]]:
        if self._keymap is None:
            return []
        return [{"id": layer.id, "index": i, "name": layer.name} for i, layer in enumerate(self._keymap.layers)]

    @Property(int, notify=layersChanged)
    def currentLayer(self) -> int:
        return self._layer_index

    @Property(int, notify=layersChanged)
    def availableLayers(self) -> int:
        return self._keymap.available_layers if self._keymap is not None else 0

    @Property(int, notify=layersChanged)
    def maxLayerNameLength(self) -> int:
        return self._keymap.max_layer_name_length if self._keymap is not None else 0

    @Property(bool, notify=layersChanged)
    def canAddLayer(self) -> bool:
        return self._can_write() and self.availableLayers > 0

    @Property(list, notify=keysChanged)
    def keyLabels(self) -> list[dict[str, str]]:
        return self._key_labels

    @Property(int, notify=keysChanged)
    def keyCount(self) -> int:
        layout = self._layouts.active() if self._layouts is not None else None
        return len(layout.keys) if layout is not None else 0

    @Property(list, notify=keysChanged)
    def behaviorChoices(self) -> list[dict[str, Any]]:
        return self._behavior_choices

    @Property(int, notify=draftChanged)
    def selectedKey(self) -> int:
        return self._selected

    @Property(dict, notify=draftChanged)
    def draft(self) -> dict[str, Any]:
        return self._draft_view()

    @Property(list, constant=True)
    def hidModifiers(self) -> list[dict[str, Any]]:
        return [{"name": name, "bit": bit} for name, bit in hid_picker.MODIFIERS]

    # --- reads -------------------------------------------------------------

    @Slot()
    def reload(self) -> None:
        """Read the state, the layouts, the keymap and the behaviors. Replies for an older call are ignored."""
        self._generation += 1
        generation = self._generation
        self._failures = []
        self._pending = {}
        self._remaining = 4
        self._error = ""
        self._set_status(LOADING, "Reading the keyboard data.")
        calls = (
            ("state", "GetState"),
            ("layouts", "GetPhysicalLayouts"),
            ("keymap", "GetKeymap"),
            ("behaviors", "GetBehaviors"),
        )
        for key, method in calls:
            self._bus.call(
                method,
                (),
                lambda text, k=key: self._loaded(generation, k, text, None),
                lambda err, k=key: self._loaded(generation, k, None, err),
            )

    def _loaded(self, generation: int, key: str, text: str | None, error: BusError | None) -> None:
        if generation != self._generation:
            return
        if error is not None:
            self._failures.append(error)
        else:
            self._pending[key] = text
        self._remaining -= 1
        if self._remaining == 0:
            self._finish_reload()

    def _finish_reload(self) -> None:
        if self._failures:
            problems = [classify(error) for error in self._failures]
            self._apply_problem(_worst(problems), as_status=True)
            return
        try:
            state = _object(self._pending["state"])
            layouts_raw = _object(self._pending["layouts"])
            keymap_raw = _object(self._pending["keymap"])
            behaviors_raw = _object(self._pending["behaviors"])
            layouts = model.parse_layouts(layouts_raw)
            keymap = model.parse_keymap(keymap_raw)
            behaviors = model.parse_behaviors(behaviors_raw)
        except (KeyError, TypeError, ValueError) as exc:
            self._set_status(ERROR, f"The daemon sent data that the editor does not understand: {exc}")
            return
        self._apply_state(state)
        self._layouts_raw, self._layouts = layouts_raw, layouts
        self._keymap_raw, self._keymap = keymap_raw, keymap
        self._behaviors_raw, self._behaviors = behaviors_raw, behaviors
        self._behavior_choices = sorted(
            ({"id": b.id, "name": b.display_name} for b in behaviors.values()),
            key=lambda choice: choice["name"].casefold(),
        )
        self._layer_index = min(self._layer_index, max(len(keymap.layers) - 1, 0))
        self._selected = -1
        self._draft = None
        self._render_keys()
        # The status goes last: its signal tells listeners to read the new data.
        if self._connected:
            self._status, self._status_text = READY, ""
        else:
            self._status, self._status_text = NOT_CONNECTED, not_connected_text()
        self.layersChanged.emit()
        self.keysChanged.emit()
        self.draftChanged.emit()
        self.stateChanged.emit()

    def _refresh_keymap(self, done: Callable[[], None]) -> None:
        generation = self._generation

        def reply(text: str) -> None:
            if generation != self._generation:
                return
            try:
                raw = _object(text)
                keymap = model.parse_keymap(raw)
            except (KeyError, TypeError, ValueError) as exc:
                self._set_status(ERROR, f"The daemon sent data that the editor does not understand: {exc}")
                done()
                return
            self._keymap_raw, self._keymap = raw, keymap
            self._layer_index = min(self._layer_index, max(len(keymap.layers) - 1, 0))
            self._render_keys()
            self._refresh_draft()
            self.layersChanged.emit()
            self.keysChanged.emit()
            self.draftChanged.emit()
            done()

        def failed(error: BusError) -> None:
            if generation == self._generation:
                self._apply_problem(classify(error), as_status=False)
            done()

        self._bus.call("GetKeymap", (), reply, failed)

    # --- signals from the daemon -------------------------------------------

    def _on_state_changed(self, text: str) -> None:
        try:
            state = _object(text)
        except ValueError:
            return
        self._apply_state(state)
        if self._status in (DAEMON_MISSING, ERROR):
            # The daemon sends a signal, so it answers now. A read that ran too early may have failed.
            self.reload()
        elif self._status == READY and not self._connected:
            self._set_status(NOT_CONNECTED, not_connected_text())
        elif self._status == NOT_CONNECTED and self._connected:
            self.reload()
        elif self._status == READY and self._layers_differ(state):
            self._refresh_keymap(lambda: None)
        self.stateChanged.emit()

    def _on_owner_changed(self, has_owner: bool) -> None:
        if has_owner:
            self.reload()
        else:
            self._generation += 1
            self._apply_problem(Problem(DAEMON_MISSING, daemon_missing_text()), as_status=True)

    def _layers_differ(self, state: Mapping[str, Any]) -> bool:
        if self._keymap is None:
            return False
        listed = [(item.get("id"), item.get("name")) for item in state.get("layers", [])]
        return listed != [(layer.id, layer.name) for layer in self._keymap.layers]

    def _apply_state(self, state: Mapping[str, Any]) -> None:
        self._connected = bool(state.get("connected"))
        device = state.get("device") or {}
        self._device_name = str(device.get("name") or "")
        self._device_address = str(device.get("address") or "")
        locked = device.get("locked")
        self._locked = None if locked is None else bool(locked)
        self._unsaved = bool(state.get("unsaved"))

    # --- selection and draft -----------------------------------------------

    @Slot(int)
    def selectLayer(self, index: int) -> None:
        if self._keymap is None or not 0 <= index < len(self._keymap.layers) or index == self._layer_index:
            return
        self._layer_index = index
        self._selected = -1
        self._draft = None
        self._render_keys()
        self.layersChanged.emit()
        self.keysChanged.emit()
        self.draftChanged.emit()

    @Slot(int)
    def selectKey(self, index: int) -> None:
        layer = self._current_layer()
        if layer is None or not 0 <= index < len(layer.bindings):
            self.clearSelection()
            return
        self._selected = index
        self._draft = binding.draft_from_binding(index, layer.bindings[index])
        self.draftChanged.emit()

    @Slot()
    def clearSelection(self) -> None:
        self._selected = -1
        self._draft = None
        self.draftChanged.emit()

    @Slot(int)
    def setDraftBehavior(self, behavior_id: int) -> None:
        behavior = self._behaviors.get(behavior_id)
        if self._draft is None or behavior is None or self._keymap is None:
            return
        self._draft = binding.change_behavior(self._draft.key_index, behavior, self._keymap.layers)
        self.draftChanged.emit()

    @Slot(int, int)
    def setDraftParam(self, slot: int, value: int) -> None:
        if self._draft is None or self._keymap is None:
            return
        layers_list = self._keymap.layers
        if slot == 1:
            behavior = self._behaviors.get(self._draft.behavior_id)
            if behavior is None:
                self._draft = replace(self._draft, param1=value)
            else:
                self._draft = binding.change_param1(self._draft, behavior, value, layers_list)
        else:
            self._draft = binding.change_param2(self._draft, value)
        self.draftChanged.emit()

    @Slot(int, int, int)
    def setDraftHid(self, slot: int, usage: int, modifiers: int) -> None:
        if self._draft is None:
            return
        self._draft = binding.change_hid(self._draft, slot, usage, modifiers)
        self.draftChanged.emit()

    @Slot(str, int, int, result=list)
    def hidItems(self, query: str, keyboard_max: int, consumer_max: int) -> list[dict[str, Any]]:
        return [
            {"value": usage.value, "name": usage.name, "label": usage.label}
            for usage in hid_picker.search(query, keyboard_max, consumer_max)
        ]

    @Slot(float, float, result=dict)
    def boardGeometry(self, width: float, height: float) -> dict[str, Any]:
        layout = self._layouts.active() if self._layouts is not None else None
        keys = layout.keys if layout is not None else ()
        board = geometry.fit(keys, width, height)
        return {
            "width": board.width,
            "height": board.height,
            "keys": [
                {
                    "index": key.index,
                    "x": key.x,
                    "y": key.y,
                    "width": key.width,
                    "height": key.height,
                    "angle": key.angle,
                    "originX": key.origin_x,
                    "originY": key.origin_y,
                }
                for key in board.keys
            ],
        }

    @Slot(str, result=str)
    def layerNameError(self, name: str) -> str:
        if self._keymap is None:
            return UNREADY_TEXT
        return layers.name_error(name, self._keymap.max_layer_name_length) or ""

    # --- writes ------------------------------------------------------------

    @Slot()
    def applyBinding(self) -> None:
        if self._draft is None or self._keymap is None:
            self._set_error("Select a key first.")
            return
        behavior = self._behaviors.get(self._draft.behavior_id)
        problems = binding.errors(behavior, self._draft, self._keymap.layers)
        if problems:
            self._set_error(" ".join(problems))
            return
        layer = self._keymap.layers[self._layer_index]
        draft = self._draft
        self._write(
            "apply",
            "SetBinding",
            (
                ("u", layer.id),
                ("i", draft.key_index),
                ("i", draft.behavior_id),
                ("u", draft.param1),
                ("u", draft.param2),
            ),
            unsaved=True,
            refresh=True,
        )

    @Slot()
    def addLayer(self) -> None:
        def select_new(value: dict[str, Any]) -> None:
            if "index" in value:
                self._layer_index = int(value["index"])

        self._write("add layer", "AddLayer", (), unsaved=True, refresh=True, on_value=select_new)

    @Slot(int)
    def removeLayer(self, index: int) -> None:
        if self._keymap is None or not 0 <= index < len(self._keymap.layers):
            return
        remaining = len(self._keymap.layers) - 1

        def keep_selection(_: dict[str, Any]) -> None:
            self._layer_index = layers.index_after_remove(self._layer_index, index, remaining)

        self._write(
            "remove layer", "RemoveLayer", (("u", index),), unsaved=True, refresh=True, on_value=keep_selection
        )

    @Slot(int, int)
    def moveLayer(self, start: int, dest: int) -> None:
        if self._keymap is None or not (0 <= start < len(self._keymap.layers) and 0 <= dest < len(self._keymap.layers)):
            return

        def follow(_: dict[str, Any]) -> None:
            self._layer_index = layers.index_after_move(self._layer_index, start, dest)

        self._write(
            "move layer", "MoveLayer", (("u", start), ("u", dest)), unsaved=True, refresh=True, on_value=follow
        )

    @Slot(int, str)
    def renameLayer(self, index: int, name: str) -> None:
        if self._keymap is None or not 0 <= index < len(self._keymap.layers):
            return
        problem = layers.name_error(name, self._keymap.max_layer_name_length)
        if problem is not None:
            self._set_error(problem)
            return
        layer = self._keymap.layers[index]
        self._write(
            "rename layer",
            "RenameLayer",
            (("u", layer.id), ("s", name.strip())),
            unsaved=True,
            refresh=True,
        )

    @Slot()
    def saveChanges(self) -> None:
        self._write("save", "SaveChanges", (), unsaved=False, refresh=False)

    @Slot()
    def discardChanges(self) -> None:
        self._write("discard", "DiscardChanges", (), unsaved=False, refresh=True)

    @Slot(str)
    def writeBackup(self, location: str) -> None:
        """Write the loaded data to a JSON file. location is a file URL or a local path."""
        if self._status != READY:
            self.operationDone.emit("backup", False, UNREADY_TEXT)
            return
        path = QUrl(location).toLocalFile() if location.startswith("file:") else location
        document = backup.document(
            timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            device_name=self._device_name or None,
            device_address=self._device_address or None,
            locked=self._locked,
            unsaved=self._unsaved,
            physical_layouts=self._layouts_raw,
            keymap=self._keymap_raw,
            behaviors=self._behaviors_raw,
        )
        try:
            backup.write(path, document)
        except OSError as exc:
            self.operationDone.emit("backup", False, f"The file could not be written: {exc}")
            return
        self.operationDone.emit("backup", True, f"Saved {path}")

    def _write(
        self,
        operation: str,
        method: str,
        args: tuple[tuple[str, Any], ...],
        *,
        unsaved: bool,
        refresh: bool,
        on_value: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        """Send one write. One write runs at a time. After a reply the keymap is read again if refresh is set."""
        if self._busy:
            self._set_error("Wait for the last change to finish.")
            return
        if self._status != READY:
            self._set_error(self._status_text or UNREADY_TEXT)
            return
        self._busy = True
        self._error = ""
        self.stateChanged.emit()

        def reply(text: str) -> None:
            try:
                value = _object(text)
            except ValueError:
                value = {}
            if on_value is not None:
                on_value(value)
            self._unsaved = unsaved

            def finish() -> None:
                self._busy = False
                self.stateChanged.emit()
                self.layersChanged.emit()
                self.operationDone.emit(operation, True, "")

            if refresh:
                self._refresh_keymap(finish)
            else:
                finish()

        def failed(error: BusError) -> None:
            problem = classify(error)
            self._busy = False
            self._apply_problem(problem, as_status=False)
            self.stateChanged.emit()
            self.operationDone.emit(operation, False, problem.text)

        self._bus.call(method, args, reply, failed)

    # --- helpers -----------------------------------------------------------

    def _can_write(self) -> bool:
        return self._status == READY and self._connected and not self._busy

    def _current_layer(self) -> model.Layer | None:
        if self._keymap is None or not self._keymap.layers:
            return None
        return self._keymap.layers[self._layer_index]

    def _render_keys(self) -> None:
        layer = self._current_layer()
        if layer is None or self._keymap is None:
            self._key_labels = []
            return
        self._key_labels = [
            {"text": view.text, "tooltip": view.tooltip}
            for view in (labels.render(b, self._behaviors, self._keymap.layers) for b in layer.bindings)
        ]

    def _refresh_draft(self) -> None:
        layer = self._current_layer()
        if self._selected < 0 or layer is None or self._selected >= len(layer.bindings):
            self._selected = -1
            self._draft = None
            return
        self._draft = binding.draft_from_binding(self._selected, layer.bindings[self._selected])

    def _draft_view(self) -> dict[str, Any]:
        if self._draft is None or self._keymap is None:
            return {
                "active": False,
                "keyIndex": -1,
                "behaviorId": -1,
                "behaviorIndex": -1,
                "controls": [],
                "errors": [],
                "valid": False,
            }
        draft = self._draft
        behavior = self._behaviors.get(draft.behavior_id)
        first, second = binding.controls(behavior, draft, self._keymap.layers)
        problems = binding.errors(behavior, draft, self._keymap.layers)
        behavior_index = next(
            (i for i, choice in enumerate(self._behavior_choices) if choice["id"] == draft.behavior_id), -1
        )
        return {
            "active": True,
            "keyIndex": draft.key_index,
            "behaviorId": draft.behavior_id,
            "behaviorIndex": behavior_index,
            "controls": [_control_view(control) for control in (first, second)],
            "errors": list(problems),
            "valid": not problems,
        }

    def _set_status(self, status: str, text: str) -> None:
        self._status = status
        self._status_text = text
        self.stateChanged.emit()

    def _set_error(self, text: str) -> None:
        self._error = text
        self.stateChanged.emit()

    def _apply_problem(self, problem: Problem, *, as_status: bool) -> None:
        """Show a problem as the status (the whole editor) or as the error line (one action)."""
        if problem.status in (DAEMON_MISSING, NOT_CONNECTED):
            self._connected = False
        if as_status or problem.status in (DAEMON_MISSING, NOT_CONNECTED):
            self._set_status(problem.status, problem.text)
        else:
            self._error = problem.text
        self.stateChanged.emit()


def _control_view(control: binding.Control) -> dict[str, Any]:
    usage, modifiers = hid_picker.split_value(control.value)
    is_hid = control.kind == model.HID_USAGE
    return {
        "slot": control.slot,
        "kind": control.kind,
        "label": control.label,
        "value": control.value,
        "text": control.text,
        "options": [{"value": option.value, "name": option.name} for option in control.options],
        "index": control.index,
        "minimum": control.minimum,
        "maximum": control.maximum,
        "keyboardMax": control.keyboard_max,
        "consumerMax": control.consumer_max,
        "hidBase": usage if is_hid else 0,
        "hidMods": modifiers if is_hid else 0,
    }


def _worst(problems: list[Problem]) -> Problem:
    """The problem that the user must see first: daemon missing, then not connected, then the rest."""
    for status in (DAEMON_MISSING, NOT_CONNECTED):
        for problem in problems:
            if problem.status == status:
                return problem
    return problems[0]


def _object(text: str) -> dict[str, Any]:
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value
