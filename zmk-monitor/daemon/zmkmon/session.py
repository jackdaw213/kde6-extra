"""Keyboard session: one Studio client, the cached device data and the writes.

DeviceSession owns the StudioClient of one link. It loads the device data once
per connection and keeps it in a cache. DeviceManager picks the keyboard to use
from the BlueZ links (it implements bluez.LinkListener).

Async steps are generators that yield futures; spawn() drives them.
"""

import logging
from collections.abc import Callable, Generator
from concurrent.futures import CancelledError, Future
from dataclasses import dataclass
from collections.abc import Mapping
from typing import Any, Protocol, TypeVar

from . import messages as m
from .hostlink import HostlinkError, HostState, encode_command, parse_state
from .studio import (
    DEFAULT_TIMEOUT,
    ConnectionLost,
    Scheduler,
    StudioClient,
    StudioError,
    Transport,
)

log = logging.getLogger(__name__)

T = TypeVar("T")
Task = Generator[Future[Any], Any, T]

# Seconds to wait after each setup attempt that timed out. The last value repeats.
SETUP_RETRY_DELAYS = (2.0, 5.0, 10.0, 30.0)


def _retry_delay(attempt: int) -> float:
    """The wait after the failed setup attempt with this number (the first attempt is 1)."""
    return SETUP_RETRY_DELAYS[min(attempt, len(SETUP_RETRY_DELAYS)) - 1]


def spawn(task: Task[T]) -> Future[T]:
    """Run a generator that yields futures. The returned future gets its return value."""
    result: Future[T] = Future()

    def advance(value: Any = None, error: BaseException | None = None) -> None:
        try:
            awaited = task.throw(error) if error is not None else task.send(value)
        except StopIteration as stop:
            _settle(result, value=stop.value)
            return
        except Exception as exc:
            _settle(result, error=exc)
            return
        awaited.add_done_callback(_resume)

    def _resume(done: Future[Any]) -> None:
        if done.cancelled():
            advance(error=CancelledError("awaited request was cancelled"))
            return
        error = done.exception()
        if error is None:
            advance(value=done.result())
        else:
            advance(error=error)

    advance()
    return result


def _settle(result: Future[Any], value: Any = None, error: BaseException | None = None) -> None:
    if result.done():
        return
    if error is not None:
        result.set_exception(error)
    else:
        result.set_result(value)


def _done(value: T) -> Future[T]:
    future: Future[T] = Future()
    future.set_result(value)
    return future


def log_failure(what: str) -> Callable[[Future[Any]], None]:
    def callback(done: Future[Any]) -> None:
        if not done.cancelled() and done.exception() is not None:
            log.warning("%s: %s", what, done.exception())

    return callback


@dataclass(frozen=True)
class Snapshot:
    """Everything the backup and dump commands need."""

    device_name: str | None
    serial: bytes
    lock_state: m.LockState | None
    unsaved: bool
    layouts: m.PhysicalLayouts
    keymap: m.Keymap
    behaviors: dict[int, m.GetBehaviorDetailsResponse]
    combos: m.Combos | None  # None: the firmware has no combos subsystem


class HostlinkChannel(Protocol):
    """The hostlink feed of a link (bluez.GattHostlink)."""

    up: bool
    on_state: Callable[[bytes], None] | None

    def start(
        self,
        on_started: Callable[["HostlinkChannel"], None],
        on_failed: Callable[["HostlinkChannel"], None],
    ) -> None: ...

    def write_command(self, data: bytes) -> None: ...


class KeyboardLink(Protocol):
    """What DeviceSession needs from a BlueZ link (bluez.GattLink)."""

    address: str
    battery: int | None
    on_value: Callable[[bytes], None] | None
    hostlink: HostlinkChannel | None

    def send(self, data: bytes) -> None: ...


class CommandRefused(Exception):
    """A layer command was not sent. code is the error word of the D-Bus API."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class NotSupported(Exception):
    """The keyboard firmware does not have the feature (for example combo editing)."""


class PartsFailedError(Exception):
    """A save or discard did not finish for every part (keymap, combos).

    outcome maps each part to None (done) or to its error. str() names every part.
    """

    def __init__(self, action: str, done_word: str, outcome: Mapping[str, BaseException | None]) -> None:
        self.failed = {part: exc for part, exc in outcome.items() if exc is not None}
        parts = [
            f"{part} {done_word}" if exc is None else f"{part} failed ({_reason(exc)})"
            for part, exc in outcome.items()
        ]
        super().__init__(f"{action} failed: " + "; ".join(parts))


def _reason(exc: BaseException) -> str:
    if isinstance(exc, StudioError):
        return exc.code
    return str(exc) or type(exc).__name__


class DeviceSession:
    def __init__(
        self,
        transport: Transport,
        scheduler: Scheduler,
        *,
        address: str,
        on_change: Callable[[], None],
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.address = address
        self._scheduler = scheduler
        self.client = StudioClient(transport, scheduler, timeout=timeout)
        self.client.on_lock_state = self._set_lock_state
        self.client.on_unsaved_changes = self._set_keymap_unsaved
        self.client.on_combos_unsaved_changes = self._set_combos_unsaved
        self._on_change = on_change
        self.device_name: str | None = None
        self.serial: bytes | None = None
        self.lock_state: m.LockState | None = None
        self.keymap_unsaved = False
        self.combos_unsaved = False
        self.combos_supported: bool | None = None  # None until the firmware answers
        self.ready = False
        self._cache: dict[str, Any] = {}
        self._tasks: dict[str, Future[Any]] = {}
        self._last_keymap: m.Keymap | None = None
        self._cancel_wait: Callable[[], None] | None = None  # set while a setup retry waits
        self.hostlink_state: HostState | None = None

    def feed(self, chunk: bytes) -> None:
        self.client.feed(chunk)

    def feed_hostlink(self, value: bytes) -> None:
        """A STATE value of the hostlink feed. A bad value is logged and ignored."""
        try:
            state = parse_state(value)
        except HostlinkError as exc:
            log.warning("bad hostlink STATE value %s: %s", value.hex(), exc)
            return
        if state == self.hostlink_state:
            return
        self.hostlink_state = state
        self._on_change()

    def start(self) -> Future[None]:
        """Load the device info, lock state, layouts and keymap. Behaviors load on demand.

        A timeout is retried, because the keyboard may still be starting up. The future ends when
        the setup succeeds, fails with another error, or the session closes.
        """
        future = spawn(self._setup())
        future.add_done_callback(log_failure("keyboard setup failed"))
        return future

    def close(self) -> None:
        self.ready = False
        if self._cancel_wait is not None:
            self._cancel_wait()
        self.client.close(ConnectionLost("keyboard disconnected"))

    # --- cached reads ------------------------------------------------------

    def layouts(self) -> Future[m.PhysicalLayouts]:
        return self._load("layouts", self._fetch_layouts)

    def keymap(self) -> Future[m.Keymap]:
        return self._load("keymap", self._fetch_keymap)

    def known_keymap(self) -> m.Keymap | None:
        """The last keymap read in this connection, or None. Never asks the keyboard."""
        return self._last_keymap

    def behaviors(self) -> Future[dict[int, m.GetBehaviorDetailsResponse]]:
        return self._load("behaviors", self._fetch_behaviors)

    def snapshot(self) -> Future[Snapshot]:
        return spawn(self._snapshot())

    def combos(self) -> Future[m.Combos | None]:
        """The combo slots. None when the firmware has no combos subsystem."""
        return self._load("combos", self._fetch_combos)

    def check_unsaved(self) -> Future[bool]:
        return spawn(self._check_unsaved())

    @property
    def unsaved(self) -> bool:
        """True when the keymap or the combos have changes that are not saved."""
        return self.keymap_unsaved or self.combos_unsaved

    # --- writes (RAM until save_changes) -----------------------------------

    def set_layer_binding(
        self, layer_id: int, key_position: int, behavior_id: int, param1: int, param2: int
    ) -> Future[None]:
        binding = m.BehaviorBinding(behavior_id=behavior_id, param1=param1, param2=param2)
        return self._write(lambda: self.client.set_layer_binding(layer_id, key_position, binding))

    def add_layer(self) -> Future[m.AddLayerResponseDetails]:
        return self._write(self.client.add_layer)

    def remove_layer(self, index: int) -> Future[None]:
        return self._write(lambda: self.client.remove_layer(index))

    def move_layer(self, start_index: int, dest_index: int) -> Future[m.Keymap]:
        return self._write(lambda: self.client.move_layer(start_index, dest_index))

    def rename_layer(self, layer_id: int, name: str) -> Future[None]:
        return self._write(lambda: self.client.set_layer_props(layer_id, name))

    def set_combo(self, index: int, combo: m.Combo) -> Future[None]:
        return self._write(lambda: self.client.set_combo(index, combo), reread="combos")

    def add_combo(self, combo: m.Combo) -> Future[m.AddComboResponseDetails]:
        return self._write(lambda: self.client.add_combo(combo), reread="combos")

    def remove_combo(self, index: int) -> Future[None]:
        return self._write(lambda: self.client.remove_combo(index), reread="combos")

    def save_changes(self) -> Future[None]:
        """Save the keymap and the combos. A part that fails does not stop the other part."""
        return spawn(self._save_all())

    def discard_changes(self) -> Future[None]:
        """Discard the unsaved keymap and combo changes. A part that fails does not stop the other part."""
        return spawn(self._discard_all())

    # --- internals ---------------------------------------------------------

    def _setup(self) -> Task[None]:
        """Run _initialise. After a timeout, wait and run it again with the next attempt number."""
        attempt = 1
        while True:
            try:
                yield from self._initialise()
                if attempt > 1:
                    log.info("keyboard setup succeeded on attempt %d", attempt)
                return
            except TimeoutError as exc:
                delay = _retry_delay(attempt)
                log.warning(
                    "keyboard setup failed (attempt %d): %s; next try in %g s", attempt, exc, delay
                )
                yield self._pause(delay)
                attempt += 1

    def _pause(self, delay: float) -> Future[None]:
        """A future that resolves after delay seconds. close() ends the wait early and fails it."""
        wait: Future[None] = Future()

        def resume() -> None:
            self._cancel_wait = None
            _settle(wait)

        cancel_timer = self._scheduler.call_later(delay, resume)

        def cancel() -> None:
            self._cancel_wait = None
            cancel_timer()
            _settle(wait, error=ConnectionLost("keyboard disconnected"))

        self._cancel_wait = cancel
        return wait

    def _initialise(self) -> Task[None]:
        info = yield self.client.get_device_info()
        self.device_name = info.name
        self.serial = info.serial_number
        self._on_change()
        self.lock_state = yield self.client.get_lock_state()
        yield from self._refresh_unsaved()
        yield self.layouts()
        yield self.keymap()
        self.ready = True
        self._on_change()

    def _load(self, key: str, fetch: Callable[[], Task[Any]]) -> Future[Any]:
        if key in self._cache:
            return _done(self._cache[key])
        task = self._tasks.get(key)
        if task is None or task.done():
            task = spawn(self._fill(key, fetch))
            self._tasks[key] = task
        return task

    def _fill(self, key: str, fetch: Callable[[], Task[Any]]) -> Task[Any]:
        value = yield from fetch()
        self._cache[key] = value
        return value

    def _invalidate(self, key: str) -> None:
        self._cache.pop(key, None)
        self._tasks.pop(key, None)

    def _fetch_layouts(self) -> Task[m.PhysicalLayouts]:
        layouts = yield self.client.get_physical_layouts()
        return layouts

    def _fetch_keymap(self) -> Task[m.Keymap]:
        keymap = yield self.client.get_keymap()
        self._last_keymap = keymap
        self._on_change()
        return keymap

    def _fetch_behaviors(self) -> Task[dict[int, m.GetBehaviorDetailsResponse]]:
        ids = yield self.client.list_all_behaviors()
        details: dict[int, m.GetBehaviorDetailsResponse] = {}
        for behavior_id in ids:
            details[behavior_id] = yield self.client.get_behavior_details(behavior_id)
        return details

    def _fetch_combos(self) -> Task[m.Combos | None]:
        value = yield from self._from_combos(self.client.get_combos())
        return value

    def _from_combos(self, request: Future[T]) -> Task[T | None]:
        """Wait for a combos request. RPC_NOT_FOUND means the firmware has no combos subsystem: None."""
        try:
            value = yield request
        except StudioError as exc:
            if exc.code != "RPC_NOT_FOUND":
                raise
            self.combos_supported = False
            return None
        self.combos_supported = True
        return value

    def _check_unsaved(self) -> Task[bool]:
        yield from self._refresh_unsaved()
        return self.unsaved

    def _refresh_unsaved(self) -> Task[None]:
        self.keymap_unsaved = yield self.client.check_unsaved_changes()
        if self.combos_supported is False:
            self.combos_unsaved = False
        else:
            pending = yield from self._from_combos(self.client.check_combos_unsaved())
            self.combos_unsaved = bool(pending)
        self._on_change()

    def _write(self, make: Callable[[], Future[T]], *, reread: str = "keymap") -> Future[T]:
        """One RAM-only write. Then the read of the part it changed, and the unsaved flags."""

        def run() -> Task[T]:
            if reread == "combos" and self.combos_supported is False:
                raise NotSupported("the keyboard firmware has no combo editing")
            result = yield make()
            self._invalidate(reread)
            yield self.keymap() if reread == "keymap" else self.combos()
            yield from self._refresh_unsaved()
            return result

        return spawn(run())

    def _save_all(self) -> Task[None]:
        outcome: dict[str, BaseException | None] = {}
        yield from self._attempt("keymap", self._save_keymap, outcome)
        yield from self._attempt("combos", self._save_combos, outcome)
        yield from self._refresh_unsaved()
        if any(exc is not None for exc in outcome.values()):
            raise PartsFailedError("save", "saved", outcome)

    def _discard_all(self) -> Task[None]:
        outcome: dict[str, BaseException | None] = {}
        yield from self._attempt("keymap", self._discard_keymap, outcome)
        yield from self._attempt("combos", self._discard_combos, outcome)
        yield from self._refresh_unsaved()
        if any(exc is not None for exc in outcome.values()):
            raise PartsFailedError("discard", "discarded", outcome)

    def _attempt(
        self, part: str, step: Callable[[], Task[bool]], outcome: dict[str, BaseException | None]
    ) -> Task[None]:
        """Run one part. Its error goes to outcome; a part without a subsystem is not listed."""
        try:
            ran = yield from step()
        except Exception as exc:
            outcome[part] = exc
            return
        if ran:
            outcome[part] = None

    def _save_keymap(self) -> Task[bool]:
        yield self.client.save_changes()
        return True

    def _save_combos(self) -> Task[bool]:
        if self.combos_supported is False:
            return False
        yield from self._from_combos(self.client.save_combos())
        return True

    def _discard_keymap(self) -> Task[bool]:
        yield self.client.discard_changes()
        self._invalidate("keymap")
        yield self.keymap()
        return True

    def _discard_combos(self) -> Task[bool]:
        if self.combos_supported is False:
            return False
        yield from self._from_combos(self.client.discard_combos())
        self._invalidate("combos")
        yield self.combos()
        return True

    def _snapshot(self) -> Task[Snapshot]:
        layouts = yield self.layouts()
        keymap = yield self.keymap()
        behaviors = yield self.behaviors()
        combos = yield self.combos()
        return Snapshot(
            device_name=self.device_name,
            serial=self.serial or b"",
            lock_state=self.lock_state,
            unsaved=self.unsaved,
            layouts=layouts,
            keymap=keymap,
            behaviors=behaviors,
            combos=combos,
        )

    def _set_lock_state(self, state: m.LockState) -> None:
        self.lock_state = state
        self._on_change()

    def _set_keymap_unsaved(self, unsaved: bool) -> None:
        self.keymap_unsaved = unsaved
        self._on_change()

    def _set_combos_unsaved(self, unsaved: bool) -> None:
        self.combos_unsaved = unsaved
        self._on_change()


class DeviceManager:
    """Uses one keyboard at a time. A second keyboard waits until the first one leaves."""

    def __init__(
        self, scheduler: Scheduler, on_change: Callable[[], None], timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._scheduler = scheduler
        self._on_change = on_change
        self._timeout = timeout
        self._links: list[KeyboardLink] = []
        self._active: KeyboardLink | None = None
        self.session: DeviceSession | None = None

    @property
    def active_link(self) -> KeyboardLink | None:
        return self._active

    def link_up(self, link: KeyboardLink) -> None:
        self._links.append(link)
        if self._active is None:
            self._activate(link)
        else:
            log.info("keyboard %s is connected but not used; %s is active", link.address, self._active.address)

    def link_down(self, link: KeyboardLink) -> None:
        if link in self._links:
            self._links.remove(link)
        if link is not self._active:
            return
        self._deactivate()
        if self._links:
            self._activate(self._links[0])
        else:
            self._on_change()

    def battery_changed(self, link: KeyboardLink, percent: int | None) -> None:
        if link is self._active:
            self._on_change()

    @property
    def hostlink_up(self) -> bool:
        """True when the active keyboard has a started hostlink feed."""
        link = self._active
        return link is not None and link.hostlink is not None and link.hostlink.up

    def hostlink_feed(self) -> HostState | None:
        """The last STATE of the hostlink feed, or None when the feed is not up."""
        if self.session is None or not self.hostlink_up:
            return None
        return self.session.hostlink_state

    def send_layer_command(self, op: int, layer_id: int) -> None:
        """Write one layer command to the active keyboard. Raises CommandRefused if it cannot be sent."""
        link = self._active
        if link is None:
            raise CommandRefused("NOT_CONNECTED", "no keyboard is connected")
        if link.hostlink is None or not link.hostlink.up:
            raise CommandRefused("NO_HOSTLINK", "the keyboard has no hostlink feed")
        try:
            data = encode_command(op, layer_id)
        except HostlinkError as exc:
            raise CommandRefused("BAD_ARGUMENT", str(exc)) from exc
        link.hostlink.write_command(data)

    def _activate(self, link: KeyboardLink) -> None:
        session = DeviceSession(
            link, self._scheduler, address=link.address, on_change=self._on_change, timeout=self._timeout
        )
        link.on_value = session.feed
        self._active = link
        self.session = session
        session.start()
        self._start_hostlink(link, session)
        self._on_change()

    def _start_hostlink(self, link: KeyboardLink, session: DeviceSession) -> None:
        hostlink = link.hostlink
        if hostlink is None:
            return
        hostlink.on_state = session.feed_hostlink
        hostlink.start(self._hostlink_started, self._hostlink_failed)

    def _hostlink_started(self, hostlink: HostlinkChannel) -> None:
        if self._active is not None and self._active.hostlink is hostlink:
            self._on_change()

    def _hostlink_failed(self, hostlink: HostlinkChannel) -> None:
        log.info("the keyboard has no usable hostlink feed; the auto game layer stays off")

    def _deactivate(self) -> None:
        if self.session is not None:
            self.session.close()
        if self._active is not None:
            self._active.on_value = None
            if self._active.hostlink is not None:
                self._active.hostlink.on_state = None
                self._active.hostlink.up = False
        self._active = None
        self.session = None
