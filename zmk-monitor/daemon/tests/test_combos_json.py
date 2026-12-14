"""JSON of the combo D-Bus methods (views.py) and the error words of the service (no bus)."""

import unittest

from zmkmon import messages as m
from zmkmon import views
from zmkmon.service import _code_and_text
from zmkmon.session import NotSupported, PartsFailedError, Snapshot
from zmkmon.studio import ConnectionLost, StudioError


def sample_json() -> dict:
    return {
        "index": 4,
        "keyPositions": [12, 5],
        "layers": 5,
        "binding": {"behaviorId": 3, "param1": 0x0007_0004, "param2": 0},
        "timeoutMs": 40,
        "requirePriorIdleMs": -1,
        "slowRelease": True,
    }


class CombosReplyTest(unittest.TestCase):
    def test_unsupported_firmware_reply(self) -> None:
        self.assertEqual(
            views.combos(None),
            {"supported": False, "combos": [], "maxCombos": 0, "maxKeysPerCombo": 0},
        )

    def test_entries_carry_every_field_in_camel_case(self) -> None:
        value = m.Combos(
            combos=[
                m.ComboEntry(
                    index=9,
                    combo=m.Combo(
                        key_positions=[1, 2, 3],
                        layers=0b11,
                        binding=m.BehaviorBinding(behavior_id=-2, param1=7, param2=1),
                        timeout_ms=-1,
                        require_prior_idle_ms=30,
                        slow_release=True,
                    ),
                )
            ],
            max_combos=64,
            max_keys_per_combo=4,
        )
        self.assertEqual(
            views.combos(value),
            {
                "supported": True,
                "combos": [
                    {
                        "index": 9,
                        "keyPositions": [1, 2, 3],
                        "layers": 3,
                        "binding": {"behaviorId": -2, "param1": 7, "param2": 1},
                        "timeoutMs": -1,
                        "requirePriorIdleMs": 30,
                        "slowRelease": True,
                    }
                ],
                "maxCombos": 64,
                "maxKeysPerCombo": 4,
            },
        )

    def test_missing_binding_reads_as_zero(self) -> None:
        entry = m.ComboEntry(index=0, combo=m.Combo(key_positions=[1, 2]))
        self.assertEqual(views.combo_entry(entry)["binding"], {"behaviorId": 0, "param1": 0, "param2": 0})

    def test_added_index_reply(self) -> None:
        self.assertEqual(views.combo_added(m.AddComboResponseDetails(index=6)), {"index": 6})


class ComboArgumentTest(unittest.TestCase):
    def test_set_combo_argument_reads_index_and_combo(self) -> None:
        index, combo = views.indexed_combo_from_json(sample_json())
        self.assertEqual(index, 4)
        self.assertEqual(combo.key_positions, [12, 5])
        self.assertEqual(combo.layers, 5)
        self.assertEqual(combo.binding, m.BehaviorBinding(behavior_id=3, param1=0x70004, param2=0))
        self.assertEqual((combo.timeout_ms, combo.require_prior_idle_ms), (40, -1))
        self.assertTrue(combo.slow_release)

    def test_add_combo_argument_ignores_an_index(self) -> None:
        combo = views.combo_from_json(sample_json())
        self.assertEqual(combo.key_positions, [12, 5])

    def test_argument_round_trips_through_the_reply_shape(self) -> None:
        combo = views.combo_from_json(sample_json())
        entry = m.ComboEntry(index=4, combo=combo)
        self.assertEqual(views.combo_entry(entry)["keyPositions"], [12, 5])
        self.assertEqual(views.combo_entry(entry)["binding"]["param1"], 0x70004)

    def test_bad_arguments_name_the_field(self) -> None:
        cases = [
            ("not an object", ["x"], "must be a JSON object"),
            ("no keyPositions", {**sample_json(), "keyPositions": 5}, "keyPositions must be a list"),
            ("bool key", {**sample_json(), "keyPositions": [True]}, "keyPositions[0] must be an integer"),
            ("negative key", {**sample_json(), "keyPositions": [-1]}, "keyPositions[0] must be from 0"),
            ("no binding", {k: v for k, v in sample_json().items() if k != "binding"}, "binding must be"),
            ("float behavior", {**sample_json(), "binding": {"behaviorId": 1.0, "param1": 0, "param2": 0}},
             "binding.behaviorId must be an integer"),
            ("param too big", {**sample_json(), "binding": {"behaviorId": 1, "param1": 2**32, "param2": 0}},
             "binding.param1 must be from 0"),
            ("layers too big", {**sample_json(), "layers": 2**32}, "layers must be from 0"),
            ("timeout below -1", {**sample_json(), "timeoutMs": -2}, "timeoutMs must be from -1"),
            ("idle missing", {k: v for k, v in sample_json().items() if k != "requirePriorIdleMs"},
             "requirePriorIdleMs must be an integer"),
            ("slow as text", {**sample_json(), "slowRelease": "yes"}, "slowRelease must be true or false"),
        ]
        for label, data, fragment in cases:
            with self.subTest(label):
                with self.assertRaises(views.BadArgument) as caught:
                    views.combo_from_json(data)
                self.assertIn(fragment, str(caught.exception))

    def test_set_combo_needs_an_index(self) -> None:
        data = sample_json()
        del data["index"]
        with self.assertRaises(views.BadArgument) as caught:
            views.indexed_combo_from_json(data)
        self.assertIn("index must be an integer", str(caught.exception))

    def test_negative_index_is_refused(self) -> None:
        with self.assertRaises(views.BadArgument):
            views.indexed_combo_from_json({**sample_json(), "index": -1})

    def test_text_that_is_not_json(self) -> None:
        with self.assertRaises(views.BadArgument) as caught:
            views.parse_json_text("{oops")
        self.assertIn("not JSON", str(caught.exception))


def _snapshot(combos: m.Combos | None) -> Snapshot:
    return Snapshot(
        device_name="Sofle",
        serial=b"\x01",
        lock_state=None,
        unsaved=True,
        layouts=m.PhysicalLayouts(),
        keymap=m.Keymap(),
        behaviors={},
        combos=combos,
    )


class DocumentTest(unittest.TestCase):
    def test_backup_document_has_the_combos(self) -> None:
        value = m.Combos(
            combos=[m.ComboEntry(index=0, combo=m.Combo(key_positions=[1, 2]))],
            max_combos=64,
            max_keys_per_combo=4,
        )
        document = views.backup_document(_snapshot(value), "2026-01-02T03:04:05+00:00")
        self.assertEqual(document["combos"]["supported"], True)
        self.assertEqual(document["combos"]["combos"][0]["keyPositions"], [1, 2])

    def test_backup_document_of_unsupported_firmware(self) -> None:
        document = views.backup_document(_snapshot(None), "t")
        self.assertEqual(document["combos"], views.combos(None))

    def test_dump_summary_counts_the_combos(self) -> None:
        value = m.Combos(combos=[m.ComboEntry(index=3)], max_combos=64, max_keys_per_combo=4)
        summary = views.dump_summary(_snapshot(value))
        self.assertEqual(summary["combos"], {"supported": True, "count": 1, "maxCombos": 64, "maxKeysPerCombo": 4})
        self.assertEqual(views.dump_summary(_snapshot(None))["combos"], {"supported": False})


class ServiceErrorWordTest(unittest.TestCase):
    def test_rpc_not_found_is_not_supported(self) -> None:
        code, _ = _code_and_text(StudioError("RPC_NOT_FOUND"))
        self.assertEqual(code, "NOT_SUPPORTED")

    def test_device_refusal_keeps_its_code(self) -> None:
        self.assertEqual(_code_and_text(StudioError("NO_SPACE")), ("DEVICE_REFUSED", "NO_SPACE"))

    def test_other_errors(self) -> None:
        self.assertEqual(_code_and_text(NotSupported("no combos"))[0], "NOT_SUPPORTED")
        self.assertEqual(_code_and_text(views.BadArgument("layers too big"))[0], "BAD_ARGUMENT")
        self.assertEqual(_code_and_text(TimeoutError("late"))[0], "TIMEOUT")
        self.assertEqual(_code_and_text(ConnectionLost("gone"))[0], "DISCONNECTED")
        self.assertEqual(_code_and_text(ValueError("odd")), ("ValueError", "odd"))

    def test_partial_save_takes_the_word_of_the_failed_part(self) -> None:
        error = PartsFailedError("save", "saved", {"keymap": None, "combos": StudioError("GENERIC")})
        code, text = _code_and_text(error)
        self.assertEqual(code, "DEVICE_REFUSED")
        self.assertEqual(text, "save failed: keymap saved; combos failed (GENERIC)")


if __name__ == "__main__":
    unittest.main()
