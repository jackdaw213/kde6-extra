import json
import tempfile
import unittest
from pathlib import Path

from zmkeditor import backup
from zmkmon import keymap_export

from .support import DAEMON_DIR, load_fixture


class BackupTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.fixture = load_fixture()
        self.combos = {"supported": True, "combos": [], "maxCombos": 64, "maxKeysPerCombo": 4}

    def document(self, locked: bool | None = False) -> dict:
        return backup.document(
            timestamp="2026-12-14T12:00:00+00:00",
            device_name="Sofle",
            device_address="EA:C8:C7:1D:29:35",
            locked=locked,
            unsaved=False,
            physical_layouts=self.fixture["physicalLayouts"],
            keymap=self.fixture["keymap"],
            behaviors=self.fixture["behaviors"],
            combos=self.combos,
        )

    def test_document_has_the_cli_keys(self) -> None:
        document = self.document()
        self.assertEqual(
            set(document),
            {
                "timestamp",
                "device",
                "lockState",
                "unsavedChanges",
                "physicalLayouts",
                "keymap",
                "behaviors",
                "combos",
            },
        )
        self.assertEqual(document["lockState"], "UNLOCKED")
        self.assertEqual(self.document(None)["lockState"], None)

    def test_written_file_is_read_by_the_daemon_export_code(self) -> None:
        path = Path(self._dir.name) / "backup.json"
        backup.write(path, self.document())
        loaded = keymap_export.load_backup(path)
        self.assertEqual(loaded["keymap"], self.fixture["keymap"])
        self.assertEqual(loaded["behaviors"], self.fixture["behaviors"])
        self.assertEqual(loaded["combos"], self.combos)
        repo_text = (DAEMON_DIR / "tests" / "data" / "sofle.keymap").read_text(encoding="utf-8")
        exported = keymap_export.export_keymap(loaded, repo_text)
        self.assertIn("default", exported)

    def test_file_format_matches_the_cli(self) -> None:
        path = Path(self._dir.name) / "backup.json"
        backup.write(path, self.document())
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(json.loads(text)["timestamp"], "2026-12-14T12:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
