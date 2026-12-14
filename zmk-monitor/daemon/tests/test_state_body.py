import json
import unittest

from zmkmon import messages as m
from zmkmon.config import Settings
from zmkmon.session import DeviceManager
from zmkmon.state import state_body

from .fakes import FakeKeyboard, FakeScheduler, settle

LAYERS = [
    {"id": 0, "index": 0, "name": "default"},
    {"id": 1, "index": 1, "name": "lower"},
    {"id": 2, "index": 2, "name": "raise"},
    {"id": 3, "index": 3, "name": "adjust"},
]


class StateBodyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scheduler = FakeScheduler()
        self.keyboard = FakeKeyboard()
        self.devices = DeviceManager(self.scheduler, on_change=lambda: None)

    def connect(self, *, load_keymap: bool = True) -> None:
        self.devices.link_up(self.keyboard)
        if load_keymap:
            self.keyboard.pump()

    def test_no_keyboard_gives_empty_layers_and_the_defaults(self) -> None:
        body = state_body(self.devices, Settings())
        self.assertFalse(body["connected"])
        self.assertIsNone(body["device"])
        self.assertEqual(body["layers"], [])
        self.assertEqual(
            body["autoGame"],
            {"available": False, "enabled": True, "active": False, "gameLayer": None},
        )
        json.dumps(body)

    def test_connected_keyboard_lists_the_cached_layers(self) -> None:
        self.connect()
        body = state_body(self.devices, Settings())
        self.assertTrue(body["connected"])
        self.assertEqual(body["device"]["name"], "Sofle")
        self.assertEqual(body["layers"], LAYERS)
        self.assertEqual(body["battery"], {"central": 43, "peripheral": None})
        self.assertIsNone(body["layer"])
        self.assertEqual(body["autoGame"]["gameLayer"], 3)

    def test_layers_stay_empty_until_the_keymap_is_read(self) -> None:
        self.connect(load_keymap=False)
        self.assertEqual(state_body(self.devices, Settings())["layers"], [])

    def test_chosen_game_layer_and_switch_come_from_the_settings(self) -> None:
        self.connect()
        body = state_body(self.devices, Settings(auto_game_enabled=False, game_layer_id=1))
        self.assertEqual(
            body["autoGame"],
            {"available": False, "enabled": False, "active": False, "gameLayer": 1},
        )

    def test_layers_follow_keymap_changes_of_the_session(self) -> None:
        self.connect()
        settle(self.keyboard, self.devices.session.add_layer())
        body = state_body(self.devices, Settings())
        self.assertEqual(len(body["layers"]), 5)
        self.assertEqual(body["layers"][4], {"id": 4, "index": 4, "name": ""})

    def test_unsaved_flag_is_part_of_the_body(self) -> None:
        self.connect()
        self.assertFalse(state_body(self.devices, Settings())["unsaved"])
        settle(self.keyboard, self.devices.session.rename_layer(1, "numbers"))
        self.assertTrue(state_body(self.devices, Settings())["unsaved"])

    def test_known_keymap_is_none_before_the_read(self) -> None:
        self.connect(load_keymap=False)
        self.assertIsNone(self.devices.session.known_keymap())
        self.keyboard.pump()
        keymap = self.devices.session.known_keymap()
        self.assertIsInstance(keymap, m.Keymap)
        self.assertEqual([layer.name for layer in keymap.layers], ["default", "lower", "raise", "adjust"])


if __name__ == "__main__":
    unittest.main()
