"""Superficies de vidrio para el diseño nuevo, pensadas para no gastar CPU ni tocar el video de libobs.

- El desenfoque NO se calcula en vivo: el fondo de la ventana es una imagen diminuta que se agranda con suavizado
  (queda desenfocada gratis) y los paneles translúcidos se ven sobre ella. El video de libobs es una ventana nativa
  de Windows y no se puede desenfocar por detrás; por eso nunca se pone vidrio animado encima de él.
- La luz al pasar el mouse la mueve un solo temporizador compartido de 40 ms. Solo se repinta el panel que cambia,
  y solo mientras la luz se mueve o se apaga. Quieta, la interfaz no se repinta.
"""

from __future__ import annotations

import weakref

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QCursor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QWidget

RADIUS = 10.0
GLOW_RADIUS = 190.0
_TINT = {"ref": QColor(236, 236, 238), "onair": QColor(255, 77, 94), "live": QColor(236, 236, 238)}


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


def paint_backdrop(widget) -> None:
    global _BACKDROP
    if _BACKDROP is None:
        _BACKDROP = _backdrop_image()
    p = QPainter(widget)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(widget.rect(), _BACKDROP)


class DialogBackdrop(QObject):
    """Filtro de la aplicación: toda ventana de diálogo usa el mismo fondo que la principal."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Paint and isinstance(obj, QDialog):
            paint_backdrop(obj)
        return False


class Backdrop(QWidget):
    """Fondo de la ventana: imagen pequeña estirada con suavizado."""

    def paintEvent(self, e) -> None:
        paint_backdrop(self)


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

    def __init__(self, parent=None, *, radius: float = RADIUS, light: bool = True, edge: str = "", alpha: int = 168) -> None:
        super().__init__(parent)
        global _hub
        self.setObjectName("glass")
        self.radius, self.light, self.edge, self.alpha = radius, light, edge, alpha  # edge: lado con línea ("left", "right", "bottom") o "" = marco completo
        self.hover, self.pos_ = 0.0, QPointF(0, 0)
        self.tint: QColor | None = None
        if light:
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
        new = self.hover + max(-0.24, min(0.24, target - self.hover))  # unos 250 ms de subida o bajada
        changed = new != self.hover
        if inside:
            goal = QPointF(loc)
            if self.hover == 0.0:
                self.pos_ = goal
            elif moved:
                d = goal - self.pos_
                self.pos_ = self.pos_ + d * 0.55  # el reflejo sigue al cursor con retraso suave
                changed = changed or abs(d.x()) + abs(d.y()) > 0.5
        self.hover = new
        if changed:
            self.update()

    # -- pintura -------------------------------------------------------------
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, hv = float(self.width()), float(self.height()), self.hover
        r = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius) if self.radius else path.addRect(r)
        p.fillPath(path, QColor(22, 22, 27, self.alpha))
        p.setClipPath(path)
        sheen = QLinearGradient(0, 0, 0, min(h, 70))  # reflejo suave arriba
        sheen.setColorAt(0.0, QColor(255, 255, 255, 16))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(0, 0, w, min(h, 70)), sheen)
        depth = QLinearGradient(0, h - 26, 0, h)  # sombra interior abajo: da profundidad
        depth.setColorAt(0.0, QColor(0, 0, 0, 0))
        depth.setColorAt(1.0, QColor(0, 0, 0, 70))
        p.fillRect(QRectF(0, max(0.0, h - 26), w, 26), depth)
        if hv > 0.0:
            glow = QRadialGradient(self.pos_, GLOW_RADIUS)
            glow.setColorAt(0.0, QColor(255, 255, 255, int(9 * hv)))
            glow.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(self.rect(), glow)
        p.setClipping(False)
        base = QColor(255, 255, 255, 30 + int(16 * hv))
        if self.tint is not None:
            base = QColor(self.tint.red(), self.tint.green(), self.tint.blue(), 90 + int(20 * hv))
        pen_brush = QBrush(base)
        if hv > 0.0 and self.tint is None:  # el borde brilla más cerca del cursor
            bg = QRadialGradient(self.pos_, GLOW_RADIUS * 0.8)
            bg.setColorAt(0.0, QColor(255, 255, 255, 30 + int(40 * hv)))
            bg.setColorAt(1.0, base)
            pen_brush = QBrush(bg)
        p.setPen(QPen(pen_brush, 1.2))
        if self.edge:
            line = {"left": (0.5, 0, 0.5, h), "right": (w - 0.5, 0, w - 0.5, h), "bottom": (0, h - 0.5, w, h - 0.5)}[self.edge]
            p.drawLine(QPointF(line[0], line[1]), QPointF(line[2], line[3]))
        else:
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            top = QLinearGradient(0, 0, w, 0)  # filo de luz en el borde superior
            top.setColorAt(0.0, QColor(255, 255, 255, 0))
            top.setColorAt(0.5, QColor(255, 255, 255, 60 + int(16 * hv)))
            top.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setPen(QPen(QBrush(top), 1.0))
            m = self.radius
            p.drawLine(QPointF(m, 1.5), QPointF(w - m, 1.5))
