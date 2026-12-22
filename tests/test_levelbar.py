import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from widgets import LevelBar  # noqa: E402


class LevelBarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bar = LevelBar()
        self.redraws = 0
        self.bar.update = lambda: setattr(self, "redraws", self.redraws + 1)

    def test_en_silencio_no_redibuja(self):
        for _ in range(100):
            self.bar.set_db(-100.0)
        self.assertEqual(self.redraws, 0)

    def test_un_cambio_real_si_redibuja(self):
        self.bar.set_db(-20.0)
        self.assertEqual((self.redraws, self.bar.db), (1, -20.0))

    def test_cae_despacio_y_se_detiene(self):
        self.bar.set_db(-10.0)
        self.bar.set_db(-100.0)  # cae 3 dB por ciclo
        self.assertEqual(self.bar.db, -13.0)
        for _ in range(40):
            self.bar.set_db(-100.0)
        self.assertEqual(self.bar.db, -100.0)

    def test_cambio_minimo_no_redibuja(self):
        self.bar.set_db(-20.0)
        self.redraws = 0
        self.bar.set_db(-20.1)
        self.assertEqual(self.redraws, 0)


if __name__ == "__main__":
    unittest.main()
