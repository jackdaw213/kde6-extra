import unittest

from zmkeditor import layers


class LayerRuleTest(unittest.TestCase):
    def test_name_rules(self) -> None:
        self.assertIsNotNone(layers.name_error("   ", 20))
        self.assertIsNotNone(layers.name_error("x" * 21, 20))
        self.assertIsNone(layers.name_error("  raise  ", 20))

    def test_move_target_stops_at_the_edges(self) -> None:
        self.assertIsNone(layers.move_target(0, 4, -1))
        self.assertEqual(layers.move_target(0, 4, 1), 1)
        self.assertIsNone(layers.move_target(3, 4, 1))

    def test_selection_follows_a_move_forward(self) -> None:
        self.assertEqual(layers.index_after_move(0, 0, 2), 2)  # the moved layer stays selected
        self.assertEqual(layers.index_after_move(1, 0, 2), 0)  # a layer that shifts back
        self.assertEqual(layers.index_after_move(3, 0, 2), 3)  # a layer that does not move

    def test_selection_follows_a_move_backward(self) -> None:
        self.assertEqual(layers.index_after_move(3, 3, 1), 1)
        self.assertEqual(layers.index_after_move(1, 3, 1), 2)  # shifts forward
        self.assertEqual(layers.index_after_move(0, 3, 1), 0)

    def test_selection_after_remove(self) -> None:
        self.assertEqual(layers.index_after_remove(3, 1, 3), 2)
        self.assertEqual(layers.index_after_remove(2, 2, 2), 1)  # the last layer was removed
        self.assertEqual(layers.index_after_remove(0, 0, 0), 0)


if __name__ == "__main__":
    unittest.main()
