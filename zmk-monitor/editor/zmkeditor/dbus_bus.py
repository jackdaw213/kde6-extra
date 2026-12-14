"""Qt side of the daemon bus (session bus, org.kde.zmkmonitor). The editor uses only this module
and the daemon methods; it never opens the keyboard.

Method calls run on one worker thread with dbus-python. dbus-python sends each argument with
the D-Bus type code that the daemon declares (u, i, s, b). QtDBus cannot send a uint32 from
Python: it sends a Python int as int32 or int64. So calls do not use QtDBus.

Signals come through QtDBus, in the Qt thread: StateChanged and the owner of the daemon name.
The worker reports each reply with a queued Qt signal, so no call blocks the event loop.
"""

import logging
import queue
import threading
from collections.abc import Callable, Sequence
from typing import Any

import dbus
import dbus.exceptions
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection

from .texts import INTERFACE, PATH, SERVICE, BusError

log = logging.getLogger(__name__)

CALL_TIMEOUT = 25.0  # seconds; the dbus default. The daemon answers its own requests in 5 s.
DBUS_SERVICE = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"
_TYPES: dict[str, Callable[[Any], Any]] = {
    "u": dbus.UInt32,
    "i": dbus.Int32,
    "s": dbus.String,
    "b": dbus.Boolean,
}

Arg = tuple[str, Any]  # (D-Bus type code, value)


def typed_arg(code: str, value: Any) -> Any:
    """The dbus-python value for one argument. code is u, i, s or b."""
    factory = _TYPES.get(code)
    if factory is None:
        raise ValueError(f"no D-Bus type code {code!r} is supported")
    return factory(value)


class DaemonBus(QObject):
    """Calls to the daemon and its signals. Create it in the Qt thread."""

    stateChanged = Signal(str)  # StateChanged(s): the state JSON
    ownerChanged = Signal(bool)  # True when the daemon name gets an owner, False when it loses it

    _finished = Signal(int, bool, str, str, str)  # token, ok, text, error name, error message

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._callbacks: dict[int, tuple[Callable[[str], None], Callable[[BusError], None]]] = {}
        self._token = 0
        self._jobs: queue.Queue[tuple[int, str, list[Any]] | None] = queue.Queue()
        self._finished.connect(self._dispatch)
        self._worker = threading.Thread(target=self._run, name="zmk-editor-dbus", daemon=True)
        self._worker.start()

    def start_signals(self) -> bool:
        """Subscribe to StateChanged and to the owner of the daemon name. False when no bus is reachable."""
        bus = QDBusConnection.sessionBus()
        state_ok = bus.connect(
            SERVICE, PATH, INTERFACE, "StateChanged", self, "1onStateChanged(QString)"
        )
        owner_ok = bus.connect(
            DBUS_SERVICE,
            DBUS_PATH,
            DBUS_SERVICE,
            "NameOwnerChanged",
            self,
            "1onNameOwnerChanged(QString,QString,QString)",
        )
        if not (state_ok and owner_ok):
            log.warning("could not subscribe to the daemon signals: %s", bus.lastError().message())
        return bool(state_ok and owner_ok)

    def call(
        self,
        method: str,
        args: Sequence[Arg],
        reply: Callable[[str], None],
        failed: Callable[[BusError], None],
    ) -> None:
        """Call a daemon method. reply gets the JSON text; failed gets the bus error.

        Both run later, in the Qt thread, never inside this call.
        """
        token = self._token
        self._token += 1
        self._callbacks[token] = (reply, failed)
        self._jobs.put((token, method, [typed_arg(code, value) for code, value in args]))

    def close(self) -> None:
        self._jobs.put(None)

    @Slot(str)
    def onStateChanged(self, text: str) -> None:
        self.stateChanged.emit(text)

    @Slot(str, str, str)
    def onNameOwnerChanged(self, name: str, old_owner: str, new_owner: str) -> None:
        if name == SERVICE:
            self.ownerChanged.emit(bool(new_owner))

    def _run(self) -> None:
        connection: dbus.Bus | None = None
        while True:
            job = self._jobs.get()
            if job is None:
                return
            token, method, args = job
            try:
                if connection is None:
                    connection = dbus.SessionBus(private=True)
                proxy = dbus.Interface(connection.get_object(SERVICE, PATH), INTERFACE)
                value = getattr(proxy, method)(*args, timeout=CALL_TIMEOUT)
                self._finished.emit(token, True, str(value), "", "")
            except dbus.exceptions.DBusException as exc:
                self._finished.emit(
                    token, False, "", exc.get_dbus_name() or "", exc.get_dbus_message() or ""
                )
            except Exception as exc:  # no bus, or a broken connection: treat as a lost daemon
                self._finished.emit(token, False, "", "org.freedesktop.DBus.Error.Disconnected", str(exc))

    def _dispatch(self, token: int, ok: bool, text: str, name: str, message: str) -> None:
        reply, failed = self._callbacks.pop(token)
        if ok:
            reply(text)
        else:
            failed(BusError(name, message))
