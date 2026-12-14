"""The auto game layer with a DeviceManager, a fake keyboard and a firmware-like hostlink.

FirmwareHostlink applies each COMMAND to its layer mask. It answers with STATE later (settle()),
the way BLE notifications arrive, so the feed can lag behind the commands.
"""

import unittest
from dataclasses import replace

from zmkmon.config import Settings
from zmkmon.games import Focus, GameInfo
from zmkmon.policy import AutoGameLayer
from zmkmon.service import drive_auto_game
from zmkmon.session import DeviceManager
from zmkmon.state import state_body

from .fakes import FakeHostlink, FakeKeyboard, FakeScheduler, state_bytes

GAME_LAYER = 3  # "adjust" in the fake keymap


class FirmwareHostlink(FakeHostlink):
    def __init__(self, mask: int = 0b1) -> None:
        super().__init__(state_bytes(layer_index=0, active_mask=mask))
        self.mask = mask
        self.queued: list[bytes] = []

    def write_command(self, data: bytes) -> None:
        super().write_command(data)
        op, layer = data[0], data[1]
        if op == 1:
            self.mask |= 1 << layer
        elif op == 2:
            self.mask &= ~(1 << layer)
        self.queued.append(state_bytes(layer_index=self.mask.bit_length() - 1, active_mask=self.mask))

    def settle(self) -> None:
        """Deliver the STATE notifications of the commands written so far."""
        while self.queued:
            self.push(self.queued.pop(0))


class AutoGameFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.focus: Focus | None = None
        self.settings = Settings()
        self.auto = AutoGameLayer()
        self.scheduler = FakeScheduler()
        self.manager = DeviceManager(self.scheduler, on_change=self.publish)
        self.keyboard = self.connect(FakeKeyboard(), FirmwareHostlink())

    def publish(self) -> None:
        drive_auto_game(self.auto, self.manager, self.settings, self.focus)

    def connect(self, keyboard: FakeKeyboard, hostlink: FirmwareHostlink | None) -> FakeKeyboard:
        keyboard.hostlink = hostlink
        self.manager.link_up(keyboard)
        keyboard.pump()
        if hostlink is not None:
            hostlink.settle()
        return keyboard

    def focus_on(self, game: bool) -> None:
        info = GameInfo(True, "steam", "window class steam_app_") if game else GameInfo(False, None, "no game marker")
        self.focus = Focus("steam_app_440" if game else "firefox", info)
        self.publish()

    def hostlink(self) -> FirmwareHostlink:
        assert isinstance(self.keyboard.hostlink, FirmwareHostlink)
        return self.keyboard.hostlink

    def auto_state(self) -> dict:
        return state_body(self.manager, self.settings, self.focus)

    def test_alt_tab_switches_the_layer_on_the_keyboard(self) -> None:
        self.focus_on(True)
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes, [b"\x01\x03"])
        self.assertTrue(self.auto_state()["autoGame"]["active"])
        self.assertEqual(self.auto_state()["layer"]["name"], "adjust")

        self.focus_on(False)
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes, [b"\x01\x03", b"\x02\x03"])
        self.assertFalse(self.auto_state()["autoGame"]["active"])

        self.focus_on(True)
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes, [b"\x01\x03", b"\x02\x03", b"\x01\x03"])
        self.assertTrue(self.auto_state()["autoGame"]["active"])

    def test_feed_updates_do_not_send_the_command_again(self) -> None:
        self.focus_on(True)
        self.hostlink().settle()
        self.hostlink().push(state_bytes(layer_index=0, active_mask=0b1, central=50))  # a battery change
        self.assertEqual(self.hostlink().writes, [b"\x01\x03"])

    def test_focus_leaving_before_the_feed_answers_still_releases(self) -> None:
        self.focus_on(True)
        self.focus_on(False)
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes, [b"\x01\x03", b"\x02\x03"])
        self.assertEqual(self.hostlink().mask, 0b1)

    def test_switch_off_releases_and_switch_on_restores(self) -> None:
        self.focus_on(True)
        self.settings = replace(self.settings, auto_game_enabled=False)
        self.publish()
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes, [b"\x01\x03", b"\x02\x03"])
        self.settings = replace(self.settings, auto_game_enabled=True)
        self.publish()
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes[-1], b"\x01\x03")

    def test_game_layer_change_moves_the_layer(self) -> None:
        self.focus_on(True)
        self.hostlink().settle()
        self.settings = replace(self.settings, game_layer_id=1)
        self.publish()
        self.hostlink().settle()
        self.assertEqual(self.hostlink().writes[1:], [b"\x02\x03", b"\x01\x01"])
        self.assertEqual(self.auto_state()["layer"]["name"], "lower")
        self.assertEqual(self.auto_state()["autoGame"]["gameLayer"], 1)

    def test_keyboard_reconnect_with_game_focus_activates_on_the_new_link(self) -> None:
        self.focus_on(True)
        self.hostlink().settle()
        self.manager.link_down(self.keyboard)
        self.publish()
        self.assertFalse(self.auto_state()["autoGame"]["available"])

        second = self.connect(FakeKeyboard(address="11:22:33:44:55:66"), FirmwareHostlink(mask=0b1))
        self.assertEqual(second.hostlink.writes, [b"\x01\x03"])
        self.assertTrue(self.auto_state()["autoGame"]["available"])

    def test_keyboard_without_the_feed_gets_no_commands(self) -> None:
        self.manager.link_down(self.keyboard)
        self.connect(FakeKeyboard(address="11:22:33:44:55:66"), None)
        self.focus_on(True)
        body = self.auto_state()
        self.assertFalse(body["autoGame"]["available"])
        self.assertIsNone(body["layer"])


if __name__ == "__main__":
    unittest.main()
