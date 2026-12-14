import unittest
from unittest import mock

import dbus

from zmkmon import bluez
from zmkmon.bluez import (
    BATTERY_IFACE,
    CHAR_IFACE,
    DEVICE_IFACE,
    SERVICE_IFACE,
    STUDIO_CHAR_UUID,
    STUDIO_SERVICE_UUID,
    GattHostlink,
    GattLink,
    HostlinkPaths,
    find_studio_devices,
)
from zmkmon.hostlink import HOSTLINK_COMMAND_UUID, HOSTLINK_SERVICE_UUID, HOSTLINK_STATE_UUID

from .fakes import state_bytes

DEV = "/org/bluez/hci0/dev_EA_C8_C7_1D_29_35"
STUDIO_SVC = DEV + "/service0010"
STUDIO_CHR = STUDIO_SVC + "/char0011"
HL_SVC = DEV + "/service0040"
HL_STATE = HL_SVC + "/char0041"
HL_COMMAND = HL_SVC + "/char0042"


def keyboard_tree(*, hostlink: bool = True, command: bool = True) -> dict:
    objects: dict = {
        DEV: {DEVICE_IFACE: {"Connected": True, "ServicesResolved": True, "Address": "EA:C8:C7:1D:29:35"},
              BATTERY_IFACE: {"Percentage": 43}},
        STUDIO_SVC: {SERVICE_IFACE: {"UUID": STUDIO_SERVICE_UUID}},
        STUDIO_CHR: {CHAR_IFACE: {"UUID": STUDIO_CHAR_UUID}},
    }
    if hostlink:
        objects[HL_SVC] = {SERVICE_IFACE: {"UUID": HOSTLINK_SERVICE_UUID}}
        objects[HL_STATE] = {CHAR_IFACE: {"UUID": HOSTLINK_STATE_UUID}}
        if command:
            objects[HL_COMMAND] = {CHAR_IFACE: {"UUID": HOSTLINK_COMMAND_UUID}}
    return objects


class HostlinkDiscoveryTest(unittest.TestCase):
    def test_state_and_command_characteristics_are_found(self) -> None:
        (device,) = find_studio_devices(keyboard_tree())
        self.assertEqual(device.char_path, STUDIO_CHR)
        self.assertEqual(device.hostlink, HostlinkPaths(state_path=HL_STATE, command_path=HL_COMMAND))

    def test_firmware_without_the_service_has_no_feed(self) -> None:
        (device,) = find_studio_devices(keyboard_tree(hostlink=False))
        self.assertIsNone(device.hostlink)
        self.assertEqual(device.char_path, STUDIO_CHR)

    def test_service_without_the_command_characteristic_has_no_feed(self) -> None:
        (device,) = find_studio_devices(keyboard_tree(command=False))
        self.assertIsNone(device.hostlink)

    def test_keyboard_without_studio_is_not_listed_even_with_the_feed(self) -> None:
        objects = keyboard_tree()
        objects[STUDIO_CHR][CHAR_IFACE]["UUID"] = "00000002-0196-6107-c967-c5cfb1c2482a"
        self.assertEqual(find_studio_devices(objects), [])


class FakeBus:
    def get_object(self, service: str, path: str) -> str:
        return path


class GattHostlinkTest(unittest.TestCase):
    """The D-Bus calls of GattHostlink, with dbus.Interface replaced by a mock."""

    def setUp(self) -> None:
        self.iface = mock.MagicMock(name="interface")
        patcher = mock.patch.object(bluez.dbus, "Interface", return_value=self.iface)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.hostlink = GattHostlink(FakeBus(), HostlinkPaths(HL_STATE, HL_COMMAND))
        self.started: list[GattHostlink] = []
        self.failed: list[GattHostlink] = []

    def test_start_reads_the_state_then_enables_notifications(self) -> None:
        self.hostlink.start(self.started.append, self.failed.append)
        read = self.iface.ReadValue
        read.assert_called_once()
        self.assertEqual(read.call_args.args[0], dbus.Dictionary({}, signature="sv"))
        self.iface.StartNotify.assert_not_called()

        values: list[bytes] = []
        self.hostlink.on_state = values.append
        read.call_args.kwargs["reply_handler"](dbus.Array(list(state_bytes(central=70)), signature="y"))
        self.assertEqual(values, [state_bytes(central=70)])
        self.assertFalse(self.hostlink.up)

        self.iface.StartNotify.call_args.kwargs["reply_handler"]()
        self.assertTrue(self.hostlink.up)
        self.assertEqual(self.started, [self.hostlink])
        self.assertEqual(self.failed, [])

    def test_failed_read_reports_failure_and_stays_down(self) -> None:
        self.hostlink.start(self.started.append, self.failed.append)
        self.iface.ReadValue.call_args.kwargs["error_handler"](RuntimeError("encryption required"))
        self.assertEqual(self.failed, [self.hostlink])
        self.assertEqual(self.started, [])
        self.assertFalse(self.hostlink.up)
        self.iface.StartNotify.assert_not_called()

    def test_failed_start_notify_reports_failure(self) -> None:
        self.hostlink.start(self.started.append, self.failed.append)
        self.iface.ReadValue.call_args.kwargs["reply_handler"](dbus.Array([0] * 8, signature="y"))
        self.iface.StartNotify.call_args.kwargs["error_handler"](RuntimeError("busy"))
        self.assertEqual(self.failed, [self.hostlink])
        self.assertFalse(self.hostlink.up)

    def test_command_is_written_with_response(self) -> None:
        self.hostlink.write_command(b"\x01\x03")
        args = self.iface.WriteValue.call_args.args
        self.assertEqual(bytes(args[0]), b"\x01\x03")
        self.assertEqual(args[1], {"type": "request"})

    def test_notifications_go_to_on_state(self) -> None:
        values: list[bytes] = []
        self.hostlink.on_state = values.append
        self.hostlink.deliver(b"\x01")
        self.assertEqual(values, [b"\x01"])
        self.hostlink.on_state = None
        self.hostlink.deliver(b"\x02")  # no listener: dropped
        self.assertEqual(values, [b"\x01"])


class GattLinkRoutingTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(bluez.dbus, "Interface", return_value=mock.MagicMock())
        patcher.start()
        self.addCleanup(patcher.stop)
        (self.device,) = find_studio_devices(keyboard_tree())
        self.link = GattLink(FakeBus(), self.device)

    def test_link_has_the_feed_when_the_firmware_has_it(self) -> None:
        self.assertIsNotNone(self.link.hostlink)
        self.assertTrue(self.link.owns_char(HL_STATE))
        self.assertTrue(self.link.owns_char(STUDIO_CHR))
        self.assertFalse(self.link.owns_char(HL_COMMAND), "COMMAND is written, never notified")

    def test_values_are_routed_to_the_right_listener(self) -> None:
        studio: list[bytes] = []
        feed: list[bytes] = []
        self.link.on_value = studio.append
        assert self.link.hostlink is not None
        self.link.hostlink.on_state = feed.append
        self.link.deliver(STUDIO_CHR, b"\xab")
        self.link.deliver(HL_STATE, state_bytes())
        self.assertEqual(studio, [b"\xab"])
        self.assertEqual(feed, [state_bytes()])

    def test_same_device_with_the_same_paths_is_kept(self) -> None:
        self.assertTrue(self.link.matches(self.device))

    def test_feed_appearing_later_is_a_different_link(self) -> None:
        (without,) = find_studio_devices(keyboard_tree(hostlink=False))
        self.assertFalse(self.link.matches(without))

    def test_link_without_the_feed_has_no_hostlink(self) -> None:
        (plain,) = find_studio_devices(keyboard_tree(hostlink=False))
        link = GattLink(FakeBus(), plain)
        self.assertIsNone(link.hostlink)
        self.assertFalse(link.owns_char(HL_STATE))


if __name__ == "__main__":
    unittest.main()
