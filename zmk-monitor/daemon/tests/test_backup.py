"""Backup and dump documents built from a fake keyboard (fake transport, no bus)."""

import json
import tempfile
import unittest
from pathlib import Path

from zmkmon import views
from zmkmon.session import DeviceSession

from .fakes import FakeKeyboard, FakeScheduler, settle


def take_snapshot():
    scheduler = FakeScheduler()
    keyboard = FakeKeyboard()
    session = DeviceSession(keyboard, scheduler, address=keyboard.address, on_change=lambda: None)
    keyboard.on_value = session.feed
    settle(keyboard, session.start())
    return settle(keyboard, session.snapshot())


class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = take_snapshot()
        cls.document = views.backup_document(cls.snapshot, "2026-01-02T03:04:05+00:00")

    def test_top_level_fields(self) -> None:
        document = self.document
        self.assertEqual(document["timestamp"], "2026-01-02T03:04:05+00:00")
        self.assertEqual(document["device"], {"name": "Sofle", "serialNumber": "010203"})
        self.assertEqual(document["lockState"], "UNLOCKED")
        self.assertFalse(document["unsavedChanges"])

    def test_keymap_has_every_layer_and_binding(self) -> None:
        keymap = self.document["keymap"]
        self.assertEqual(keymap["availableLayers"], 8)
        self.assertEqual(keymap["maxLayerNameLength"], 20)
        self.assertEqual([layer["name"] for layer in keymap["layers"]], ["default", "lower", "raise", "adjust"])
        self.assertEqual([len(layer["bindings"]) for layer in keymap["layers"]], [6, 3, 2, 1])
        first = keymap["layers"][0]["bindings"][0]
        self.assertEqual(first, {"behaviorId": 1, "param1": 4, "param2": 0})

    def test_physical_layouts_keep_every_key_attribute(self) -> None:
        keys = self.document["physicalLayouts"]["layouts"][0]["keys"]
        self.assertEqual(len(keys), 2)
        self.assertEqual(
            keys[1], {"width": 100, "height": 100, "x": 100, "y": 0, "r": -450, "rx": 10, "ry": 20}
        )

    def test_behaviors_include_full_parameter_metadata(self) -> None:
        behaviors = self.document["behaviors"]
        self.assertEqual(sorted(behaviors), ["1", "2"])
        self.assertEqual(behaviors["1"]["displayName"], "Key Press")
        usage = behaviors["1"]["metadata"][0]["param1"][0]
        self.assertEqual(usage, {"name": "Usage", "type": "hidUsage", "keyboardMax": 231, "consumerMax": 684})
        momentary = behaviors["2"]["metadata"][0]
        self.assertEqual(momentary["param1"], [{"name": "Layer", "type": "layerId"}])
        self.assertEqual(
            momentary["param2"],
            [
                {"name": "Timeout", "type": "range", "min": 0, "max": 1000},
                {"name": "Unused", "type": "nil"},
                {"name": "Mode", "type": "constant", "value": 1},
            ],
        )

    def test_document_is_plain_json_and_writes_to_disk(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "backup.json"
            views.write_backup(path, self.document)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), self.document)

    def test_dump_summary_has_names_and_counts(self) -> None:
        summary = views.dump_summary(self.snapshot)
        self.assertEqual(summary["device"]["name"], "Sofle")
        self.assertEqual(summary["physicalLayouts"]["layouts"], [{"name": "Sofle", "keyCount": 2}])
        self.assertEqual(
            [(layer["name"], layer["bindingCount"]) for layer in summary["keymap"]["layers"]],
            [("default", 6), ("lower", 3), ("raise", 2), ("adjust", 1)],
        )
        self.assertEqual(summary["behaviors"][0], {"id": 1, "displayName": "Key Press"})


if __name__ == "__main__":
    unittest.main()
