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

from PySide6.QtCore import QEvent, QObject, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtQml import QQmlEngine, QQmlExpression  # noqa: E402

from zmkeditor.app import create_application, load_window  # noqa: E402
from zmkeditor.backend import EditorBackend  # noqa: E402

from .fakes import FakeBus, FakeDaemon, two_combos  # noqa: E402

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
        cls.app = create_application([])  # the same style and icon as the editor
        qInstallMessageHandler(_collect)

    @classmethod
    def tearDownClass(cls) -> None:
        qInstallMessageHandler(None)

    def setUp(self) -> None:
        WARNINGS.clear()
        self.daemon = FakeDaemon(combos=two_combos())
        self.bus = FakeBus(self.daemon)
        self.backend = EditorBackend(self.bus)  # type: ignore[arg-type]
        self.engine = QQmlEngine()
        self.root = load_window(self.engine, self.backend)
        self.addCleanup(self._close)
        self.backend.reload()
        self._settle(lambda: self.backend.status == "ready")

    def _close(self) -> None:
        """Delete the window and its engine now. The Kirigami singletons belong to the engine."""
        self.root.close()
        self.root.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.engine.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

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
        self.assertEqual(self.ask(f'{first}.label.kind'), "holdTap")
        self.assertEqual(self.ask(f'walk({first}, "keyCapText", [])[0].text'), "Esc")
        self.assertEqual(self.ask(f'walk({first}, "keyCapHold", [])[0].text'), "`")
        self.assertEqual(self.ask(f'walk({first}, "keyCapHold", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "statusPanel", [])[0].visible'), False)

    def test_keycaps_show_the_hold_line_only_for_hold_tap_and_layer_keys(self) -> None:
        cap = 'walk(contentItem, "keyCap", []).filter(function (c) { return c.index === %d; })[0]'
        self.assertEqual(self.ask(f'walk({cap % 1}, "keyCapHold", [])[0].visible'), False)
        self.assertEqual(self.ask(f'{cap % 54}.label.kind'), "layer")
        self.assertEqual(self.ask(f'walk({cap % 54}, "keyCapText", [])[0].text'), "MO raise")
        self.assertEqual(self.ask(f'walk({cap % 54}, "keyCapHold", [])[0].visible'), False)
        self.assertEqual(self.ask(f'{cap % 25}.label.kind'), "holdTap")
        self.assertEqual(self.ask(f'walk({cap % 25}, "keyCapText", [])[0].text'), "A")
        self.assertEqual(self.ask(f'walk({cap % 25}, "keyCapHold", [])[0].text'), "Meta")

    def test_keycap_labels_use_qt_rendering_so_rotated_keys_stay_smooth(self) -> None:
        qt_rendering = 0  # QQuickText::QtRendering; the Text enum is not visible from a bare expression
        for name in ("keyCapText", "keyCapHold"):
            texts = f'walk(contentItem, "{name}", [])'
            self.assertGreater(self.ask(f"{texts}.length"), 0, name)
            other = self.ask(f"{texts}.filter(function (t) {{ return t.renderType !== {qt_rendering}; }}).length")
            self.assertEqual(other, 0, name)

    def test_key_click_opens_the_binding_panel_with_the_hid_picker(self) -> None:
        self.assertEqual(self.ask('walk(contentItem, "bindingPanel", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "panelPlaceholder", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "panelScroll", [])[0].visible'), False)
        self.backend.selectKey(1)
        self._settle(lambda: self.ask('walk(contentItem, "panelScroll", [])[0].visible') is True)
        self.assertEqual(self.ask('walk(contentItem, "panelPlaceholder", [])[0].visible'), False)
        self.assertEqual(self.ask('walk(contentItem, "panelTitle", [])[0].text'), "Key 1 \u00b7 default")
        self.assertEqual(self.ask('walk(contentItem, "hidPicker1", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "hidPicker2", [])[0].visible'), False)
        self.assertEqual(self.ask('walk(contentItem, "hidResults", []).length'), 2)
        self.assertEqual(self.ask('walk(contentItem, "hidCurrent", [])[0].text'), "Current: 1")

    def test_daemon_missing_shows_the_status_panel(self) -> None:
        self.daemon.down = True
        self.backend.reload()
        self._settle(lambda: self.backend.status == "daemonMissing")
        self.assertEqual(self.ask('walk(contentItem, "statusPanel", [])[0].visible'), True)
        self.assertEqual(self.ask('walk(contentItem, "statusPanel", [])[0].text'), "Daemon not running")
        self.assertEqual(self.ask('walk(contentItem, "layerBar", [])[0].visible'), False)

    def test_closing_with_unsaved_changes_asks_first(self) -> None:
        self.daemon.unsaved = True
        self.bus.stateChanged.emit(json.dumps(self.daemon.state()))
        self.assertTrue(self.backend.unsaved)
        dialog = self.root.findChildren(QObject, "closeDialog")[0]
        self.root.close()
        self._settle(lambda: dialog.property("opened") is True)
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
        self._settle(lambda: dialog.property("opened") is True)
        self.assertEqual(len(self.backend.layers), 4)

    def test_combos_tab_lists_two_combos_with_the_keymap_hidden(self) -> None:
        self.assertEqual(self.ask('walk(contentItem, "editorRow", [])[0].visible'), True)
        self.backend.selectPage("combos")
        self._settle(lambda: self.ask('walk(contentItem, "combosPage", []).length') == 1)
        self.assertEqual(self.ask('walk(contentItem, "editorRow", [])[0].visible'), False)
        self.assertEqual(self.ask('walk(contentItem, "comboRow", []).length'), 2)
        self.assertEqual(self.ask('walk(walk(contentItem, "comboRow", [])[1], "comboOutput", [])[0].text'), "A")
        self.assertEqual(self.ask('walk(contentItem, "comboCount", [])[0].text'), "2 of 64 combos")
        self.assertEqual(self.ask('walk(contentItem, "comboEditor", [])[0].visible'), False)
        self.assertEqual(self.ask('walk(header, "combosTab", [])[0].visible'), True)

    def test_editing_a_combo_marks_its_keys_and_saves_the_change(self) -> None:
        self.backend.selectPage("combos")
        self.backend.editCombo(0)
        self._settle(lambda: self.ask('walk(contentItem, "comboEditor", [])[0].visible') is True)
        self.assertEqual(self.ask('walk(contentItem, "comboTitle", [])[0].text'), "Combo 0")
        self.assertEqual(self.ask('walk(contentItem, "comboKeysLabel", [])[0].text'), "Keys picked: 2 (2 to 4)")
        marked = 'walk(walk(contentItem, "comboBoard", [])[0], "keyCap", []).filter(function (c) { return c.marked; })'
        self.assertEqual(self.ask(f"{marked}.length"), 2)
        self.backend.toggleComboKey(5)
        self._settle(lambda: self.ask(f"{marked}.length") == 3)
        self.assertEqual(self.ask('walk(contentItem, "comboKeysLabel", [])[0].text'), "Keys picked: 3 (2 to 4)")
        self.act('walk(contentItem, "comboLayer1", [])[0].click()')
        self._settle(lambda: self.backend.comboDraft["layersMask"] == 2)
        self._settle(lambda: self.ask('walk(contentItem, "saveComboButton", [])[0].enabled') is True)
        self.act('walk(contentItem, "saveComboButton", [])[0].click()')
        self._settle(lambda: self.backend.canWrite and not self.backend.comboDraft["active"])
        writes = [call for call in self.daemon.write_calls() if call[0] == "SetCombo"]
        self.assertEqual(len(writes), 1)
        body = json.loads(writes[0][1][0][1])
        self.assertEqual((body["index"], body["keyPositions"], body["layers"]), (0, [0, 1, 5], 2))
        self.assertEqual(self.ask('walk(contentItem, "comboEditor", [])[0].visible'), False)
        self.app.processEvents()
        self.assertEqual(WARNINGS, [])

    def test_delete_button_asks_first(self) -> None:
        self.backend.selectPage("combos")
        self.backend.editCombo(5)
        self._settle(lambda: self.ask('walk(contentItem, "deleteComboButton", [])[0].enabled') is True)
        self.act('walk(contentItem, "deleteComboButton", [])[0].click()')
        dialog = self.root.findChildren(QObject, "deleteComboDialog")[0]
        self._settle(lambda: dialog.property("opened") is True)
        self.assertEqual(self.backend.comboDraft["index"], 5)
        self.assertEqual(len(self.backend.combos), 2)

    def test_old_firmware_hides_the_combos_tab(self) -> None:
        self.daemon.combos_supported = False
        self.backend.reload()
        self._settle(lambda: self.backend.status == "ready")
        self.assertEqual(self.ask('walk(header, "combosTab", [])[0].visible'), False)
        self.backend.selectPage("combos")
        self.assertEqual(self.backend.page, "keymap")

    def test_rename_asks_for_a_valid_name_and_shows_the_error(self) -> None:
        self.act('walk(contentItem, "renameButton", [])[0].click()')
        dialog = self.root.findChildren(QObject, "renameDialog")[0]
        field = self.root.findChildren(QObject, "layerNameField")[0]
        error = self.root.findChildren(QObject, "layerNameError")[0]
        self._settle(lambda: dialog.property("opened") is True)
        self.assertEqual(field.property("text"), "default")
        self.assertEqual(error.property("visible"), False)
        field.setProperty("text", "   ")
        self.app.processEvents()
        self.assertEqual(error.property("visible"), True)
        self.assertEqual(error.property("text"), self.backend.layerNameError("   "))
        field.setProperty("text", "x" * (self.backend.maxLayerNameLength + 1))
        self.app.processEvents()
        self.assertEqual(error.property("visible"), True)
        field.setProperty("text", "upper")
        self.app.processEvents()
        self.assertEqual(error.property("visible"), False)
        self.assertEqual(self.ask('walk(contentItem, "layerBar", [])[0].visible'), True)

    def test_no_qml_warnings(self) -> None:
        self.backend.selectKey(54)
        self._settle(lambda: self.backend.selectedKey == 54)
        self.app.processEvents()
        self.assertEqual(WARNINGS, [])


if __name__ == "__main__":
    unittest.main()
