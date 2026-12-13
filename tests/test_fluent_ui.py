import unittest

import fluent_ui

SAMPLE = """
/* c */ QWidget { color: #fff; }
Button { border: 1px solid #424242; padding: 4px; }
Switch { border: 1px solid #424242; }
Sidebar[tone="x"], SidebarItem:hover { border: 1px solid #1668DC; }
Input, SpinBox { border: 1px solid #424242; }
SidebarItem { border-bottom: 1px solid #303030; }
QCheckBox::indicator { width: 16px; }
"""


class FluentQss(unittest.TestCase):
    def test_filtra_reglas_genericas_y_engrosa_bordes(self):
        out = fluent_ui.qss(SAMPLE)
        self.assertNotIn("QWidget", out)
        self.assertNotIn("QCheckBox", out)
        self.assertNotIn("Button", out)
        self.assertIn("Switch {", out)
        self.assertEqual(out.count("border: 2px"), 2)       # Switch, Sidebar/SidebarItem
        self.assertIn("border-bottom: 1px", out)             # separadores intactos
        self.assertIn("font-weight: 600", out)               # navegación Semibold
        self.assertIn("font-weight: 500", out)               # Switch Medium

    def test_sin_fluent_usa_widgets_normales(self):
        self.assertFalse(fluent_ui.on())


if __name__ == "__main__":
    unittest.main()
