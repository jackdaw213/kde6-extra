import unittest

import dbus

from zmkeditor import dbus_bus


class TypedArgTest(unittest.TestCase):
    def test_codes_map_to_the_daemon_types(self) -> None:
        self.assertIsInstance(dbus_bus.typed_arg("u", 0x80000000), dbus.UInt32)
        self.assertIsInstance(dbus_bus.typed_arg("i", -1), dbus.Int32)
        self.assertIsInstance(dbus_bus.typed_arg("s", "x"), dbus.String)
        self.assertIsInstance(dbus_bus.typed_arg("b", True), dbus.Boolean)

    def test_unknown_code_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            dbus_bus.typed_arg("x", 1)

    def test_uint32_keeps_values_above_int32(self) -> None:
        self.assertEqual(int(dbus_bus.typed_arg("u", 0xFFFFFFFF)), 4294967295)


if __name__ == "__main__":
    unittest.main()
