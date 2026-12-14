"""D-Bus service org.kde.zmkmonitor (session bus, object /org/kde/zmkmonitor).

Interface org.kde.zmkmonitor1. Complex values cross D-Bus as JSON strings.
Methods that talk to the keyboard answer asynchronously. Errors use the
name org.kde.zmkmonitor.Error; the message starts with a code word
(NOT_CONNECTED, DEVICE_REFUSED, TIMEOUT, DISCONNECTED).
"""

import json
import logging
import signal
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

import dbus
import dbus.exceptions
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

from . import views
from .messages import LockState
from .bluez import BlueZMonitor
from .session import DeviceManager, DeviceSession
from .state import WAIT_TIMEOUT, StateBoard
from .studio import ConnectionLost, Scheduler, StudioError

log = logging.getLogger(__name__)

BUS_NAME = "org.kde.zmkmonitor"
OBJECT_PATH = "/org/kde/zmkmonitor"
INTERFACE = "org.kde.zmkmonitor1"
ERROR_NAME = "org.kde.zmkmonitor.Error"
_ASYNC = ("reply_handler", "error_handler")


class MonitorError(dbus.DBusException):
    _dbus_error_name = ERROR_NAME


class GLibScheduler:
    """Scheduler for studio.py and state.py on the GLib main loop."""

    def call_later(self, delay: float, fn: Callable[[], None]) -> Callable[[], None]:
        state: dict[str, Any] = {"source": 0, "done": False}

        def fire() -> bool:
            state["done"] = True
            fn()
            return False

        state["source"] = GLib.timeout_add(max(1, round(delay * 1000)), fire)

        def cancel() -> None:
            if not state["done"]:
                state["done"] = True
                GLib.source_remove(state["source"])

        return cancel


def state_body(devices: DeviceManager) -> dict[str, Any]:
    """The state JSON without seq (see state.py)."""
    session = devices.session
    link = devices.active_link
    device = None
    if session is not None:
        device = {
            "name": session.device_name,
            "address": session.address,
            "locked": _locked(session.lock_state),
        }
    return {
        "connected": link is not None,
        "device": device,
        "battery": {"central": link.battery if link is not None else None, "peripheral": None},
        "layer": None,
        "unsaved": session.unsaved if session is not None else False,
        "autoGame": {"enabled": False, "active": False, "gameLayer": None},
        "focus": None,
    }


def _locked(state: LockState | None) -> bool | None:
    if state is None:
        return None
    return state is LockState.LOCKED


def _dbus_error(exc: BaseException) -> MonitorError:
    if isinstance(exc, StudioError):
        return MonitorError(f"DEVICE_REFUSED: {exc.code}")
    if isinstance(exc, TimeoutError):
        return MonitorError(f"TIMEOUT: {exc}")
    if isinstance(exc, ConnectionLost):
        return MonitorError(f"DISCONNECTED: {exc}")
    return MonitorError(f"{type(exc).__name__}: {exc}")


def _finish(
    done: Future[Any],
    to_reply: Callable[[Any], Any],
    reply_handler: Callable[[Any], None],
    error_handler: Callable[[Exception], None],
) -> None:
    error = ConnectionLost("request cancelled") if done.cancelled() else done.exception()
    if error is not None:
        error_handler(_dbus_error(error))
        return
    try:
        reply = to_reply(done.result())
    except Exception as exc:
        error_handler(_dbus_error(exc))
        return
    reply_handler(reply)


def _text(value: Any) -> str:
    return json.dumps(value)


def _ok(_: Any) -> str:
    return _text(views.OK_REPLY)


class MonitorService(dbus.service.Object):
    def __init__(self, bus_name: dbus.service.BusName, scheduler: Scheduler) -> None:
        super().__init__(bus_name, OBJECT_PATH)
        self._state = StateBoard(scheduler, on_change=self.StateChanged, wait_timeout=WAIT_TIMEOUT)
        self.devices = DeviceManager(scheduler, on_change=self.publish)

    def publish(self) -> None:
        self._state.update(state_body(self.devices))

    def _with_session(
        self,
        op: Callable[[DeviceSession], Future[Any]],
        to_reply: Callable[[Any], Any],
        reply_handler: Callable[[Any], None],
        error_handler: Callable[[Exception], None],
    ) -> None:
        session = self.devices.session
        if session is None:
            error_handler(MonitorError("NOT_CONNECTED: no keyboard is connected"))
            return
        try:
            future = op(session)
        except Exception as exc:
            error_handler(_dbus_error(exc))
            return
        future.add_done_callback(lambda done: _finish(done, to_reply, reply_handler, error_handler))

    # --- state -------------------------------------------------------------

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s")
    def GetState(self) -> str:
        return self._state.current_text()

    @dbus.service.method(INTERFACE, in_signature="u", out_signature="s", async_callbacks=_ASYNC)
    def WaitState(self, seq: int, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._state.wait(int(seq), reply_handler)

    @dbus.service.signal(INTERFACE, signature="s")
    def StateChanged(self, state: str) -> None:
        """Emitted after every change of the state JSON."""

    # --- reads -------------------------------------------------------------

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def GetKeymap(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(
            lambda s: s.keymap(), lambda km: _text(views.keymap(km)), reply_handler, error_handler
        )

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def GetPhysicalLayouts(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(
            lambda s: s.layouts(), lambda value: _text(views.layouts(value)), reply_handler, error_handler
        )

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def GetBehaviors(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(
            lambda s: s.behaviors(),
            lambda details: _text(views.behaviors(details)),
            reply_handler,
            error_handler,
        )

    @dbus.service.method(INTERFACE, in_signature="", out_signature="b", async_callbacks=_ASYNC)
    def CheckUnsaved(self, reply_handler: Callable[[bool], None], error_handler: Callable[..., None]) -> None:
        self._with_session(
            lambda s: s.check_unsaved(), bool, reply_handler, error_handler
        )

    # --- writes (RAM until SaveChanges) -------------------------------------

    @dbus.service.method(INTERFACE, in_signature="uiiuu", out_signature="s", async_callbacks=_ASYNC)
    def SetBinding(
        self,
        layer_id: int,
        key_pos: int,
        behavior_id: int,
        param1: int,
        param2: int,
        reply_handler: Callable[[str], None],
        error_handler: Callable[..., None],
    ) -> None:
        self._with_session(
            lambda s: s.set_layer_binding(layer_id, key_pos, behavior_id, param1, param2),
            _ok,
            reply_handler,
            error_handler,
        )

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def AddLayer(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(
            lambda s: s.add_layer(),
            lambda details: _text(views.add_layer(details)),
            reply_handler,
            error_handler,
        )

    @dbus.service.method(INTERFACE, in_signature="u", out_signature="s", async_callbacks=_ASYNC)
    def RemoveLayer(self, index: int, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(lambda s: s.remove_layer(int(index)), _ok, reply_handler, error_handler)

    @dbus.service.method(INTERFACE, in_signature="uu", out_signature="s", async_callbacks=_ASYNC)
    def MoveLayer(
        self, start: int, dest: int, reply_handler: Callable[[str], None], error_handler: Callable[..., None]
    ) -> None:
        self._with_session(lambda s: s.move_layer(int(start), int(dest)), _ok, reply_handler, error_handler)

    @dbus.service.method(INTERFACE, in_signature="us", out_signature="s", async_callbacks=_ASYNC)
    def RenameLayer(
        self, layer_id: int, name: str, reply_handler: Callable[[str], None], error_handler: Callable[..., None]
    ) -> None:
        self._with_session(lambda s: s.rename_layer(int(layer_id), name), _ok, reply_handler, error_handler)

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def SaveChanges(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(lambda s: s.save_changes(), _ok, reply_handler, error_handler)

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def DiscardChanges(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(lambda s: s.discard_changes(), _ok, reply_handler, error_handler)


def run_service() -> int:
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    session_bus = dbus.SessionBus()
    system_bus = dbus.SystemBus()
    try:
        bus_name = dbus.service.BusName(BUS_NAME, bus=session_bus, do_not_queue=True)
    except dbus.exceptions.NameExistsException:
        log.error("%s is already owned on the session bus; another zmkmond may run", BUS_NAME)
        return 1
    loop = GLib.MainLoop()
    service = MonitorService(bus_name, GLibScheduler())
    monitor = BlueZMonitor(system_bus, service.devices)
    service.publish()
    monitor.start()
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, _quit(loop))
    log.info("serving %s at %s", BUS_NAME, OBJECT_PATH)
    loop.run()
    return 0


def _quit(loop: GLib.MainLoop) -> Callable[[], bool]:
    def quit_loop() -> bool:
        loop.quit()
        return False

    return quit_loop
