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
from .messages import Layer, LockState
from .session import DeviceManager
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


def state_body(devices: DeviceManager, settings: config.Settings) -> dict[str, Any]:
    """The state JSON without seq. StateBoard adds the seq.

    layers come from the keymap cache of the active connection; they stay empty until it is read.
    """
    session = devices.session
    link = devices.active_link
    device = None
    keymap = None
    if session is not None:
        device = {
            "name": session.device_name,
            "address": session.address,
            "locked": _locked(session.lock_state),
        }
        keymap = session.known_keymap()
    layers = keymap.layers if keymap is not None else []
    return {
        "connected": link is not None,
        "device": device,
        "battery": {"central": link.battery if link is not None else None, "peripheral": None},
        "layer": None,
        "layers": [layer_entry(index, layer) for index, layer in enumerate(layers)],
        "unsaved": session.unsaved if session is not None else False,
        "autoGame": {
            "enabled": settings.auto_game_enabled,
            "active": False,
            "gameLayer": config.effective_game_layer(settings, layers),
        },
        "focus": None,
    }


def layer_entry(index: int, layer: Layer) -> dict[str, Any]:
    return {"id": layer.id, "index": index, "name": layer.name}


def _locked(state: LockState | None) -> bool | None:
    if state is None:
        return None
    return state is LockState.LOCKED
