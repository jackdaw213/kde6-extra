import unittest

from zmkeditor import model
from zmkmon import hid

from .support import load_fixture, load_model


class FixtureModelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.behaviors, self.keymap, self.layouts = load_model()

    def test_fixture_counts(self) -> None:
        self.assertEqual(len(self.behaviors), 28)
        self.assertEqual([(layer.id, layer.name) for layer in self.keymap.layers],
                         [(0, "default"), (1, "lower"), (2, "raise"), (3, "adjust")])
        self.assertTrue(all(len(layer.bindings) == 60 for layer in self.keymap.layers))
        self.assertEqual(self.keymap.max_layer_name_length, 20)

    def test_layout_is_the_sofle_with_sixty_keys(self) -> None:
        layout = self.layouts.active()
        self.assertIsNotNone(layout)
        assert layout is not None
        self.assertEqual(layout.name, "Sofle")
        self.assertEqual(len(layout.keys), 60)
        self.assertEqual(layout.keys[53], model.PhysicalKey(100, 100, 490, 412, 1200, 490, 412))

    def test_two_metadata_sets_for_bluetooth(self) -> None:
        bluetooth = self.behaviors[20]
        self.assertEqual(len(bluetooth.groups), 2)
        self.assertEqual(bluetooth.group_for(3), bluetooth.groups[1])
        self.assertEqual(bluetooth.group_for(0), bluetooth.groups[0])

    def test_behavior_without_metadata_has_no_group(self) -> None:
        self.assertIsNone(self.behaviors[23].group_for(0))  # None behavior

    def test_hid_descriptor_limits(self) -> None:
        key_press = self.behaviors[6].groups[0].param1[0]
        self.assertEqual((key_press.keyboard_max, key_press.consumer_max), (255, 4095))
        self.assertTrue(key_press.accepts(0x0007001E))
        self.assertFalse(key_press.accepts(0x00070100))  # usage 0x100 is above the keyboard maximum

    def test_describe_value(self) -> None:
        layer_descs = self.behaviors[11].groups[0].param1
        names = {layer.id: layer.name for layer in self.keymap.layers}
        self.assertEqual(model.describe_value(layer_descs, 2, names), "raise")
        self.assertEqual(model.describe_value(layer_descs, 9, names), "#9")
        bluetooth = self.behaviors[20].groups[0].param1
        self.assertEqual(model.describe_value(bluetooth, 0, names), "Clear Selected Profile")
        key_descs = self.behaviors[6].groups[0].param1
        self.assertEqual(model.describe_value(key_descs, 0x0007002C, names), "Space")
        self.assertEqual(model.describe_value(key_descs, 0, names), "")
        self.assertEqual(model.describe_value((), 0, names), "")

    def test_kind_of_skips_nil(self) -> None:
        self.assertEqual(model.kind_of(()), model.NONE)
        self.assertEqual(model.kind_of((model.Descriptor("x", model.NIL),)), model.NONE)
        self.assertEqual(model.kind_of((model.Descriptor("x", model.RANGE),)), model.RANGE)

    def test_unknown_type_is_kept_as_unknown(self) -> None:
        behaviors = model.parse_behaviors({"1": {"id": 1, "displayName": "X", "metadata": [{"param1": [{"name": "?", "type": "future"}], "param2": []}]}})
        self.assertEqual(behaviors[1].groups[0].param1[0].kind, model.UNKNOWN)
        self.assertFalse(behaviors[1].groups[0].param1[0].accepts(0))


class ParseTest(unittest.TestCase):
    def test_keymap_round_trip_of_one_binding(self) -> None:
        data = load_fixture()["keymap"]
        keymap = model.parse_keymap(data)
        first = keymap.layers[0].bindings[0]
        self.assertEqual(first, model.Binding(27, hid.join(0x07, 0x35), hid.join(0x07, 0x29)))


if __name__ == "__main__":
    unittest.main()
