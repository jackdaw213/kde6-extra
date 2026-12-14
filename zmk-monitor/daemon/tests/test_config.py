import json
import tempfile
import unittest
from pathlib import Path

from zmkmon import config
from zmkmon.messages import Layer


def layers(*names: str) -> list[Layer]:
    return [Layer(id=index * 2, name=name) for index, name in enumerate(names)]


class ConfigFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.path = Path(self._dir.name) / "zmk-monitor" / "config.json"

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def test_missing_file_gives_the_defaults(self) -> None:
        self.assertEqual(config.load(self.path), config.Settings())
        self.assertTrue(config.Settings().auto_game_enabled)
        self.assertIsNone(config.Settings().game_layer_id)

    def test_save_then_load_round_trips(self) -> None:
        settings = config.Settings(auto_game_enabled=False, game_layer_id=3)
        config.save(self.path, settings)
        self.assertEqual(config.load(self.path), settings)

    def test_save_writes_the_camel_case_keys(self) -> None:
        config.save(self.path, config.Settings(auto_game_enabled=False, game_layer_id=None))
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data, {"autoGameEnabled": False, "gameLayerId": None})

    def test_save_creates_the_folder_and_leaves_no_temp_file(self) -> None:
        config.save(self.path, config.Settings())
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["config.json"])

    def test_save_replaces_an_older_file(self) -> None:
        config.save(self.path, config.Settings(game_layer_id=1))
        config.save(self.path, config.Settings(game_layer_id=2))
        self.assertEqual(config.load(self.path).game_layer_id, 2)

    def test_failed_save_keeps_the_old_file(self) -> None:
        config.save(self.path, config.Settings(game_layer_id=1))
        blocked = self.path.parent / "config.json" / "nested.json"  # parent is a file
        with self.assertRaises(OSError):
            config.save(blocked, config.Settings(game_layer_id=9))
        self.assertEqual(config.load(self.path).game_layer_id, 1)

    def test_broken_json_gives_the_defaults(self) -> None:
        self.write("{not json")
        self.assertEqual(config.load(self.path), config.Settings())

    def test_non_object_json_gives_the_defaults(self) -> None:
        self.write("[true, 3]")
        self.assertEqual(config.load(self.path), config.Settings())

    def test_wrong_types_fall_back_one_key_at_a_time(self) -> None:
        self.write(json.dumps({"autoGameEnabled": "yes", "gameLayerId": 4}))
        self.assertEqual(config.load(self.path), config.Settings(auto_game_enabled=True, game_layer_id=4))

    def test_bool_and_negative_layer_ids_are_rejected(self) -> None:
        self.write(json.dumps({"autoGameEnabled": False, "gameLayerId": True}))
        self.assertEqual(config.load(self.path), config.Settings(auto_game_enabled=False, game_layer_id=None))
        self.write(json.dumps({"gameLayerId": -1}))
        self.assertIsNone(config.load(self.path).game_layer_id)
        self.write(json.dumps({"gameLayerId": 0x1_0000_0000}))
        self.assertIsNone(config.load(self.path).game_layer_id)

    def test_unreadable_path_gives_the_defaults(self) -> None:
        self.path.mkdir(parents=True)  # a folder where the file should be
        self.assertEqual(config.load(self.path), config.Settings())


class ConfigPathTest(unittest.TestCase):
    def test_uses_xdg_config_home(self) -> None:
        path = config.config_path({"XDG_CONFIG_HOME": "/tmp/xdg-test"})
        self.assertEqual(path, Path("/tmp/xdg-test/zmk-monitor/config.json"))

    def test_relative_or_empty_xdg_falls_back_to_home_config(self) -> None:
        expected = Path.home() / ".config" / "zmk-monitor" / "config.json"
        self.assertEqual(config.config_path({"XDG_CONFIG_HOME": "relative/dir"}), expected)
        self.assertEqual(config.config_path({"XDG_CONFIG_HOME": ""}), expected)
        self.assertEqual(config.config_path({}), expected)


class GameLayerTest(unittest.TestCase):
    def test_default_is_the_adjust_layer(self) -> None:
        self.assertEqual(config.default_game_layer_id(layers("default", "lower", "raise", "adjust")), 6)

    def test_no_adjust_layer_gives_no_default(self) -> None:
        self.assertIsNone(config.default_game_layer_id(layers("default", "lower")))
        self.assertIsNone(config.default_game_layer_id([]))

    def test_chosen_layer_beats_the_default(self) -> None:
        keymap = layers("default", "adjust")
        self.assertEqual(config.effective_game_layer(config.Settings(), keymap), 2)
        self.assertEqual(config.effective_game_layer(config.Settings(game_layer_id=0), keymap), 0)

    def test_chosen_layer_is_kept_when_the_keymap_is_unknown(self) -> None:
        self.assertEqual(config.effective_game_layer(config.Settings(game_layer_id=5), []), 5)
        self.assertIsNone(config.effective_game_layer(config.Settings(), []))

    def test_unknown_game_layer_needs_a_known_keymap(self) -> None:
        self.assertFalse(config.unknown_game_layer(7, None))
        self.assertTrue(config.unknown_game_layer(7, layers("default")))
        self.assertFalse(config.unknown_game_layer(2, layers("default", "lower")))


if __name__ == "__main__":
    unittest.main()
