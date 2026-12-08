import sys
import unittest
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from audio import FLOOR_DB, LevelTap, db_of, peak_of, post_fader  # noqa: E402


class AudioMath(unittest.TestCase):
    def test_peak_and_db(self):
        self.assertEqual(peak_of(array("f", [0.1, -0.5, 0.25])), 0.5)
        self.assertEqual(peak_of(array("f")), 0.0)
        self.assertAlmostEqual(db_of(1.0), 0.0)
        self.assertAlmostEqual(db_of(0.5), -6.0206, places=3)
        self.assertEqual(db_of(0.0), FLOOR_DB)

    def test_post_fader(self):
        self.assertAlmostEqual(post_fader(-6.0, 1.0), -6.0)
        self.assertAlmostEqual(post_fader(-6.0, 0.5), -12.0206, places=3)
        self.assertEqual(post_fader(-6.0, 0.0), FLOOR_DB)   # silenciado
        self.assertEqual(post_fader(FLOOR_DB, 1.0), FLOOR_DB)

    def test_tap_keeps_peak_until_read(self):
        t = LevelTap()
        t.push(0.1)
        t.push(0.5)
        t.push(0.2)
        self.assertAlmostEqual(t.read(), -6.0206, places=3)
        self.assertEqual(t.read(), FLOOR_DB)  # sin audio nuevo, vuelve a silencio
        self.assertEqual(t.calls, 3)


if __name__ == "__main__":
    unittest.main()
