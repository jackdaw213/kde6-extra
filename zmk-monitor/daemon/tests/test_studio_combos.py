"""Studio client, combos subsystem: request bytes, answers, refusals and notifications (fake transport)."""

import unittest

from zmkmon import messages as m
from zmkmon.framing import encode_frame
from zmkmon.proto import encode
from zmkmon.studio import StudioClient, StudioError

from .fakes import FakeScheduler
from .test_studio import RecordingTransport, reply


def combos_reply(request_id: int, **part: object) -> bytes:
    return reply(request_id, combos=m.CombosResponse(**part))


def sample_combo() -> m.Combo:
    return m.Combo(key_positions=[1, 2], layers=0, binding=m.BehaviorBinding(behavior_id=1, param1=4))


class CombosClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = RecordingTransport()
        self.scheduler = FakeScheduler()
        self.client = StudioClient(self.transport, self.scheduler, timeout=5.0)

    def test_get_combos_request_bytes(self) -> None:
        self.client.get_combos()
        self.assertEqual(self.transport.sent, [encode_frame(bytes.fromhex("080132020801"))])

    def test_get_combos_returns_the_slots(self) -> None:
        future = self.client.get_combos()
        value = m.Combos(
            combos=[m.ComboEntry(index=2, combo=sample_combo())], max_combos=64, max_keys_per_combo=4
        )
        self.client.feed(combos_reply(1, get_combos=value))
        self.assertEqual(future.result(), value)

    def test_empty_slot_list_is_a_valid_answer(self) -> None:
        future = self.client.get_combos()
        self.client.feed(combos_reply(1, get_combos=m.Combos(max_combos=64, max_keys_per_combo=4)))
        self.assertEqual(future.result().combos, [])

    def test_rpc_not_found_is_a_studio_error(self) -> None:
        future = self.client.get_combos()
        self.client.feed(reply(1, meta=m.MetaResponse(simple_error=m.ErrorCondition.RPC_NOT_FOUND)))
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "RPC_NOT_FOUND")

    def test_timeout_on_a_combos_request(self) -> None:
        future = self.client.get_combos()
        self.scheduler.fire_all()
        with self.assertRaises(TimeoutError):
            future.result()

    def test_set_combo_request_bytes(self) -> None:
        self.client.set_combo(3, sample_combo())
        expected = m.StudioRequest(
            request_id=1,
            combos=m.CombosRequest(set_combo=m.SetComboRequest(index=3, combo=sample_combo())),
        )
        self.assertEqual(self.transport.sent, [encode_frame(encode(expected))])

    def test_set_combo_ok_resolves_to_none(self) -> None:
        future = self.client.set_combo(0, sample_combo())
        self.client.feed(combos_reply(1, set_combo=m.SetComboResult.OK))
        self.assertIsNone(future.result())

    def test_set_combo_refusal_is_a_studio_error(self) -> None:
        future = self.client.set_combo(70, sample_combo())
        self.client.feed(combos_reply(1, set_combo=m.SetComboResult.INVALID_LOCATION))
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "INVALID_LOCATION")

    def test_add_combo_returns_the_index_the_keyboard_chose(self) -> None:
        future = self.client.add_combo(sample_combo())
        details = m.AddComboResponseDetails(index=5, combo=sample_combo())
        self.client.feed(combos_reply(1, add_combo=m.AddComboResponse(ok=details)))
        self.assertEqual(future.result().index, 5)

    def test_add_combo_request_bytes(self) -> None:
        self.client.add_combo(sample_combo())
        expected = m.StudioRequest(
            request_id=1, combos=m.CombosRequest(add_combo=m.AddComboRequest(combo=sample_combo()))
        )
        self.assertEqual(self.transport.sent, [encode_frame(encode(expected))])

    def test_add_combo_without_space_is_a_studio_error(self) -> None:
        future = self.client.add_combo(sample_combo())
        self.client.feed(combos_reply(1, add_combo=m.AddComboResponse(err=m.AddComboErrorCode.NO_SPACE)))
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "NO_SPACE")

    def test_remove_combo_ok_and_invalid_index(self) -> None:
        ok = self.client.remove_combo(1)
        self.client.feed(combos_reply(1, remove_combo=m.RemoveComboResponse(ok=m.RemoveComboOk())))
        self.assertIsNone(ok.result())
        bad = self.client.remove_combo(60)
        self.client.feed(
            combos_reply(2, remove_combo=m.RemoveComboResponse(err=m.RemoveComboErrorCode.INVALID_INDEX))
        )
        with self.assertRaises(StudioError) as caught:
            bad.result()
        self.assertEqual(caught.exception.code, "INVALID_INDEX")

    def test_check_combos_unsaved_returns_the_flag(self) -> None:
        future = self.client.check_combos_unsaved()
        self.client.feed(combos_reply(1, check_unsaved_changes=True))
        self.assertIs(future.result(), True)

    def test_save_combos_ok_refused_and_error(self) -> None:
        ok = self.client.save_combos()
        self.client.feed(combos_reply(1, save_changes=m.CombosSaveChangesResponse(ok=True)))
        self.assertIsNone(ok.result())

        rejected = self.client.save_combos()
        self.client.feed(combos_reply(2, save_changes=m.CombosSaveChangesResponse(ok=False)))
        with self.assertRaises(StudioError) as caught:
            rejected.result()
        self.assertEqual(caught.exception.code, "SAVE_REJECTED")

        failed = self.client.save_combos()
        self.client.feed(
            combos_reply(3, save_changes=m.CombosSaveChangesResponse(err=m.SaveChangesErrorCode.GENERIC))
        )
        with self.assertRaises(StudioError) as caught:
            failed.result()
        self.assertEqual(caught.exception.code, "GENERIC")

    def test_discard_combos_resolves_to_none(self) -> None:
        future = self.client.discard_combos()
        self.client.feed(combos_reply(1, discard_changes=True))
        self.assertIsNone(future.result())

    def test_combos_unsaved_notification_calls_only_its_callback(self) -> None:
        keymap_calls: list[bool] = []
        combos_calls: list[bool] = []
        self.client.on_unsaved_changes = keymap_calls.append
        self.client.on_combos_unsaved_changes = combos_calls.append
        combos_note = m.StudioNotification(
            combos=m.CombosNotification(unsaved_changes_status_changed=True)
        )
        self.client.feed(encode_frame(encode(m.StudioResponse(notification=combos_note))))
        keymap_note = m.StudioNotification(
            keymap=m.KeymapNotification(unsaved_changes_status_changed=False)
        )
        self.client.feed(encode_frame(encode(m.StudioResponse(notification=keymap_note))))
        self.assertEqual(combos_calls, [True])
        self.assertEqual(keymap_calls, [False])


if __name__ == "__main__":
    unittest.main()
