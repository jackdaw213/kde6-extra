import unittest

from zmkmon import bluez
import dataclasses

from zmkmon.hostlink import (
    HOSTLINK_COMMAND_UUID,
    HOSTLINK_SERVICE_UUID,
    HOSTLINK_STATE_UUID,
    BleProfile,
    CommandOp,
    HostlinkError,
    Transport,
    battery_percent,
    encode_command,
    parse_state,
)

from .fakes import state_bytes, state_v2_bytes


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

    def test_unknown_version_is_refused(self) -> None:
        for version in (0, 3, 255):
            with self.subTest(version=version):
                raw = bytearray(state_bytes())
                raw[0] = version
                with self.assertRaises(HostlinkError):
                    parse_state(bytes(raw))

    def test_version_1_has_no_bluetooth_or_output_data(self) -> None:
        state = parse_state(state_bytes(layer_index=1, active_mask=2, central=50, peripheral=49))
        self.assertIsNone(state.bluetooth)
        self.assertIsNone(state.output)
        self.assertEqual((state.layer_index, state.central, state.peripheral), (1, 50, 49))

    def test_states_compare_by_value(self) -> None:
        self.assertEqual(parse_state(state_bytes(central=50)), parse_state(state_bytes(central=50)))
        self.assertNotEqual(parse_state(state_bytes(central=50)), parse_state(state_bytes(central=49)))


class ParseStateV2Test(unittest.TestCase):
    def test_v1_fields_keep_their_meaning(self) -> None:
        state = parse_state(state_v2_bytes(layer_index=2, active_mask=0b101, central=87, peripheral=255))
        self.assertEqual(state.layer_index, 2)
        self.assertEqual(state.active_ids, frozenset({0, 2}))
        self.assertEqual((state.central, state.peripheral), (87, None))

    def test_bluetooth_profiles_of_a_typical_value(self) -> None:
        state = parse_state(
            state_v2_bytes(active_profile=0, profile_count=5, paired=0b00011, connected=0b00001)
        )
        assert state.bluetooth is not None
        self.assertEqual(state.bluetooth.active, 0)
        self.assertEqual(state.bluetooth.count, 5)
        self.assertEqual(
            state.bluetooth.profiles,
            (
                BleProfile(index=0, paired=True, connected=True, active=True),
                BleProfile(index=1, paired=True, connected=False, active=False),
                BleProfile(index=2, paired=False, connected=False, active=False),
                BleProfile(index=3, paired=False, connected=False, active=False),
                BleProfile(index=4, paired=False, connected=False, active=False),
            ),
        )

    def test_active_profile_255_is_unknown(self) -> None:
        state = parse_state(state_v2_bytes(active_profile=255, profile_count=3, paired=0b111, connected=0))
        assert state.bluetooth is not None
        self.assertIsNone(state.bluetooth.active)
        self.assertFalse(any(profile.active for profile in state.bluetooth.profiles))
        self.assertEqual([profile.paired for profile in state.bluetooth.profiles], [True] * 3)

    def test_zero_profiles_is_a_valid_empty_list(self) -> None:
        state = parse_state(state_v2_bytes(active_profile=255, profile_count=0, paired=0, connected=0))
        assert state.bluetooth is not None
        self.assertEqual(state.bluetooth.profiles, ())
        self.assertEqual(state.bluetooth.count, 0)

    def test_eight_profiles_is_the_largest_count(self) -> None:
        state = parse_state(state_v2_bytes(active_profile=7, profile_count=8, paired=0xFF, connected=0x80))
        assert state.bluetooth is not None
        self.assertEqual(state.bluetooth.count, 8)
        self.assertTrue(state.bluetooth.profiles[7].connected)
        self.assertTrue(state.bluetooth.profiles[7].active)

    def test_output_transports(self) -> None:
        cases = {0: Transport.NONE, 1: Transport.USB, 2: Transport.BLE}
        for code, transport in cases.items():
            with self.subTest(transport=transport):
                output = parse_state(state_v2_bytes(transport=code)).output
                assert output is not None
                self.assertIs(output.transport, transport)

    def test_output_power_and_ready_flags(self) -> None:
        output = parse_state(state_v2_bytes(usb_powered=True, usb_ready=False)).output
        assert output is not None
        self.assertEqual((output.usb_powered, output.usb_ready), (True, False))
        output = parse_state(state_v2_bytes(usb_powered=True, usb_ready=True, transport=1)).output
        assert output is not None
        self.assertEqual((output.transport, output.usb_powered, output.usb_ready), (Transport.USB, True, True))

    def test_bad_lengths_are_refused(self) -> None:
        good = state_v2_bytes()
        for raw in (b"", good[:8], good[:12], good + b"\x00"):
            with self.subTest(length=len(raw)):
                with self.assertRaises(HostlinkError):
                    parse_state(raw)

    def test_version_1_with_v2_length_is_refused(self) -> None:
        with self.assertRaises(HostlinkError):
            parse_state(bytes([1]) + state_v2_bytes()[1:])

    def test_active_profile_must_be_below_the_count(self) -> None:
        with self.assertRaises(HostlinkError):
            parse_state(state_v2_bytes(active_profile=4, profile_count=4))
        with self.assertRaises(HostlinkError):
            parse_state(state_v2_bytes(active_profile=0, profile_count=0))

    def test_profile_count_above_eight_is_refused(self) -> None:
        with self.assertRaises(HostlinkError):
            parse_state(state_v2_bytes(active_profile=255, profile_count=9, paired=0, connected=0))

    def test_mask_bits_at_or_above_the_count_are_refused(self) -> None:
        with self.subTest(field="paired"):
            with self.assertRaises(HostlinkError):
                parse_state(state_v2_bytes(profile_count=3, paired=0b1000))
        with self.subTest(field="connected"):
            with self.assertRaises(HostlinkError):
                parse_state(state_v2_bytes(profile_count=3, connected=0b100_0000))
        with self.subTest(field="zero count"):
            with self.assertRaises(HostlinkError):
                parse_state(state_v2_bytes(active_profile=255, profile_count=0, paired=1, connected=0))

    def test_transport_3_is_refused(self) -> None:
        with self.assertRaises(HostlinkError):
            parse_state(state_v2_bytes(transport=3))

    def test_reserved_output_bits_are_refused(self) -> None:
        for bit in range(4, 8):
            with self.subTest(bit=bit):
                raw = bytearray(state_v2_bytes())
                raw[12] |= 1 << bit
                with self.assertRaises(HostlinkError):
                    parse_state(bytes(raw))

    def test_new_fields_are_frozen(self) -> None:
        state = parse_state(state_v2_bytes())
        assert state.bluetooth is not None and state.output is not None
        with self.assertRaises(dataclasses.FrozenInstanceError):
            state.output.usb_ready = True  # type: ignore[misc]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            state.bluetooth.active = 1  # type: ignore[misc]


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
