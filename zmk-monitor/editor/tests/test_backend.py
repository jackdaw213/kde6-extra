import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from zmkeditor.backend import EditorBackend
from zmkeditor.texts import ERROR_NAME
from zmkmon import hid

from .fakes import DaemonFault, FakeBus, FakeDaemon
from .support import load_fixture


class EditorBackendTest(unittest.TestCase):
    def make(self, daemon: FakeDaemon | None = None) -> tuple[EditorBackend, FakeBus, FakeDaemon]:
        daemon = daemon if daemon is not None else FakeDaemon()
        bus = FakeBus(daemon)
        backend = EditorBackend(bus)  # type: ignore[arg-type]
        self.operations: list[tuple[str, bool, str]] = []
        backend.operationDone.connect(lambda op, ok, text: self.operations.append((op, ok, text)))
        return backend, bus, daemon

    def loaded(self, daemon: FakeDaemon | None = None) -> tuple[EditorBackend, FakeBus, FakeDaemon]:
        backend, bus, daemon = self.make(daemon)
        backend.reload()
        bus.deliver()
        self.assertEqual(backend.status, "ready", backend.statusText)
        return backend, bus, daemon


class LoadTest(EditorBackendTest):
    def test_start_reads_five_things_and_shows_the_fixture(self) -> None:
        backend, bus, daemon = self.make()
        backend.reload()
        self.assertEqual(backend.status, "loading")
        self.assertEqual(bus.deliver(), 5)
        self.assertEqual(
            [method for method, _ in daemon.calls],
            ["GetState", "GetPhysicalLayouts", "GetKeymap", "GetBehaviors", "GetCombos"],
        )
        self.assertEqual(backend.status, "ready")
        self.assertEqual(backend.deviceName, "Sofle")
        self.assertTrue(backend.connected)
        self.assertTrue(backend.canWrite)
        self.assertEqual([layer["name"] for layer in backend.layers], ["default", "lower", "raise", "adjust"])
        self.assertEqual(backend.keyCount, 60)
        self.assertEqual(len(backend.keyLabels), 60)
        first = backend.keyLabels[0]
        self.assertEqual((first["text"], first["kind"], first["tap"], first["hold"]), ("`\nEsc", "holdTap", "Esc", "`"))
        self.assertIn("Hold: `", first["tooltip"])
        self.assertEqual(backend.currentLayer, 0)
        self.assertEqual(backend.availableLayers, 0)

    def test_behavior_choices_are_sorted_by_name(self) -> None:
        backend, _, _ = self.loaded()
        names = [choice["name"] for choice in backend.behaviorChoices]
        self.assertEqual(names, sorted(names, key=str.casefold))
        self.assertEqual(len(names), 28)

    def test_not_connected_state(self) -> None:
        backend, bus, _ = self.make(FakeDaemon(connected=False))
        backend.reload()
        bus.deliver()
        self.assertEqual(backend.status, "notConnected")
        self.assertEqual(backend.statusTitle, "Keyboard not connected")
        self.assertFalse(backend.canWrite)

    def test_daemon_missing_state(self) -> None:
        daemon = FakeDaemon()
        daemon.down = True
        backend, bus, _ = self.make(daemon)
        backend.reload()
        bus.deliver()
        self.assertEqual(backend.status, "daemonMissing")
        self.assertEqual(backend.statusTitle, "Daemon not running")
        self.assertIn("python3 -m zmkmon", backend.statusText)

    def test_two_reloads_leave_the_last_answer(self) -> None:
        backend, bus, daemon = self.make()
        backend.reload()
        backend.reload()
        self.assertEqual(bus.deliver(), 10)
        self.assertEqual(backend.status, "ready")
        self.assertEqual(len(backend.keyLabels), 60)

    def test_daemon_data_that_does_not_parse_is_an_error(self) -> None:
        backend, bus, daemon = self.make()
        original = daemon.handle

        def broken(method: str, args: Any) -> str:
            if method == "GetKeymap":
                return json.dumps({"layers": "nope"})
            return original(method, args)

        daemon.handle = broken  # type: ignore[method-assign]
        backend.reload()
        bus.deliver()
        self.assertEqual(backend.status, "error")
        self.assertIn("does not understand", backend.statusText)


class SelectionTest(EditorBackendTest):
    def test_select_key_shows_the_draft_with_its_controls(self) -> None:
        backend, _, _ = self.loaded()
        backend.selectKey(54)  # default layer: Momentary Layer to the raise layer (ID 2)
        draft = backend.draft
        self.assertTrue(draft["active"])
        self.assertEqual(draft["keyIndex"], 54)
        first, second = draft["controls"]
        self.assertEqual(first["kind"], "layerId")
        self.assertEqual(first["label"], "Layer")
        self.assertEqual(first["value"], 2)
        self.assertEqual(first["index"], 2)
        self.assertEqual(first["text"], "raise")
        self.assertEqual(second["kind"], "none")
        self.assertEqual(draft["errors"], [])
        self.assertTrue(draft["valid"])

    def test_layer_switch_clears_the_selection(self) -> None:
        backend, _, _ = self.loaded()
        backend.selectKey(3)
        backend.selectLayer(1)
        self.assertEqual(backend.selectedKey, -1)
        self.assertFalse(backend.draft["active"])

    def test_bad_key_index_clears_the_selection(self) -> None:
        backend, _, _ = self.loaded()
        backend.selectKey(3)
        backend.selectKey(999)
        self.assertEqual(backend.selectedKey, -1)

    def test_hid_items_respect_the_keyboard_maximum(self) -> None:
        backend, _, _ = self.loaded()
        items = backend.hidItems("", 0x1E, 0)
        self.assertTrue(items)
        for item in items:
            fields = hid.split(item["value"])
            self.assertEqual(fields.page, 0x07)
            self.assertLessEqual(fields.usage, 0x1E)

    def test_board_geometry_has_every_key(self) -> None:
        backend, _, _ = self.loaded()
        board = backend.boardGeometry(900.0, 400.0)
        self.assertEqual(len(board["keys"]), 60)
        self.assertEqual(board["keys"][53]["angle"], 12.0)

    def test_board_unit_is_the_pixel_size_of_one_key(self) -> None:
        backend, _, _ = self.loaded()
        board = backend.boardGeometry(900.0, 400.0)
        self.assertGreater(board["unit"], 0)
        self.assertAlmostEqual(board["keys"][0]["width"], board["unit"], delta=0.01)

    def test_key_labels_carry_the_kind_and_the_two_labels(self) -> None:
        backend, _, _ = self.loaded()
        kinds = {index: backend.keyLabels[index]["kind"] for index in (0, 1, 25, 54, 59)}
        self.assertEqual(kinds, {0: "holdTap", 1: "key", 25: "holdTap", 54: "layer", 59: "key"})
        self.assertEqual(backend.keyLabels[54]["tap"], "MO raise")
        self.assertEqual(backend.keyLabels[54]["hold"], "")
        self.assertEqual(backend.keyLabels[25]["tap"], "A")
        self.assertEqual(backend.keyLabels[25]["hold"], "Meta")

    def test_modifier_boxes_have_a_side_and_a_modifier(self) -> None:
        backend, _, _ = self.loaded()
        boxes = backend.hidModifiers
        self.assertEqual(len(boxes), 8)
        self.assertEqual(
            [(box["side"], box["modifier"]) for box in boxes[:4]],
            [("Left", "Ctrl"), ("Left", "Shift"), ("Left", "Alt"), ("Left", "GUI")],
        )
        self.assertEqual((boxes[7]["side"], boxes[7]["modifier"], boxes[7]["bit"]), ("Right", "GUI", 0x80))


class WriteTest(EditorBackendTest):
    def test_apply_sends_typed_arguments_and_reads_the_keymap_again(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.selectKey(1)
        backend.setDraftHid(1, 0x00070004, 0x02)  # Shift + A
        backend.applyBinding()
        self.assertFalse(backend.canWrite)  # busy until the keymap is read again
        bus.deliver()
        call = [c for c in daemon.calls if c[0] == "SetBinding"]
        self.assertEqual(len(call), 1)
        self.assertEqual(
            call[0][1],
            (("u", 0), ("i", 1), ("i", 6), ("u", 0x02070004), ("u", 0)),
        )
        self.assertEqual(backend.keyLabels[1]["text"], "Shift+A")
        self.assertTrue(backend.unsaved)
        self.assertEqual(self.operations, [("apply", True, "")])
        self.assertTrue(backend.canWrite)

    def test_the_panel_shows_the_stored_value_after_apply(self) -> None:
        backend, bus, _ = self.loaded()
        backend.selectKey(1)
        backend.setDraftHid(1, 0x00070005, 0x02)  # Shift + B
        announced: list[dict[str, Any]] = []
        backend.draftChanged.connect(lambda: announced.append(backend.draft))
        backend.applyBinding()
        bus.deliver()
        self.assertTrue(announced, "the panel is told about the reloaded draft")
        first = backend.draft["controls"][0]
        self.assertEqual((first["hidBase"], first["hidMods"]), (0x00070005, 0x02))

    def test_invalid_draft_is_refused_before_any_call(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.selectKey(1)
        backend.setDraftHid(1, 0x00070100, 0)  # usage above the keyboard maximum
        backend.applyBinding()
        self.assertEqual(bus.deliver(), 0)
        self.assertEqual(daemon.write_calls(), [])
        self.assertIn("above the maximum", backend.errorText)

    def test_refused_write_shows_the_daemon_text(self) -> None:
        daemon = FakeDaemon()
        backend, bus, _ = self.loaded(daemon)
        backend.selectKey(1)
        original = daemon.handle

        def refuse(method: str, args: Any) -> str:
            if method == "SetBinding":
                raise DaemonFault(ERROR_NAME, "DEVICE_REFUSED: 0x12")
            return original(method, args)

        daemon.handle = refuse  # type: ignore[method-assign]
        backend.applyBinding()
        bus.deliver()
        self.assertEqual(backend.status, "ready")
        self.assertEqual(backend.errorText, "The keyboard refused the change: 0x12")
        self.assertEqual(self.operations[-1][:2], ("apply", False))
        self.assertTrue(backend.canWrite)

    def test_keyboard_lost_during_a_write_changes_the_status(self) -> None:
        daemon = FakeDaemon()
        backend, bus, _ = self.loaded(daemon)
        backend.selectKey(1)
        daemon.connected = False
        backend.applyBinding()
        bus.deliver()
        self.assertEqual(backend.status, "notConnected")
        self.assertFalse(backend.connected)

    def test_second_write_while_busy_is_refused(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.selectKey(1)
        backend.setDraftHid(1, 0x00070005, 0)
        backend.applyBinding()
        backend.saveChanges()
        self.assertEqual(backend.errorText, "Wait for the last change to finish.")
        bus.deliver()
        self.assertEqual([c[0] for c in daemon.write_calls()], ["SetBinding"])

    def test_save_and_discard(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.selectKey(1)
        backend.setDraftHid(1, 0x00070005, 0)
        backend.applyBinding()
        bus.deliver()
        backend.saveChanges()
        bus.deliver()
        self.assertFalse(backend.unsaved)
        self.assertEqual(self.operations[-1], ("save", True, ""))
        backend.discardChanges()
        bus.deliver()
        self.assertEqual(self.operations[-1], ("discard", True, ""))
        self.assertEqual([c[0] for c in daemon.write_calls()], ["SetBinding", "SaveChanges", "DiscardChanges"])

    def test_add_layer_selects_the_new_layer(self) -> None:
        backend, bus, daemon = self.loaded(FakeDaemon(available_layers=1))
        self.assertTrue(backend.canAddLayer)
        backend.addLayer()
        bus.deliver()
        self.assertEqual(len(backend.layers), 5)
        self.assertEqual(backend.currentLayer, 4)
        self.assertEqual(backend.availableLayers, 0)
        self.assertFalse(backend.canAddLayer)

    def test_add_layer_is_refused_by_the_daemon_when_full(self) -> None:
        backend, bus, _ = self.loaded(FakeDaemon(available_layers=0))
        self.assertFalse(backend.canAddLayer)
        backend.addLayer()
        bus.deliver()
        self.assertEqual(self.operations[-1][:2], ("add layer", False))

    def test_remove_layer_keeps_the_selected_layer(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.selectLayer(3)
        backend.removeLayer(1)
        bus.deliver()
        self.assertEqual([layer["name"] for layer in backend.layers], ["default", "raise", "adjust"])
        self.assertEqual(backend.currentLayer, 2)  # adjust moved from 3 to 2

    def test_move_layer_follows_the_moved_layer(self) -> None:
        backend, bus, _ = self.loaded()
        backend.moveLayer(0, 2)
        bus.deliver()
        self.assertEqual([layer["name"] for layer in backend.layers], ["lower", "raise", "default", "adjust"])
        self.assertEqual(backend.currentLayer, 2)

    def test_rename_checks_the_name_before_any_call(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.renameLayer(0, "   ")
        self.assertIn("cannot be empty", backend.errorText)
        backend.renameLayer(0, "x" * 21)
        self.assertEqual(backend.errorText, "A layer name can have at most 20 characters.")
        self.assertEqual(bus.deliver(), 0)
        self.assertEqual(daemon.write_calls(), [])
        self.assertEqual(backend.layerNameError(""), "A layer name cannot be empty.")

    def test_rename_sends_the_layer_id(self) -> None:
        backend, bus, daemon = self.loaded()
        backend.renameLayer(2, "  base  ")
        bus.deliver()
        self.assertEqual(daemon.write_calls()[0], ("RenameLayer", (("u", 2), ("s", "base"))))
        self.assertEqual(backend.layers[2]["name"], "base")


class SignalTest(EditorBackendTest):
    def test_state_signal_updates_unsaved_and_connection(self) -> None:
        backend, bus, daemon = self.loaded()
        daemon.unsaved = True
        bus.stateChanged.emit(json.dumps(daemon.state()))
        self.assertTrue(backend.unsaved)
        daemon.connected = False
        bus.stateChanged.emit(json.dumps(daemon.state()))
        self.assertEqual(backend.status, "notConnected")

    def test_connecting_again_reloads(self) -> None:
        daemon = FakeDaemon(connected=False)
        backend, bus, _ = self.make(daemon)
        backend.reload()
        bus.deliver()
        self.assertEqual(backend.status, "notConnected")
        daemon.connected = True
        bus.stateChanged.emit(json.dumps(daemon.state()))
        bus.deliver()
        self.assertEqual(backend.status, "ready")

    def test_a_state_signal_ends_a_failed_start_even_without_a_keyboard(self) -> None:
        daemon = FakeDaemon(connected=False)
        daemon.down = True
        backend, bus, _ = self.make(daemon)
        backend.reload()
        bus.deliver()
        self.assertEqual(backend.status, "daemonMissing")
        daemon.down = False
        bus.stateChanged.emit(json.dumps(daemon.state()))
        bus.deliver()
        self.assertEqual(backend.status, "notConnected")

    def test_owner_change_to_missing_daemon(self) -> None:
        backend, bus, _ = self.loaded()
        bus.ownerChanged.emit(False)
        self.assertEqual(backend.status, "daemonMissing")

    def test_owner_change_to_a_new_daemon_reloads(self) -> None:
        backend, bus, _ = self.loaded()
        bus.ownerChanged.emit(True)
        self.assertEqual(backend.status, "loading")
        bus.deliver()
        self.assertEqual(backend.status, "ready")

    def test_layers_changed_elsewhere_are_read_again(self) -> None:
        backend, bus, daemon = self.loaded()
        daemon.keymap["layers"][0]["name"] = "base"
        bus.stateChanged.emit(json.dumps(daemon.state()))
        bus.deliver()
        self.assertEqual(backend.layers[0]["name"], "base")


class BackupTest(EditorBackendTest):
    def test_backup_file_has_the_loaded_data(self) -> None:
        backend, _, _ = self.loaded()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "out.json"
            backend.writeBackup(target.as_uri())
            written = json.loads(target.read_text(encoding="utf-8"))
        fixture = load_fixture()
        self.assertEqual(written["keymap"], fixture["keymap"])
        self.assertEqual(written["behaviors"], fixture["behaviors"])
        self.assertEqual(written["physicalLayouts"], fixture["physicalLayouts"])
        self.assertEqual(written["lockState"], "UNLOCKED")
        self.assertEqual(self.operations[-1][:2], ("backup", True))

    def test_backup_needs_loaded_data(self) -> None:
        backend, _, _ = self.make(FakeDaemon(connected=False))
        backend.writeBackup("/tmp/never-written.json")
        self.assertEqual(self.operations[-1][:2], ("backup", False))


if __name__ == "__main__":
    unittest.main()
