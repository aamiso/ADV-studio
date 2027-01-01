"""Iconos dibujados en código (un solo trazo y tamaño), en vez de símbolos de texto."""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

SIZE = 18


def asset(name: str) -> Path:
    """Archivo de la carpeta assets, tanto en el código como dentro del .exe (PyInstaller lo deja en _MEIPASS)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets" / name


def logo_icon() -> QIcon:
    return QIcon(str(asset("logo_icono.png")))


def _gear_path(cx: float, cy: float, r_out: float, r_in: float, teeth: int = 8) -> QPainterPath:
    pts = []
    step = 2 * math.pi / teeth
    for i in range(teeth):
        a = i * step
        for ang, rad in ((a - step * 0.22, r_in), (a - step * 0.12, r_out), (a + step * 0.12, r_out), (a + step * 0.22, r_in)):
            pts.append(QPointF(cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    path = QPainterPath()
    path.addPolygon(QPolygonF(pts))
    path.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(QPointF(cx, cy), r_in * 0.42, r_in * 0.42)
    return path.subtracted(hole)


def icon(name: str, color: str) -> QIcon:
    scale = 2  # nítido en pantallas con zoom
    pm = QPixmap(SIZE * scale, SIZE * scale)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale, scale)
    c = QColor(color)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    m = SIZE / 2
    if name == "gear":
        p.drawPath(_gear_path(m, m, 8.2, 6.0))
    elif name == "play":
        p.drawPolygon(QPolygonF([QPointF(5, 3), QPointF(15, 9), QPointF(5, 15)]))
    elif name == "pause":
        p.drawRoundedRect(QRectF(4, 3, 3.6, 12), 1, 1)
        p.drawRoundedRect(QRectF(10.4, 3, 3.6, 12), 1, 1)
    elif name == "restart":
        pen = QPen(c, 1.8, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(3.5, 3.5, 11, 11), 40 * 16, 280 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawPolygon(QPolygonF([QPointF(12.6, 1.6), QPointF(15.6, 6.6), QPointF(10, 6.2)]))
    elif name == "chevron":
        p.setPen(QPen(c, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(4.5, 7), QPointF(9, 11.5), QPointF(13.5, 7)]))
    elif name in ("record", "dot"):
        p.drawEllipse(QPointF(m, m), *((5.5, 5.5) if name == "record" else (4.0, 4.0)))
    elif name == "stop":
        p.drawRoundedRect(QRectF(4.5, 4.5, 9, 9), 2, 2)
    else:  # iconos de línea: mismo trazo y extremos redondos
        p.setPen(QPen(c, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if name == "plus":
            p.drawLine(QPointF(9, 3.5), QPointF(9, 14.5))
            p.drawLine(QPointF(3.5, 9), QPointF(14.5, 9))
        elif name == "grid":
            for x in (2.8, 10.2):
                for y in (2.8, 10.2):
                    p.drawRoundedRect(QRectF(x, y, 5, 5), 1.4, 1.4)
        elif name == "broadcast":
            p.drawEllipse(QPointF(m, m), 1.3, 1.3)
            for rad in (4.2, 7.2):
                box = QRectF(m - rad, m - rad, 2 * rad, 2 * rad)
                p.drawArc(box, -45 * 16, 90 * 16)
                p.drawArc(box, 135 * 16, 90 * 16)
        elif name == "sliders":
            for y, x in ((4.5, 11.5), (9, 6), (13.5, 11.5)):
                p.drawLine(QPointF(2.5, y), QPointF(x - 1.9, y))
                p.drawLine(QPointF(x + 1.9, y), QPointF(15.5, y))
                p.drawEllipse(QPointF(x, y), 1.9, 1.9)
        elif name == "expand":
            p.drawPolyline(QPolygonF([QPointF(10.5, 3.5), QPointF(14.5, 3.5), QPointF(14.5, 7.5)]))
            p.drawPolyline(QPolygonF([QPointF(7.5, 14.5), QPointF(3.5, 14.5), QPointF(3.5, 10.5)]))
            p.drawLine(QPointF(14.5, 3.5), QPointF(10.4, 7.6))
            p.drawLine(QPointF(3.5, 14.5), QPointF(7.6, 10.4))
    p.end()
    ic = QIcon(pm)
    ic.addPixmap(pm, QIcon.Selected)  # sin esto Qt tiñe el icono del elemento elegido de una lista
    return ic
