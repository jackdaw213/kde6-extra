"""Combo rules of the editor: parsing, drafts, checks, the JSON for the daemon and the labels (no Qt)."""

import unittest

from zmkeditor import binding, combos, model

from .fakes import combo, two_combos
from .support import load_model

KEY_PRESS = 6  # "Key Press" in the Sofle backup fixture
LAYERS = (
    model.Layer(id=0, name="default", bindings=()),
    model.Layer(id=1, name="lower", bindings=()),
    model.Layer(id=2, name="raise", bindings=()),
    model.Layer(id=3, name="adjust", bindings=()),
)
OUTPUT = binding.Draft(-1, KEY_PRESS, 0x00070004, 0)


def draft(keys=(), *, index=None, layers=0, timeout=-1, idle=-1, output=OUTPUT) -> combos.Draft:
    return combos.Draft(
        index=index,
        key_positions=tuple(keys),
        layers=layers,
        timeout_ms=timeout,
        require_prior_idle_ms=idle,
        slow_release=False,
        output=output,
    )


def existing(*entries) -> tuple[combos.Combo, ...]:
    return combos.parse({"supported": True, "combos": list(entries), "maxCombos": 64, "maxKeysPerCombo": 4})


def check(d: combos.Draft, slots: tuple[combos.Combo, ...] = (), *, key_count: int = 60, max_keys: int = 4,
          max_combos: int = 64) -> tuple[str, ...]:
    return combos.errors(
        d, existing=slots, key_count=key_count, max_keys=max_keys, max_combos=max_combos, layers=LAYERS
    )


def combo_from(*, index: int, keys, layers: int = 0, timeout: int = -1) -> combos.Combo:
    """A combo as parse() reads it from the GetCombos JSON."""
    reply = {
        "supported": True,
        "combos": [combo(index, list(keys), layers=layers, timeout=timeout)],
        "maxCombos": 64,
        "maxKeysPerCombo": 4,
    }
    return combos.parse(reply).combos[0]


def stored(index: int, keys, *, layers: int = 0) -> combos.Combo:
    return combo_from(index=index, keys=keys, layers=layers)


class ParseTest(unittest.TestCase):
    def test_reply_with_two_combos(self) -> None:
        parsed = existing(*two_combos())
        self.assertTrue(parsed.supported)
        self.assertEqual((parsed.max_combos, parsed.max_keys), (64, 4))
        first, second = parsed.combos
        self.assertEqual(first.index, 0)
        self.assertEqual(first.key_positions, (0, 1))
        self.assertEqual(first.binding, model.Binding(KEY_PRESS, 0x00070029, 0))
        self.assertEqual(second.layers, 0b10)
        self.assertEqual(second.timeout_ms, 40)

    def test_unsupported_reply(self) -> None:
        parsed = combos.parse({"supported": False, "combos": [], "maxCombos": 0, "maxKeysPerCombo": 0})
        self.assertFalse(parsed.supported)
        self.assertEqual(parsed.combos, ())


class DraftTest(unittest.TestCase):
    def test_keys_stay_sorted_and_toggle_off(self) -> None:
        d = combos.toggle_key(combos.toggle_key(draft(), 9), 2)
        self.assertEqual(d.key_positions, (2, 9))
        self.assertEqual(combos.toggle_key(d, 9).key_positions, (2,))

    def test_layer_bits(self) -> None:
        d = combos.toggle_layer(draft(), 2)
        self.assertEqual(d.layers, 0b100)
        self.assertEqual(combos.toggle_layer(d, 2).layers, 0)
        self.assertEqual(combos.toggle_layer(d, 40).layers, 0b100, "a layer ID above 31 is ignored")

    def test_layer_ids_of_a_mask(self) -> None:
        self.assertEqual(combos.layer_ids(0b1011), (0, 1, 3))
        self.assertEqual(combos.layer_ids(0), ())

    def test_draft_from_a_combo_copies_every_field(self) -> None:
        source = combo_from(index=3, keys=[12, 5], layers=0b1, timeout=40)
        d = combos.draft_from(source)
        self.assertEqual((d.index, d.key_positions, d.layers, d.timeout_ms), (3, (5, 12), 1, 40))
        self.assertEqual((d.output.key_index, d.output.behavior_id), (-1, KEY_PRESS))

    def test_new_draft_has_no_index(self) -> None:
        self.assertIsNone(combos.new_draft(OUTPUT).index)


class ErrorsTest(unittest.TestCase):
    def test_a_valid_new_combo_has_no_errors(self) -> None:
        self.assertEqual(check(draft((3, 7))), ())

    def test_at_least_two_keys(self) -> None:
        self.assertEqual(check(draft(())), ("Pick at least 2 keys.",))
        self.assertEqual(check(draft((4,))), ("Pick at least 2 keys.",))

    def test_at_most_max_keys(self) -> None:
        self.assertEqual(check(draft((1, 2, 3, 4, 5)), max_keys=4), ("A combo can have at most 4 keys.",))
        self.assertEqual(check(draft((1, 2, 3, 4)), max_keys=4), ())

    def test_duplicate_key_is_reported(self) -> None:
        self.assertIn("A key is picked more than once.", check(draft((1, 1))))

    def test_position_out_of_range(self) -> None:
        self.assertEqual(check(draft((1, 60)), key_count=60), ("Key 60 does not exist on this keyboard.",))
        self.assertEqual(check(draft((-1, 2))), ("Key -1 does not exist on this keyboard.",))

    def test_unknown_layer_is_reported(self) -> None:
        self.assertEqual(check(draft((1, 2), layers=0b1000_0000_0000)), ("Layer 11 does not exist.",))

    def test_mask_above_32_bits(self) -> None:
        self.assertIn("The layer mask is not a 32-bit value.", check(draft((1, 2), layers=2**32)))

    def test_timeout_and_idle_range(self) -> None:
        problems = check(draft((1, 2), timeout=-2, idle=10001))
        self.assertIn("Timeout must be -1 (default) or from 0 to 10000 ms.", problems)
        self.assertIn("Require prior idle must be -1 (default) or from 0 to 10000 ms.", problems)
        self.assertEqual(check(draft((1, 2), timeout=0, idle=10000)), ())

    def test_all_slots_in_use_blocks_a_new_combo(self) -> None:
        full = tuple(stored(i, [0, 1]) for i in range(64))
        self.assertIn("All 64 combo slots are in use.", check(draft((3, 7)), full))

    def test_edit_of_a_combo_that_is_gone(self) -> None:
        problems = check(draft((3, 7), index=9), (stored(0, [1, 2]),))
        self.assertEqual(problems, ("Combo 9 does not exist any more.",))

    def test_same_keys_on_an_overlapping_layer_is_a_duplicate(self) -> None:
        slots = (stored(2, [3, 7], layers=0b01),)
        self.assertEqual(
            check(draft((3, 7), layers=0b11), slots),
            ("Combo 2 already uses these keys on an overlapping layer.",),
        )

    def test_same_keys_on_all_layers_overlap_everything(self) -> None:
        slots = (stored(2, [3, 7], layers=0b01),)
        self.assertEqual(
            check(draft((3, 7), layers=0), slots),
            ("Combo 2 already uses these keys on an overlapping layer.",),
        )
        self.assertEqual(
            check(draft((3, 7), layers=0b10), (stored(2, [3, 7], layers=0),)),
            ("Combo 2 already uses these keys on an overlapping layer.",),
        )

    def test_same_keys_on_separate_layers_is_allowed(self) -> None:
        slots = (stored(2, [3, 7], layers=0b01),)
        self.assertEqual(check(draft((3, 7), layers=0b10), slots), ())

    def test_editing_a_combo_does_not_clash_with_itself(self) -> None:
        slots = (stored(2, [3, 7]),)
        self.assertEqual(check(draft((3, 7), index=2), slots), ())

    def test_same_keys_in_another_order_is_the_same_set(self) -> None:
        slots = (stored(2, [7, 3]),)
        self.assertEqual(
            check(draft((3, 7)), slots),
            ("Combo 2 already uses these keys on an overlapping layer.",),
        )


class JsonTest(unittest.TestCase):
    def test_add_request_has_no_index_and_sorted_keys(self) -> None:
        d = draft((9, 2), layers=0b10, timeout=30, idle=5)
        body = combos.request_json(d)
        self.assertNotIn("index", body)
        self.assertEqual(body["keyPositions"], [2, 9])
        self.assertEqual(body["layers"], 0b10)
        self.assertEqual(body["binding"], {"behaviorId": KEY_PRESS, "param1": 0x00070004, "param2": 0})
        self.assertEqual((body["timeoutMs"], body["requirePriorIdleMs"]), (30, 5))
        self.assertIs(body["slowRelease"], False)

    def test_set_request_has_the_index(self) -> None:
        self.assertEqual(combos.request_json(draft((1, 2), index=5))["index"], 5)


class LabelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.behaviors, self.keymap, _ = load_model()

    def test_key_label_uses_the_layer_binding(self) -> None:
        bindings = self.keymap.layers[0].bindings
        self.assertEqual(combos.key_label(0, bindings, self.behaviors, self.keymap.layers), "` Esc")
        self.assertEqual(combos.key_label(999, bindings, self.behaviors, self.keymap.layers), "key 999")

    def test_row_of_a_combo(self) -> None:
        entry = combo_from(index=5, keys=[30, 0], layers=0b10, timeout=40)
        row = combos.row(entry, self.keymap.layers[0].bindings, self.behaviors, self.keymap.layers)
        self.assertEqual(row["index"], 5)
        bindings, layers = self.keymap.layers[0].bindings, self.keymap.layers
        self.assertEqual(row["keys"], "` Esc + " + combos.key_label(30, bindings, self.behaviors, layers))
        self.assertEqual(row["keyChips"], ["` Esc", combos.key_label(30, bindings, self.behaviors, layers)])
        self.assertEqual(row["keyPositions"], [0, 30])
        self.assertEqual(row["layers"], "lower")
        self.assertEqual(row["timeout"], "40 ms")
        self.assertEqual(row["requirePriorIdle"], "default")
        self.assertEqual(row["output"], "A")

    def test_layers_text(self) -> None:
        self.assertEqual(combos.layers_text(0, LAYERS), "all layers")
        self.assertEqual(combos.layers_text(0b1010, LAYERS), "lower, adjust")
        self.assertEqual(combos.layers_text(1 << 9, LAYERS), "#9")

    def test_timeout_text(self) -> None:
        self.assertEqual(combos.timeout_text(-1), "default")
        self.assertEqual(combos.timeout_text(0), "0 ms")


class DraftViewTest(unittest.TestCase):
    def test_form_lists_every_layer_with_its_check(self) -> None:
        view = combos.draft_view(
            draft((3, 7), layers=0b100), layers=LAYERS, max_keys=4, problems=(), valid=True
        )
        self.assertTrue(view["active"])
        self.assertTrue(view["isNew"])
        self.assertEqual(view["index"], -1)
        self.assertEqual([item["checked"] for item in view["layers"]], [False, False, True, False])
        self.assertEqual(view["keyPositions"], [3, 7])
        self.assertTrue(view["valid"])

    def test_inactive_view(self) -> None:
        view = combos.inactive_view()
        self.assertFalse(view["active"])
        self.assertFalse(view["valid"])
        self.assertEqual(view["timeoutMin"], -1)
        self.assertEqual(view["timeoutMax"], combos.TIMEOUT_MAX_MS)


if __name__ == "__main__":
    unittest.main()
