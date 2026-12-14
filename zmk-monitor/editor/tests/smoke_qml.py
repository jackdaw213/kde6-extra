"""Offscreen smoke test: the QML window loads, draws the Sofle keymap and reacts to a key click.

The window gets the real EditorBackend, and the backend gets a FakeBus that answers from the
Sofle fixture. Nothing is shown on a screen (QT_QPA_PLATFORM=offscreen). Run with:
  QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s editor/tests -t editor -p 'smoke_*.py'

Repeater delegates are visual items without QObject parents, so the test asks QML for them:
a small JavaScript walker finds items by objectName in the visual tree.
"""

import json
import os
import time
import unittest
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlEngine, QQmlExpression  # noqa: E402

from zmkeditor.app import load_window  # noqa: E402
from zmkeditor.backend import EditorBackend  # noqa: E402

from .fakes import FakeBus, FakeDaemon  # noqa: E402

WARNINGS: list[str] = []
WALK = """
function walk(item, name, out) {
    if (item.objectName === name) { out.push(item) }
    for (var i = 0; i < item.children.length; ++i) { walk(item.children[i], name, out) }
    return out
}
"""


def _collect(mode: QtMsgType, _context: Any, message: str) -> None:
    if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
        WARNINGS.append(message)


class QmlSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        qInstallMessageHandler(_collect)

    @classmethod
    def tearDownClass(cls) -> None:
        qInstallMessageHandler(None)

    def setUp(self) -> None:
        WARNINGS.clear()
        self.daemon = FakeDaemon()
        self.bus = FakeBus(self.daemon)
        self.backend = EditorBackend(self.bus)  # type: ignore[arg-type]
        self.engine = QQmlEngine()
        self.root = load_window(self.engine, self.backend)
        self.addCleanup(self._close)
        self.backend.reload()
        self._settle(lambda: self.backend.status == "ready")

    def _close(self) -> None:
        self.root.close()
        self.root.deleteLater()
        self.app.processEvents()

    def _settle(self, done: Any, timeout: float = 10.0) -> None:
        """Run the Qt loop and answer the fake bus until done() is true."""
        deadline = time.monotonic() + timeout
        while not done():
            self.bus.deliver()
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail("the window did not settle")
        self.app.processEvents()

    def ask(self, body: str) -> Any:
        """Evaluate a QML expression in the window. body may call walk(contentItem, name, [])."""
        value, undefined = self._evaluate(body)
        self.assertFalse(undefined, body)
        return value

    def act(self, body: str) -> None:
        """Run a QML action (for example a button click). The expression must not fail."""
        self._evaluate(body)

    def _evaluate(self, body: str) -> tuple[Any, bool]:
        expression = "(function () {" + WALK + " return (" + body + "); })()"
        expr = QQmlExpression(self.engine.rootContext(), self.root, expression)
        value, undefined = expr.evaluate()
        self.assertFalse(expr.hasError(), body)
        return value, undefined

    def test_window_draws_sixty_keys_and_the_first_key_shows_grave_escape(self) -> None:
        self.assertEqual(self.ask('walk(contentItem, "keyCap", []).length'), 60)
        first = 'walk(contentItem, "keyCap", []).filter(function (c) { return c.index === 0; })[0]'
        self.assertEqual(self.ask(f'{first}.label.text'), "`\nEsc")
        self.assertEqual(self.ask(f'walk({first}, "keyCapText", [])[0].text'), "`\nEsc")
        self.assertEqual(self.ask('walk(contentItem, "statusPanel", [])[0].visible'), False)

    def test_key_click_opens_the_binding_panel_with_the_hid_picker(self) -> None:
        self.assertEqual(self.ask('walk(contentItem, "bindingPanel", [])[0].visible'), False)
        self.backend.selectKey(1)
        self._settle(lambda: self.ask('walk(contentItem, "bindingPanel", [])[0].visible') is True)
        self.assertEqual(self.ask('walk(contentItem, "panelTitle", [])[0].text'), "Key 1")
        self.assertEqual(self.ask('walk(contentItem, "hidPicker1", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "hidPicker2", [])[0].visible'), False)
        self.assertEqual(self.ask('walk(contentItem, "hidResults", []).length'), 2)
        self.assertEqual(self.ask('walk(contentItem, "hidCurrent", [])[0].text'), "Key: 1")

    def test_daemon_missing_shows_the_status_panel(self) -> None:
        self.daemon.down = True
        self.backend.reload()
        self._settle(lambda: self.backend.status == "daemonMissing")
        self.assertEqual(self.ask('walk(contentItem, "statusPanel", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "statusTitle", [])[0].text'), "Daemon not running")
        self.assertEqual(self.ask('walk(contentItem, "layerBar", [])[0].visible'), False)

    def test_closing_with_unsaved_changes_asks_first(self) -> None:
        self.daemon.unsaved = True
        self.bus.stateChanged.emit(json.dumps(self.daemon.state()))
        self.assertTrue(self.backend.unsaved)
        dialog = self.root.findChildren(QObject, "closeDialog")[0]
        self.root.close()
        self.app.processEvents()
        self.assertTrue(dialog.property("opened"))
        self.assertTrue(self.root.isVisible())

    def test_apply_button_sends_the_binding(self) -> None:
        self.backend.selectKey(1)
        self.backend.setDraftHid(1, 0x00070005, 0x02)  # Shift + B
        self._settle(lambda: self.ask('walk(contentItem, "applyButton", [])[0].enabled') is True)
        self.act('walk(contentItem, "applyButton", [])[0].click()')
        self._settle(lambda: self.backend.canWrite)
        writes = [call for call in self.daemon.write_calls() if call[0] == "SetBinding"]
        self.assertEqual(writes, [("SetBinding", (("u", 0), ("i", 1), ("i", 6), ("u", 0x02070005), ("u", 0)))])
        footer_label = self.root.findChildren(QObject, "unsavedLabel")[0]  # the footer is not in the content item
        self.assertEqual(footer_label.property("text"), "Unsaved changes")

    def test_remove_button_asks_before_it_removes_the_layer(self) -> None:
        self.act('walk(contentItem, "removeLayerButton", [])[0].click()')
        dialog = self.root.findChildren(QObject, "removeDialog")[0]
        self.assertTrue(dialog.property("opened"))
        self.assertEqual(len(self.backend.layers), 4)

    def test_no_qml_warnings(self) -> None:
        self.backend.selectKey(54)
        self._settle(lambda: self.backend.selectedKey == 54)
        self.app.processEvents()
        self.assertEqual(WARNINGS, [])


if __name__ == "__main__":
    unittest.main()
