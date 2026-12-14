"""D-Bus service org.kde.zmkmonitor (session bus, object /org/kde/zmkmonitor).

Interface org.kde.zmkmonitor1. Complex values cross D-Bus as JSON strings.
Methods that talk to the keyboard answer asynchronously. Errors use the
name org.kde.zmkmonitor.Error; the message starts with a code word
(NOT_CONNECTED, DEVICE_REFUSED, TIMEOUT, DISCONNECTED, NOT_SUPPORTED, BAD_ARGUMENT).
"""

import json
import logging
import signal
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
from typing import Any

import dbus
import dbus.exceptions
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

from . import config, games, kwin, policy, views
from .bluez import BlueZMonitor
from .session import (
    CommandRefused,
    DeviceManager,
    DeviceSession,
    NotSupported,
    PartsFailedError,
    log_failure,
)
from .state import WAIT_TIMEOUT, StateBoard, auto_game_inputs, state_body
from .studio import ConnectionLost, Scheduler, StudioError

log = logging.getLogger(__name__)

BUS_NAME = "org.kde.zmkmonitor"
OBJECT_PATH = "/org/kde/zmkmonitor"
INTERFACE = "org.kde.zmkmonitor1"
ERROR_NAME = "org.kde.zmkmonitor.Error"
_ASYNC = ("reply_handler", "error_handler")
EDITOR_SCRIPT = Path(__file__).resolve().parents[2] / "editor" / "zmk_editor.py"


class MonitorError(dbus.DBusException):
    _dbus_error_name = ERROR_NAME


def launch_editor(script: Path = EDITOR_SCRIPT, spawn: Callable[..., Any] = subprocess.Popen) -> None:
    """Start the editor as a detached process of this Python. No shell is used."""
    if not script.is_file():
        raise MonitorError(f"NO_EDITOR: {script} does not exist")
    try:
        spawn([sys.executable, str(script)], start_new_session=True, stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise MonitorError(f"SPAWN_FAILED: {exc}") from exc


def drive_auto_game(
    auto: policy.AutoGameLayer,
    devices: DeviceManager,
    settings: config.Settings,
    focus: games.Focus | None,
) -> None:
    """Run the auto game layer policy and send its commands to the active keyboard."""
    for command in auto.evaluate(auto_game_inputs(devices, settings, focus)):
        try:
            devices.send_layer_command(command.op, command.layer_id)
        except CommandRefused as exc:
            log.warning("auto game layer: %s: %s", exc.code, exc)
            continue
        log.info("auto game layer: %s layer %d", command.op.name.lower(), command.layer_id)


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


def _dbus_error(exc: BaseException) -> MonitorError:
    code, text = _code_and_text(exc)
    return MonitorError(f"{code}: {text}")


def _code_and_text(exc: BaseException) -> tuple[str, str]:
    """The error word that starts the D-Bus message, and the text after it."""
    if isinstance(exc, PartsFailedError):
        cause = next(iter(exc.failed.values()))
        return _code_and_text(cause)[0], str(exc)
    if isinstance(exc, StudioError):
        if exc.code == "RPC_NOT_FOUND":
            return "NOT_SUPPORTED", "the keyboard firmware has no such feature (RPC_NOT_FOUND)"
        return "DEVICE_REFUSED", exc.code
    if isinstance(exc, NotSupported):
        return "NOT_SUPPORTED", str(exc)
    if isinstance(exc, views.BadArgument):
        return "BAD_ARGUMENT", str(exc)
    if isinstance(exc, TimeoutError):
        return "TIMEOUT", str(exc)
    if isinstance(exc, ConnectionLost):
        return "DISCONNECTED", str(exc)
    return type(exc).__name__, str(exc)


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
    def __init__(
        self,
        bus_name: dbus.service.BusName,
        scheduler: Scheduler,
        config_file: Path | None = None,
        proc: games.ProcReader | None = None,
    ) -> None:
        super().__init__(bus_name, OBJECT_PATH)
        self._config_file = config_file if config_file is not None else config.config_path()
        self.settings = config.load(self._config_file)
        self.focus: games.Focus | None = None
        self._proc: games.ProcReader = proc if proc is not None else games.LinuxProc()
        self._auto = policy.AutoGameLayer()
        self._state = StateBoard(scheduler, on_change=self.StateChanged, wait_timeout=WAIT_TIMEOUT)
        self.devices = DeviceManager(scheduler, on_change=self.publish)

    def publish(self) -> None:
        drive_auto_game(self._auto, self.devices, self.settings, self.focus)
        self._state.update(state_body(self.devices, self.settings, self.focus))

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

    # --- focus input (kwin/focus.js) and layer commands ----------------------

    @dbus.service.method(INTERFACE, in_signature="isss", out_signature="")
    def FocusChanged(self, pid: int, resource_class: str, resource_name: str, caption: str) -> None:
        """Called by kwin/focus.js on each window activation. Only the class is classified.

        resource_name and caption are not kept: window titles can show private text.
        """
        info = games.classify(int(pid), str(resource_class), self._proc)
        self.focus = games.Focus(str(resource_class), info)
        self.publish()

    @dbus.service.method(INTERFACE, in_signature="uu", out_signature="s")
    def SetLayer(self, op: int, layer_id: int) -> str:
        """Send one layer command: 1 activate, 2 deactivate, 3 to-layer. For tests and a later UI."""
        try:
            self.devices.send_layer_command(int(op), int(layer_id))
        except CommandRefused as exc:
            raise MonitorError(f"{exc.code}: {exc}") from exc
        return _ok(None)

    # --- settings (config.json) and the editor ------------------------------

    @dbus.service.method(INTERFACE, in_signature="b", out_signature="s")
    def SetAutoGame(self, enabled: bool) -> str:
        self._store(replace(self.settings, auto_game_enabled=bool(enabled)))
        return _ok(None)

    @dbus.service.method(INTERFACE, in_signature="u", out_signature="s")
    def SetGameLayer(self, layer_id: int) -> str:
        layer = int(layer_id)
        session = self.devices.session
        keymap = session.known_keymap() if session is not None else None
        if config.unknown_game_layer(layer, keymap.layers if keymap is not None else None):
            raise MonitorError(f"UNKNOWN_LAYER: the keymap has no layer {layer}")
        self._store(replace(self.settings, game_layer_id=layer))
        return _ok(None)

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s")
    def OpenEditor(self) -> str:
        launch_editor()
        return _ok(None)

    def _store(self, settings: config.Settings) -> None:
        try:
            config.save(self._config_file, settings)
        except OSError as exc:
            raise MonitorError(f"WRITE_FAILED: {self._config_file}: {exc}") from exc
        self.settings = settings
        self.publish()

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
        """Save the keymap and the combos. On a failure the message names each part."""
        self._with_session(lambda s: s.save_changes(), _ok, reply_handler, error_handler)

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def DiscardChanges(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        """Discard the unsaved keymap and combo changes. On a failure the message names each part."""
        self._with_session(lambda s: s.discard_changes(), _ok, reply_handler, error_handler)

    # --- combos (fork subsystem 6) -------------------------------------------

    @dbus.service.method(INTERFACE, in_signature="", out_signature="s", async_callbacks=_ASYNC)
    def GetCombos(self, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(
            lambda s: s.combos(), lambda value: _text(views.combos(value)), reply_handler, error_handler
        )

    @dbus.service.method(INTERFACE, in_signature="s", out_signature="s", async_callbacks=_ASYNC)
    def SetCombo(self, combo_json: str, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        """combo_json is a combo object with its slot "index". RAM only until SaveChanges."""
        try:
            index, combo = views.indexed_combo_from_json(views.parse_json_text(combo_json))
        except views.BadArgument as exc:
            error_handler(_dbus_error(exc))
            return
        self._with_session(lambda s: s.set_combo(index, combo), _ok, reply_handler, error_handler)

    @dbus.service.method(INTERFACE, in_signature="s", out_signature="s", async_callbacks=_ASYNC)
    def AddCombo(self, combo_json: str, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        """combo_json is a combo object. The keyboard picks the lowest free slot. Replies {index}."""
        try:
            combo = views.combo_from_json(views.parse_json_text(combo_json))
        except views.BadArgument as exc:
            error_handler(_dbus_error(exc))
            return
        self._with_session(
            lambda s: s.add_combo(combo),
            lambda details: _text(views.combo_added(details)),
            reply_handler,
            error_handler,
        )

    @dbus.service.method(INTERFACE, in_signature="u", out_signature="s", async_callbacks=_ASYNC)
    def RemoveCombo(self, index: int, reply_handler: Callable[[str], None], error_handler: Callable[..., None]) -> None:
        self._with_session(lambda s: s.remove_combo(int(index)), _ok, reply_handler, error_handler)


def run_service(*, use_kwin: bool = True) -> int:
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
    focus_script = kwin.FocusScript(kwin.DBusKWin(session_bus)) if use_kwin else None
    if focus_script is not None:
        focus_script.load().add_done_callback(log_failure("KWin focus script"))
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, _quit(loop))
    log.info("serving %s at %s", BUS_NAME, OBJECT_PATH)
    try:
        loop.run()
    finally:
        if focus_script is not None:
            focus_script.unload_now()
    return 0


def _quit(loop: GLib.MainLoop) -> Callable[[], bool]:
    def quit_loop() -> bool:
        loop.quit()
        return False

    return quit_loop
