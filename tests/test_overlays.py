import unittest

from core.layers import clean_overlay_settings, overlay_rect
from core.types import N_OVERLAYS
from engine import Engine


class Overlays(unittest.TestCase):
    def test_eight_channels(self):
        self.assertEqual(N_OVERLAYS, 8)
        self.assertEqual(len(Engine({}).overlays), 8)
        self.assertEqual(len(Engine({}).overlay_settings), 8)

    def test_full_screen_and_unknown_size_use_fit(self):
        self.assertIsNone(overlay_rect("full", 40, 1280, 720, 1920, 1080))
        self.assertIsNone(overlay_rect("br", 40, 1280, 720, 0, 0))

    def test_corners_keep_aspect_and_margin(self):
        cx, cy, w, h = overlay_rect("br", 25, 1280, 720, 1920, 1080)
        self.assertAlmostEqual(w, 320)
        self.assertAlmostEqual(h, 180)
        self.assertAlmostEqual(cx + w / 2, 1280 - 1280 * 0.03)
        self.assertAlmostEqual(cy + h / 2, 720 - 1280 * 0.03)
        cx, cy, w, h = overlay_rect("tl", 25, 1280, 720, 1920, 1080)
        self.assertAlmostEqual(cx - w / 2, 1280 * 0.03)
        self.assertAlmostEqual(cy - h / 2, 1280 * 0.03)
        cx, cy, *_ = overlay_rect("center", 25, 1280, 720, 1920, 1080)
        self.assertEqual((cx, cy), (640, 360))

    def test_tall_source_never_taller_than_screen(self):
        _, _, w, h = overlay_rect("center", 100, 1280, 720, 100, 1000)
        self.assertLessEqual(h, 720)
        self.assertAlmostEqual(w / h, 0.1)

    def test_settings_are_cleaned(self):
        s = clean_overlay_settings([{"pos": "xx", "size": 999, "key": "nada", "ms": "mal"}, {"pos": "tr", "ms": 900}])
        self.assertEqual(len(s), 8)
        self.assertEqual(s[0]["pos"], "full")
        self.assertEqual((s[0]["size"], s[0]["key"]), (100, "fade"))
        self.assertEqual((s[1]["pos"], s[1]["ms"]), ("tr", 900))
        self.assertEqual(clean_overlay_settings(None)[7]["size"], 40)


if __name__ == "__main__":
    unittest.main()
