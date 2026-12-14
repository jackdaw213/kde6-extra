import unittest

from zmkeditor import hid_picker
from zmkmon import hid


class UsageErrorTest(unittest.TestCase):
    def test_zero_means_no_key(self) -> None:
        self.assertIsNone(hid_picker.usage_error(0, 255, 4095))

    def test_keyboard_usage_limit(self) -> None:
        self.assertIsNone(hid_picker.usage_error(0x00070004, 0x1E, 0))
        self.assertIn("above the maximum", hid_picker.usage_error(0x00070029, 0x1E, 0) or "")

    def test_consumer_usage_limit(self) -> None:
        self.assertIsNone(hid_picker.usage_error(0x000C00CD, 255, 0x0FFF))
        self.assertIn("consumer usage", hid_picker.usage_error(0x000C00CD, 255, 0x0C) or "")

    def test_bad_pages_and_values(self) -> None:
        self.assertIn("not a keyboard", hid_picker.usage_error(0x00010004, 255, 4095) or "")
        self.assertIn("no key", hid_picker.usage_error(0x02000000, 255, 4095) or "")
        self.assertIn("32-bit", hid_picker.usage_error(2**32, 255, 4095) or "")
        self.assertIn("32-bit", hid_picker.usage_error(-1, 255, 4095) or "")


class SearchTest(unittest.TestCase):
    def test_exact_name_comes_first(self) -> None:
        first = hid_picker.search("a", 255, 4095)[0]
        self.assertEqual((first.name, first.label), ("A", "A"))

    def test_modifier_words_find_the_modifier_keys(self) -> None:
        labels = {usage.label for usage in hid_picker.search("ctrl", 255, 4095)}
        self.assertTrue({"Ctrl", "RCtrl"} <= labels)

    def test_keyboard_limit_removes_later_keys(self) -> None:
        names = {usage.name for usage in hid_picker.search("", 0x1E, 0)}
        self.assertIn("N1", names)
        self.assertNotIn("F1", names)
        self.assertFalse(any(name.startswith("C_") for name in names))

    def test_empty_query_lists_by_value(self) -> None:
        usages = hid_picker.search("", 255, 4095)
        self.assertEqual(usages[0].value, 0x00070004)
        self.assertEqual([u.value for u in usages], sorted(u.value for u in usages))

    def test_no_match(self) -> None:
        self.assertEqual(hid_picker.search("zzqq", 255, 4095), ())


class ComposeTest(unittest.TestCase):
    def test_split_and_compose_round_trip(self) -> None:
        value = hid_picker.compose(0x00070004, 0x81)
        self.assertEqual(hid_picker.split_value(value), (0x00070004, 0x81))

    def test_ctrl_c_matches_the_zmk_name(self) -> None:
        value = hid_picker.compose(0x00070006, 0x01)
        self.assertEqual(value, hid.encode("LC(C)"))
        self.assertEqual(hid.label(value), "Ctrl+C")

    def test_shift_one_is_the_exclamation_mark(self) -> None:
        self.assertEqual(hid.label(hid_picker.compose(0x0007001E, 0x02)), "!")

    def test_modifier_table_matches_hid_bits(self) -> None:
        self.assertEqual(sorted(bit for _, bit in hid_picker.MODIFIERS), [1, 2, 4, 8, 16, 32, 64, 128])
        self.assertEqual(hid.label(hid_picker.compose(0x00070004, 0x80)), "RMeta+A")


if __name__ == "__main__":
    unittest.main()
