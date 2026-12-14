import unittest

from zmkmon import messages as m
from zmkmon.proto import DecodeError, Kind, decode, encode, pb
from dataclasses import dataclass


@dataclass
class _Wide:
    value: int = pb(1, Kind.UINT32)
    signed: int = pb(2, Kind.INT32)
    zig: int = pb(3, Kind.SINT32)
    flag: bool = pb(4, Kind.BOOL)
    text: str = pb(5, Kind.STRING)
    blob: bytes = pb(6, Kind.BYTES)
    nums: list[int] = pb(7, Kind.UINT32, repeated=True)


class VarintTest(unittest.TestCase):
    def test_uint32_round_trip(self) -> None:
        for value in (0, 1, 127, 128, 300, 2**31, 2**32 - 1):
            message = _Wide(value=value)
            self.assertEqual(decode(_Wide, encode(message)).value, value)

    def test_one_byte_varint_encoding(self) -> None:
        self.assertEqual(encode(_Wide(value=1)), b"\x08\x01")
        self.assertEqual(encode(_Wide(value=300)), b"\x08\xac\x02")

    def test_uint32_out_of_range_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            encode(_Wide(value=2**32))
        with self.assertRaises(ValueError):
            encode(_Wide(value=-1))

    def test_varint_longer_than_ten_bytes_is_rejected(self) -> None:
        with self.assertRaises(DecodeError):
            decode(_Wide, b"\x08" + b"\xff" * 10 + b"\x01")

    def test_truncated_varint_is_rejected(self) -> None:
        with self.assertRaises(DecodeError):
            decode(_Wide, b"\x08\x80")


class SignedTest(unittest.TestCase):
    def test_sint32_zigzag_encoding(self) -> None:
        self.assertEqual(encode(m.BehaviorBinding(behavior_id=-1)), b"\x08\x01")
        self.assertEqual(encode(m.BehaviorBinding(behavior_id=1)), b"\x08\x02")

    def test_sint32_round_trip_at_limits(self) -> None:
        for value in (-(2**31), -1, 0, 1, 2**31 - 1):
            message = m.BehaviorBinding(behavior_id=value, param1=1, param2=2)
            self.assertEqual(decode(m.BehaviorBinding, encode(message)).behavior_id, value)

    def test_int32_negative_takes_ten_bytes(self) -> None:
        data = encode(m.SetLayerBindingRequest(key_position=-1))
        self.assertEqual(len(data), 1 + 10)
        self.assertEqual(decode(m.SetLayerBindingRequest, data).key_position, -1)

    def test_int32_out_of_range_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            encode(m.SetLayerBindingRequest(key_position=2**31))


class PresenceTest(unittest.TestCase):
    def test_implicit_default_is_not_written(self) -> None:
        self.assertEqual(encode(m.BehaviorBinding()), b"")
        self.assertEqual(encode(_Wide()), b"")

    def test_oneof_false_is_written(self) -> None:
        self.assertEqual(encode(m.CoreResponse(reset_settings=False)), b"\x20\x00")
        decoded = decode(m.CoreResponse, b"\x20\x00")
        self.assertIs(decoded.reset_settings, False)

    def test_unset_oneof_member_is_absent_after_decode(self) -> None:
        decoded = decode(m.CoreResponse, b"")
        self.assertIsNone(decoded.reset_settings)
        self.assertIsNone(decoded.get_device_info)

    def test_empty_message_in_oneof_is_present(self) -> None:
        data = encode(m.KeymapRequest(add_layer=m.AddLayerRequest()))
        self.assertEqual(data, b"\x4a\x00")
        self.assertIsInstance(decode(m.KeymapRequest, data).add_layer, m.AddLayerRequest)


class RepeatedTest(unittest.TestCase):
    def test_repeated_scalars_are_written_packed(self) -> None:
        self.assertEqual(encode(_Wide(nums=[1, 2, 3])), b"\x3a\x03\x01\x02\x03")

    def test_packed_and_unpacked_both_decode(self) -> None:
        packed = decode(m.ListAllBehaviorsResponse, b"\x0a\x03\x01\x02\x03")
        unpacked = decode(m.ListAllBehaviorsResponse, b"\x08\x01\x08\x02\x08\x03")
        self.assertEqual(packed.behaviors, [1, 2, 3])
        self.assertEqual(unpacked.behaviors, [1, 2, 3])

    def test_repeated_messages_round_trip(self) -> None:
        keymap = m.Keymap(
            layers=[
                m.Layer(id=0, name="default", bindings=[m.BehaviorBinding(behavior_id=1, param1=4)]),
                m.Layer(id=1, name="lower", bindings=[]),
            ],
            available_layers=8,
            max_layer_name_length=20,
        )
        self.assertEqual(decode(m.Keymap, encode(keymap)), keymap)


class StringTest(unittest.TestCase):
    def test_utf8_round_trip(self) -> None:
        message = _Wide(text="Sofle ü", blob=b"\x00\xab")
        decoded = decode(_Wide, encode(message))
        self.assertEqual(decoded.text, "Sofle ü")
        self.assertEqual(decoded.blob, b"\x00\xab")

    def test_invalid_utf8_is_rejected(self) -> None:
        with self.assertRaises(DecodeError):
            decode(_Wide, b"\x2a\x01\xff")


class UnknownFieldTest(unittest.TestCase):
    def test_unknown_varint_field_is_skipped(self) -> None:
        data = encode(m.BehaviorBinding(behavior_id=1)) + b"\x78\x05"  # field 15, varint 5
        self.assertEqual(decode(m.BehaviorBinding, data).behavior_id, 1)

    def test_unknown_length_delimited_field_is_skipped(self) -> None:
        data = b"\x7a\x02ab" + encode(m.BehaviorBinding(param1=9))  # field 15, len 2
        self.assertEqual(decode(m.BehaviorBinding, data).param1, 9)

    def test_group_wire_type_is_rejected(self) -> None:
        with self.assertRaises(DecodeError):
            decode(m.BehaviorBinding, b"\x0b")  # field 1, start group

    def test_truncated_length_is_rejected(self) -> None:
        with self.assertRaises(DecodeError):
            decode(m.Layer, b"\x12\x05ab")

    def test_field_number_zero_is_rejected(self) -> None:
        with self.assertRaises(DecodeError):
            decode(m.BehaviorBinding, b"\x00\x00")

    def test_unknown_enum_value_is_kept_as_number(self) -> None:
        decoded = decode(m.MetaResponse, b"\x10\x63")  # simple_error = 99
        self.assertEqual(decoded.simple_error, 99)
        self.assertEqual(decode(m.MetaResponse, b"\x10\x01").simple_error, m.ErrorCondition.UNLOCK_REQUIRED)


class SchemaTest(unittest.TestCase):
    def test_request_bytes_match_the_probe(self) -> None:
        cases = {
            "08011a020801": m.StudioRequest(request_id=1, core=m.CoreRequest(get_device_info=True)),
            "08021a021001": m.StudioRequest(request_id=2, core=m.CoreRequest(get_lock_state=True)),
            "08032a023001": m.StudioRequest(request_id=3, keymap=m.KeymapRequest(get_physical_layouts=True)),
            "080422020801": m.StudioRequest(request_id=4, behaviors=m.BehaviorsRequest(list_all_behaviors=True)),
        }
        for expected, request in cases.items():
            self.assertEqual(encode(request).hex(), expected)

    def test_duplicate_field_number_is_a_schema_error(self) -> None:
        @dataclass
        class Broken:
            a: int = pb(1, Kind.UINT32)
            b: int = pb(1, Kind.UINT32)

        with self.assertRaises(TypeError):
            decode(Broken, b"")

    def test_missing_declaration_is_a_schema_error(self) -> None:
        @dataclass
        class Undeclared:
            a: int = 0

        with self.assertRaises(TypeError):
            encode(Undeclared())


if __name__ == "__main__":
    unittest.main()
