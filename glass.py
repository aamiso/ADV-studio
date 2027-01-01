"""Superficies de vidrio para el diseño nuevo, pensadas para no gastar CPU ni tocar el video de libobs.

- El desenfoque NO se calcula en vivo: el fondo de la ventana es una imagen diminuta que se agranda con suavizado
  (queda desenfocada gratis) y los paneles translúcidos se ven sobre ella. El video de libobs es una ventana nativa
  de Windows y no se puede desenfocar por detrás; por eso nunca se pone vidrio animado encima de él.
- El vidrio en reposo (relleno, profundidad y filo de luz) se pinta una sola vez por tamaño y se guarda como foto; lo mismo
  el fondo. Los medidores se mueven 10 veces por segundo encima de los paneles y solo copian esa foto.
- La luz que sigue al mouse la mueve un solo temporizador: 60 veces por segundo mientras algo cambia y 20 en reposo, solo
  para mirar dónde está el cursor. Se repinta nada más el trozo iluminado. Quieta, la interfaz no se repinta.
"""

from __future__ import annotations

import weakref

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QPushButton, QToolButton, QWidget
from shiboken6 import isValid

RADIUS = 18.0
GLOW_RADIUS = 180.0
REACH = 130.0  # a esta distancia del borde, por fuera, un panel ya empieza a recibir la luz del cursor
_TINT = {"ref": QColor(235, 235, 238), "onair": QColor(255, 69, 58), "live": QColor(235, 235, 238)}


def _backdrop_image() -> QImage:
    """Fondo negro con luces grises muy suaves: sin ellas el vidrio no tendría qué dejar ver. 192x120: al agrandarlo se ve desenfocado."""
    w, h = 192, 120
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, w * 0.4, h)
    g.setColorAt(0.0, QColor("#1a1a1c"))
    g.setColorAt(1.0, QColor("#070708"))
    p.fillRect(0, 0, w, h, g)
    for cx, cy, rad, col in ((0.12, 0.0, 100, QColor(92, 92, 97, 110)), (0.92, 0.25, 80, QColor(70, 70, 75, 95)),
                             (0.60, 1.05, 90, QColor(62, 62, 66, 90))):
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
    """Un temporizador para toda la luz. Si el cursor no se mueve y nada se está apagando, solo mira dónde está."""

    FAST, IDLE = 16, 50
    LIVE = 33  # al grabar o transmitir, la luz va a 30 cuadros: el procesador es para el video
    live = False

    def __init__(self) -> None:
        self.panels: weakref.WeakSet = weakref.WeakSet()
        self.timer = QTimer()
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(self.IDLE)
        self.timer.timeout.connect(self.tick)
        self.last = None

    def add(self, panel) -> None:
        self.panels.add(panel)
        if not self.timer.isActive():
            self.timer.start()

    def tick(self) -> None:
        pos = QCursor.pos()
        moved, self.last = pos != self.last, pos
        win = QApplication.activeWindow()
        active = win is not None and QApplication.activePopupWidget() is None  # con un menú abierto, lo de atrás se apaga
        if moved and active:
            _light_button(win.childAt(win.mapFromGlobal(pos)))
        busy = moved
        for p in list(self.panels):
            if not isValid(p):  # Qt ya borró el control (un canal o un input que se quitó)
                self.panels.discard(p)
            elif p.isVisible():
                busy = p.step(pos, moved, active) or busy
        want = (self.LIVE if self.live else self.FAST) if busy else self.IDLE
        if self.timer.interval() != want:
            self.timer.setInterval(want)


_hub: _Hub | None = None


def _register(w) -> None:
    global _hub
    if _hub is None:
        _hub = _Hub()
    _hub.add(w)


class Lit:
    """Luz que sigue al cursor con inercia. El filo cercano brilla y el opuesto devuelve un reflejo, como un cristal grueso.
    La usan los paneles, los mosaicos, los canales de audio y los botones."""

    GLOW, RIM, REFLEX = 30, 200, 75  # fuerza de la luz por dentro, del filo cercano y del filo opuesto
    SPOT, NEAR = GLOW_RADIUS, REACH

    def init_light(self, radius: float) -> None:
        self.radius, self.hover, self.pos_ = radius, 0.0, QPointF(0, 0)
        _register(self)

    def _spot(self) -> float:
        return self.SPOT

    def _strength(self, loc) -> float:
        """1 con el cursor dentro; por fuera baja suavemente hasta 0."""
        dx = max(-loc.x(), 0, loc.x() - self.width())
        dy = max(-loc.y(), 0, loc.y() - self.height())
        d = (dx * dx + dy * dy) ** 0.5
        return 1.0 if d == 0 else (max(0.0, 1.0 - d / self.NEAR) * 0.8 if self.NEAR else 0.0)

    def _lit_region(self) -> QRegion:
        """Lo que hay que repintar: el círculo de luz si el cursor está dentro; del resto, solo la franja del filo."""
        def around(c: QPointF, r: float) -> QRect:
            r = int(r) + 2
            return QRect(int(c.x()) - r, int(c.y()) - r, 2 * r, 2 * r)

        full, spot = self.rect(), self._spot()
        edge = QRegion(full) - QRegion(full.adjusted(5, 5, -5, -5))
        region = edge & (QRegion(around(self.pos_, spot * 0.9)) + around(self._mirror(), spot * 0.7))
        if self._inside():
            region += around(self.pos_, spot) & full
        return region

    def _inside(self) -> bool:
        return QRectF(self.rect()).adjusted(-2, -2, 2, 2).contains(self.pos_)

    def _mirror(self) -> QPointF:
        return QPointF(self.width() - self.pos_.x(), self.height() - self.pos_.y())

    def step(self, global_pos, moved: bool, active: bool) -> bool:
        """Un cuadro de la luz. Devuelve True si algo cambió (y por lo tanto hay que seguir a 60 cuadros)."""
        loc = QPointF(self.mapFromGlobal(global_pos))
        target = self._strength(loc) if active else 0.0
        if self.hover == 0.0 and target == 0.0:
            return False
        before = self._lit_region()
        hover = self.hover + (target - self.hover) * 0.2
        if abs(target - hover) < 0.01:
            hover = target
        if self.hover == 0.0:
            self.pos_ = loc  # entra por donde entra el cursor, no desde el último sitio
            before = QRegion()
        d = loc - self.pos_
        far = abs(d.x()) + abs(d.y()) > 0.5
        changed = far or hover != self.hover
        if far:
            self.pos_ = self.pos_ + d * 0.28
        self.hover = hover
        if changed:
            self.update(before + self._lit_region())
        return changed

    def _outline(self) -> QPainterPath:
        r = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
        rad = min(self.radius, r.height() / 2, r.width() / 2)
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        return path

    def paint_light(self, p: QPainter, strength: float | None = None) -> None:
        hv = self.hover if strength is None else strength
        if hv <= 0.0:
            return
        p.setRenderHint(QPainter.Antialiasing)
        path, spot = self._outline(), self._spot()

        def light(center: QPointF, radius: float, alpha: float) -> QBrush:
            g = QRadialGradient(center, radius)
            a = min(alpha * hv, 255.0)
            g.setColorAt(0.0, QColor(255, 255, 255, int(a)))
            g.setColorAt(0.45, QColor(255, 255, 255, int(a * 0.36)))
            g.setColorAt(1.0, QColor(255, 255, 255, 0))
            return QBrush(g)

        if self._inside():
            glow, c = light(self.pos_, spot, self.GLOW), self.radius
            zone = QRectF(self.pos_.x() - spot, self.pos_.y() - spot, 2 * spot, 2 * spot) & QRectF(self.rect())
            if zone.left() > c and zone.top() > c and zone.right() < self.width() - c and zone.bottom() < self.height() - c:
                p.fillRect(zone, glow)  # lejos de las esquinas no hace falta recortar la curva
            else:
                p.fillPath(path, glow)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(light(self.pos_, spot * 0.9, self.RIM), 1.4))
        p.drawPath(path)
        p.setPen(QPen(light(self._mirror(), spot * 0.7, self.REFLEX), 1.2))
        p.drawPath(path)


class _Lens(Lit, QWidget):
    """Brillo de un botón: nace al acercar el cursor, lo sigue y se expande como una onda al presionar.
    Es una capa transparente encima del botón; se crea la primera vez que el cursor pasa por él."""

    GLOW, RIM, REFLEX, NEAR = 62, 235, 110, 0

    def __init__(self, button) -> None:
        super().__init__(button)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.wave = 0.0
        self.down = False
        self.resize(button.size())
        self.init_light(_radius(button))
        self.show()

    def _spot(self) -> float:
        return max(38.0, min(self.width(), 150) * 0.62)

    def step(self, global_pos, moved: bool, active: bool) -> bool:
        b = self.parentWidget()
        if self.size() != b.size():
            self.resize(b.size())
        down = b.isDown()
        if down and not self.down:
            self.wave = 1.0
        self.down = down
        changed = super().step(global_pos, moved, active and b.isEnabled())
        if self.wave > 0.0:
            self.wave = max(0.0, self.wave - 0.045)
            self.update()
            changed = True
        return changed

    def _outline(self) -> QPainterPath:
        # El botón de transición son dos mitades pegadas: cada una solo es redonda por fuera
        ext = {"takeMain": (0, 14), "takeMore": (14, 0)}.get(self.parentWidget().objectName(), (0, 0))
        r = QRectF(0.75 - ext[0], 0.75, self.width() - 1.5 + ext[0] + ext[1], self.height() - 1.5)
        rad = min(self.radius, r.height() / 2, r.width() / 2)
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        return path

    def paintEvent(self, _e) -> None:
        if self.hover <= 0.0 and self.wave <= 0.0:
            return
        b = self.parentWidget()
        silver = b.isChecked() or b.objectName() in ("primary", "takeMain", "takeMore")
        p = QPainter(self)
        if not silver:  # sobre plata la luz blanca taparía el texto: ahí responde el propio botón, que se aclara
            self.paint_light(p)
        if self.wave > 0.0:
            p.setRenderHint(QPainter.Antialiasing)
            grow = (1.0 - self.wave) * max(self.width(), 60) + 8.0
            g = QRadialGradient(self.pos_, grow)
            a, v = int((60 if silver else 110) * self.wave), 0 if silver else 255  # en plata, la onda es una sombra
            g.setColorAt(0.0, QColor(v, v, v, a // 3))
            g.setColorAt(0.75, QColor(v, v, v, a))
            g.setColorAt(1.0, QColor(v, v, v, 0))
            p.fillPath(self._outline(), g)


def _radius(button) -> float:
    h = button.height()
    return {"round": h / 2, "rec": h / 2, "stream": h / 2, "live": 9.0, "gear": 8.0, "takeMain": 11.0,
            "takeMore": 11.0}.get(button.objectName(), 10.0)


_lights = False  # los botones solo tienen brillo en el diseño nuevo


def set_live(on: bool) -> None:
    """Avisa que se está grabando o transmitiendo, para gastar menos en la luz."""
    _Hub.live = on


def enable_lights() -> None:
    global _lights
    _lights = True


def _light_button(w) -> None:
    """Pone el brillo al botón que está bajo el cursor, si aún no lo tiene."""
    if not _lights or type(w) is QWidget or not isinstance(w, (QPushButton, QToolButton)):
        return
    if w.objectName() in ("segment", "winButton") or getattr(w, "_lens", None) is not None:
        return
    w._lens = _Lens(w)


class GlassFrame(Lit, QFrame):
    """Panel de vidrio: relleno translúcido, filo fino, reflejo arriba y luz que sigue al cursor."""

    def __init__(self, parent=None, *, radius: float = RADIUS, light: bool = True, edge: str = "", alpha: int = 110) -> None:
        super().__init__(parent)
        self.setObjectName("glass")
        self.radius, self.light, self.edge, self.alpha = radius, light, edge, alpha  # edge: lado con línea ("left", "right", "bottom") o "" = marco completo
        self.hover, self.pos_ = 0.0, QPointF(0, 0)
        self.tint: QColor | None = None
        self._rest: tuple = (None, None)  # (medidas, foto del vidrio en reposo)
        if light:
            self.init_light(radius)

    def setKind(self, kind: str) -> None:
        self.tint = _TINT.get(kind)
        self.update()

    # -- pintura -------------------------------------------------------------
    def _paint_rest(self, p: QPainter) -> None:
        """Vidrio en reposo: cuerpo translúcido, luz que entra por arriba, rebote abajo y filo que brilla en diagonal."""
        path = self._outline()
        w, h = float(self.width()), float(self.height())
        p.fillPath(path, QColor(18, 18, 20, self.alpha))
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
            rim.setColorAt(0.0, QColor(255, 255, 255, 92))
            rim.setColorAt(0.35, QColor(255, 255, 255, 34))
            rim.setColorAt(0.7, QColor(255, 255, 255, 22))
            rim.setColorAt(1.0, QColor(255, 255, 255, 52))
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
        self.paint_light(p)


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
        self._from = self._to = (0.0, 0.0)  # bordes (izquierdo, derecho) de la gota al salir y al llegar
        self._squeeze = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(460)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._flow)

    def _edges_of(self, i: int) -> tuple[float, float]:
        g = self.buttons[i].geometry()
        return float(g.x()), float(g.x() + g.width())

    def setCurrent(self, i: int) -> None:
        self.buttons[i].setChecked(True)
        if i == self.cur:
            return
        self.cur = i
        self._anim.stop()
        self._from, self._to = (self._x, self._x + self._w), self._edges_of(i)  # sale de donde esté, aunque vaya a medias
        if self.isVisible():
            self._anim.start()
        else:
            self._flow(1.0)

    def _flow(self, t: float) -> None:
        """El borde de adelante llega primero y el de atrás lo alcanza: la gota se estira y se recoge."""
        lead, trail = 1 - (1 - min(t * 1.5, 1.0)) ** 3, 1 - (1 - t) ** 3 if t >= 1 else t * t * (3 - 2 * t)
        right = self._to[0] >= self._from[0]
        kl, kr = (trail, lead) if right else (lead, trail)
        a = self._from[0] + (self._to[0] - self._from[0]) * kl
        b = self._from[1] + (self._to[1] - self._from[1]) * kr
        self._x, self._w, self._squeeze = a, b - a, 3.0 * max(lead - trail, 0.0)
        self.update()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.layout().activate()
        self._anim.stop()
        self._from = self._to = self._edges_of(self.cur)
        self._flow(1.0)

    def paintEvent(self, ev) -> None:
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self._squeeze
        r = QRectF(self._x + 0.5, self.PAD + 0.5 + s, self._w - 1, self.H - 2 * self.PAD - 1 - 2 * s)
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
