"""HID usage parameters: names, encoding round trips and display labels."""

import unittest

from zmkmon import hid


class KnownValueTest(unittest.TestCase):
    """Values from ZMK v0.3.0 dt-bindings/zmk/keys.h."""

    def test_keyboard_usages(self) -> None:
        self.assertEqual(hid.encode("ESC"), 0x070029)
        self.assertEqual(hid.encode("GRAVE"), 0x070035)
        self.assertEqual(hid.encode("N1"), 0x07001E)
        self.assertEqual(hid.encode("LCTRL"), 0x0700E0)
        self.assertEqual(hid.encode("CAPS"), 0x070039)

    def test_consumer_usages(self) -> None:
        self.assertEqual(hid.encode("C_VOL_UP"), 0x0C00E9)
        self.assertEqual(hid.encode("C_PP"), 0x0C00CD)
        self.assertEqual(hid.encode("C_MUTE"), 0x0C00E2)

    def test_shifted_symbols_carry_lshift(self) -> None:
        self.assertEqual(hid.encode("EXCL"), 0x0207001E)
        self.assertEqual(hid.encode("LBRC"), 0x0207002F)

    def test_modifier_wrappers(self) -> None:
        self.assertEqual(hid.encode("LC(LEFT)"), 0x01070050)
        self.assertEqual(hid.encode("LG(LS(S))"), 0x0A070016)


class EncodingTest(unittest.TestCase):
    def test_every_table_entry_round_trips(self) -> None:
        entries = hid.entries()
        self.assertGreater(len(entries), 300)
        for entry in entries:
            with self.subTest(name=entry.name):
                self.assertEqual(hid.zmk_name(entry.value), entry.name)
                self.assertEqual(hid.encode(entry.name), entry.value)
                self.assertEqual(hid.label(entry.value), entry.label)
                self.assertTrue(entry.label)

    def test_entries_have_no_modifiers_and_are_sorted(self) -> None:
        values = [entry.value for entry in hid.entries()]
        self.assertEqual(values, sorted(values))
        self.assertTrue(all(value >> 24 == 0 for value in values))

    def test_modifier_wrappers_round_trip(self) -> None:
        cases = [
            ("LC(C)", 0x01070006),
            ("LG(LS(S))", 0x0A070016),
            ("LC(LEFT)", 0x01070050),
            ("RALT", 0x070000 | 0xE6),
            ("LC(EXCL)", 0x0307001E),
        ]
        for name, value in cases:
            with self.subTest(name=name):
                self.assertEqual(hid.encode(name), value)
                self.assertEqual(hid.zmk_name(value), name)

    def test_alias_names_encode_to_the_canonical_value(self) -> None:
        self.assertEqual(hid.encode("RET"), hid.encode("ENTER"))
        self.assertEqual(hid.encode("K_APP"), hid.encode("K_CMENU"))
        self.assertEqual(hid.encode("CLCK"), hid.encode("CAPS"))
        self.assertEqual(hid.encode("DQT"), hid.encode("LS(SQT)"))

    def test_encode_accepts_surrounding_spaces(self) -> None:
        self.assertEqual(hid.encode("  LC( C ) "), 0x01070006)


class LabelTest(unittest.TestCase):
    def test_labels_are_short_display_text(self) -> None:
        self.assertEqual(hid.label(0x070029), "Esc")
        self.assertEqual(hid.label(0x070035), "`")
        self.assertEqual(hid.label(0x07001E), "1")
        self.assertEqual(hid.label(0x0C00CD), "Play/Pause")
        self.assertEqual(hid.label(0x0C00E9), "Vol+")

    def test_modifiers_join_with_plus(self) -> None:
        self.assertEqual(hid.label(0x01070006), "Ctrl+C")
        self.assertEqual(hid.label(0x01070050), "Ctrl+Left")
        self.assertEqual(hid.label(0x0A070016), "Shift+Meta+S")
        self.assertEqual(hid.label(0x0207001E), "!")
        self.assertEqual(hid.label(0x0307001E), "Ctrl+!")

    def test_modifier_keys_have_their_own_label(self) -> None:
        self.assertEqual(hid.label(0x0700E0), "Ctrl")
        self.assertEqual(hid.label(0x0700E7), "RMeta")


class ErrorTest(unittest.TestCase):
    def test_usage_without_zmk_name_raises_but_labels(self) -> None:
        with self.assertRaises(hid.HidError):
            hid.zmk_name(0x070000)
        self.assertEqual(hid.label(0x070000), "0x00070000")

    def test_page_without_zmk_name_raises(self) -> None:
        with self.assertRaises(hid.HidError):
            hid.zmk_name(0x00080004)
        self.assertEqual(hid.label(0x00080004), "0x00080004")

    def test_unknown_names_raise(self) -> None:
        for name in ("NOPE", "LC(NOPE)", "", "LX(A)"):
            with self.subTest(name=name):
                with self.assertRaises(hid.HidError):
                    hid.encode(name)

    def test_split_rejects_values_outside_32_bits(self) -> None:
        with self.assertRaises(hid.HidError):
            hid.split(-1)
        with self.assertRaises(hid.HidError):
            hid.split(1 << 32)

    def test_split_and_join_are_inverse(self) -> None:
        self.assertEqual(hid.split(0x0A070016), hid.Fields(page=0x07, usage=0x16, mods=0x0A))
        self.assertEqual(hid.join(0x07, 0x16, 0x0A), 0x0A070016)


if __name__ == "__main__":
    unittest.main()
