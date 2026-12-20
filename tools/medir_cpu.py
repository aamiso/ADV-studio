"""Mide el CPU de la ventana real: en reposo y con el cursor recorriendo los paneles. Uso: python tools/medir_cpu.py <carpeta del código>"""
import os
import sys
import time

repo = os.path.abspath(sys.argv[1])
os.chdir(repo)
sys.path.insert(0, repo)
os.environ.setdefault("QT_QPA_PLATFORM", "windows")
import main as m
from PySide6.QtCore import QPoint
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QLabel

import config

app = QApplication([])
cfg, inputs = config.load()
if "--clasico" not in sys.argv:
    cfg["fluent_ui"] = True  # el diseño nuevo ya no es el predeterminado: se fuerza para medirlo
colors, _ = m.apply_style(app, cfg) if hasattr(m, "apply_style") else (None, None)
win = m.MainWindow(cfg, inputs, colors)
win.resize(1280, 660)  # ventana baja, como la abre el usuario en modo ventana
win.show()


def correr(seg, mover=False):
    t0, c0, fin, i = time.time(), time.process_time(), time.time() + seg, 0
    while time.time() < fin:
        app.processEvents()
        if mover:  # barrido del cursor de izquierda a derecha y de vuelta
            f = abs(((i % 100) / 50.0) - 1.0)
            QCursor.setPos(win.mapToGlobal(QPoint(int(20 + f * (win.width() - 40)), 150 + (i // 100 % 3) * 200)))
            i += 1
        time.sleep(0.02)
    return (time.process_time() - c0) / (time.time() - t0) * 100


correr(4.0)  # arranque del motor
print("CPU en reposo: %.1f %%" % correr(8.0), flush=True)
print("CPU con el cursor moviendose: %.1f %%" % correr(8.0, True), flush=True)
for lb in win.findChildren(QLabel):
    if "FPS" in lb.text():
        print("indicador de la app:", lb.text(), flush=True)
os._exit(0)
