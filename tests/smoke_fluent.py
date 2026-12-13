"""Humo de la interfaz con Fluent Blue real (solo CI, sin ventana): estilo, Sidebar, botones y switches."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

import fluent_ui
import theme

app = QApplication([])
assert fluent_ui.enable(), "Fluent Blue no cargó"
qss = theme.build_qss(True, True) + "\n" + fluent_ui.qss(app.styleSheet())
app.setStyleSheet(qss)

import voice_panel
from voice_panel import _SideTabs, _btn

win = QWidget()
lay = QVBoxLayout(win)
side = _SideTabs()
for i, name in enumerate(("Biblia", "Texto de la Biblia", "Títulos", "Opciones")):
    page = QLabel(name)
    side.addTab(page, name)
lay.addWidget(side)
lay.addWidget(_btn("Botón pequeño", lambda: None))
sw = fluent_ui.switch("Interruptor", checked=True)
lay.addWidget(sw)
win.resize(700, 360)
win.show()
app.processEvents()
side.setCurrentIndex(2)
app.processEvents()
assert side.stack.currentIndex() == 2
assert sw.isChecked()
sw.setChecked(False)
assert not sw.isChecked()
print("styleSheet intacto tras crear widgets Fluent:", app.styleSheet() == qss, "| largo:", len(qss))
print("clase del botón:", type(_btn("x", lambda: None)).__mro__[0].__name__, "| Sidebar:", type(side.menu).__name__)
win.grab().save(sys.argv[1] if len(sys.argv) > 1 else "humo.png")
print("OK")
