import unittest

from zmkmon import bluez
from zmkmon.hostlink import (
    HOSTLINK_COMMAND_UUID,
    HOSTLINK_SERVICE_UUID,
    HOSTLINK_STATE_UUID,
    CommandOp,
    HostlinkError,
    battery_percent,
    encode_command,
    parse_state,
)

from .fakes import state_bytes


class UuidTest(unittest.TestCase):
    def test_uuids_match_the_firmware_spec(self) -> None:
        self.assertEqual(HOSTLINK_SERVICE_UUID, "87150000-e023-4257-a933-bd35e7b3ca74")
        self.assertEqual(HOSTLINK_STATE_UUID, "87150001-e023-4257-a933-bd35e7b3ca74")
        self.assertEqual(HOSTLINK_COMMAND_UUID, "87150002-e023-4257-a933-bd35e7b3ca74")

    def test_bluez_uses_the_same_uuids(self) -> None:
        self.assertEqual(bluez.HOSTLINK_SERVICE_UUID, HOSTLINK_SERVICE_UUID)


class ParseStateTest(unittest.TestCase):
    def test_fields_of_a_typical_value(self) -> None:
        state = parse_state(state_bytes(layer_index=2, active_mask=0b101, central=87, peripheral=64))
        self.assertEqual(state.layer_index, 2)
        self.assertEqual(state.active_ids, frozenset({0, 2}))
        self.assertEqual((state.central, state.peripheral), (87, 64))

    def test_mask_is_uint32_little_endian(self) -> None:
        raw = bytes([1, 0, 0x00, 0x00, 0x00, 0x80, 43, 40])
        self.assertEqual(parse_state(raw).active_ids, frozenset({31}))
        raw = bytes([1, 0, 0x01, 0x00, 0x01, 0x00, 43, 40])
        self.assertEqual(parse_state(raw).active_ids, frozenset({0, 16}))

    def test_zero_mask_has_no_active_layer(self) -> None:
        self.assertEqual(parse_state(state_bytes(active_mask=0)).active_ids, frozenset())

    def test_255_battery_is_unknown(self) -> None:
        state = parse_state(state_bytes(central=255, peripheral=255))
        self.assertIsNone(state.central)
        self.assertIsNone(state.peripheral)

    def test_battery_values_above_100_are_unknown(self) -> None:
        self.assertEqual(battery_percent(0), 0)
        self.assertEqual(battery_percent(100), 100)
        self.assertIsNone(battery_percent(101))
        self.assertIsNone(battery_percent(254))

    def test_wrong_length_is_refused(self) -> None:
        for length in (0, 7, 9):
            with self.subTest(length=length):
                with self.assertRaises(HostlinkError):
                    parse_state(bytes([1] * length))

    def test_other_version_is_refused(self) -> None:
        raw = bytearray(state_bytes())
        raw[0] = 2
        with self.assertRaises(HostlinkError):
            parse_state(bytes(raw))

    def test_states_compare_by_value(self) -> None:
        self.assertEqual(parse_state(state_bytes(central=50)), parse_state(state_bytes(central=50)))
        self.assertNotEqual(parse_state(state_bytes(central=50)), parse_state(state_bytes(central=49)))


class EncodeCommandTest(unittest.TestCase):
    def test_frame_is_op_then_layer(self) -> None:
        self.assertEqual(encode_command(CommandOp.ACTIVATE, 6), b"\x01\x06")
        self.assertEqual(encode_command(2, 3), b"\x02\x03")
        self.assertEqual(encode_command(CommandOp.TO_LAYER, 0), b"\x03\x00")

    def test_unknown_op_is_refused(self) -> None:
        for op in (0, 4, 255):
            with self.subTest(op=op):
                with self.assertRaises(HostlinkError):
                    encode_command(op, 1)

    def test_layer_id_must_fit_one_byte(self) -> None:
        self.assertEqual(encode_command(1, 255), b"\x01\xff")
        for layer in (-1, 256):
            with self.subTest(layer=layer):
                with self.assertRaises(HostlinkError):
                    encode_command(1, layer)

    def test_bool_is_not_a_layer_id(self) -> None:
        with self.assertRaises(HostlinkError):
            encode_command(1, True)


if __name__ == "__main__":
    unittest.main()
