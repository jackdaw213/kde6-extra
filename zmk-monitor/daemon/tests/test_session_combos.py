"""DeviceSession with the combos subsystem: cache, the two unsaved flags, save and discard of both parts."""

import unittest

from zmkmon import messages as m
from zmkmon.session import DeviceSession, NotSupported, PartsFailedError
from zmkmon.studio import StudioError

from .fakes import FakeKeyboard, FakeScheduler, settle


def start(keyboard: FakeKeyboard, changes: list[int] | None = None) -> DeviceSession:
    session = DeviceSession(
        keyboard,
        FakeScheduler(),
        address=keyboard.address,
        on_change=lambda: changes.append(1) if changes is not None else None,
    )
    keyboard.on_value = session.feed
    settle(keyboard, session.start())
    return session


def combo(*keys: int, layers: int = 0) -> m.Combo:
    return m.Combo(
        key_positions=list(keys),
        layers=layers,
        binding=m.BehaviorBinding(behavior_id=1, param1=4, param2=0),
        timeout_ms=-1,
        require_prior_idle_ms=-1,
        slow_release=False,
    )


class CombosSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.keyboard = FakeKeyboard()
        self.changes: list[int] = []
        self.session = start(self.keyboard, self.changes)

    def test_combos_are_read_once_and_cached(self) -> None:
        first = settle(self.keyboard, self.session.combos())
        self.assertEqual((first.max_combos, first.max_keys_per_combo), (64, 4))
        self.assertEqual(first.combos, [])
        before = len(self.keyboard.requests)
        settle(self.keyboard, self.session.combos())
        self.assertEqual(len(self.keyboard.requests), before)
        self.assertTrue(self.session.combos_supported)

    def test_add_combo_returns_the_index_and_refreshes_the_list(self) -> None:
        details = settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        self.assertEqual(details.index, 0)
        listed = settle(self.keyboard, self.session.combos())
        self.assertEqual([entry.index for entry in listed.combos], [0])
        self.assertEqual(listed.combos[0].combo.key_positions, [1, 2])

    def test_set_and_remove_update_the_list(self) -> None:
        settle(self.keyboard, self.session.set_combo(3, combo(4, 5)))
        self.assertEqual([e.index for e in settle(self.keyboard, self.session.combos()).combos], [3])
        settle(self.keyboard, self.session.remove_combo(3))
        self.assertEqual(settle(self.keyboard, self.session.combos()).combos, [])

    def test_refused_write_fails_with_the_device_code(self) -> None:
        future = self.session.set_combo(99, combo(1, 2))
        self.keyboard.pump()
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "INVALID_LOCATION")

    def test_too_many_keys_is_refused_by_the_keyboard(self) -> None:
        future = self.session.add_combo(combo(1, 2, 3, 4, 5))
        self.keyboard.pump()
        with self.assertRaises(StudioError) as caught:
            future.result()
        self.assertEqual(caught.exception.code, "INVALID_PARAMETERS")

    def test_a_combo_change_sets_only_the_combos_flag(self) -> None:
        settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        self.assertTrue(self.session.combos_unsaved)
        self.assertFalse(self.session.keymap_unsaved)
        self.assertTrue(self.session.unsaved)

    def test_a_keymap_change_sets_only_the_keymap_flag(self) -> None:
        settle(self.keyboard, self.session.set_layer_binding(0, 0, 1, 9, 0))
        self.assertTrue(self.session.keymap_unsaved)
        self.assertFalse(self.session.combos_unsaved)
        self.assertTrue(self.session.unsaved)

    def test_save_changes_saves_both_parts(self) -> None:
        settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        settle(self.keyboard, self.session.set_layer_binding(0, 0, 1, 9, 0))
        settle(self.keyboard, self.session.save_changes())
        self.assertFalse(self.session.unsaved)
        self.assertFalse(self.keyboard.unsaved)
        self.assertFalse(self.keyboard.combos_unsaved)
        self.assertEqual(self.keyboard.saved_combos, self.keyboard.combos)
        self.assertEqual(len(self.keyboard.saved_combos), 1)

    def test_a_refused_keymap_save_does_not_stop_the_combos_save(self) -> None:
        settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        settle(self.keyboard, self.session.set_layer_binding(0, 0, 1, 9, 0))
        self.keyboard.refuse_keymap_save = True
        future = self.session.save_changes()
        self.keyboard.pump()
        with self.assertRaises(PartsFailedError) as caught:
            future.result()
        self.assertEqual(set(caught.exception.failed), {"keymap"})
        self.assertIn("keymap failed (GENERIC)", str(caught.exception))
        self.assertIn("combos saved", str(caught.exception))
        self.assertEqual(self.keyboard.saved_combos, self.keyboard.combos)
        self.assertFalse(self.session.combos_unsaved)
        self.assertTrue(self.session.keymap_unsaved)
        self.assertTrue(self.session.unsaved)

    def test_discard_changes_reverts_the_combos(self) -> None:
        settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        settle(self.keyboard, self.session.discard_changes())
        self.assertEqual(settle(self.keyboard, self.session.combos()).combos, [])
        self.assertFalse(self.session.unsaved)
        self.assertFalse(self.keyboard.combos_unsaved)

    def test_combos_notification_sets_only_the_combos_flag(self) -> None:
        note = m.StudioNotification(combos=m.CombosNotification(unsaved_changes_status_changed=True))
        self.keyboard.notify(note)
        self.keyboard.pump()
        self.assertTrue(self.session.combos_unsaved)
        self.assertFalse(self.session.keymap_unsaved)

    def test_check_unsaved_reports_either_part(self) -> None:
        settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        self.assertTrue(settle(self.keyboard, self.session.check_unsaved()))

    def test_snapshot_carries_the_combos(self) -> None:
        settle(self.keyboard, self.session.add_combo(combo(1, 2)))
        snapshot = settle(self.keyboard, self.session.snapshot())
        self.assertIsNotNone(snapshot.combos)
        self.assertEqual(len(snapshot.combos.combos), 1)


class FirmwareWithoutCombosTest(unittest.TestCase):
    def setUp(self) -> None:
        self.keyboard = FakeKeyboard()
        self.keyboard.has_combos = False
        self.session = start(self.keyboard)

    def test_setup_probes_the_subsystem_once_and_marks_it_unsupported(self) -> None:
        self.assertFalse(self.session.combos_supported)
        self.assertFalse(self.session.unsaved)
        self.assertTrue(self.session.ready)

    def test_combos_read_gives_none_and_asks_only_once(self) -> None:
        self.assertIsNone(settle(self.keyboard, self.session.combos()))
        self.assertIsNone(settle(self.keyboard, self.session.combos()))
        combo_requests = [r for r in self.keyboard.requests if r.combos is not None]
        self.assertEqual(len(combo_requests), 2, "the probe of the unsaved flag and one read of the list")

    def test_combo_writes_are_refused_without_a_request(self) -> None:
        before = len(self.keyboard.requests)
        future = self.session.add_combo(combo(1, 2))
        self.assertIsInstance(future.exception(), NotSupported)
        self.assertEqual(len(self.keyboard.requests), before)

    def test_save_and_discard_still_work_for_the_keymap(self) -> None:
        settle(self.keyboard, self.session.set_layer_binding(0, 0, 1, 9, 0))
        settle(self.keyboard, self.session.save_changes())
        self.assertFalse(self.session.unsaved)

    def test_snapshot_has_no_combos(self) -> None:
        self.assertIsNone(settle(self.keyboard, self.session.snapshot()).combos)


if __name__ == "__main__":
    unittest.main()
