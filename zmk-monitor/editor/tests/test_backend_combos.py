"""EditorBackend with the combo slots: list, draft, add, edit, delete, save and discard (fake daemon)."""

import json
import tempfile
import unittest
from pathlib import Path

from zmkeditor.texts import ERROR_NAME

from .fakes import DaemonFault, FakeDaemon, combo, two_combos
from .test_backend import EditorBackendTest

KEY_PRESS = 6  # "Key Press" in the Sofle backup fixture
MOMENTARY_LAYER = 11  # "Momentary Layer" in the fixture


class CombosBackendTest(EditorBackendTest):
    def combos_loaded(self, daemon: FakeDaemon | None = None):  # type: ignore[no-untyped-def]
        return self.loaded(daemon if daemon is not None else FakeDaemon(combos=two_combos()))

    def on_combos_page(self, daemon: FakeDaemon | None = None):  # type: ignore[no-untyped-def]
        backend, bus, daemon = self.combos_loaded(daemon)
        backend.selectPage("combos")
        return backend, bus, daemon

    def written(self, daemon: FakeDaemon, method: str) -> list[tuple[str, tuple]]:
        return [call for call in daemon.write_calls() if call[0] == method]

    def test_the_list_shows_the_daemon_combos(self) -> None:
        backend, _, _ = self.combos_loaded()
        self.assertTrue(backend.combosSupported)
        self.assertEqual((backend.maxCombos, backend.maxKeysPerCombo), (64, 4))
        rows = backend.combos
        self.assertEqual([row["index"] for row in rows], [0, 5])
        self.assertEqual(rows[1]["layers"], "lower")
        self.assertEqual(rows[1]["timeout"], "40 ms")
        self.assertTrue(backend.canAddCombo)
        self.assertEqual(backend.page, "keymap")

    def test_unsupported_firmware_has_no_combos_page(self) -> None:
        backend, _, _ = self.combos_loaded(FakeDaemon(combos_supported=False))
        self.assertFalse(backend.combosSupported)
        backend.selectPage("combos")
        self.assertEqual(backend.page, "keymap")
        self.assertFalse(backend.canAddCombo)
        backend.newCombo()
        self.assertEqual(backend.errorText, "Combo editing is not available on this keyboard.")
        self.assertFalse(backend.comboDraft["active"])

    def test_selecting_the_page_clears_the_key_selection(self) -> None:
        backend, _, _ = self.combos_loaded()
        backend.selectKey(3)
        pages: list[str] = []
        backend.pageChanged.connect(lambda: pages.append(backend.page))
        backend.selectPage("combos")
        self.assertEqual(pages, ["combos"])
        self.assertEqual(backend.selectedKey, -1)
        self.assertFalse(backend.draft["active"])
        backend.selectPage("bogus")
        self.assertEqual(backend.page, "combos")

    def test_a_new_combo_starts_empty_with_key_press(self) -> None:
        backend, _, _ = self.on_combos_page()
        backend.newCombo()
        draft = backend.comboDraft
        self.assertTrue(draft["active"])
        self.assertTrue(draft["isNew"])
        self.assertEqual(draft["keyPositions"], [])
        self.assertEqual(draft["errors"], ["Pick at least 2 keys."])
        self.assertFalse(draft["valid"])
        self.assertEqual(len(draft["layers"]), 4)
        output = backend.comboBinding
        self.assertTrue(output["active"])
        self.assertEqual((output["keyIndex"], output["behaviorId"]), (-1, KEY_PRESS))

    def test_picked_keys_layers_and_output_then_add_combo_sends_the_json(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.newCombo()
        backend.toggleComboKey(7)
        backend.toggleComboKey(3)
        backend.toggleComboLayer(2)
        backend.setComboHid(1, 0x00070004, 0x02)  # Shift + A
        backend.setComboTimeout(30)
        backend.setComboRequireIdle(12)
        backend.setComboSlowRelease(True)
        self.assertEqual(backend.comboDraft["keyPositions"], [3, 7])
        self.assertTrue(backend.comboDraft["valid"])
        backend.saveCombo()
        self.assertFalse(backend.canWrite)
        bus.deliver()
        calls = self.written(daemon, "AddCombo")
        self.assertEqual(len(calls), 1)
        body = json.loads(calls[0][1][0][1])
        self.assertEqual(
            body,
            {
                "keyPositions": [3, 7],
                "layers": 4,
                "binding": {"behaviorId": KEY_PRESS, "param1": 0x02070004, "param2": 0},
                "timeoutMs": 30,
                "requirePriorIdleMs": 12,
                "slowRelease": True,
            },
        )
        self.assertFalse(backend.comboDraft["active"])
        self.assertEqual([row["index"] for row in backend.combos], [0, 1, 5])
        self.assertTrue(backend.unsaved)
        self.assertEqual(self.operations[-1], ("save combo", True, ""))

    def test_edit_sends_set_combo_with_the_index(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.editCombo(0)
        self.assertEqual(backend.comboDraft["index"], 0)
        self.assertFalse(backend.comboDraft["isNew"])
        backend.toggleComboKey(2)
        backend.saveCombo()
        bus.deliver()
        body = json.loads(self.written(daemon, "SetCombo")[0][1][0][1])
        self.assertEqual((body["index"], body["keyPositions"]), (0, [0, 1, 2]))
        self.assertEqual([row["keyPositions"] for row in backend.combos if row["index"] == 0], [[0, 1, 2]])

    def test_a_duplicate_is_refused_before_any_call(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.newCombo()
        backend.toggleComboKey(0)
        backend.toggleComboKey(1)  # the keys of combo 0, which uses all layers
        expected = "Combo 0 already uses these keys on an overlapping layer."
        self.assertEqual(backend.comboDraft["errors"], [expected])
        backend.saveCombo()
        self.assertEqual(backend.errorText, expected)
        bus.deliver()
        self.assertEqual(daemon.write_calls(), [])
        self.assertTrue(backend.comboDraft["active"])

    def test_an_output_error_blocks_the_save(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.newCombo()
        backend.toggleComboKey(3)
        backend.toggleComboKey(7)
        backend.setComboHid(1, 0x00070100, 0)  # above the keyboard maximum
        self.assertFalse(backend.comboDraft["valid"])
        self.assertEqual(backend.comboDraft["errors"], [])
        backend.saveCombo()
        self.assertIn("above the maximum", backend.errorText)
        bus.deliver()
        self.assertEqual(daemon.write_calls(), [])

    def test_the_keyboard_refusal_keeps_the_draft_open(self) -> None:
        daemon = FakeDaemon(combos=two_combos())
        backend, bus, _ = self.combos_loaded(daemon)
        original = daemon.handle

        def refuse(method: str, args: object) -> str:
            if method == "AddCombo":
                raise DaemonFault(ERROR_NAME, "DEVICE_REFUSED: NO_SPACE")
            return original(method, args)  # type: ignore[arg-type]

        daemon.handle = refuse  # type: ignore[method-assign]
        backend.selectPage("combos")
        backend.newCombo()
        backend.toggleComboKey(3)
        backend.toggleComboKey(7)
        backend.saveCombo()
        bus.deliver()
        self.assertEqual(backend.errorText, "The keyboard refused the change: NO_SPACE")
        self.assertTrue(backend.comboDraft["active"])
        self.assertTrue(backend.canWrite)
        self.assertEqual(self.operations[-1][:2], ("save combo", False))

    def test_full_slots_disable_adding(self) -> None:
        daemon = FakeDaemon(combos=[combo(i, [0, 1]) for i in range(64)])
        backend, _, _ = self.combos_loaded(daemon)
        self.assertFalse(backend.canAddCombo)
        backend.selectPage("combos")
        backend.newCombo()
        backend.toggleComboKey(3)
        backend.toggleComboKey(7)
        self.assertIn("All 64 combo slots are in use.", backend.comboDraft["errors"])

    def test_delete_removes_the_combo_and_closes_its_editor(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.editCombo(0)
        backend.deleteCombo(0)
        bus.deliver()
        self.assertEqual(self.written(daemon, "RemoveCombo"), [("RemoveCombo", (("u", 0),))])
        self.assertEqual([row["index"] for row in backend.combos], [5])
        self.assertFalse(backend.comboDraft["active"])
        self.assertEqual(self.operations[-1], ("delete combo", True, ""))

    def test_delete_of_an_unknown_combo_makes_no_call(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.deleteCombo(9)
        self.assertEqual(backend.errorText, "Combo 9 does not exist.")
        self.assertEqual(bus.deliver(), 0)
        self.assertEqual(daemon.write_calls(), [])

    def test_cancel_closes_the_editor_without_a_call(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.editCombo(5)
        backend.cancelCombo()
        self.assertFalse(backend.comboDraft["active"])
        self.assertEqual(daemon.write_calls(), [])

    def test_save_changes_and_discard_cover_the_combos(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.newCombo()
        backend.toggleComboKey(3)
        backend.toggleComboKey(7)
        backend.saveCombo()
        bus.deliver()
        backend.saveChanges()
        bus.deliver()
        self.assertFalse(backend.unsaved)
        self.assertEqual(daemon.saved_combos, daemon.combos)
        self.assertEqual([row["index"] for row in backend.combos], [0, 1, 5])
        backend.deleteCombo(0)
        bus.deliver()
        self.assertEqual([row["index"] for row in backend.combos], [1, 5])
        backend.discardChanges()
        bus.deliver()
        self.assertEqual([row["index"] for row in backend.combos], [0, 1, 5])
        self.assertEqual(self.operations[-1], ("discard", True, ""))

    def test_selecting_a_layer_keeps_the_combo_being_edited(self) -> None:
        backend, _, _ = self.on_combos_page()
        backend.editCombo(0)
        backend.selectLayer(1)
        self.assertTrue(backend.comboDraft["active"])
        self.assertEqual(backend.comboDraft["index"], 0)

    def test_reload_closes_the_editor(self) -> None:
        backend, bus, _ = self.on_combos_page()
        backend.editCombo(0)
        backend.reload()
        bus.deliver()
        self.assertFalse(backend.comboDraft["active"])
        self.assertEqual(backend.page, "combos")

    def test_the_output_can_be_a_layer_behavior(self) -> None:
        backend, bus, daemon = self.on_combos_page()
        backend.newCombo()
        backend.setComboBehavior(MOMENTARY_LAYER)
        backend.setComboParam(1, 2)
        output = backend.comboBinding
        self.assertEqual(output["behaviorId"], MOMENTARY_LAYER)
        self.assertEqual(output["controls"][0]["kind"], "layerId")
        self.assertEqual(output["controls"][0]["value"], 2)
        backend.toggleComboKey(3)
        backend.toggleComboKey(7)
        backend.saveCombo()
        bus.deliver()
        body = json.loads(self.written(daemon, "AddCombo")[0][1][0][1])
        self.assertEqual(body["binding"]["behaviorId"], MOMENTARY_LAYER)
        self.assertEqual(body["binding"]["param1"], 2)

    def test_changes_to_the_draft_announce_the_combo_signal(self) -> None:
        backend, _, _ = self.on_combos_page()
        backend.newCombo()
        announced: list[int] = []
        backend.combosChanged.connect(lambda: announced.append(1))
        backend.toggleComboKey(3)
        backend.setComboTimeout(20)
        self.assertEqual(len(announced), 2)

    def test_the_backup_has_the_combos(self) -> None:
        backend, _, _ = self.combos_loaded()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "out.json"
            backend.writeBackup(target.as_uri())
            written = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(written["combos"]["supported"], True)
        self.assertEqual([entry["index"] for entry in written["combos"]["combos"]], [0, 5])


if __name__ == "__main__":
    unittest.main()
