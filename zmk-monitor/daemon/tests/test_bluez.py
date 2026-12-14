import unittest

from zmkmon.bluez import (
    BATTERY_IFACE,
    CHAR_IFACE,
    DEVICE_IFACE,
    SERVICE_IFACE,
    STUDIO_CHAR_UUID,
    STUDIO_SERVICE_UUID,
    ObjectMirror,
    SerialWriter,
    battery_percentage,
    find_studio_devices,
)

DEV = "/org/bluez/hci0/dev_EA_C8_C7_1D_29_35"
SVC = DEV + "/service0010"
CHAR = SVC + "/char0011"


def tree(
    *,
    connected: bool = True,
    resolved: bool = True,
    service_uuid: str = STUDIO_SERVICE_UUID,
    char_uuid: str = STUDIO_CHAR_UUID,
    battery: int | None = 43,
) -> dict:
    objects: dict = {
        DEV: {DEVICE_IFACE: {"Connected": connected, "ServicesResolved": resolved, "Address": "EA:C8:C7:1D:29:35"}},
        SVC: {SERVICE_IFACE: {"UUID": service_uuid}},
        CHAR: {CHAR_IFACE: {"UUID": char_uuid}},
    }
    if battery is not None:
        objects[DEV][BATTERY_IFACE] = {"Percentage": battery}
    return objects


class FindStudioDevicesTest(unittest.TestCase):
    def test_connected_keyboard_with_studio_service_is_found(self) -> None:
        found = find_studio_devices(tree())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].device_path, DEV)
        self.assertEqual(found[0].char_path, CHAR)
        self.assertEqual(found[0].address, "EA:C8:C7:1D:29:35")
        self.assertEqual(found[0].battery, 43)

    def test_disconnected_device_is_not_used(self) -> None:
        self.assertEqual(find_studio_devices(tree(connected=False)), [])

    def test_services_not_resolved_yet_is_not_used(self) -> None:
        self.assertEqual(find_studio_devices(tree(resolved=False)), [])

    def test_other_service_uuid_is_not_used(self) -> None:
        self.assertEqual(find_studio_devices(tree(service_uuid="0000180f-0000-1000-8000-00805f9b34fb")), [])

    def test_missing_studio_characteristic_is_not_used(self) -> None:
        self.assertEqual(find_studio_devices(tree(char_uuid="00000002-0196-6107-c967-c5cfb1c2482a")), [])

    def test_uuid_comparison_ignores_case(self) -> None:
        found = find_studio_devices(tree(service_uuid=STUDIO_SERVICE_UUID.upper(), char_uuid=STUDIO_CHAR_UUID.upper()))
        self.assertEqual(len(found), 1)

    def test_battery_is_optional(self) -> None:
        self.assertIsNone(find_studio_devices(tree(battery=None))[0].battery)
        self.assertIsNone(battery_percentage(tree(battery=None), DEV))

    def test_two_devices_are_listed_in_path_order(self) -> None:
        objects = tree()
        other = "/org/bluez/hci0/dev_11_22_33_44_55_66"
        objects[other] = {DEVICE_IFACE: {"Connected": True, "ServicesResolved": True}}
        objects[other + "/service0020"] = {SERVICE_IFACE: {"UUID": STUDIO_SERVICE_UUID}}
        objects[other + "/service0020/char0021"] = {CHAR_IFACE: {"UUID": STUDIO_CHAR_UUID}}
        self.assertEqual([d.device_path for d in find_studio_devices(objects)], sorted([DEV, other]))

    def test_device_path_prefix_does_not_match_a_longer_address(self) -> None:
        objects = tree()
        longer = DEV + "X"
        objects[longer + "/service0030"] = {SERVICE_IFACE: {"UUID": STUDIO_SERVICE_UUID}}
        objects[longer + "/service0030/char0031"] = {CHAR_IFACE: {"UUID": STUDIO_CHAR_UUID}}
        objects[longer] = {DEVICE_IFACE: {"Connected": False, "ServicesResolved": False}}
        self.assertEqual([d.device_path for d in find_studio_devices(objects)], [DEV])


class ObjectMirrorTest(unittest.TestCase):
    def test_property_update_changes_the_device_state(self) -> None:
        mirror = ObjectMirror(tree(connected=False))
        self.assertEqual(find_studio_devices(mirror.objects), [])
        mirror.update(DEV, DEVICE_IFACE, {"Connected": True}, [])
        self.assertEqual(len(find_studio_devices(mirror.objects)), 1)

    def test_removed_interfaces_drop_the_device(self) -> None:
        mirror = ObjectMirror(tree())
        mirror.remove(CHAR, [CHAR_IFACE])
        self.assertEqual(find_studio_devices(mirror.objects), [])

    def test_invalidated_property_is_removed(self) -> None:
        mirror = ObjectMirror(tree())
        mirror.update(DEV, BATTERY_IFACE, {}, ["Percentage"])
        self.assertIsNone(battery_percentage(mirror.objects, DEV))

    def test_added_object_is_visible(self) -> None:
        mirror = ObjectMirror()
        mirror.add(DEV, {DEVICE_IFACE: {"Connected": True, "ServicesResolved": True}})
        self.assertIn(DEVICE_IFACE, mirror.objects[DEV])


class SerialWriterTest(unittest.TestCase):
    """BlueZ answers InProgress to a write that starts while another write on the characteristic is
    pending. The writer must hold the next write until the answer of the previous one."""

    def setUp(self) -> None:
        self.started: list[bytes] = []
        self.answers: list[tuple[object, object]] = []  # (on_done, on_error) of the writes in flight
        self.errors: list[Exception] = []
        self.writer = SerialWriter(self._write, on_error=self.errors.append)

    def _write(self, data: bytes, on_done: object, on_error: object) -> None:
        self.started.append(data)
        self.answers.append((on_done, on_error))

    def test_second_write_waits_for_the_answer_of_the_first(self) -> None:
        self.writer.send(b"a")
        self.writer.send(b"b")
        self.assertEqual(self.started, [b"a"])
        self.answers.pop(0)[0]()
        self.assertEqual(self.started, [b"a", b"b"])

    def test_writes_are_sent_in_order_one_at_a_time(self) -> None:
        for item in (b"1", b"2", b"3"):
            self.writer.send(item)
        self.assertEqual(self.started, [b"1"])
        self.answers.pop(0)[0]()
        self.answers.pop(0)[0]()
        self.assertEqual(self.started, [b"1", b"2", b"3"])
        self.assertEqual(self.writer.pending, 1)

    def test_a_failed_write_is_reported_and_the_queue_goes_on(self) -> None:
        self.writer.send(b"a")
        self.writer.send(b"b")
        self.answers.pop(0)[1](RuntimeError("In Progress"))
        self.assertEqual([str(exc) for exc in self.errors], ["In Progress"])
        self.assertEqual(self.started, [b"a", b"b"])

    def test_an_idle_writer_starts_at_once(self) -> None:
        self.writer.send(b"a")
        self.answers.pop(0)[0]()
        self.writer.send(b"b")
        self.assertEqual(self.started, [b"a", b"b"])
        self.assertEqual(self.writer.pending, 1)


if __name__ == "__main__":
    unittest.main()
