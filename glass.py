"""Superficies de vidrio para el diseño nuevo, pensadas para no gastar CPU ni tocar el video de libobs.

- El desenfoque NO se calcula en vivo: el fondo de la ventana es una imagen diminuta que se agranda con suavizado
  (queda desenfocada gratis) y los paneles translúcidos se ven sobre ella. El video de libobs es una ventana nativa
  de Windows y no se puede desenfocar por detrás; por eso nunca se pone vidrio animado encima de él.
- El vidrio en reposo (relleno, profundidad y filo de luz) se pinta una sola vez por tamaño y se guarda como foto; lo mismo
  el fondo. Los medidores se mueven 10 veces por segundo encima de los paneles y solo copian esa foto.
- La luz al pasar el mouse la mueve un solo temporizador compartido de 40 ms. Solo se repinta el panel que cambia,
  y solo mientras la luz se mueve o se apaga. Quieta, la interfaz no se repinta.
"""

from __future__ import annotations

import weakref

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)
from PySide6.QtWidgets import QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QPushButton, QWidget

RADIUS = 18.0
GLOW_RADIUS = 190.0
_TINT = {"ref": QColor(74, 165, 255), "onair": QColor(255, 69, 58), "live": QColor(74, 165, 255)}


def _backdrop_image() -> QImage:
    """Fondo oscuro con manchas de color: es lo que da vida al vidrio. 192x120: al agrandarlo se ve desenfocado."""
    w, h = 192, 120
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, w * 0.4, h)
    g.setColorAt(0.0, QColor("#101626"))
    g.setColorAt(1.0, QColor("#090b12"))
    p.fillRect(0, 0, w, h, g)
    for cx, cy, rad, col in ((0.10, 0.05, 95, QColor(38, 92, 190, 115)), (0.95, 0.20, 85, QColor(92, 70, 180, 82)),
                             (0.62, 1.05, 95, QColor(20, 110, 150, 78)), (0.02, 1.0, 60, QColor(70, 56, 150, 62))):
        rg = QRadialGradient(cx * w, cy * h, rad)
        rg.setColorAt(0.0, col)
        rg.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.fillRect(0, 0, w, h, rg)
    p.end()
    return img


_BACKDROP: QImage | None = None


def _photo(widget, draw) -> QPixmap:
    """Lo que pinta `draw(painter)` a tamaño del widget, guardado como foto nítida en pantallas con zoom."""
    ratio = widget.devicePixelRatioF()
    pm = QPixmap(widget.size() * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    draw(p)
    p.end()
    return pm


def paint_backdrop(widget) -> None:
    global _BACKDROP
    if _BACKDROP is None:
        _BACKDROP = _backdrop_image()
    key, pm = getattr(widget, "_back_photo", (None, None))
    want = (widget.width(), widget.height(), widget.devicePixelRatioF())
    if key != want:
        pm = _photo(widget, lambda p: p.drawImage(widget.rect(), _BACKDROP))
        widget._back_photo = (want, pm)
    QPainter(widget).drawPixmap(0, 0, pm)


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

    def __init__(self, parent=None, *, radius: float = RADIUS, light: bool = True, edge: str = "", alpha: int = 96) -> None:
        super().__init__(parent)
        global _hub
        self.setObjectName("glass")
        self.radius, self.light, self.edge, self.alpha = radius, light, edge, alpha  # edge: lado con línea ("left", "right", "bottom") o "" = marco completo
        self.hover, self.pos_ = 0.0, QPointF(0, 0)
        self.tint: QColor | None = None
        self._rest: tuple = (None, None)  # (medidas, foto del vidrio en reposo)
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
    def _shape(self) -> tuple[QPainterPath, QRectF]:
        r = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
        rad = min(self.radius, r.height() / 2, r.width() / 2)
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        return path, r

    def _paint_rest(self, p: QPainter) -> None:
        """Vidrio en reposo: cuerpo translúcido, luz que entra por arriba, rebote abajo y filo que brilla en diagonal."""
        path, r = self._shape()
        w, h = float(self.width()), float(self.height())
        p.fillPath(path, QColor(20, 24, 36, self.alpha))
        p.save()
        p.setClipPath(path)
        body = QLinearGradient(0, 0, 0, h)
        body.setColorAt(0.0, QColor(255, 255, 255, 30))
        body.setColorAt(min(60.0 / max(h, 61.0), 0.5), QColor(255, 255, 255, 13))
        body.setColorAt(1.0, QColor(255, 255, 255, 8))
        p.fillRect(self.rect(), body)
        for i in range(3):  # canto: la luz se dobla cerca del borde, como en una lente
            p.setPen(QPen(QColor(255, 255, 255, 9 - 2 * i), 2.5 * (i + 1)))
            p.drawPath(path)
        p.restore()
        rim = QLinearGradient(0, 0, w, h)
        if self.tint is not None:
            t = self.tint
            rim.setColorAt(0.0, QColor(t.red(), t.green(), t.blue(), 230))
            rim.setColorAt(1.0, QColor(t.red(), t.green(), t.blue(), 110))
        else:
            rim.setColorAt(0.0, QColor(255, 255, 255, 120))
            rim.setColorAt(0.35, QColor(255, 255, 255, 34))
            rim.setColorAt(0.7, QColor(255, 255, 255, 22))
            rim.setColorAt(1.0, QColor(255, 255, 255, 74))
        p.setPen(QPen(QBrush(rim), 1.1))
        if self.edge:
            line = {"left": (0.5, 0, 0.5, h), "right": (w - 0.5, 0, w - 0.5, h), "bottom": (0, h - 0.5, w, h - 0.5)}[self.edge]
            p.drawLine(QPointF(line[0], line[1]), QPointF(line[2], line[3]))
        else:
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

    def paintEvent(self, _e) -> None:
        key = (self.width(), self.height(), self.devicePixelRatioF(), self.tint.rgba() if self.tint else 0)
        if self._rest[0] != key:
            self._rest = (key, _photo(self, self._paint_rest))
        p = QPainter(self)
        p.drawPixmap(0, 0, self._rest[1])
        hv = self.hover
        if hv <= 0.0:
            return
        p.setRenderHint(QPainter.Antialiasing)
        path, _r = self._shape()
        glow = QRadialGradient(self.pos_, GLOW_RADIUS)
        glow.setColorAt(0.0, QColor(255, 255, 255, int(13 * hv)))
        glow.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillPath(path, glow)
        if self.tint is None and not self.edge:  # el filo brilla más cerca del cursor
            rim = QRadialGradient(self.pos_, GLOW_RADIUS * 0.8)
            rim.setColorAt(0.0, QColor(255, 255, 255, int(80 * hv)))
            rim.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setPen(QPen(QBrush(rim), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)


class Segmented(QFrame):
    """Selector de pantallas: una cápsula con una gota de vidrio que se desliza hasta la opción elegida."""

    chosen = Signal(int)
    H, PAD = 36, 3

    def __init__(self, names, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setFixedHeight(self.H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(self.PAD, self.PAD, self.PAD, self.PAD)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.buttons: list[QPushButton] = []
        for i, name in enumerate(names):
            b = QPushButton(name)
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)  # Espacio y Enter son de las transiciones: ningún botón se los queda
            b.setFixedHeight(self.H - 2 * self.PAD)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        self.cur, self._x, self._w = 0, 0.0, 0.0
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.chosen)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._move)

    def setCurrent(self, i: int) -> None:
        self.buttons[i].setChecked(True)
        if i == self.cur:
            return
        self.cur = i
        g = self.buttons[i].geometry()
        self._anim.stop()
        self._anim.setStartValue(QPointF(self._x, self._w))
        self._anim.setEndValue(QPointF(g.x(), g.width()))
        if self.isVisible():
            self._anim.start()
        else:
            self._move(QPointF(g.x(), g.width()))

    def _move(self, v: QPointF) -> None:
        self._x, self._w = v.x(), v.y()
        self.update()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.layout().activate()
        self._anim.stop()
        g = self.buttons[self.cur].geometry()
        self._move(QPointF(g.x(), g.width()))

    def paintEvent(self, ev) -> None:
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self._x + 0.5, self.PAD + 0.5, self._w - 1, self.H - 2 * self.PAD - 1)
        fill = QLinearGradient(r.topLeft(), r.bottomLeft())
        fill.setColorAt(0.0, QColor(255, 255, 255, 74))
        fill.setColorAt(1.0, QColor(255, 255, 255, 36))
        rim = QLinearGradient(r.topLeft(), r.bottomRight())
        rim.setColorAt(0.0, QColor(255, 255, 255, 150))
        rim.setColorAt(0.5, QColor(255, 255, 255, 40))
        rim.setColorAt(1.0, QColor(255, 255, 255, 100))
        p.setPen(QPen(QBrush(rim), 1))
        p.setBrush(fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
