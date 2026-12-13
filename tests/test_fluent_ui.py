import unittest

import fluent_ui

SAMPLE = """
/* c */ QWidget { color: #fff; }
Button { border: 1px solid #424242; padding: 4px; }
Button[variant="primary"], Button[variant="danger"] { border: 1px solid #1668DC; }
Input, SpinBox { border: 1px solid #424242; }
Divider { border-bottom: 1px solid #303030; }
QCheckBox::indicator { width: 16px; }
"""


class FluentQss(unittest.TestCase):
    def test_filtra_reglas_genericas_y_engrosa_bordes(self):
        out = fluent_ui.qss(SAMPLE)
        self.assertNotIn("QWidget", out)
        self.assertNotIn("QCheckBox", out)
        self.assertIn("Button {", out)
        self.assertEqual(out.count("border: 2px"), 3)       # Button, primary/danger, Input/SpinBox
        self.assertIn("border-bottom: 1px", out)             # separadores intactos
        self.assertIn("font-weight: 600", out)               # botones Semibold
        self.assertIn("font-weight: 500", out)               # campos Medium

    def test_sin_fluent_usa_widgets_normales(self):
        self.assertFalse(fluent_ui.on())


if __name__ == "__main__":
    unittest.main()
