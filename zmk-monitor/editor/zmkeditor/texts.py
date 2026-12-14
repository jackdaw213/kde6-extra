"""Status texts and the mapping of D-Bus errors to editor states. Pure: no Qt.

A status is one of: loading, ready, notConnected, daemonMissing, error.
"""

from dataclasses import dataclass

SERVICE = "org.kde.zmkmonitor"
PATH = "/org/kde/zmkmonitor"
INTERFACE = "org.kde.zmkmonitor1"
ERROR_NAME = "org.kde.zmkmonitor.Error"

LOADING = "loading"
READY = "ready"
NOT_CONNECTED = "notConnected"
DAEMON_MISSING = "daemonMissing"
ERROR = "error"

NO_REPLY = "org.freedesktop.DBus.Error.NoReply"  # the call timed out; the daemon may still run

# Bus errors that mean the daemon is not there (not running, or its bus connection is gone).
_DAEMON_GONE = frozenset(
    {
        "org.freedesktop.DBus.Error.ServiceUnknown",
        "org.freedesktop.DBus.Error.Disconnected",
        "org.freedesktop.DBus.Error.UnknownObject",
        "org.freedesktop.DBus.Error.NameHasNoOwner",
    }
)


@dataclass(frozen=True)
class BusError:
    name: str
    message: str


@dataclass(frozen=True)
class Problem:
    """A failed request: the status it causes and the text to show."""

    status: str
    text: str


def classify(error: BusError) -> Problem:
    """Map a bus error to a status. The daemon codes (NOT_CONNECTED, ...) start the message."""
    if error.name in _DAEMON_GONE:
        return Problem(DAEMON_MISSING, daemon_missing_text())
    if error.name == NO_REPLY:
        return Problem(ERROR, "The daemon did not answer in time. Press Reload.")
    if error.name == ERROR_NAME:
        code, _, rest = error.message.partition(":")
        rest = rest.strip()
        if code == "NOT_CONNECTED":
            return Problem(NOT_CONNECTED, not_connected_text())
        return Problem(ERROR, _daemon_code_text(code, rest, error.message))
    return Problem(ERROR, error.message or error.name)


def _daemon_code_text(code: str, rest: str, message: str) -> str:
    texts = {
        "TIMEOUT": "The keyboard did not answer in time. Try again.",
        "DISCONNECTED": "The keyboard disconnected during the request. Connect it and try again.",
        "DEVICE_REFUSED": f"The keyboard refused the change: {rest}",
        "UNKNOWN_LAYER": f"The layer does not exist: {rest}",
        "WRITE_FAILED": f"The file could not be written: {rest}",
    }
    return texts.get(code, message)


def daemon_missing_text() -> str:
    return (
        "Start the zmk-monitor daemon, then press Reload. "
        "From the daemon folder, run: python3 -m zmkmon"
    )


def not_connected_text() -> str:
    return "Connect the keyboard. The editor updates by itself when it connects. Or press Reload."


def status_title(status: str) -> str:
    return {
        LOADING: "Loading",
        READY: "",
        NOT_CONNECTED: "Keyboard not connected",
        DAEMON_MISSING: "Daemon not running",
        ERROR: "Error",
    }.get(status, "")
