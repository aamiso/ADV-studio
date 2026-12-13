"""Mide cuánto cuesta pintar un panel de vidrio frente a un desenfoque real. Solo informa."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QGraphicsBlurEffect, QLabel, QWidget

import glass

app = QApplication([])
W, H = 900, 300
img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)


def bench(fn, n=60):
    fn()
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t) * 1000 / n


bg = glass.Backdrop()
bg.resize(1240, 760)
big = QImage(1240, 760, QImage.Format_ARGB32_Premultiplied)
print("fondo de ventana completo 1240x760: %.2f ms por pintura" % bench(lambda: bg.render(big)))

g = glass.GlassFrame(light=False)
g.resize(W, H)


def paint():
    img.fill(0)
    g.render(img)


print("panel de vidrio %dx%d en reposo: %.2f ms" % (W, H, bench(paint)))
g.hover, g.pos_ = 1.0, QPointF(300, 120)
print("panel con luz del cursor: %.2f ms" % bench(paint))

host = QWidget()
host.resize(W, H)
lab = QLabel("x" * 200, host)
lab.resize(W, H)
eff = QGraphicsBlurEffect()
eff.setBlurRadius(24)
host.setGraphicsEffect(eff)


def blur():
    img.fill(0)
    host.render(img)


print("COMPARACIÓN desenfoque real (QGraphicsBlurEffect) mismo tamaño: %.2f ms" % bench(blur, 20))
print("a 25 repintados por segundo, 1 ms = %.1f%% de un núcleo" % (1 * 25 / 10))
