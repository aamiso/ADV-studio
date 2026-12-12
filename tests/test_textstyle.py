import unittest

from core.layers import clean_overlay_settings, overlay_rect
from core.tools import abgr


class TextStyle(unittest.TestCase):
    def test_custom_rect_centered_on_xy(self):
        cx, cy, w, h = overlay_rect("custom", 50, 1920, 1080, 1600, 260, 0.25, 0.8)
        self.assertEqual((cx, cy), (480.0, 864.0))
        self.assertAlmostEqual(w, 960)
        self.assertAlmostEqual(h, 960 * 260 / 1600)

    def test_clean_keeps_and_clamps_xy(self):
        s = clean_overlay_settings([{"pos": "custom", "x": 2, "y": -1}] + [{}] * 7)[0]
        self.assertEqual((s["pos"], s["x"], s["y"]), ("custom", 1.0, 0.0))
        self.assertNotIn("x", clean_overlay_settings([{}] * 8)[1])

    def test_abgr(self):
        self.assertEqual(abgr("#ff0000", 0), 0xFF0000FF)
        self.assertEqual(abgr("#0000ff", 0), 0xFFFF0000)
        self.assertEqual(abgr("zz", 7), 7)


if __name__ == "__main__":
    unittest.main()
