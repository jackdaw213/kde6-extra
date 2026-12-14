"""Fake daemon and fake bus for the editor tests. No hardware, no real bus.

FakeDaemon answers the daemon methods from the Sofle fixture and keeps its own copy of the
keymap. It refuses bad values, as a real keyboard would. Every call is recorded in .calls.
FakeBus queues the calls. deliver() answers them in order, so a test controls when replies arrive.
"""

import copy
import json
from collections import deque
from typing import Any

from PySide6.QtCore import QObject, Signal

from zmkeditor.texts import ERROR_NAME, BusError

from .support import load_fixture


class DaemonFault(Exception):
    """A daemon error. The fake raises it; deliver() passes its BusError to the failure callback."""

    def __init__(self, name: str, message: str) -> None:
        super().__init__(message)
        self.error = BusError(name, message)


NOT_CONNECTED_TEXT = "NOT_CONNECTED: no keyboard is connected"
KEYBOARD_METHODS = frozenset(
    {
        "GetPhysicalLayouts",
        "GetKeymap",
        "GetBehaviors",
        "SetBinding",
        "AddLayer",
        "RemoveLayer",
        "MoveLayer",
        "RenameLayer",
        "SaveChanges",
        "DiscardChanges",
    }
)
NONE_BEHAVIOR = 23


class FakeDaemon:
    def __init__(self, *, connected: bool = True, available_layers: int | None = None) -> None:
        data = load_fixture()
        self.connected = connected
        self.down = False  # True: every call fails as if the daemon were not running
        self.layouts: dict[str, Any] = copy.deepcopy(data["physicalLayouts"])
        self.keymap: dict[str, Any] = copy.deepcopy(data["keymap"])
        self.behaviors: dict[str, Any] = copy.deepcopy(data["behaviors"])
        if available_layers is not None:
            self.keymap["availableLayers"] = available_layers
        self.unsaved = False
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self._next_layer_id = max(layer["id"] for layer in self.keymap["layers"]) + 1

    def state(self) -> dict[str, Any]:
        device = {"name": "Sofle", "address": "EA:C8:C7:1D:29:35", "locked": False} if self.connected else None
        return {
            "seq": 1,
            "connected": self.connected,
            "device": device,
            "battery": {"central": 80 if self.connected else None, "peripheral": None},
            "layer": None,
            "layers": [
                {"id": layer["id"], "index": i, "name": layer["name"]}
                for i, layer in enumerate(self.keymap["layers"])
            ],
            "unsaved": self.unsaved,
            "autoGame": {"enabled": True, "active": False, "gameLayer": "adjust"},
            "focus": None,
        }

    def handle(self, method: str, args: tuple[Any, ...]) -> str:
        """Answer one call. Raises DaemonFault for a daemon error."""
        self.calls.append((method, args))
        if self.down:
            raise DaemonFault("org.freedesktop.DBus.Error.ServiceUnknown", "no owner for org.kde.zmkmonitor")
        if method == "GetState":
            return json.dumps(self.state())
        if method in KEYBOARD_METHODS and not self.connected:
            raise DaemonFault(ERROR_NAME, NOT_CONNECTED_TEXT)
        if method == "GetPhysicalLayouts":
            return json.dumps(self.layouts)
        if method == "GetKeymap":
            return json.dumps(self.keymap)
        if method == "GetBehaviors":
            return json.dumps(self.behaviors)
        return json.dumps(self._write(method, [value for _, value in args]))

    def _write(self, method: str, values: list[Any]) -> dict[str, Any]:
        if method == "SetBinding":
            layer_id, key_pos, behavior_id, param1, param2 = values
            layer = self._layer_by_id(layer_id)
            if not 0 <= key_pos < len(layer["bindings"]):
                raise DaemonFault(ERROR_NAME, f"DEVICE_REFUSED: key position {key_pos} does not exist")
            if str(behavior_id) not in self.behaviors:
                raise DaemonFault(ERROR_NAME, f"DEVICE_REFUSED: behavior {behavior_id} does not exist")
            layer["bindings"][key_pos] = {"behaviorId": behavior_id, "param1": param1, "param2": param2}
            self.unsaved = True
            return {"ok": True}
        if method == "AddLayer":
            if self.keymap["availableLayers"] == 0:
                raise DaemonFault(ERROR_NAME, "DEVICE_REFUSED: no free layer")
            layer = {
                "id": self._next_layer_id,
                "name": f"layer {self._next_layer_id}",
                "bindings": [{"behaviorId": NONE_BEHAVIOR, "param1": 0, "param2": 0}] * 60,
            }
            self._next_layer_id += 1
            self.keymap["layers"].append(layer)
            self.keymap["availableLayers"] -= 1
            self.unsaved = True
            return {"index": len(self.keymap["layers"]) - 1, "layer": layer}
        if method == "RemoveLayer":
            (index,) = values
            del self.keymap["layers"][index]
            self.keymap["availableLayers"] += 1
            self.unsaved = True
            return {"ok": True}
        if method == "MoveLayer":
            start, dest = values
            layer = self.keymap["layers"].pop(start)
            self.keymap["layers"].insert(dest, layer)
            self.unsaved = True
            return {"ok": True}
        if method == "RenameLayer":
            layer_id, name = values
            if len(name) > self.keymap["maxLayerNameLength"]:
                raise DaemonFault(ERROR_NAME, "DEVICE_REFUSED: name too long")
            self._layer_by_id(layer_id)["name"] = name
            self.unsaved = True
            return {"ok": True}
        if method == "SaveChanges":
            self.unsaved = False
            return {"ok": True}
        if method == "DiscardChanges":
            self.unsaved = False
            return {"ok": True}
        raise AssertionError(f"the fake daemon has no method {method}")

    def _layer_by_id(self, layer_id: int) -> dict[str, Any]:
        for layer in self.keymap["layers"]:
            if layer["id"] == layer_id:
                return layer
        raise DaemonFault(ERROR_NAME, f"DEVICE_REFUSED: layer {layer_id} does not exist")

    def write_calls(self) -> list[tuple[str, tuple[Any, ...]]]:
        return [call for call in self.calls if call[0] not in ("GetState", "GetPhysicalLayouts", "GetKeymap", "GetBehaviors")]


class FakeBus(QObject):
    """Same API as DaemonBus: call(), close(), and the stateChanged and ownerChanged signals."""

    stateChanged = Signal(str)
    ownerChanged = Signal(bool)

    def __init__(self, daemon: FakeDaemon) -> None:
        super().__init__()
        self.daemon = daemon
        self.queue: deque[tuple[str, tuple[Any, ...], Any, Any]] = deque()
        self.closed = False

    def call(self, method: str, args: Any, reply: Any, failed: Any) -> None:
        self.queue.append((method, tuple(args), reply, failed))

    def deliver(self) -> int:
        """Answer every queued call in order, including calls that the answers queue. Returns the count."""
        count = 0
        while self.queue:
            method, args, reply, failed = self.queue.popleft()
            count += 1
            try:
                text = self.daemon.handle(method, args)
            except DaemonFault as fault:
                failed(fault.error)
            else:
                reply(text)
        return count

    def close(self) -> None:
        self.closed = True
