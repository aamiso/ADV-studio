"""Iconos dibujados en código (un solo trazo y tamaño), en vez de símbolos de texto."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

SIZE = 18
# Icono por tipo de input (clave de INPUT_TYPES)
TYPE_ICON = {"camera": "camera", "screen": "monitor", "image": "image", "video": "film", "stream": "film",
             "text": "text", "mic": "mic", "desktop_audio": "speaker"}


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


def _pts(*xy: float) -> QPolygonF:
    return QPolygonF([QPointF(xy[i], xy[i + 1]) for i in range(0, len(xy), 2)])


def _l(p: QPainter, *xy: float) -> None:
    p.drawPolyline(_pts(*xy))


_OUTLINE = {
    "plus": lambda p: (_l(p, 9, 4, 9, 14), _l(p, 4, 9, 14, 9)),
    "grid": lambda p: [p.drawRoundedRect(QRectF(x, y, 5.5, 5.5), 1.3, 1.3) for x in (3, 9.5) for y in (3, 9.5)],
    "wand": lambda p: (_l(p, 3.5, 14.5, 11.5, 6.5), _l(p, 13.5, 2.8, 13.5, 6.8), _l(p, 11.5, 4.8, 15.5, 4.8)),
    "scene": lambda p: (p.drawRoundedRect(QRectF(2.5, 4.5, 13, 10), 2, 2), _l(p, 2.5, 7.8, 15.5, 7.8)),
    "camera": lambda p: (p.drawRoundedRect(QRectF(2.5, 5.5, 10, 8), 2, 2), p.drawPolygon(_pts(12.5, 8.4, 15.5, 6.4, 15.5, 12.6, 12.5, 10.6))),
    "monitor": lambda p: (p.drawRoundedRect(QRectF(2.5, 3.5, 13, 9), 2, 2), _l(p, 6, 15.3, 12, 15.3), _l(p, 9, 12.5, 9, 15.3)),
    "image": lambda p: (p.drawRoundedRect(QRectF(2.5, 3.5, 13, 11), 2, 2), p.drawEllipse(QPointF(6.6, 7.6), 1.3, 1.3),
                        _l(p, 3.5, 13, 7.6, 9.8, 10.4, 12.2, 12.4, 10.8, 14.5, 13)),
    "film": lambda p: (p.drawRoundedRect(QRectF(2.5, 3.5, 13, 11), 2, 2), p.drawPolygon(_pts(7.6, 6.6, 11.6, 9, 7.6, 11.4))),
    "text": lambda p: (_l(p, 4, 4.5, 14, 4.5), _l(p, 9, 4.5, 9, 14.5)),
    "mic": lambda p: (p.drawRoundedRect(QRectF(6.5, 2.5, 5, 8), 2.5, 2.5), p.drawArc(QRectF(4.5, 5.5, 9, 8), 180 * 16, 180 * 16),
                      _l(p, 9, 13.5, 9, 15.8)),
    "speaker": lambda p: (p.drawPolygon(_pts(3, 7.5, 6, 7.5, 9.6, 4.6, 9.6, 13.4, 6, 10.5, 3, 10.5)),
                          p.drawArc(QRectF(10, 6.4, 4.4, 5.2), -70 * 16, 140 * 16)),
}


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
    stroke = QPen(c, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)  # todos los iconos de contorno comparten este trazo
    if name == "gear":
        p.setPen(stroke)
        p.setBrush(Qt.NoBrush)
        p.drawPath(_gear_path(m, m, 8.2, 6.0))
    elif name in _OUTLINE:
        p.setPen(stroke)
        p.setBrush(Qt.NoBrush)
        _OUTLINE[name](p)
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
