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
    p.end()
    return QIcon(pm)
