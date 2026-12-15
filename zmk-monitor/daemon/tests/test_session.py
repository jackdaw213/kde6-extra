import unittest

from zmkmon import messages as m
from zmkmon.session import DeviceManager, DeviceSession
from zmkmon.studio import ConnectionLost, StudioError

from .fakes import FakeKeyboard, FakeScheduler, settle


def make_session(keyboard: FakeKeyboard, scheduler: FakeScheduler, changes: list[int]) -> DeviceSession:
    session = DeviceSession(
        keyboard, scheduler, address=keyboard.address, on_change=lambda: changes.append(1)
    )
    keyboard.on_value = session.feed
    return session


class DeviceSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scheduler = FakeScheduler()
        self.keyboard = FakeKeyboard()
        self.changes: list[int] = []
        self.session = make_session(self.keyboard, self.scheduler, self.changes)

    def start(self) -> None:
        settle(self.keyboard, self.session.start())

    def test_start_loads_device_data_once(self) -> None:
        self.start()
        self.assertTrue(self.session.ready)
        self.assertEqual(self.session.device_name, "Sofle")
        self.assertEqual(self.session.lock_state, m.LockState.UNLOCKED)
        self.assertFalse(self.session.unsaved)
        self.assertGreater(len(self.changes), 0)
        before = len(self.keyboard.requests)
        keymap = settle(self.keyboard, self.session.keymap())
        self.assertEqual([layer.name for layer in keymap.layers], ["default", "lower", "raise", "adjust"])
        self.assertEqual(len(self.keyboard.requests), before, "cached keymap must not ask the keyboard again")

    def test_behaviors_load_once_per_connection(self) -> None:
        self.start()
        first = settle(self.keyboard, self.session.behaviors())
        second = settle(self.keyboard, self.session.behaviors())
        self.assertIs(first, second)
        self.assertEqual(sorted(first), [1, 2])
        self.assertEqual(first[1].display_name, "Key Press")
        self.assertEqual(self.keyboard.count("behaviors", "list_all_behaviors"), 1)

    def test_behavior_requests_are_sequential_and_all_read_only(self) -> None:
        self.start()
        settle(self.keyboard, self.session.snapshot())
        names = {
            "list_all_behaviors", "get_behavior_details", "get_keymap",
            "get_physical_layouts", "check_unsaved_changes", "get_device_info", "get_lock_state",
            "get_combos", "check_unsaved_changes",
        }
        for request in self.keyboard.requests:
            for field in ("core", "behaviors", "keymap", "combos"):
                part = getattr(request, field)
                if part is None:
                    continue
                set_fields = [k for k, v in vars(part).items() if v not in (None, False)]
                self.assertTrue(set(set_fields) <= names, f"unexpected request {set_fields}")

    def test_set_layer_binding_refreshes_the_keymap(self) -> None:
        self.start()
        settle(self.keyboard, self.session.set_layer_binding(1, 2, 2, 5, 0))
        keymap = settle(self.keyboard, self.session.keymap())
        self.assertEqual(keymap.layers[1].bindings[2].behavior_id, 2)
        self.assertEqual(keymap.layers[1].bindings[2].param1, 5)
        self.assertTrue(self.session.unsaved)

    def test_locked_keyboard_refuses_writes_with_the_error_name(self) -> None:
        self.start()
        self.keyboard.locked = True
        future = self.session.set_layer_binding(0, 0, 1, 0, 0)
        self.keyboard.pump()
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "UNLOCK_REQUIRED")

    def test_save_and_discard_update_the_unsaved_flag(self) -> None:
        self.start()
        settle(self.keyboard, self.session.set_layer_binding(0, 0, 1, 1, 0))
        self.assertTrue(self.session.unsaved)
        settle(self.keyboard, self.session.save_changes())
        self.assertFalse(self.session.unsaved)
        settle(self.keyboard, self.session.discard_changes())
        self.assertFalse(self.session.unsaved)

    def test_add_and_remove_layer(self) -> None:
        self.start()
        details = settle(self.keyboard, self.session.add_layer())
        self.assertEqual(details.index, 4)
        keymap = settle(self.keyboard, self.session.keymap())
        self.assertEqual(len(keymap.layers), 5)
        settle(self.keyboard, self.session.remove_layer(4))
        keymap = settle(self.keyboard, self.session.keymap())
        self.assertEqual(len(keymap.layers), 4)

    def test_rename_layer(self) -> None:
        self.start()
        settle(self.keyboard, self.session.rename_layer(1, "numbers"))
        keymap = settle(self.keyboard, self.session.keymap())
        self.assertEqual(keymap.layers[1].name, "numbers")

    def test_lock_notification_updates_the_session(self) -> None:
        self.start()
        self.keyboard.notify(m.StudioNotification(core=m.CoreNotification(lock_state_changed=m.LockState.LOCKED)))
        self.keyboard.pump()
        self.assertEqual(self.session.lock_state, m.LockState.LOCKED)

    def test_unsaved_notification_updates_the_session(self) -> None:
        self.start()
        self.keyboard.notify(m.StudioNotification(keymap=m.KeymapNotification(unsaved_changes_status_changed=True)))
        self.keyboard.pump()
        self.assertTrue(self.session.unsaved)

    def test_close_fails_the_setup(self) -> None:
        future = self.session.start()
        self.session.close()
        self.assertTrue(future.done(), "close() must end the setup")
        with self.assertRaises(ConnectionLost):
            future.result()

    def test_setup_timeout_is_retried_and_the_second_attempt_loads_the_device(self) -> None:
        future = self.session.start()
        self.scheduler.fire_all()  # the first get_device_info gets no answer
        self.assertFalse(future.done())
        self.assertEqual(self.scheduler.live_delays(), [2.0])
        self.assertFalse(self.session.ready)
        self.scheduler.fire_all()  # the retry starts
        settle(self.keyboard, future)
        self.assertEqual(self.session.device_name, "Sofle")
        self.assertTrue(self.session.ready)

    def test_close_cancels_a_pending_retry(self) -> None:
        future = self.session.start()
        self.scheduler.fire_all()
        self.assertEqual(self.scheduler.live_delays(), [2.0])
        requests_before = len(self.keyboard.requests)
        self.session.close()
        self.scheduler.fire_all()
        self.assertEqual(len(self.keyboard.requests), requests_before, "no request after close()")
        with self.assertRaises(ConnectionLost):
            future.result()

    def test_device_error_during_setup_is_not_retried(self) -> None:
        self.keyboard.device_info_refused = m.ErrorCondition.MSG_DECODE_FAILED
        future = self.session.start()
        self.keyboard.pump()
        self.assertTrue(future.done(), "a device error must end the setup")
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "MSG_DECODE_FAILED")
        self.assertEqual(self.scheduler.live_delays(), [])

    def test_retries_back_off_and_then_wait_thirty_seconds(self) -> None:
        self.session.start()
        for attempt, delay in enumerate(["2", "5", "10", "30", "30"], start=1):
            with self.assertLogs("zmkmon.session", level="WARNING") as logs:
                self.scheduler.fire_all()  # this attempt gets no answer
            self.assertEqual(len(logs.records), 1, "one warning per failed attempt")
            message = logs.records[0].getMessage()
            self.assertIn(f"(attempt {attempt}):", message)
            self.assertTrue(message.endswith(f"; next try in {delay} s"), message)
            self.scheduler.fire_all()  # the wait ends and the next attempt starts
        self.assertFalse(self.session.ready)


class DeviceManagerTest(unittest.TestCase):
    def test_second_keyboard_waits_and_takes_over(self) -> None:
        scheduler = FakeScheduler()
        changes: list[int] = []
        manager = DeviceManager(scheduler, on_change=lambda: changes.append(1))
        first = FakeKeyboard(address="AA:AA:AA:AA:AA:AA")
        second = FakeKeyboard(address="BB:BB:BB:BB:BB:BB")
        manager.link_up(first)
        self.assertIsNotNone(manager.session)
        self.assertEqual(manager.session.address, "AA:AA:AA:AA:AA:AA")
        manager.link_up(second)
        self.assertEqual(manager.session.address, "AA:AA:AA:AA:AA:AA")
        self.assertIsNone(second.on_value)
        manager.link_down(first)
        self.assertEqual(manager.session.address, "BB:BB:BB:BB:BB:BB")
        self.assertIsNone(first.on_value)
        self.assertIs(manager.active_link, second)

    def test_link_down_without_others_clears_the_session(self) -> None:
        scheduler = FakeScheduler()
        manager = DeviceManager(scheduler, on_change=lambda: None)
        keyboard = FakeKeyboard()
        manager.link_up(keyboard)
        manager.link_down(keyboard)
        self.assertIsNone(manager.session)
        self.assertIsNone(manager.active_link)


if __name__ == "__main__":
    unittest.main()
