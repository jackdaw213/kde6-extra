import unittest

from zmkeditor import labels, model

from .support import load_model


class FixtureLabelsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.behaviors, self.keymap, _ = load_model()

    def view(self, layer: int, key: int) -> labels.KeyView:
        return labels.render(self.keymap.layers[layer].bindings[key], self.behaviors, self.keymap.layers)

    def test_hold_tap_grave_escape_on_the_first_key(self) -> None:
        view = self.view(0, 0)
        self.assertEqual(view.lines, ("`", "Esc"))
        self.assertEqual(view.text, "`\nEsc")
        self.assertIn("Hold: `", view.tooltip)
        self.assertIn("Tap: Esc", view.tooltip)

    def test_key_press_uses_the_hid_label(self) -> None:
        self.assertEqual(self.view(0, 23).lines, ("{",))  # LSHIFT + LBKT
        self.assertEqual(self.view(0, 30).lines, ("H",))
        self.assertEqual(self.view(0, 59).lines, ("RMeta",))

    def test_mod_tap_shows_hold_over_tap(self) -> None:
        self.assertEqual(self.view(0, 25).lines, ("Meta", "A"))

    def test_momentary_layer_names(self) -> None:
        self.assertEqual(self.view(0, 54).lines, ("MO raise",))
        self.assertEqual(self.view(0, 56).lines, ("MO lower",))

    def test_toggle_layer_on_the_raise_layer(self) -> None:
        self.assertEqual(self.view(2, 59).lines, ("TG adjust",))

    def test_transparent_and_none(self) -> None:
        self.assertEqual(self.view(1, 42).text, "▽")
        self.assertEqual(self.view(2, 34).text, "")

    def test_bluetooth_shows_its_profile(self) -> None:
        self.assertEqual(self.view(2, 1).lines, ("Bluetooth", "Select Profile 0"))
        self.assertEqual(self.view(2, 17).lines, ("Bluetooth", "Clear Selected Profile"))
        self.assertIn("Profile: 0", self.view(2, 1).tooltip)

    def test_unknown_behavior(self) -> None:
        view = labels.render(model.Binding(999, 0, 0), self.behaviors, self.keymap.layers)
        self.assertEqual(view.lines, ("#999",))
        self.assertIn("Unknown behavior 999", view.tooltip)

    def test_layer_tap_with_layer_hold(self) -> None:
        behavior = model.Behavior(
            id=50,
            display_name="Layer-Tap",
            groups=(model.ParamGroup(
                (model.Descriptor("Layer", model.LAYER_ID),),
                (model.Descriptor("Key", model.HID_USAGE, keyboard_max=255, consumer_max=4095),),
            ),),
        )
        view = labels.render(model.Binding(50, 2, 0x0007002C), {50: behavior}, self.keymap.layers)
        self.assertEqual(view.lines, ("LT raise", "Space"))

    def test_single_hid_behavior_other_than_key_press_shows_its_name(self) -> None:
        behavior = model.Behavior(
            id=51,
            display_name="Key Toggle",
            groups=(model.ParamGroup((model.Descriptor("Key", model.HID_USAGE, keyboard_max=255, consumer_max=4095),), ()),),
        )
        view = labels.render(model.Binding(51, 0x00070004, 0), {51: behavior}, self.keymap.layers)
        self.assertEqual(view.lines, ("Key Toggle", "A"))

    def test_kinds_of_the_keycaps(self) -> None:
        self.assertEqual(self.view(0, 0).kind, labels.KIND_HOLD_TAP)
        self.assertEqual(self.view(0, 23).kind, labels.KIND_KEY)
        self.assertEqual(self.view(0, 54).kind, labels.KIND_LAYER)
        self.assertEqual(self.view(1, 42).kind, labels.KIND_TRANSPARENT)
        self.assertEqual(self.view(2, 34).kind, labels.KIND_EMPTY)
        self.assertEqual(self.view(2, 1).kind, labels.KIND_BEHAVIOR)

    def test_hold_tap_has_the_tap_as_the_main_label_and_the_hold_as_the_small_one(self) -> None:
        view = self.view(0, 0)
        self.assertEqual((view.tap, view.hold), ("Esc", "`"))
        view = self.view(0, 25)
        self.assertEqual((view.tap, view.hold), ("A", "Meta"))

    def test_layer_key_has_its_name_as_the_main_label(self) -> None:
        view = self.view(0, 54)
        self.assertEqual((view.tap, view.hold), ("MO raise", ""))

    def test_layer_tap_is_a_layer_with_the_layer_as_the_hold(self) -> None:
        behavior = model.Behavior(
            id=50,
            display_name="Layer-Tap",
            groups=(model.ParamGroup(
                (model.Descriptor("Layer", model.LAYER_ID),),
                (model.Descriptor("Key", model.HID_USAGE, keyboard_max=255, consumer_max=4095),),
            ),),
        )
        view = labels.render(model.Binding(50, 2, 0x0007002C), {50: behavior}, self.keymap.layers)
        self.assertEqual(view.kind, labels.KIND_LAYER)
        self.assertEqual((view.tap, view.hold), ("Space", "LT raise"))

    def test_hold_tap_without_a_tap_key_shows_the_hold_as_the_main_label(self) -> None:
        behavior = model.Behavior(
            id=52,
            display_name="Mod-Tap",
            groups=(model.ParamGroup(
                (model.Descriptor("Hold", model.HID_USAGE, keyboard_max=255, consumer_max=4095),),
                (model.Descriptor("Tap", model.HID_USAGE, keyboard_max=255, consumer_max=4095),),
            ),),
        )
        view = labels.render(model.Binding(52, 0x000700E1, 0), {52: behavior}, self.keymap.layers)
        self.assertEqual(view.kind, labels.KIND_HOLD_TAP)
        self.assertEqual((view.tap, view.hold), ("Shift", ""))

    def test_behavior_parameters_are_the_small_line(self) -> None:
        view = self.view(2, 1)
        self.assertEqual((view.kind, view.tap, view.hold), (labels.KIND_BEHAVIOR, "Bluetooth", "Select Profile 0"))

    def test_empty_and_transparent_have_no_small_line(self) -> None:
        self.assertEqual((self.view(2, 34).tap, self.view(2, 34).hold), ("", ""))
        self.assertEqual((self.view(1, 42).tap, self.view(1, 42).hold), ("\u25bd", ""))

    def test_behavior_without_metadata_shows_its_name(self) -> None:
        view = labels.render(model.Binding(3, 0, 0), self.behaviors, self.keymap.layers)
        self.assertEqual(view.lines, ("mouse_scroll",))


if __name__ == "__main__":
    unittest.main()
