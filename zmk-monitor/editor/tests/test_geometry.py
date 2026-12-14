import unittest

from zmkeditor import geometry
from zmkeditor.model import PhysicalKey

from .support import load_model


class GeometryTest(unittest.TestCase):
    def setUp(self) -> None:
        _, _, layouts = load_model()
        self.keys = layouts.active().keys  # type: ignore[union-attr]

    def test_every_key_is_inside_the_window(self) -> None:
        board = geometry.fit(self.keys, 900, 420)
        self.assertEqual(len(board.keys), 60)
        for box in board.keys:
            self.assertGreaterEqual(box.x, 0)
            self.assertGreaterEqual(box.y, 0)
            self.assertLessEqual(box.x + box.width, 900)
            self.assertLessEqual(box.y + box.height, 420)

    def test_scale_fits_the_tighter_side(self) -> None:
        board = geometry.fit(self.keys, 2000, 200)
        self.assertLess(board.scale, 2000 / 1500)
        self.assertGreater(board.scale, 0)

    def test_unrotated_keys_have_no_angle(self) -> None:
        board = geometry.fit(self.keys, 900, 420)
        self.assertEqual(board.keys[0].angle, 0.0)
        self.assertAlmostEqual(min(box.x for box in board.keys), geometry.MARGIN)  # the left margin

    def test_thumb_keys_are_rotated_about_their_own_corner(self) -> None:
        board = geometry.fit(self.keys, 900, 420)
        self.assertEqual(board.keys[53].angle, 12.0)
        self.assertEqual(board.keys[54].angle, 24.0)
        self.assertEqual(board.keys[55].angle, -24.0)
        self.assertEqual(board.keys[56].angle, -12.0)
        self.assertEqual((board.keys[53].origin_x, board.keys[53].origin_y), (0.0, 0.0))
        # Key 54 pivots on its left edge, halfway down (ry 433 - y 383 = 50 units).
        self.assertAlmostEqual(board.keys[54].origin_x, 0.0)
        self.assertAlmostEqual(board.keys[54].origin_y, 50 * board.scale)

    def test_positive_rotation_is_clockwise_on_screen(self) -> None:
        key = PhysicalKey(width=100, height=100, x=0, y=0, r=9000, rx=0, ry=0)
        corners = geometry.rotated_corners(key)
        self.assertAlmostEqual(corners[1][0], 0.0, places=6)
        self.assertAlmostEqual(corners[1][1], 100.0, places=6)  # top right turns down

    def test_bounds_include_the_rotated_corners(self) -> None:
        min_x, min_y, max_x, max_y = geometry.bounds(self.keys)
        for key in self.keys:
            for x, y in geometry.rotated_corners(key):
                self.assertTrue(min_x - 1e-9 <= x <= max_x + 1e-9)
                self.assertTrue(min_y - 1e-9 <= y <= max_y + 1e-9)

    def test_empty_layout(self) -> None:
        board = geometry.fit((), 300, 200)
        self.assertEqual(board.keys, ())


if __name__ == "__main__":
    unittest.main()
