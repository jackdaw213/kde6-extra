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

    def test_behavior_without_metadata_shows_its_name(self) -> None:
        view = labels.render(model.Binding(3, 0, 0), self.behaviors, self.keymap.layers)
        self.assertEqual(view.lines, ("mouse_scroll",))


if __name__ == "__main__":
    unittest.main()
