import unittest

from zmkmon import messages as m
from zmkmon.framing import encode_frame
from zmkmon.proto import encode
from zmkmon.studio import ConnectionLost, StudioClient, StudioError

from .fakes import FakeScheduler


class RecordingTransport:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def send(self, data: bytes) -> None:
        self.sent.append(data)


def reply(request_id: int, **part: object) -> bytes:
    response = m.StudioResponse(request_response=m.RequestResponse(request_id=request_id, **part))
    return encode_frame(encode(response))


class StudioClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = RecordingTransport()
        self.scheduler = FakeScheduler()
        self.client = StudioClient(self.transport, self.scheduler, timeout=5.0)

    def test_request_bytes_and_increasing_ids(self) -> None:
        self.client.get_device_info()
        self.client.get_lock_state()
        self.assertEqual(
            self.transport.sent,
            [
                encode_frame(bytes.fromhex("08011a020801")),
                encode_frame(bytes.fromhex("08021a021001")),
            ],
        )

    def test_response_matches_by_request_id_out_of_order(self) -> None:
        first = self.client.get_device_info()
        second = self.client.get_lock_state()
        self.client.feed(reply(2, core=m.CoreResponse(get_lock_state=m.LockState.UNLOCKED)))
        self.assertTrue(second.done())
        self.assertEqual(second.result(), m.LockState.UNLOCKED)
        self.assertFalse(first.done())
        self.client.feed(reply(1, core=m.CoreResponse(
            get_device_info=m.GetDeviceInfoResponse(name="Sofle", serial_number=b"\x01"))))
        self.assertEqual(first.result().name, "Sofle")
        self.assertEqual(self.client.pending_count, 0)

    def test_response_split_over_several_chunks(self) -> None:
        future = self.client.get_lock_state()
        frame = reply(1, core=m.CoreResponse(get_lock_state=m.LockState.LOCKED))
        for index in range(len(frame)):
            self.client.feed(frame[index : index + 1])
        self.assertEqual(future.result(), m.LockState.LOCKED)

    def test_timeout_raises_timeout_error(self) -> None:
        future = self.client.get_keymap()
        self.assertEqual(self.scheduler.live_delays(), [5.0])
        self.scheduler.fire_all()
        with self.assertRaises(TimeoutError):
            future.result()
        self.assertEqual(self.client.pending_count, 0)

    def test_late_response_after_timeout_is_ignored(self) -> None:
        future = self.client.get_lock_state()
        self.scheduler.fire_all()
        self.client.feed(reply(1, core=m.CoreResponse(get_lock_state=m.LockState.UNLOCKED)))
        with self.assertRaises(TimeoutError):
            future.result()

    def test_answered_request_cancels_its_timer(self) -> None:
        future = self.client.get_lock_state()
        self.client.feed(reply(1, core=m.CoreResponse(get_lock_state=m.LockState.UNLOCKED)))
        self.assertTrue(future.done())
        self.assertEqual(self.scheduler.live_delays(), [])

    def test_meta_error_becomes_studio_error_with_condition_name(self) -> None:
        future = self.client.set_layer_binding(
            0, 0, m.BehaviorBinding(behavior_id=1)
        )
        self.client.feed(reply(1, meta=m.MetaResponse(simple_error=m.ErrorCondition.UNLOCK_REQUIRED)))
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "UNLOCK_REQUIRED")

    def test_enum_refusal_becomes_studio_error(self) -> None:
        future = self.client.set_layer_binding(9, 0, m.BehaviorBinding(behavior_id=1))
        self.client.feed(reply(1, keymap=m.KeymapResponse(
            set_layer_binding=m.SetLayerBindingResult.INVALID_LOCATION)))
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "INVALID_LOCATION")

    def test_set_layer_binding_ok_resolves_to_none(self) -> None:
        future = self.client.set_layer_binding(0, 1, m.BehaviorBinding(behavior_id=2))
        self.client.feed(reply(1, keymap=m.KeymapResponse(set_layer_binding=m.SetLayerBindingResult.OK)))
        self.assertIsNone(future.result())

    def test_set_layer_binding_request_bytes(self) -> None:
        self.client.set_layer_binding(1, 2, m.BehaviorBinding(behavior_id=-1, param1=7, param2=0))
        expected = m.StudioRequest(
            request_id=1,
            keymap=m.KeymapRequest(
                set_layer_binding=m.SetLayerBindingRequest(
                    layer_id=1, key_position=2, binding=m.BehaviorBinding(behavior_id=-1, param1=7)
                )
            ),
        )
        self.assertEqual(self.transport.sent, [encode_frame(encode(expected))])

    def test_undecodable_frame_is_dropped_and_the_stream_goes_on(self) -> None:
        future = self.client.get_lock_state()
        self.client.feed(encode_frame(b"\xff"))  # truncated varint
        self.assertFalse(future.done())
        self.client.feed(reply(1, core=m.CoreResponse(get_lock_state=m.LockState.UNLOCKED)))
        self.assertEqual(future.result(), m.LockState.UNLOCKED)

    def test_lock_and_unsaved_notifications_call_back(self) -> None:
        locks: list[m.LockState] = []
        unsaved: list[bool] = []
        self.client.on_lock_state = locks.append
        self.client.on_unsaved_changes = unsaved.append
        lock_note = m.StudioNotification(core=m.CoreNotification(lock_state_changed=m.LockState.LOCKED))
        self.client.feed(encode_frame(encode(m.StudioResponse(notification=lock_note))))
        unsaved_note = m.StudioNotification(keymap=m.KeymapNotification(unsaved_changes_status_changed=True))
        self.client.feed(encode_frame(encode(m.StudioResponse(notification=unsaved_note))))
        self.assertEqual(locks, [m.LockState.LOCKED])
        self.assertEqual(unsaved, [True])

    def test_close_fails_pending_requests(self) -> None:
        future = self.client.get_keymap()
        self.client.close()
        with self.assertRaises(ConnectionLost):
            future.result()
        self.assertEqual(self.scheduler.live_delays(), [])

    def test_transport_failure_fails_the_request(self) -> None:
        class BrokenTransport:
            def send(self, data: bytes) -> None:
                raise OSError("link is down")

        client = StudioClient(BrokenTransport(), self.scheduler)
        future = client.get_lock_state()
        with self.assertRaises(OSError):
            future.result()
        self.assertEqual(client.pending_count, 0)


if __name__ == "__main__":
    unittest.main()
