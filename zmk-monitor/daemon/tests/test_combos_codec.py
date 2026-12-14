"""Codec of the fork combos subsystem (docs/proto/fork/combos.proto) and its Studio envelope (field 6).

Every message is encoded and decoded back. The byte strings were worked out by hand from the schema.
"""

import unittest

from zmkmon import messages as m
from zmkmon.proto import decode, encode


def binding(behavior_id: int = 1, param1: int = 0x20, param2: int = 0) -> m.BehaviorBinding:
    return m.BehaviorBinding(behavior_id=behavior_id, param1=param1, param2=param2)


def sample_combo() -> m.Combo:
    return m.Combo(
        key_positions=[5, 12],
        layers=0b1010,
        binding=binding(),
        timeout_ms=50,
        require_prior_idle_ms=-1,
        slow_release=True,
    )


class WireBytesTest(unittest.TestCase):
    def test_get_combos_request_is_subsystem_six(self) -> None:
        request = m.StudioRequest(request_id=1, combos=m.CombosRequest(get_combos=True))
        self.assertEqual(encode(request).hex(), "080132020801")

    def test_combo_bytes(self) -> None:
        combo = m.Combo(
            key_positions=[5, 12],
            binding=binding(behavior_id=1, param1=0x20),
            timeout_ms=-1,
            require_prior_idle_ms=-1,
            slow_release=True,
        )
        # key_positions packed (field 1), binding (field 3), timeout_ms zigzag -1 = 1 (field 4),
        # require_prior_idle_ms zigzag -1 = 1 (field 5), slow_release (field 6)
        self.assertEqual(encode(combo).hex(), "0a02050c" "1a04" "08021020" "2001" "2801" "3001")

    def test_timeout_is_zigzag(self) -> None:
        self.assertEqual(encode(m.Combo(timeout_ms=50)).hex(), "2064")
        self.assertEqual(decode(m.Combo, bytes.fromhex("2064")).timeout_ms, 50)

    def test_set_combo_request_bytes(self) -> None:
        request = m.StudioRequest(
            request_id=2,
            combos=m.CombosRequest(set_combo=m.SetComboRequest(index=3, combo=m.Combo())),
        )
        # request_id 2; subsystem 6 holds CombosRequest: set_combo (field 2) holds index 3, combo {}
        self.assertEqual(encode(request).hex(), "08023206" "1204" "0803" "1200")

    def test_default_values_are_not_written(self) -> None:
        self.assertEqual(encode(m.Combo(layers=0)), b"")


class RoundTripTest(unittest.TestCase):
    def assertRoundTrip(self, cls: type, value: object) -> None:
        self.assertEqual(decode(cls, encode(value)), value)

    def test_combo_round_trip_with_every_field(self) -> None:
        self.assertRoundTrip(m.Combo, sample_combo())

    def test_combo_round_trip_at_sint32_limits(self) -> None:
        combo = m.Combo(key_positions=[0, 63], timeout_ms=-(2**31), require_prior_idle_ms=2**31 - 1)
        self.assertRoundTrip(m.Combo, combo)

    def test_combo_entry_round_trip(self) -> None:
        self.assertRoundTrip(m.ComboEntry, m.ComboEntry(index=7, combo=sample_combo()))

    def test_combos_round_trip(self) -> None:
        value = m.Combos(
            combos=[m.ComboEntry(index=0, combo=sample_combo()), m.ComboEntry(index=9, combo=m.Combo())],
            max_combos=64,
            max_keys_per_combo=4,
        )
        self.assertRoundTrip(m.Combos, value)

    def test_empty_combos_round_trip(self) -> None:
        self.assertRoundTrip(m.Combos, m.Combos(max_combos=64, max_keys_per_combo=4))

    def test_set_combo_request_round_trip(self) -> None:
        self.assertRoundTrip(m.SetComboRequest, m.SetComboRequest(index=63, combo=sample_combo()))

    def test_add_combo_request_round_trip(self) -> None:
        self.assertRoundTrip(m.AddComboRequest, m.AddComboRequest(combo=sample_combo()))

    def test_add_combo_response_ok_round_trip(self) -> None:
        details = m.AddComboResponseDetails(index=0, combo=sample_combo())
        self.assertRoundTrip(m.AddComboResponse, m.AddComboResponse(ok=details))

    def test_add_combo_response_ok_with_index_zero_is_still_present(self) -> None:
        decoded = decode(m.AddComboResponse, encode(m.AddComboResponse(ok=m.AddComboResponseDetails())))
        self.assertIsNotNone(decoded.ok)
        self.assertEqual(decoded.ok.index, 0)
        self.assertIsNone(decoded.err)

    def test_add_combo_response_error_round_trip(self) -> None:
        for code in m.AddComboErrorCode:
            with self.subTest(code=code):
                self.assertRoundTrip(m.AddComboResponse, m.AddComboResponse(err=code))

    def test_remove_combo_request_round_trip(self) -> None:
        self.assertRoundTrip(m.RemoveComboRequest, m.RemoveComboRequest(index=12))

    def test_remove_combo_response_ok_round_trip(self) -> None:
        decoded = decode(m.RemoveComboResponse, encode(m.RemoveComboResponse(ok=m.RemoveComboOk())))
        self.assertIsInstance(decoded.ok, m.RemoveComboOk)
        self.assertIsNone(decoded.err)

    def test_remove_combo_response_error_round_trip(self) -> None:
        for code in m.RemoveComboErrorCode:
            with self.subTest(code=code):
                self.assertRoundTrip(m.RemoveComboResponse, m.RemoveComboResponse(err=code))

    def test_combos_save_changes_response_round_trip(self) -> None:
        self.assertRoundTrip(m.CombosSaveChangesResponse, m.CombosSaveChangesResponse(ok=True))
        self.assertRoundTrip(m.CombosSaveChangesResponse, m.CombosSaveChangesResponse(ok=False))
        for code in m.SaveChangesErrorCode:
            with self.subTest(code=code):
                self.assertRoundTrip(m.CombosSaveChangesResponse, m.CombosSaveChangesResponse(err=code))

    def test_combos_request_every_member_round_trip(self) -> None:
        members = [
            m.CombosRequest(get_combos=True),
            m.CombosRequest(set_combo=m.SetComboRequest(index=1, combo=sample_combo())),
            m.CombosRequest(check_unsaved_changes=True),
            m.CombosRequest(save_changes=True),
            m.CombosRequest(discard_changes=True),
            m.CombosRequest(add_combo=m.AddComboRequest(combo=sample_combo())),
            m.CombosRequest(remove_combo=m.RemoveComboRequest(index=2)),
        ]
        for value in members:
            with self.subTest(value=value):
                self.assertRoundTrip(m.CombosRequest, value)

    def test_combos_response_every_member_round_trip(self) -> None:
        details = m.AddComboResponseDetails(index=4, combo=sample_combo())
        members = [
            m.CombosResponse(get_combos=m.Combos(max_combos=64, max_keys_per_combo=4)),
            m.CombosResponse(set_combo=m.SetComboResult.OK),
            m.CombosResponse(set_combo=m.SetComboResult.INVALID_PARAMETERS),
            m.CombosResponse(check_unsaved_changes=True),
            m.CombosResponse(check_unsaved_changes=False),
            m.CombosResponse(save_changes=m.CombosSaveChangesResponse(ok=True)),
            m.CombosResponse(discard_changes=True),
            m.CombosResponse(add_combo=m.AddComboResponse(ok=details)),
            m.CombosResponse(add_combo=m.AddComboResponse(err=m.AddComboErrorCode.NO_SPACE)),
            m.CombosResponse(remove_combo=m.RemoveComboResponse(ok=m.RemoveComboOk())),
            m.CombosResponse(remove_combo=m.RemoveComboResponse(err=m.RemoveComboErrorCode.INVALID_INDEX)),
        ]
        for value in members:
            with self.subTest(value=value):
                self.assertRoundTrip(m.CombosResponse, value)

    def test_set_combo_enum_values_match_the_schema(self) -> None:
        self.assertEqual(
            [member.value for member in m.SetComboResult],
            [0, 1, 2, 3],
        )
        self.assertEqual(m.SetComboResult.INVALID_LOCATION.name, "INVALID_LOCATION")

    def test_combos_notification_round_trip(self) -> None:
        for flag in (True, False):
            with self.subTest(flag=flag):
                value = m.CombosNotification(unsaved_changes_status_changed=flag)
                self.assertRoundTrip(m.CombosNotification, value)

    def test_envelope_request_round_trip(self) -> None:
        value = m.StudioRequest(request_id=77, combos=m.CombosRequest(remove_combo=m.RemoveComboRequest(3)))
        self.assertRoundTrip(m.StudioRequest, value)

    def test_envelope_response_round_trip(self) -> None:
        part = m.CombosResponse(get_combos=m.Combos(max_combos=64, max_keys_per_combo=4))
        value = m.StudioResponse(request_response=m.RequestResponse(request_id=5, combos=part))
        self.assertRoundTrip(m.StudioResponse, value)

    def test_envelope_notification_round_trip(self) -> None:
        note = m.CombosNotification(unsaved_changes_status_changed=True)
        value = m.StudioResponse(notification=m.StudioNotification(combos=note))
        self.assertRoundTrip(m.StudioResponse, value)

    def test_combos_field_is_six_in_every_envelope(self) -> None:
        request = m.StudioRequest(request_id=1, combos=m.CombosRequest(get_combos=True))
        self.assertIsNone(decode(m.StudioRequest, encode(request)).keymap)
        response = m.RequestResponse(request_id=1, combos=m.CombosResponse(check_unsaved_changes=True))
        self.assertIsNotNone(decode(m.RequestResponse, encode(response)).combos)
        note = m.StudioNotification(combos=m.CombosNotification(unsaved_changes_status_changed=True))
        self.assertIsNotNone(decode(m.StudioNotification, encode(note)).combos)


if __name__ == "__main__":
    unittest.main()
