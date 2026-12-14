"""State board: the state JSON, its seq counter and the WaitState long-poll waiters.

No D-Bus here. service.py forwards replies and signals. state_body() builds the JSON body.

Rules:
- update() bumps seq only when the body changes.
- wait(seq) replies at once when the current seq > seq.
- otherwise the caller waits for the next change, or for wait_timeout seconds.
  After the timeout the reply carries the unchanged state.
- every waiter is answered exactly once.
"""

import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import config
from .games import Focus
from .hostlink import HostState
from .messages import Layer, LockState
from .policy import Inputs
from .session import DeviceManager, KeyboardLink
from .studio import Scheduler

log = logging.getLogger(__name__)

WAIT_TIMEOUT = 20.0


@dataclass(eq=False)
class _Waiter:
    reply: Callable[[str], None]
    cancel: Callable[[], None] | None = None


class StateBoard:
    def __init__(
        self,
        scheduler: Scheduler,
        *,
        on_change: Callable[[str], None],
        wait_timeout: float = WAIT_TIMEOUT,
    ) -> None:
        self._scheduler = scheduler
        self._on_change = on_change
        self._timeout = wait_timeout
        self._seq = 0
        self._body: dict[str, Any] = {}
        self._waiters: list[_Waiter] = []

    @property
    def seq(self) -> int:
        return self._seq

    def current_text(self) -> str:
        return json.dumps({"seq": self._seq, **self._body})

    def update(self, body: Mapping[str, Any]) -> bool:
        """Store a new body. Returns True when it differs from the old one."""
        new_body = dict(body)
        if self._seq and new_body == self._body:
            return False
        self._body = new_body
        self._seq += 1
        text = self.current_text()
        waiters, self._waiters = self._waiters, []
        for waiter in waiters:
            if waiter.cancel is not None:
                waiter.cancel()
            _reply(waiter.reply, text)
        self._on_change(text)
        return True

    def wait(self, seq: int, reply: Callable[[str], None]) -> None:
        if self._seq > seq:
            _reply(reply, self.current_text())
            return
        waiter = _Waiter(reply)
        waiter.cancel = self._scheduler.call_later(self._timeout, lambda: self._expire(waiter))
        self._waiters.append(waiter)

    def _expire(self, waiter: _Waiter) -> None:
        if any(item is waiter for item in self._waiters):
            self._waiters = [item for item in self._waiters if item is not waiter]
            _reply(waiter.reply, self.current_text())


def _reply(reply: Callable[[str], None], text: str) -> None:
    try:
        reply(text)
    except Exception:
        log.exception("WaitState reply failed")


def known_layers(devices: DeviceManager) -> list[Layer]:
    """Layers of the keymap cache of the active connection. Empty until the keymap is read."""
    session = devices.session
    keymap = session.known_keymap() if session is not None else None
    return keymap.layers if keymap is not None else []


def state_body(devices: DeviceManager, settings: config.Settings, focus: Focus | None = None) -> dict[str, Any]:
    """The state JSON without seq. StateBoard adds the seq.

    With a hostlink feed, battery and layer come from it. Without one (old firmware),
    the central battery comes from BlueZ Battery1, the peripheral battery is null and layer is null.
    """
    session = devices.session
    link = devices.active_link
    feed = devices.hostlink_feed()
    layers = known_layers(devices)
    device = None
    if session is not None:
        device = {
            "name": session.device_name,
            "address": session.address,
            "locked": _locked(session.lock_state),
        }
    game_layer = config.effective_game_layer(settings, layers)
    return {
        "connected": link is not None,
        "device": device,
        "battery": _battery(link, feed),
        "layer": _layer(feed, layers),
        "layers": [layer_entry(index, layer) for index, layer in enumerate(layers)],
        "bluetooth": _bluetooth(feed),
        "output": _output(feed),
        "unsaved": session.unsaved if session is not None else False,
        "autoGame": {
            "available": devices.hostlink_up,
            "enabled": settings.auto_game_enabled,
            "active": feed is not None and game_layer is not None and game_layer in feed.active_ids,
            "gameLayer": game_layer,
        },
        "focus": focus_entry(focus),
    }


def auto_game_inputs(devices: DeviceManager, settings: config.Settings, focus: Focus | None) -> Inputs:
    """The inputs of the auto game layer policy, from the same data as state_body."""
    feed = devices.hostlink_feed()
    return Inputs(
        focus_game=focus is not None and focus.game.is_game,
        enabled=settings.auto_game_enabled,
        game_layer=config.effective_game_layer(settings, known_layers(devices)),
        connected=devices.active_link is not None,
        hostlink=devices.hostlink_up,
        active_ids=feed.active_ids if feed is not None else None,
    )


def focus_entry(focus: Focus | None) -> dict[str, Any] | None:
    if focus is None:
        return None
    return {
        "class": focus.resource_class,
        "isGame": focus.game.is_game,
        "kind": focus.game.kind,
        "reason": focus.game.reason,
    }


def _battery(link: KeyboardLink | None, feed: HostState | None) -> dict[str, Any]:
    if feed is not None:
        return {"central": feed.central, "peripheral": feed.peripheral}
    return {"central": link.battery if link is not None else None, "peripheral": None}


def _bluetooth(feed: HostState | None) -> dict[str, Any] | None:
    """The BLE profiles. None without the feed or with firmware version 1."""
    if feed is None or feed.bluetooth is None:
        return None
    ble = feed.bluetooth
    return {
        "activeProfile": ble.active,
        "profileCount": ble.count,
        "profiles": [
            {"index": item.index, "paired": item.paired, "connected": item.connected, "active": item.active}
            for item in ble.profiles
        ],
    }


def _output(feed: HostState | None) -> dict[str, Any] | None:
    """The output (USB or BLE). None without the feed or with firmware version 1."""
    if feed is None or feed.output is None:
        return None
    output = feed.output
    return {
        "transport": output.transport.value,
        "usbPowered": output.usb_powered,
        "usbReady": output.usb_ready,
    }


def _layer(feed: HostState | None, layers: list[Layer]) -> dict[str, Any] | None:
    if feed is None:
        return None
    index = feed.layer_index
    known = layers[index] if index < len(layers) else None
    return {
        "index": index,
        "id": known.id if known is not None else None,
        "name": known.name if known is not None else None,
        "activeIds": sorted(feed.active_ids),
    }


def layer_entry(index: int, layer: Layer) -> dict[str, Any]:
    return {"id": layer.id, "index": index, "name": layer.name}


def _locked(state: LockState | None) -> bool | None:
    if state is None:
        return None
    return state is LockState.LOCKED
