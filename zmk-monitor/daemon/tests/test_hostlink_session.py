import json
import unittest

from zmkmon.config import Settings
from zmkmon.games import Focus, GameInfo
from zmkmon.session import CommandRefused, DeviceManager
from zmkmon.state import state_body

from .fakes import FakeHostlink, FakeKeyboard, FakeScheduler, settle, state_bytes, state_v2_bytes


class HostlinkSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scheduler = FakeScheduler()
        self.changes: list[int] = []
        self.manager = DeviceManager(self.scheduler, on_change=lambda: self.changes.append(1))
        self.keyboard = FakeKeyboard()
        self.keyboard.hostlink = FakeHostlink(state_bytes(layer_index=1, active_mask=0b10, central=87, peripheral=64))

    def connect(self) -> None:
        self.manager.link_up(self.keyboard)
        self.keyboard.pump()

    def test_first_state_read_and_notify_start_the_feed(self) -> None:
        self.connect()
        self.assertTrue(self.keyboard.hostlink.up)
        feed = self.manager.hostlink_feed()
        self.assertIsNotNone(feed)
        assert feed is not None
        self.assertEqual((feed.layer_index, sorted(feed.active_ids)), (1, [1]))

    def test_body_has_layer_name_and_both_batteries(self) -> None:
        self.connect()
        body = state_body(self.manager, Settings())
        self.assertEqual(body["layer"], {"index": 1, "id": 1, "name": "lower", "activeIds": [1]})
        self.assertEqual(body["battery"], {"central": 87, "peripheral": 64})
        self.assertEqual(body["autoGame"]["available"], True)
        self.assertFalse(body["autoGame"]["active"], "the game layer (3) is not active")

    def test_game_layer_is_active_when_the_feed_lists_it(self) -> None:
        self.connect()
        self.keyboard.hostlink.push(state_bytes(layer_index=3, active_mask=0b1000, central=87, peripheral=64))
        body = state_body(self.manager, Settings())
        self.assertTrue(body["autoGame"]["active"])
        self.assertEqual(body["layer"]["name"], "adjust")

    def test_new_values_bump_the_state_and_equal_values_do_not(self) -> None:
        self.connect()
        before = len(self.changes)
        self.keyboard.hostlink.push(state_bytes(layer_index=2, active_mask=0b100, central=86, peripheral=64))
        self.assertEqual(len(self.changes), before + 1)
        self.keyboard.hostlink.push(state_bytes(layer_index=2, active_mask=0b100, central=86, peripheral=64))
        self.assertEqual(len(self.changes), before + 1)

    def test_peripheral_255_is_unknown(self) -> None:
        self.connect()
        self.keyboard.hostlink.push(state_bytes(central=80, peripheral=255))
        self.assertEqual(state_body(self.manager, Settings())["battery"], {"central": 80, "peripheral": None})

    def test_bad_value_is_logged_and_the_last_good_value_stays(self) -> None:
        self.connect()
        with self.assertLogs("zmkmon.session", level="WARNING"):
            self.keyboard.hostlink.push(b"\x02\x00\x00\x00\x00\x00\x00\x00")
        feed = self.manager.hostlink_feed()
        assert feed is not None
        self.assertEqual(feed.layer_index, 1)

    def test_layer_without_keymap_name_has_null_name_and_id(self) -> None:
        self.keyboard.hostlink = FakeHostlink(state_bytes(layer_index=9, active_mask=0))
        self.manager.link_up(self.keyboard)  # no pump: the keymap is not read yet
        body = state_body(self.manager, Settings())
        self.assertEqual(body["layer"], {"index": 9, "id": None, "name": None, "activeIds": []})

    def test_failed_start_leaves_the_feed_off_and_the_old_battery_in_use(self) -> None:
        self.keyboard.hostlink = FakeHostlink(fail=True)
        self.connect()
        self.assertFalse(self.manager.hostlink_up)
        body = state_body(self.manager, Settings())
        self.assertEqual(body["battery"], {"central": 43, "peripheral": None})
        self.assertIsNone(body["layer"])
        self.assertFalse(body["autoGame"]["available"])

    def test_no_hostlink_service_is_the_old_behavior(self) -> None:
        self.keyboard.hostlink = None
        self.connect()
        body = state_body(self.manager, Settings())
        self.assertIsNone(body["layer"])
        self.assertEqual(body["battery"], {"central": 43, "peripheral": None})
        self.assertFalse(body["autoGame"]["available"])

    def test_layer_command_is_written_as_two_bytes(self) -> None:
        self.connect()
        self.manager.send_layer_command(1, 3)
        self.manager.send_layer_command(2, 3)
        self.assertEqual(self.keyboard.hostlink.writes, [b"\x01\x03", b"\x02\x03"])

    def test_no_keyboard_refuses_a_layer_command(self) -> None:
        with self.assertRaises(CommandRefused) as caught:
            self.manager.send_layer_command(1, 3)
        self.assertEqual(caught.exception.code, "NOT_CONNECTED")

    def test_keyboard_without_feed_refuses_a_layer_command(self) -> None:
        self.keyboard.hostlink = None
        self.connect()
        with self.assertRaises(CommandRefused) as caught:
            self.manager.send_layer_command(1, 3)
        self.assertEqual(caught.exception.code, "NO_HOSTLINK")

    def test_bad_command_arguments_are_refused_and_nothing_is_written(self) -> None:
        self.connect()
        with self.assertRaises(CommandRefused) as bad_op:
            self.manager.send_layer_command(9, 3)
        self.assertEqual(bad_op.exception.code, "BAD_ARGUMENT")
        with self.assertRaises(CommandRefused) as bad_layer:
            self.manager.send_layer_command(1, 256)
        self.assertEqual(bad_layer.exception.code, "BAD_ARGUMENT")
        self.assertEqual(self.keyboard.hostlink.writes, [])

    def test_link_down_clears_the_feed(self) -> None:
        self.connect()
        hostlink = self.keyboard.hostlink
        self.manager.link_down(self.keyboard)
        self.assertIsNone(self.manager.hostlink_feed())
        self.assertFalse(self.manager.hostlink_up)
        self.assertIsNone(hostlink.on_state)
        self.assertFalse(hostlink.up)

    def test_reconnect_starts_the_feed_again(self) -> None:
        self.connect()
        self.manager.link_down(self.keyboard)
        second = FakeKeyboard(address="11:22:33:44:55:66")
        second.hostlink = FakeHostlink(state_bytes(layer_index=2, active_mask=0b100))
        self.manager.link_up(second)
        second.pump()
        feed = self.manager.hostlink_feed()
        assert feed is not None
        self.assertEqual(feed.layer_index, 2)

    def test_a_focus_report_is_part_of_the_body(self) -> None:
        self.connect()
        focus = Focus("steam_app_440", GameInfo(True, "steam", "window class steam_app_"))
        body = state_body(self.manager, Settings(), focus)
        self.assertEqual(
            body["focus"],
            {"class": "steam_app_440", "isGame": True, "kind": "steam", "reason": "window class steam_app_"},
        )
        self.assertIsNone(state_body(self.manager, Settings())["focus"])

    def test_version_2_feed_fills_bluetooth_and_output(self) -> None:
        self.keyboard.hostlink = FakeHostlink(
            state_v2_bytes(
                active_profile=1,
                profile_count=4,
                paired=0b0011,
                connected=0b0010,
                transport=2,
                usb_powered=True,
            )
        )
        self.connect()
        body = state_body(self.manager, Settings())
        self.assertEqual(
            body["bluetooth"],
            {
                "activeProfile": 1,
                "profileCount": 4,
                "profiles": [
                    {"index": 0, "paired": True, "connected": False, "active": False},
                    {"index": 1, "paired": True, "connected": True, "active": True},
                    {"index": 2, "paired": False, "connected": False, "active": False},
                    {"index": 3, "paired": False, "connected": False, "active": False},
                ],
            },
        )
        self.assertEqual(body["output"], {"transport": "ble", "usbPowered": True, "usbReady": False})
        self.assertEqual(body["battery"], {"central": 43, "peripheral": 40})
        json.dumps(body)

    def test_version_2_unknown_profile_and_usb_output(self) -> None:
        self.keyboard.hostlink = FakeHostlink(
            state_v2_bytes(
                active_profile=255, profile_count=2, paired=0, connected=0, transport=1, usb_ready=True
            )
        )
        self.connect()
        body = state_body(self.manager, Settings())
        self.assertIsNone(body["bluetooth"]["activeProfile"])
        self.assertEqual(body["bluetooth"]["profileCount"], 2)
        self.assertFalse(any(item["active"] for item in body["bluetooth"]["profiles"]))
        self.assertEqual(body["output"], {"transport": "usb", "usbPowered": False, "usbReady": True})

    def test_version_1_feed_gives_null_bluetooth_and_output(self) -> None:
        self.connect()
        body = state_body(self.manager, Settings())
        self.assertIsNone(body["bluetooth"])
        self.assertIsNone(body["output"])
        self.assertEqual(body["layer"]["index"], 1)

    def test_no_feed_and_no_keyboard_give_null_bluetooth_and_output(self) -> None:
        self.keyboard.hostlink = None
        self.connect()
        body = state_body(self.manager, Settings())
        self.assertIsNone(body["bluetooth"])
        self.assertIsNone(body["output"])
        empty = state_body(DeviceManager(self.scheduler, on_change=lambda: None), Settings())
        self.assertIsNone(empty["bluetooth"])
        self.assertIsNone(empty["output"])

    def test_version_2_change_bumps_the_state(self) -> None:
        self.keyboard.hostlink = FakeHostlink(state_v2_bytes(active_profile=0))
        self.connect()
        before = len(self.changes)
        self.keyboard.hostlink.push(state_v2_bytes(active_profile=2, profile_count=4, paired=0b0101))
        self.assertEqual(len(self.changes), before + 1)
        self.assertEqual(state_body(self.manager, Settings())["bluetooth"]["activeProfile"], 2)

    def test_bad_version_2_value_keeps_the_last_good_one(self) -> None:
        self.keyboard.hostlink = FakeHostlink(state_v2_bytes(active_profile=1, profile_count=4))
        self.connect()
        with self.assertLogs("zmkmon.session", level="WARNING"):
            self.keyboard.hostlink.push(state_v2_bytes(active_profile=1, profile_count=4, paired=0b1_0000))
        self.assertEqual(state_body(self.manager, Settings())["bluetooth"]["activeProfile"], 1)

    def test_keymap_loaded_later_names_the_layer(self) -> None:
        self.manager.link_up(self.keyboard)
        self.assertIsNone(state_body(self.manager, Settings())["layer"]["name"])
        settle(self.keyboard, self.manager.session.keymap())
        self.assertEqual(state_body(self.manager, Settings())["layer"]["name"], "lower")


if __name__ == "__main__":
    unittest.main()
