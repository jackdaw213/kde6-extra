"""Loads kwin/focus.js into KWin through its Scripting interface (session bus).

KWin 6 interfaces (confirmed by introspecting org.kde.KWin, read only):
  /Scripting  org.kde.kwin.Scripting  isScriptLoaded(s)->b, unloadScript(s)->b,
                                      loadScript(s path, s pluginName)->i, start()
  /Scripting/Script<id>  org.kde.kwin.Script  run(), stop()

load(): unload an older copy by name, load the file, run the new script object.
unload_now(): synchronous unload by name, for daemon exit.
The script calls back org.kde.zmkmonitor1.FocusChanged on each window activation.
"""

import logging
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Protocol

import dbus

from .session import Task, spawn

log = logging.getLogger(__name__)

KWIN_SERVICE = "org.kde.KWin"
SCRIPTING_PATH = "/Scripting"
SCRIPTING_IFACE = "org.kde.kwin.Scripting"
SCRIPT_IFACE = "org.kde.kwin.Script"
SCRIPT_NAME = "zmkmonitor-focus"
FOCUS_SCRIPT = Path(__file__).resolve().parents[2] / "kwin" / "focus.js"
UNLOAD_TIMEOUT = 5.0


class ScriptError(Exception):
    """KWin refused the script."""


class KWinCalls(Protocol):
    # Each call names its D-Bus signature: KWin overloads methods (loadScript(s), loadScript(ss)),
    # so a signature taken from introspection can pick the wrong overload.
    def call(self, path: str, iface: str, method: str, signature: str, *args: Any) -> Future[Any]:
        """Asynchronous method call. The future gets the reply value (None for no value)."""

    def call_now(self, path: str, iface: str, method: str, signature: str, *args: Any) -> Any:
        """Synchronous method call. Used only at exit."""


class FocusScript:
    def __init__(self, calls: KWinCalls, script: Path = FOCUS_SCRIPT) -> None:
        self._calls = calls
        self._script = script
        self.script_id: int | None = None

    def load(self) -> Future[None]:
        return spawn(self._load())

    def unload_now(self) -> None:
        try:
            self._calls.call_now(SCRIPTING_PATH, SCRIPTING_IFACE, "unloadScript", "s", SCRIPT_NAME)
        except Exception as exc:
            log.warning("KWin focus script was not unloaded: %s", exc)
        self.script_id = None

    def _load(self) -> Task[None]:
        loaded = yield self._calls.call(SCRIPTING_PATH, SCRIPTING_IFACE, "isScriptLoaded", "s", SCRIPT_NAME)
        if loaded:
            yield self._calls.call(SCRIPTING_PATH, SCRIPTING_IFACE, "unloadScript", "s", SCRIPT_NAME)
        script_id = yield self._calls.call(
            SCRIPTING_PATH, SCRIPTING_IFACE, "loadScript", "ss", str(self._script), SCRIPT_NAME
        )
        script_id = int(script_id)
        if script_id < 0:
            raise ScriptError(f"KWin did not load {self._script}")
        yield self._calls.call(f"{SCRIPTING_PATH}/Script{script_id}", SCRIPT_IFACE, "run", "")
        self.script_id = script_id
        log.info("KWin focus script %s runs as script %d", SCRIPT_NAME, script_id)


class DBusKWin:
    """KWinCalls over the session bus (python-dbus). The GLib main loop must run."""

    def __init__(self, bus: dbus.Bus) -> None:
        self._bus = bus

    def call(self, path: str, iface: str, method: str, signature: str, *args: Any) -> Future[Any]:
        future: Future[Any] = Future()

        def done(*values: Any) -> None:
            future.set_result(values[0] if len(values) == 1 else None)

        def failed(exc: Exception) -> None:
            future.set_exception(exc)

        self._bus.call_async(KWIN_SERVICE, path, iface, method, signature, args, done, failed)
        return future

    def call_now(self, path: str, iface: str, method: str, signature: str, *args: Any) -> Any:
        return self._bus.call_blocking(
            KWIN_SERVICE, path, iface, method, signature, args, timeout=UNLOAD_TIMEOUT
        )
