"""ZMK Studio RPC client.

Sends StudioRequest messages through a Transport. Each RequestResponse is
matched to its request by request_id. A Scheduler arms the timeout of each
request. Notifications go to the on_* callbacks.

No D-Bus or BlueZ imports here: tests use a fake transport.
"""

import enum
import logging
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from . import messages as m
from .framing import FrameDecoder, encode_frame
from .proto import DecodeError, decode, encode

log = logging.getLogger(__name__)

T = TypeVar("T")
DEFAULT_TIMEOUT = 5.0
_MAX_REQUEST_ID = 0xFFFF_FFFF


class Transport(Protocol):
    """Sends raw bytes (GATT value payloads) to the device."""

    def send(self, data: bytes) -> None: ...


class Scheduler(Protocol):
    """Runs a callback after a delay. Returns a function that cancels the callback."""

    def call_later(self, delay: float, fn: Callable[[], None]) -> Callable[[], None]: ...


class StudioError(Exception):
    """The device refused a request. `code` is the ZMK enum name, e.g. UNLOCK_REQUIRED."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class StudioProtocolError(Exception):
    """The response does not have the shape that the request needs."""


class ConnectionLost(Exception):
    """The link closed while requests were pending."""


@dataclass(eq=False)
class _Pending:
    label: str
    convert: Callable[[m.RequestResponse], Any]
    future: Future[Any]
    cancel_timer: Callable[[], None]


class StudioClient:
    def __init__(
        self, transport: Transport, scheduler: Scheduler, *, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._transport = transport
        self._scheduler = scheduler
        self._timeout = timeout
        self._decoder = FrameDecoder()
        self._pending: dict[int, _Pending] = {}
        self._last_id = 0
        self.on_lock_state: Callable[[m.LockState], None] | None = None
        self.on_unsaved_changes: Callable[[bool], None] | None = None
        self.on_combos_unsaved_changes: Callable[[bool], None] | None = None

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def feed(self, chunk: bytes) -> None:
        """Feed raw bytes from the device. Frames may be split or joined across calls."""
        for payload in self._decoder.feed(chunk):
            try:
                message = decode(m.StudioResponse, payload)
            except DecodeError as exc:
                log.warning("dropping undecodable frame: %s", exc)
                continue
            if message.request_response is not None:
                self._on_response(message.request_response)
            elif message.notification is not None:
                self._on_notification(message.notification)

    def close(self, reason: Exception | None = None) -> None:
        """Fail every pending request. Call this when the link goes away."""
        error = reason if reason is not None else ConnectionLost("link closed")
        pending, self._pending = self._pending, {}
        for item in pending.values():
            item.cancel_timer()
            if not item.future.done():
                item.future.set_exception(error)

    # --- read requests -----------------------------------------------------

    def get_device_info(self) -> Future[m.GetDeviceInfoResponse]:
        return self._call("core", "get_device_info", m.CoreRequest(get_device_info=True), _same)

    def get_lock_state(self) -> Future[m.LockState]:
        return self._call("core", "get_lock_state", m.CoreRequest(get_lock_state=True), _same)

    def list_all_behaviors(self) -> Future[list[int]]:
        body = m.BehaviorsRequest(list_all_behaviors=True)
        return self._call("behaviors", "list_all_behaviors", body, _behavior_ids)

    def get_behavior_details(self, behavior_id: int) -> Future[m.GetBehaviorDetailsResponse]:
        body = m.BehaviorsRequest(
            get_behavior_details=m.GetBehaviorDetailsRequest(behavior_id=behavior_id)
        )
        return self._call("behaviors", "get_behavior_details", body, _same)

    def check_unsaved_changes(self) -> Future[bool]:
        body = m.KeymapRequest(check_unsaved_changes=True)
        return self._call("keymap", "check_unsaved_changes", body, _same)

    def get_physical_layouts(self) -> Future[m.PhysicalLayouts]:
        body = m.KeymapRequest(get_physical_layouts=True)
        return self._call("keymap", "get_physical_layouts", body, _same)

    def get_keymap(self) -> Future[m.Keymap]:
        return self._call("keymap", "get_keymap", m.KeymapRequest(get_keymap=True), _same)

    # --- write requests (RAM only until save_changes) ----------------------

    def set_layer_binding(
        self, layer_id: int, key_position: int, binding: m.BehaviorBinding
    ) -> Future[None]:
        body = m.KeymapRequest(
            set_layer_binding=m.SetLayerBindingRequest(
                layer_id=layer_id, key_position=key_position, binding=binding
            )
        )
        return self._call("keymap", "set_layer_binding", body, _ok_enum)

    def add_layer(self) -> Future[m.AddLayerResponseDetails]:
        return self._call(
            "keymap", "add_layer", m.KeymapRequest(add_layer=m.AddLayerRequest()), _result
        )

    def remove_layer(self, index: int) -> Future[None]:
        body = m.KeymapRequest(remove_layer=m.RemoveLayerRequest(layer_index=index))
        return self._call("keymap", "remove_layer", body, _discard_result)

    def move_layer(self, start_index: int, dest_index: int) -> Future[m.Keymap]:
        body = m.KeymapRequest(
            move_layer=m.MoveLayerRequest(start_index=start_index, dest_index=dest_index)
        )
        return self._call("keymap", "move_layer", body, _result)

    def set_layer_props(self, layer_id: int, name: str) -> Future[None]:
        body = m.KeymapRequest(set_layer_props=m.SetLayerPropsRequest(layer_id=layer_id, name=name))
        return self._call("keymap", "set_layer_props", body, _ok_enum)

    def save_changes(self) -> Future[None]:
        return self._call("keymap", "save_changes", m.KeymapRequest(save_changes=True), _save)

    def discard_changes(self) -> Future[None]:
        body = m.KeymapRequest(discard_changes=True)
        return self._call("keymap", "discard_changes", body, _nothing)

    # --- combos (fork subsystem 6): read, then RAM-only writes ------------

    def get_combos(self) -> Future[m.Combos]:
        return self._call("combos", "get_combos", m.CombosRequest(get_combos=True), _same)

    def set_combo(self, index: int, combo: m.Combo) -> Future[None]:
        body = m.CombosRequest(set_combo=m.SetComboRequest(index=index, combo=combo))
        return self._call("combos", "set_combo", body, _ok_enum)

    def add_combo(self, combo: m.Combo) -> Future[m.AddComboResponseDetails]:
        body = m.CombosRequest(add_combo=m.AddComboRequest(combo=combo))
        return self._call("combos", "add_combo", body, _result)

    def remove_combo(self, index: int) -> Future[None]:
        body = m.CombosRequest(remove_combo=m.RemoveComboRequest(index=index))
        return self._call("combos", "remove_combo", body, _discard_result)

    def check_combos_unsaved(self) -> Future[bool]:
        body = m.CombosRequest(check_unsaved_changes=True)
        return self._call("combos", "check_unsaved_changes", body, _same)

    def save_combos(self) -> Future[None]:
        return self._call("combos", "save_changes", m.CombosRequest(save_changes=True), _save)

    def discard_combos(self) -> Future[None]:
        body = m.CombosRequest(discard_changes=True)
        return self._call("combos", "discard_changes", body, _nothing)

    # --- internals ---------------------------------------------------------

    def _call(
        self, subsystem: str, field: str, body: object, convert: Callable[[Any], T]
    ) -> Future[T]:
        request_id = self._next_request_id()
        future: Future[T] = Future()
        cancel = self._scheduler.call_later(self._timeout, lambda: self._expire(request_id))
        self._pending[request_id] = _Pending(
            f"{subsystem}.{field}", _converter(subsystem, field, convert), future, cancel
        )
        request = m.StudioRequest(request_id=request_id, **{subsystem: body})
        try:
            self._transport.send(encode_frame(encode(request)))
        except Exception as exc:
            self._pending.pop(request_id, None)
            cancel()
            future.set_exception(exc)
        return future

    def _next_request_id(self) -> int:
        self._last_id = self._last_id % _MAX_REQUEST_ID + 1
        return self._last_id

    def _expire(self, request_id: int) -> None:
        pending = self._pending.pop(request_id, None)
        if pending is not None and not pending.future.done():
            pending.future.set_exception(
                TimeoutError(f"{pending.label} got no answer within {self._timeout:g} s")
            )

    def _on_response(self, response: m.RequestResponse) -> None:
        pending = self._pending.pop(response.request_id, None)
        if pending is None:
            log.debug("response for unknown or expired request %d", response.request_id)
            return
        pending.cancel_timer()
        if pending.future.done():
            return
        meta = response.meta
        try:
            if meta is not None and meta.simple_error is not None:
                raise StudioError(_name(meta.simple_error))
            value = pending.convert(response)
        except Exception as exc:
            pending.future.set_exception(exc)
        else:
            pending.future.set_result(value)

    def _on_notification(self, note: m.StudioNotification) -> None:
        if note.core is not None and note.core.lock_state_changed is not None:
            _emit(self.on_lock_state, note.core.lock_state_changed)
        if note.keymap is not None and note.keymap.unsaved_changes_status_changed is not None:
            _emit(self.on_unsaved_changes, note.keymap.unsaved_changes_status_changed)
        if note.combos is not None and note.combos.unsaved_changes_status_changed is not None:
            _emit(self.on_combos_unsaved_changes, note.combos.unsaved_changes_status_changed)


def _converter(
    subsystem: str, field: str, convert: Callable[[Any], T]
) -> Callable[[m.RequestResponse], T]:
    def convert_response(response: m.RequestResponse) -> T:
        part = getattr(response, subsystem)
        if part is None:
            raise StudioProtocolError(f"response has no {subsystem} part")
        value = getattr(part, field)
        if value is None:
            raise StudioProtocolError(f"{subsystem} response has no {field} value")
        return convert(value)

    return convert_response


def _same(value: Any) -> Any:
    return value


def _nothing(_: Any) -> None:
    return None


def _behavior_ids(part: m.ListAllBehaviorsResponse) -> list[int]:
    return list(part.behaviors)


def _ok_enum(value: Any) -> None:
    if value != 0:
        raise StudioError(_name(value))


def _result(part: Any) -> Any:
    """Unwrap an ok/err result message (oneof result)."""
    if part.err is not None:
        raise StudioError(_name(part.err))
    if part.ok is None:
        raise StudioProtocolError("result has neither ok nor err")
    return part.ok


def _discard_result(part: Any) -> None:
    _result(part)


def _save(part: m.SaveChangesResponse | m.CombosSaveChangesResponse) -> None:
    if _result(part) is False:
        raise StudioError("SAVE_REJECTED")


def _name(value: object) -> str:
    return value.name if isinstance(value, enum.Enum) else str(value)


def _emit(callback: Callable[[Any], None] | None, value: Any) -> None:
    if callback is None:
        return
    try:
        callback(value)
    except Exception:
        log.exception("notification callback failed")
