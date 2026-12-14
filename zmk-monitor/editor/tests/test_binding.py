import unittest

from zmkeditor import binding, model

from .support import load_model


class FixtureBindingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.behaviors, self.keymap, _ = load_model()
        self.layers = self.keymap.layers

    def test_every_fixture_binding_is_valid(self) -> None:
        for layer in self.layers:
            for key, item in enumerate(layer.bindings):
                draft = binding.draft_from_binding(key, item)
                behavior = self.behaviors[item.behavior_id]
                self.assertEqual(binding.errors(behavior, draft, self.layers), (), (layer.name, key))

    def test_draft_round_trips_to_a_binding(self) -> None:
        item = self.layers[0].bindings[54]
        draft = binding.draft_from_binding(54, item)
        self.assertEqual(draft.to_binding(), item)


class ChangeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.behaviors, self.keymap, _ = load_model()
        self.layers = self.keymap.layers

    def test_key_press_defaults_to_no_key_with_a_key_control(self) -> None:
        draft = binding.change_behavior(5, self.behaviors[6], self.layers)
        self.assertEqual((draft.behavior_id, draft.param1, draft.param2), (6, 0, 0))
        first, second = binding.controls(self.behaviors[6], draft, self.layers)
        self.assertEqual((first.kind, second.kind), (model.HID_USAGE, model.NONE))
        self.assertEqual(first.label, "Key")

    def test_layer_control_offers_the_layer_names(self) -> None:
        draft = binding.change_behavior(3, self.behaviors[11], self.layers)
        first, _ = binding.controls(self.behaviors[11], draft, self.layers)
        self.assertEqual(first.kind, model.LAYER_ID)
        self.assertEqual([o.name for o in first.options], ["default", "lower", "raise", "adjust"])
        self.assertEqual(first.index, 0)
        self.assertEqual(first.text, "default")

    def test_bluetooth_set_switch_resets_parameter_two(self) -> None:
        bluetooth = self.behaviors[20]
        draft = binding.Draft(1, 20, 0, 0)
        draft = binding.change_param1(draft, bluetooth, 3, self.layers)
        self.assertEqual((draft.param1, draft.param2), (3, 0))
        _, second = binding.controls(bluetooth, draft, self.layers)
        self.assertEqual((second.kind, second.minimum, second.maximum), (model.RANGE, 0, 5))
        draft = binding.change_param2(draft, 4)
        draft = binding.change_param1(draft, bluetooth, 5, self.layers)
        self.assertEqual(draft.param2, 4, "the range still accepts 4, so the value stays")
        draft = binding.change_param1(draft, bluetooth, 0, self.layers)
        self.assertEqual(draft.param2, 0, "the first set has no parameter 2")

    def test_hold_tap_parameters_are_named_hold_and_tap(self) -> None:
        draft = binding.Draft(0, 27, 0x00070035, 0x00070029)
        first, second = binding.controls(self.behaviors[27], draft, self.layers)
        self.assertEqual((first.label, second.label), ("Hold", "Tap"))
        mod_tap, _ = binding.controls(self.behaviors[11], binding.Draft(0, 11, 2, 0), self.layers)
        self.assertEqual(mod_tap.label, "Layer")

    def test_hid_change_keeps_the_modifiers_separate(self) -> None:
        draft = binding.Draft(2, 6, 0, 0)
        draft = binding.change_hid(draft, 1, 0x00070004, 0x02)
        self.assertEqual(draft.param1, 0x02070004)
        first, _ = binding.controls(self.behaviors[6], draft, self.layers)
        self.assertEqual((first.kind, first.value), (model.HID_USAGE, 0x02070004))

    def test_hold_tap_keeps_parameter_two_when_the_key_changes(self) -> None:
        draft = binding.Draft(0, 27, 0x00070035, 0x00070029)
        draft = binding.change_param1(draft, self.behaviors[27], 0x00070004, self.layers)
        self.assertEqual(draft.param2, 0x00070029)


class ErrorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.behaviors, self.keymap, _ = load_model()
        self.layers = self.keymap.layers

    def test_no_behavior(self) -> None:
        self.assertEqual(binding.errors(None, binding.Draft(0, 99, 0, 0), self.layers), ("Choose a behavior.",))

    def test_constant_not_listed(self) -> None:
        problems = binding.errors(self.behaviors[20], binding.Draft(1, 20, 7, 0), self.layers)
        self.assertEqual(len(problems), 1)
        self.assertIn("not one of the listed values", problems[0])

    def test_range_out_of_bounds(self) -> None:
        problems = binding.errors(self.behaviors[20], binding.Draft(1, 20, 3, 9), self.layers)
        self.assertEqual(problems, ("Profile must be from 0 to 5.",))

    def test_key_above_keyboard_maximum(self) -> None:
        problems = binding.errors(self.behaviors[6], binding.Draft(0, 6, 0x00070100, 0), self.layers)
        self.assertEqual(len(problems), 1)
        self.assertIn("above the maximum", problems[0])

    def test_unknown_layer(self) -> None:
        problems = binding.errors(self.behaviors[11], binding.Draft(0, 11, 9, 0), self.layers)
        self.assertEqual(problems, ("Layer: layer 9 does not exist.",))

    def test_parameter_that_the_behavior_does_not_use(self) -> None:
        problems = binding.errors(self.behaviors[6], binding.Draft(0, 6, 0x00070004, 5), self.layers)
        self.assertEqual(problems, ("Parameter 2 is not used. It must be 0.",))

    def test_behavior_without_parameters(self) -> None:
        problems = binding.errors(self.behaviors[5], binding.Draft(0, 5, 1, 0), self.layers)
        self.assertEqual(problems, ("Caps Word has no parameters. Both values must be 0.",))
        self.assertEqual(binding.errors(self.behaviors[5], binding.Draft(0, 5, 0, 0), self.layers), ())

    def test_value_outside_32_bits(self) -> None:
        problems = binding.errors(self.behaviors[6], binding.Draft(0, 6, 2**32, 0), self.layers)
        self.assertEqual(len(problems), 1)
        self.assertIn("32-bit", problems[0])

    def test_unknown_parameter_type_is_refused(self) -> None:
        unknown = model.Behavior(70, "Future", (model.ParamGroup((model.Descriptor("?", model.UNKNOWN),), ()),))
        problems = binding.errors(unknown, binding.Draft(0, 70, 1, 0), self.layers)
        self.assertEqual(len(problems), 1)
        self.assertIn("cannot write", problems[0])


if __name__ == "__main__":
    unittest.main()
