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
        self.assertEqual(peak_of(memoryview(array("f", [0.25, -0.75, 0.5]).tobytes()).cast("f")), 0.75)  # como lo entrega libobs
        self.assertEqual(peak_of([0.1, -0.2]), 0.2)  # una lista sigue funcionando
        self.assertEqual(peak_of(array("d", [0.5, -0.25])), 0.5)  # otro ancho de dato: sin numpy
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


class Routing(unittest.TestCase):
    def test_set_route(self):
        from audio import ROUTE_DEFAULT, set_route
        self.assertEqual(ROUTE_DEFAULT, 1)
        self.assertEqual(set_route(1, 1, True), 0b011)
        self.assertEqual(set_route(0b111, 0, False), 0b110)
        self.assertEqual(set_route(0b010, 1, True), 0b010)

    def test_solo_overrides_listen(self):
        from audio import monitor_wants
        self.assertTrue(monitor_wants(True, True, False, False, True))     # solo se oye aunque no salga
        self.assertFalse(monitor_wants(True, False, True, True, False))    # con solo activo, lo demás calla
        self.assertTrue(monitor_wants(False, False, True, True, False))    # sin solo: manda "Escuchar"
        self.assertFalse(monitor_wants(False, False, True, True, True))    # silenciado no se oye
        self.assertFalse(monitor_wants(False, False, False, True, False))


if __name__ == "__main__":
    unittest.main()
