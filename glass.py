"""Superficies de vidrio para el diseño nuevo, pensadas para no gastar CPU ni tocar el video de libobs.

- El desenfoque NO se calcula en vivo: el fondo de la ventana es una imagen diminuta que se agranda con suavizado
  (queda desenfocada gratis) y los paneles translúcidos se ven sobre ella. El video de libobs es una ventana nativa
  de Windows y no se puede desenfocar por detrás; por eso nunca se pone vidrio animado encima de él.
- La luz al pasar el mouse la mueve un solo temporizador compartido de 40 ms. Solo se repinta el panel que cambia,
  y solo mientras la luz se mueve o se apaga. Quieta, la interfaz no se repinta.
"""

from __future__ import annotations

import weakref

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QCursor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QApplication, QFrame, QWidget

from theme import TOKENS as T

RADIUS = float(T["radius"]["lg"])      # paneles grandes
CARD_RADIUS = RADIUS  # mosaicos, canales y tarjetas: mismo radio que los paneles, para que todos los marcos sean iguales
GLOW_RADIUS = 260.0
SPOT_RADIUS = 90.0
# tipo -> (color, grosor, opacidad del borde). Los tipos "preview", "program" y "mute" son estados fuertes (2 px).
_TINT = {
    "ref": (QColor(236, 236, 238), 1.2, 90),
    "onair": (QColor(255, 77, 94), 1.2, 90),
    "live": (QColor(236, 236, 238), 1.2, 90),
    "preview": (QColor(236, 236, 238), 2.0, T["line"]["active"]),
    "program": (QColor(255, 77, 94), 2.0, T["line"]["active"]),
    "mute": (QColor(255, 77, 94), 1.6, 150),
}


def _backdrop_image() -> QImage:
    """Fondo oscuro con dos manchas suaves y frías. 192x120: al agrandarlo se ve desenfocado."""
    w, h = 192, 120
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0.0, QColor("#0d0d11"))
    g.setColorAt(1.0, QColor("#0b0b0e"))
    p.fillRect(0, 0, w, h, g)
    for cx, cy, rad, col in ((0.18, 0.12, 80, QColor(52, 66, 96, 120)), (0.88, 0.85, 90, QColor(70, 62, 84, 90))):
        rg = QRadialGradient(cx * w, cy * h, rad)
        rg.setColorAt(0.0, col)
        rg.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.fillRect(0, 0, w, h, rg)
    p.end()
    return img


_BACKDROP: QImage | None = None


class Backdrop(QWidget):
    """Fondo de la ventana: imagen pequeña estirada con suavizado."""

    def paintEvent(self, e) -> None:
        global _BACKDROP
        if _BACKDROP is None:
            _BACKDROP = _backdrop_image()
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(self.rect(), _BACKDROP)


class _Hub:
    """Un temporizador para todos los paneles. Si el cursor no se mueve y nada se está apagando, no hace nada."""

    def __init__(self) -> None:
        self.panels: weakref.WeakSet = weakref.WeakSet()
        self.timer = QTimer()
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.tick)
        self.last = None

    def add(self, panel) -> None:
        self.panels.add(panel)
        if not self.timer.isActive():
            self.timer.start()

    def tick(self) -> None:
        pos = QCursor.pos()
        moved, self.last = pos != self.last, pos
        active = QApplication.activeWindow() is not None
        for p in list(self.panels):
            if p.isVisible():
                p.step(pos, moved, active)


_hub: _Hub | None = None


class GlassFrame(QFrame):
    """Panel de vidrio: relleno translúcido, borde fino, reflejo arriba y luz suave que sigue al cursor."""

    def __init__(self, parent=None, *, radius: float = RADIUS, light: bool = True, edge: str = "", alpha: int = 168,
                 name: str = "glass", plain: bool = False) -> None:
        super().__init__(parent)
        global _hub
        self.setObjectName(name)
        self.radius, self.light, self.edge, self.alpha = radius, light, edge, alpha  # edge: lado con línea ("left", "right", "bottom") o "" = marco completo
        self.plain = plain  # diseño clásico: se comporta como un QFrame normal
        self.hover, self.pos_ = 0.0, QPointF(0, 0)
        self.tint: tuple | None = None
        if light and not plain:
            if _hub is None:
                _hub = _Hub()
            _hub.add(self)

    def setKind(self, kind: str) -> None:
        self.tint = _TINT.get(kind)
        self.update()

    # -- luz ---------------------------------------------------------------
    def step(self, global_pos, moved: bool, active: bool) -> None:
        loc = self.mapFromGlobal(global_pos)
        inside = active and self.rect().contains(loc)
        target = 1.0 if inside else 0.0
        if self.hover == 0.0 and not inside:
            return  # nada que hacer: sin repintar
        new = self.hover + max(-0.16, min(0.16, target - self.hover))  # unos 250 ms de subida o bajada
        changed = new != self.hover
        if inside:
            goal = QPointF(loc)
            if self.hover == 0.0:
                self.pos_ = goal
            elif moved:
                d = goal - self.pos_
                self.pos_ = self.pos_ + d * 0.35  # el reflejo sigue al cursor con retraso suave
                changed = changed or abs(d.x()) + abs(d.y()) > 0.5
        self.hover = new
        if changed:
            self.update()

    # -- pintura -------------------------------------------------------------
    def paintEvent(self, e) -> None:
        if self.plain:
            QFrame.paintEvent(self, e)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        t = self.hover
        hv = t * t * (3.0 - 2.0 * t)  # entra y sale suave, sin tirones
        r = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius) if self.radius else path.addRect(r)
        p.fillPath(path, QColor(22, 22, 27, self.alpha))
        p.setClipPath(path)
        # luz fija de ambiente: esquina superior izquierda y reflejo arriba
        amb = QRadialGradient(QPointF(0, 0), max(w, h) * 0.9)
        amb.setColorAt(0.0, QColor(255, 255, 255, 12))
        amb.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(self.rect(), amb)
        sheen = QLinearGradient(0, 0, 0, min(h, 70))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 16))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(0, 0, w, min(h, 70)), sheen)
        depth = QLinearGradient(0, h - 26, 0, h)
        depth.setColorAt(0.0, QColor(0, 0, 0, 0))
        depth.setColorAt(1.0, QColor(0, 0, 0, 70))
        p.fillRect(QRectF(0, max(0.0, h - 26), w, 26), depth)
        tint = self.tint
        if tint is not None:  # el estado seleccionado deja un lavado de su color bajo el borde
            wash = QLinearGradient(0, 0, 0, min(h, 80))
            wash.setColorAt(0.0, QColor(tint[0].red(), tint[0].green(), tint[0].blue(), 34))
            wash.setColorAt(1.0, QColor(tint[0].red(), tint[0].green(), tint[0].blue(), 0))
            p.fillRect(QRectF(0, 0, w, min(h, 80)), wash)
        if hv > 0.0:
            glow = QRadialGradient(self.pos_, GLOW_RADIUS)  # luz ancha que acompaña al cursor
            glow.setColorAt(0.0, QColor(214, 224, 255, int(T["glow"]["ambient"] * hv)))
            glow.setColorAt(1.0, QColor(214, 224, 255, 0))
            p.fillRect(self.rect(), glow)
            spot = QRadialGradient(self.pos_, SPOT_RADIUS)  # brillo concentrado, como un reflejo en el cristal
            spot.setColorAt(0.0, QColor(255, 255, 255, int(T["glow"]["spot"] * hv)))
            spot.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(self.rect(), spot)
        p.setClipping(False)
        if tint is not None:
            base = QColor(tint[0].red(), tint[0].green(), tint[0].blue(), tint[2] + int(40 * hv))
            width = tint[1]
        else:
            base = QColor(255, 255, 255, T["line"]["rest"] + int((T["line"]["hover"] - T["line"]["rest"]) * hv))
            width = 1.2
        pen_brush = QBrush(base)
        if hv > 0.0 and tint is None:  # el borde brilla más cerca del cursor
            bg = QRadialGradient(self.pos_, GLOW_RADIUS * 0.8)
            bg.setColorAt(0.0, QColor(255, 255, 255, 40 + int(T["glow"]["rim"] * hv)))
            bg.setColorAt(1.0, base)
            pen_brush = QBrush(bg)
        p.setBrush(Qt.NoBrush)
        if self.edge:
            line = {"left": (0.5, 0, 0.5, h), "right": (w - 0.5, 0, w - 0.5, h), "bottom": (0, h - 0.5, w, h - 0.5)}[self.edge]
            p.setPen(QPen(pen_brush, width))
            p.drawLine(QPointF(line[0], line[1]), QPointF(line[2], line[3]))
            return
        inset = width / 2.0
        rr = QRectF(inset, inset, w - width, h - width)
        bp = QPainterPath()
        bp.addRoundedRect(rr, self.radius, self.radius) if self.radius else bp.addRect(rr)
        p.setPen(QPen(pen_brush, width))
        p.drawPath(bp)
        if hv > 0.0 and self.radius:  # segundo filo interior, solo cerca del cursor
            rim = QRadialGradient(self.pos_, GLOW_RADIUS * 0.6)
            rim.setColorAt(0.0, QColor(255, 255, 255, int(46 * hv)))
            rim.setColorAt(1.0, QColor(255, 255, 255, 0))
            ip = QPainterPath()
            ip.addRoundedRect(rr.adjusted(1.4, 1.4, -1.4, -1.4), max(self.radius - 1.4, 1.0), max(self.radius - 1.4, 1.0))
            p.setPen(QPen(QBrush(rim), 1.0))
            p.drawPath(ip)
        # filo de luz en el borde superior; con el cursor, se desplaza hacia él
        cx = self.pos_.x() / w if (hv > 0.0 and w > 0) else 0.5
        top = QLinearGradient(0, 0, w, 0)
        top.setColorAt(0.0, QColor(255, 255, 255, 0))
        top.setColorAt(max(0.05, min(0.95, cx)), QColor(255, 255, 255, 60 + int(90 * hv)))
        top.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(QBrush(top), 1.0))
        m = self.radius
        p.drawLine(QPointF(m, 1.5), QPointF(w - m, 1.5))
