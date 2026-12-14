import re
import unittest
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from zmkmon import service
from zmkmon.kwin import (
    FOCUS_SCRIPT,
    SCRIPT_IFACE,
    SCRIPT_NAME,
    SCRIPTING_IFACE,
    SCRIPTING_PATH,
    DBusKWin,
    FocusScript,
    ScriptError,
)

ROOT = Path(__file__).resolve().parents[2]


class FakeKWin:
    """Answers the KWin Scripting calls. loadScript returns script_id (or -1 when refused)."""

    def __init__(self, *, loaded: bool = False, script_id: int = 7, down: bool = False) -> None:
        self.loaded = loaded
        self.script_id = script_id
        self.down = down  # the call itself fails, like a missing KWin service
        self.fail_method: str | None = None
        self.calls: list[tuple[str, str, str, tuple[Any, ...]]] = []

    def _answer(self, method: str, args: tuple[Any, ...]) -> Any:
        if method == self.fail_method:
            raise RuntimeError(f"{method} failed")
        if method == "isScriptLoaded":
            return self.loaded
        if method == "unloadScript":
            was = self.loaded
            self.loaded = False
            return was
        if method == "loadScript":
            if self.script_id < 0:
                return -1
            self.loaded = True
            return self.script_id
        return None

    def call(self, path: str, iface: str, method: str, signature: str, *args: Any) -> Future[Any]:
        assert len(signature) == len(args), (method, signature, args)
        self.calls.append((path, iface, method, args))
        if self.down:
            raise ConnectionError("org.kde.KWin is not on the bus")
        future: Future[Any] = Future()
        try:
            future.set_result(self._answer(method, args))
        except Exception as exc:
            future.set_exception(exc)
        return future

    def call_now(self, path: str, iface: str, method: str, signature: str, *args: Any) -> Any:
        assert len(signature) == len(args), (method, signature, args)
        self.calls.append((path, iface, method, args))
        if self.down:
            raise ConnectionError("org.kde.KWin is not on the bus")
        return self._answer(method, args)

    def methods(self) -> list[str]:
        return [method for _, _, method, _ in self.calls]


class FocusScriptTest(unittest.TestCase):
    def test_loads_the_file_and_runs_the_script_object(self) -> None:
        kwin = FakeKWin(loaded=False, script_id=7)
        script = FocusScript(kwin)
        script.load().result()
        self.assertEqual(kwin.methods(), ["isScriptLoaded", "loadScript", "run"])
        self.assertEqual(
            kwin.calls[1],
            (SCRIPTING_PATH, SCRIPTING_IFACE, "loadScript", (str(FOCUS_SCRIPT), SCRIPT_NAME)),
        )
        self.assertEqual(kwin.calls[2], ("/Scripting/Script7", SCRIPT_IFACE, "run", ()))
        self.assertEqual(script.script_id, 7)

    def test_older_copy_is_unloaded_before_the_new_one_loads(self) -> None:
        kwin = FakeKWin(loaded=True, script_id=9)
        FocusScript(kwin).load().result()
        self.assertEqual(kwin.methods(), ["isScriptLoaded", "unloadScript", "loadScript", "run"])
        self.assertEqual(kwin.calls[1][3], (SCRIPT_NAME,))
        self.assertEqual(kwin.calls[3][0], "/Scripting/Script9")

    def test_refused_script_is_an_error_and_never_runs(self) -> None:
        kwin = FakeKWin(script_id=-1)
        future = FocusScript(kwin).load()
        with self.assertRaises(ScriptError):
            future.result()
        self.assertNotIn("run", kwin.methods())

    def test_failed_run_is_an_error(self) -> None:
        kwin = FakeKWin()
        kwin.fail_method = "run"
        with self.assertRaises(RuntimeError):
            FocusScript(kwin).load().result()

    def test_missing_kwin_is_an_error_on_the_future_not_an_exception(self) -> None:
        kwin = FakeKWin(down=True)
        future = FocusScript(kwin).load()
        self.assertIsInstance(future.exception(), ConnectionError)

    def test_unload_at_exit_is_by_name_and_synchronous(self) -> None:
        kwin = FakeKWin(loaded=True)
        script = FocusScript(kwin)
        script.load().result()
        script.unload_now()
        self.assertEqual(kwin.calls[-1], (SCRIPTING_PATH, SCRIPTING_IFACE, "unloadScript", (SCRIPT_NAME,)))
        self.assertFalse(kwin.loaded)
        self.assertIsNone(script.script_id)

    def test_unload_failure_is_logged_not_raised(self) -> None:
        kwin = FakeKWin(down=True)
        with self.assertLogs("zmkmon.kwin", level="WARNING"):
            FocusScript(kwin).unload_now()


class FocusScriptFileTest(unittest.TestCase):
    def test_the_script_file_is_kwin_focus_js_in_the_gate_folder(self) -> None:
        self.assertEqual(FOCUS_SCRIPT, ROOT / "kwin" / "focus.js")
        self.assertTrue(FOCUS_SCRIPT.is_file())


class FocusContractTest(unittest.TestCase):
    """The script and the daemon must agree on the D-Bus call."""

    def setUp(self) -> None:
        self.source = FOCUS_SCRIPT.read_text(encoding="utf-8")

    def test_script_calls_the_daemon_focus_method(self) -> None:
        match = re.search(
            r'callDBus\(\s*"([^"]+)",\s*"([^"]+)",\s*"([^"]+)",\s*"([^"]+)"', self.source
        )
        self.assertIsNotNone(match, "callDBus with the zmkmonitor service not found")
        assert match is not None
        self.assertEqual(match.groups(), (service.BUS_NAME, service.OBJECT_PATH, service.INTERFACE, "FocusChanged"))

    def test_focus_method_signature_matches_the_script_arguments(self) -> None:
        method = service.MonitorService.FocusChanged
        self.assertEqual(method._dbus_in_signature, "isss")  # pid, class, name, caption

    def test_script_reports_on_activation_and_once_at_start(self) -> None:
        self.assertIn("workspace.windowActivated.connect(report)", self.source)
        self.assertIn("report(workspace.activeWindow)", self.source)

    def test_no_window_sends_pid_zero_and_empty_strings(self) -> None:
        self.assertIn("var pid = 0;", self.source)
        self.assertIn('var resourceClass = "";', self.source)


if __name__ == "__main__":
    unittest.main()


class RecordingBus:
    """Stands in for dbus.SessionBus: records the raw calls, answers loadScript with 7."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, str, str, tuple[Any, ...]]] = []

    def call_async(self, service: str, path: str, iface: str, method: str, signature: str,
                   args: tuple[Any, ...], reply_handler: Any, error_handler: Any, **_: Any) -> None:
        self.calls.append((service, path, iface, method, signature, tuple(args)))
        reply_handler(*((7,) if method == "loadScript" else (False,) if method == "isScriptLoaded" else ()))

    def call_blocking(self, service: str, path: str, iface: str, method: str, signature: str,
                      args: tuple[Any, ...], **_: Any) -> Any:
        self.calls.append((service, path, iface, method, signature, tuple(args)))
        return True


class DBusKWinTest(unittest.TestCase):
    """KWin overloads loadScript (s) and (ss): every call must carry its own signature."""

    def test_every_call_sends_an_explicit_signature(self) -> None:
        bus = RecordingBus()
        script = FocusScript(DBusKWin(bus))  # type: ignore[arg-type]
        script.load().result(timeout=1)
        script.unload_now()
        sent = {(method, signature) for _, _, _, method, signature, _ in bus.calls}
        self.assertEqual(sent, {("isScriptLoaded", "s"), ("loadScript", "ss"), ("run", ""),
                                ("unloadScript", "s")})
        for _, _, _, _, signature, args in bus.calls:
            self.assertEqual(len(signature), len(args))
