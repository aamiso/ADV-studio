import unittest

import volume


class VolumeCurveTest(unittest.TestCase):
    def test_ends(self):
        self.assertEqual(volume.pos_to_vol(0), 0.0)
        self.assertAlmostEqual(volume.pos_to_vol(1), 1.0)
        self.assertEqual(volume.vol_to_slider(1.0), 100)
        self.assertEqual(volume.vol_to_slider(0.0), 0)

    def test_roundtrip(self):
        for v in (0.9, 0.5, 0.2, 0.05, 0.01):
            self.assertAlmostEqual(volume.pos_to_vol(volume.vol_to_pos(v)), v, places=4)

    def test_more_resolution_at_top(self):
        # de 90 a 100 el volumen cambia mucho más que con la curva lineal (que daba solo 0.9 dB)
        top = volume.db_text(volume.slider_to_vol(90))
        self.assertLess(float(top.split()[0]), -2.0)
        # y siempre sube al subir el fader
        vs = [volume.slider_to_vol(i) for i in range(101)]
        self.assertEqual(vs, sorted(vs))
