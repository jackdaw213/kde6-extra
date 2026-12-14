import sys
import tempfile
import unittest
from pathlib import Path

from zmkmon.service import EDITOR_SCRIPT, MonitorError, launch_editor


class FakeSpawn:
    def __init__(self, error: BaseException | None = None) -> None:
        self.error = error
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, argv: list[str], **kwargs: object) -> None:
        self.calls.append((argv, kwargs))
        if self.error is not None:
            raise self.error


class LaunchEditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.script = Path(self._dir.name) / "zmk_editor.py"

    def test_default_script_is_the_editor_in_the_zmk_monitor_folder(self) -> None:
        self.assertEqual(EDITOR_SCRIPT.name, "zmk_editor.py")
        self.assertEqual(EDITOR_SCRIPT.parent.name, "editor")
        self.assertEqual(EDITOR_SCRIPT.parent.parent.name, "zmk-monitor")

    def test_missing_script_raises_no_editor(self) -> None:
        spawn = FakeSpawn()
        with self.assertRaises(MonitorError) as caught:
            launch_editor(self.script, spawn)
        self.assertTrue(caught.exception.get_dbus_message().startswith("NO_EDITOR"))
        self.assertEqual(spawn.calls, [])

    def test_a_folder_in_place_of_the_script_raises_no_editor(self) -> None:
        self.script.mkdir()
        with self.assertRaises(MonitorError) as caught:
            launch_editor(self.script, FakeSpawn())
        self.assertTrue(caught.exception.get_dbus_message().startswith("NO_EDITOR"))

    def test_existing_script_starts_a_detached_python_process_without_a_shell(self) -> None:
        self.script.write_text("", encoding="utf-8")
        spawn = FakeSpawn()
        launch_editor(self.script, spawn)
        self.assertEqual(len(spawn.calls), 1)
        argv, kwargs = spawn.calls[0]
        self.assertEqual(argv, [sys.executable, str(self.script)])
        self.assertIs(kwargs["start_new_session"], True)
        self.assertNotIn("shell", kwargs)

    def test_spawn_failure_raises_spawn_failed(self) -> None:
        self.script.write_text("", encoding="utf-8")
        with self.assertRaises(MonitorError) as caught:
            launch_editor(self.script, FakeSpawn(OSError("exec format error")))
        self.assertTrue(caught.exception.get_dbus_message().startswith("SPAWN_FAILED"))


if __name__ == "__main__":
    unittest.main()
