"""State board: the state JSON, its seq counter and the WaitState long-poll waiters.

No D-Bus here. service.py forwards replies and signals.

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
