import unittest

from sysmon import Sampler, label, pct


class Sysmon(unittest.TestCase):
    def test_pct_is_clamped(self):
        self.assertEqual(pct(50, 200), 25.0)
        self.assertEqual(pct(5, 0), 0.0)
        self.assertEqual(pct(300, 100), 100.0)

    def test_sample_and_label(self):
        s = Sampler()
        sum(i * i for i in range(200000))
        out = s.sample()
        self.assertTrue(0.0 <= out["cpu_app"] <= 100.0)
        text = label(out, 30.0, 5.2)
        self.assertIn("FPS 30", text)
        self.assertIn("Render 5 ms", text)
        self.assertIn("CPU app", text)


if __name__ == "__main__":
    unittest.main()
