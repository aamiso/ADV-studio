"""La app Python en reposo, con el motor real, igual que tools/medir_cpu.py pero sin mover el cursor.
Uso: python tools/reposo_python.py <carpeta del codigo> <segundos>"""
import os
import sys
import time

repo = os.path.abspath(sys.argv[1])
os.chdir(repo)
sys.path.insert(0, repo)
os.environ.setdefault("QT_QPA_PLATFORM", "windows")
import main as m
from PySide6.QtWidgets import QApplication

import config

app = QApplication([])
cfg, inputs = config.load()
cfg["fluent_ui"] = True
colors, _ = m.apply_style(app, cfg)
win = m.MainWindow(cfg, inputs, colors)
win.resize(1280, 660)
win.show()
fin = time.time() + float(sys.argv[2])
while time.time() < fin:
    app.processEvents()
    time.sleep(0.02)
os._exit(0)
