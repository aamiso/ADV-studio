"""Superficies de vidrio para el diseño nuevo, pensadas para no gastar CPU ni tocar el video de libobs.

- El desenfoque y la refracción NO se calculan en vivo. El fondo de la ventana es una textura pequeña de pliegues de luz
  que se agranda con suavizado. Cada panel calcula una vez, por tamaño y posición, cómo se ve ese fondo a través de él:
  esmerilado por dentro y doblado en el borde, como en una lente (`_refract`). El video de libobs es una ventana nativa
  de Windows y no se puede desenfocar por detrás; por eso nunca se pone vidrio animado encima de él.
- El vidrio en reposo (relleno, profundidad y filo de luz) se pinta una sola vez por tamaño y se guarda como foto; lo mismo
  el fondo. Los medidores se mueven 10 veces por segundo encima de los paneles y solo copian esa foto.
- La luz que sigue al mouse la mueve un solo temporizador: 60 veces por segundo mientras algo cambia y 20 en reposo, solo
  para mirar dónde está el cursor. Se repinta nada más el trozo iluminado. Quieta, la interfaz no se repinta.
"""

from __future__ import annotations

import math
import weakref

try:
    import numpy as np
except ImportError:  # sin numpy no hay refracción: queda el vidrio translúcido de siempre
    np = None

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QPushButton, QToolButton, QWidget
from shiboken6 import isValid

RADIUS = 20.0
BEVEL, BEND = 20.0, 85.0  # ancho del canto del cristal y cuánto desvía lo que se ve detrás, en píxeles
GLOW_RADIUS = 180.0
REACH = 130.0  # a esta distancia del borde, por fuera, un panel ya empieza a recibir la luz del cursor
_TINT = {"ref": QColor(235, 235, 238), "onair": QColor(255, 69, 58), "live": QColor(235, 235, 238)}


TEX_W, TEX_H = 480, 300


def _folds():
    """Pliegues de luz en grises, como seda negra: (nítido, esmerilado), con valores de 0 a 1. Lo que el vidrio deja ver y dobla."""
    v, u = np.mgrid[0:TEX_H, 0:TEX_W].astype(np.float32)
    u, v = u / TEX_H, v / TEX_H  # misma escala en los dos ejes
    wave = u * 0.95 + v * 0.75 + 0.16 * np.sin(2.6 * u - 2.0 * v + 0.6) + 0.07 * np.sin(5.2 * v + 1.7 * u)
    fold = (0.5 + 0.5 * np.sin(2 * np.pi * 1.55 * wave - 0.7)) ** 3
    fine = (0.5 + 0.5 * np.sin(2 * np.pi * 3.9 * wave + 1.1)) ** 5
    lit = 0.35 + 0.65 * np.clip(1.15 - np.hypot(u - 0.25, v + 0.05) / 1.5, 0, 1)  # la luz viene de arriba a la izquierda
    sharp = 0.028 + (0.20 * fold + 0.06 * fine) * lit
    frost = sharp
    for _ in range(3):
        for axis, k in ((0, 12), (1, 12)):
            pad = [(k, k) if a == axis else (0, 0) for a in (0, 1)]
            c = np.cumsum(np.pad(frost, pad, mode="edge"), axis=axis, dtype=np.float64)
            n = c.shape[axis]
            frost = (np.take(c, range(2 * k, n), axis) - np.take(c, range(0, n - 2 * k), axis)) / (2 * k)
    return sharp.astype(np.float32), frost.astype(np.float32)


_TEX = None


def _textures():
    global _TEX
    if _TEX is None:
        _TEX = _folds()
    return _TEX


def _gray_image(a) -> QImage:
    """Matriz de 0 a 1 como imagen gris apenas fría, opaca."""
    g = np.clip(a * 255.0, 0, 255)
    out = np.empty((*a.shape, 4), np.uint8)
    out[..., 0] = np.minimum(g * 1.03 + 0.5, 255)
    out[..., 1] = out[..., 2] = g
    out[..., 3] = 255
    return QImage(out.data, a.shape[1], a.shape[0], 4 * a.shape[1], QImage.Format_RGB32).copy()


def _sample(tex, x, y):
    """Lectura bilineal de la textura en posiciones con decimales."""
    x, y = np.clip(x, 0, TEX_W - 1.001), np.clip(y, 0, TEX_H - 1.001)
    i, j = x.astype(np.int32), y.astype(np.int32)
    fx, fy = x - i, y - j
    return ((tex[j, i] * (1 - fx) + tex[j, i + 1] * fx) * (1 - fy) + (tex[j + 1, i] * (1 - fx) + tex[j + 1, i + 1] * fx) * fy)


def _refract(w: int, h: int, x0: int, y0: int, hw: int, hh: int, radius: float) -> QImage:
    """Cómo se ve el fondo (una ventana de hw x hh) a través de un cristal de w x h puesto en (x0, y0).
    Se calcula a media resolución: el fondo es suave y los filos se pintan después con líneas."""
    sharp, frost = _textures()
    step = 2.0
    y, x = np.mgrid[0:max(h // 2, 2), 0:max(w // 2, 2)].astype(np.float32)
    x, y = x * step + 1.0, y * step + 1.0
    # distancia al borde y hacia dónde mira el canto, para un rectángulo de esquinas redondas
    r = min(radius, w / 2, h / 2)
    qx, qy = np.abs(x - w / 2) - (w / 2 - r), np.abs(y - h / 2) - (h / 2 - r)
    ox, oy = np.maximum(qx, 0), np.maximum(qy, 0)
    length = np.hypot(ox, oy)
    depth = r - length - np.minimum(np.maximum(qx, qy), 0)
    corner = length > 0.01
    nx = np.where(corner, ox / np.maximum(length, 0.01), (qx > qy)) * np.sign(x - w / 2)
    ny = np.where(corner, oy / np.maximum(length, 0.01), (qx <= qy)) * np.sign(y - h / 2)
    bevel = min(BEVEL, h / 3, w / 3)
    t = np.clip(1.0 - depth / bevel, 0, 1)
    bend = BEND * t * t * t
    kx, ky = TEX_W / max(hw, 1), TEX_H / max(hh, 1)
    sx, sy = (x + x0 - nx * bend) * kx, (y + y0 - ny * bend) * ky
    lens = t * t * (3 - 2 * t)  # en el canto se ve nítido y doblado; hacia adentro, esmerilado
    inside = _sample(frost, sx, sy) * 0.66 + 0.050
    edge = _sample(sharp, sx, sy) * 1.35 + 0.045
    top = 0.030 * np.clip(1 - y / 90.0, 0, 1)
    shade = 0.010 * np.exp(-((depth - bevel) / (bevel * 0.35)) ** 2)  # sombra donde termina el canto: da grosor
    return _gray_image(inside * (1 - lens) + edge * lens + top - shade)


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


_CALM: QImage | None = None


def paint_backdrop(widget, calm: bool = False) -> None:
    """`calm`: los mismos pliegues pero esmerilados, para ventanas donde el texto va directo sobre el fondo."""
    global _BACKDROP, _CALM
    if _BACKDROP is None:
        if np is not None:
            _BACKDROP = _gray_image(_textures()[0])
        else:
            _BACKDROP = QImage(2, 2, QImage.Format_RGB32)
            _BACKDROP.fill(QColor("#121213"))
    if calm and _CALM is None:
        _CALM = _gray_image(_textures()[1] * 0.55 + 0.03) if np is not None else _BACKDROP
    image = _CALM if calm else _BACKDROP
    key, pm = getattr(widget, "_back_photo", (None, None))
    want = (widget.width(), widget.height(), widget.devicePixelRatioF())
    if key != want:
        pm = _photo(widget, lambda p: p.drawImage(widget.rect(), image))
        widget._back_photo = (want, pm)
    QPainter(widget).drawPixmap(0, 0, pm)


class DialogBackdrop(QObject):
    """Filtro de la aplicación: toda ventana de diálogo usa el mismo fondo que la principal."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Paint and isinstance(obj, QDialog):
            paint_backdrop(obj, calm=True)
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
            region += around(self.pos_, spot * 0.84) & full  # más allá la luz ya es imperceptible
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

    def _stroke(self, p: QPainter, brush: QBrush, width: float, zone: QRectF) -> None:
        """El filo por partes: lados rectos como tiras y cada esquina como arco, y solo lo que cae en `zone`.
        Trazar el contorno entero con suavizado costaba más que todo lo demás junto."""
        w, h = self.width(), self.height()
        r = int(min(self.radius, w / 2, h / 2)) + 1
        for side in (QRect(r, 0, w - 2 * r, 1), QRect(r, h - 1, w - 2 * r, 1), QRect(0, r, 1, h - 2 * r), QRect(w - 1, r, 1, h - 2 * r)):
            part = side & zone.toAlignedRect()
            if part.isEmpty():
                continue
            p.fillRect(part, brush)
            p.setOpacity(0.35)  # segunda fila más tenue: la línea no se ve dura
            flat = part.height() == 1 and side.height() == 1
            p.fillRect(part.translated(0, 1 if side.y() == 0 else -1) if flat else part.translated(1 if side.x() == 0 else -1, 0), brush)
            p.setOpacity(1.0)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(brush, width, Qt.SolidLine, Qt.FlatCap))
        d = 2.0 * r - 0.75
        for x, y, a in ((0.75, 0.75, 90), (w - 0.75 - d, 0.75, 0), (0.75, h - 0.75 - d, 180), (w - 0.75 - d, h - 0.75 - d, 270)):
            box = QRectF(x, y, d, d)
            if zone.intersects(QRectF(x + (r if a in (0, 270) else 0), y + (r if a in (180, 270) else 0), r, r)):
                p.drawArc(box, a * 16, 90 * 16)

    def paint_light(self, p: QPainter, strength: float | None = None) -> None:
        hv = self.hover if strength is None else strength
        if hv <= 0.0:
            return
        p.setRenderHint(QPainter.Antialiasing)
        spot = self._spot()

        def light(center: QPointF, radius: float, alpha: float) -> QBrush:
            g = QRadialGradient(center, radius)
            a = min(alpha * hv, 255.0)
            g.setColorAt(0.0, QColor(255, 255, 255, int(a)))
            g.setColorAt(0.45, QColor(255, 255, 255, int(a * 0.36)))
            g.setColorAt(0.84, QColor(255, 255, 255, 0))
            return QBrush(g)

        if self._inside():
            glow, c = light(self.pos_, spot, self.GLOW), self.radius
            reach = spot * 0.84
            zone = QRectF(self.pos_.x() - reach, self.pos_.y() - reach, 2 * reach, 2 * reach) & QRectF(self.rect())
            if zone.left() > c and zone.top() > c and zone.right() < self.width() - c and zone.bottom() < self.height() - c:
                p.fillRect(zone, glow)  # lejos de las esquinas no hace falta recortar la curva
            else:
                p.fillPath(self._outline(), glow)
        for c, size, alpha, width in ((self.pos_, spot * 0.9, self.RIM, 1.4), (self._mirror(), spot * 0.7, self.REFLEX, 1.2)):
            self._stroke(p, light(c, size, alpha), width, QRectF(c.x() - size, c.y() - size, 2 * size, 2 * size))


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

    def _stroke(self, p: QPainter, brush: QBrush, width: float, zone: QRectF) -> None:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(brush, width))
        p.drawPath(self._outline())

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
        self._spin = 0.0  # hacia dónde apunta el brillo del filo, en grados
        self._later = QTimer(self)  # en paneles grandes la refracción se recalcula al terminar de cambiar el tamaño
        self._later.setSingleShot(True)
        self._later.setInterval(90)
        self._later.timeout.connect(self._refresh_rest)
        if light:
            self.init_light(radius)

    def setKind(self, kind: str) -> None:
        self.tint = _TINT.get(kind)
        self.update()

    # -- pintura -------------------------------------------------------------
    def _place(self) -> tuple[int, int, int, int]:
        """Posición dentro de la ventana y tamaño de esa ventana: de ahí sale qué parte del fondo queda detrás."""
        host = self.parentWidget()
        while host is not None and not isinstance(host, Backdrop) and not host.isWindow():
            host = host.parentWidget()
        if host is None:
            return 0, 0, self.width(), self.height()
        at = self.mapTo(host, QPoint(0, 0))
        return at.x(), at.y(), host.width(), host.height()

    def _paint_rest(self, p: QPainter) -> None:
        """Vidrio en reposo: el fondo refractado, una línea de luz pegada al borde y otra, más tenue, donde acaba el canto."""
        path = self._outline()
        w, h = float(self.width()), float(self.height())
        p.save()
        p.setClipPath(path)
        if np is not None:
            p.drawImage(QRectF(0, 0, w, h), _refract(self.width(), self.height(), *self._place(), self.radius))
        else:
            p.fillRect(self.rect(), QColor(40, 40, 43, self.alpha))
        for i in range(3):
            p.setPen(QPen(QColor(255, 255, 255, 13 - 3 * i), 2.0 * (i + 1)))
            p.drawPath(path)
        p.restore()
        p.setBrush(Qt.NoBrush)
        if self.tint is not None:
            p.setPen(QPen(QColor(self.tint.red(), self.tint.green(), self.tint.blue(), 190), 1.2))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        if self.edge:
            line = {"left": (0.5, 0, 0.5, h), "right": (w - 0.5, 0, w - 0.5, h), "bottom": (0, h - 0.5, w, h - 0.5)}[self.edge]
            p.drawLine(QPointF(line[0], line[1]), QPointF(line[2], line[3]))
        else:
            p.drawPath(path)

    def _key(self) -> tuple:
        return (self.width(), self.height(), *self._place(), self.devicePixelRatioF(), self.tint.rgba() if self.tint else 0)

    def _refresh_rest(self) -> None:
        self._rest = (self._key(), _photo(self, self._paint_rest))
        self.update()

    def step(self, global_pos, moved: bool, active: bool) -> bool:
        changed = super().step(global_pos, moved, active)
        if self.tint is not None or self.edge or not active:
            return changed
        loc = self.mapFromGlobal(global_pos)
        goal = math.degrees(math.atan2(self.height() / 2 - loc.y(), loc.x() - self.width() / 2))
        d = (goal - self._spin + 180.0) % 360.0 - 180.0
        if abs(d) < 1.5:
            return changed
        self._spin += d * 0.16
        notice = 5.0 if self.hover > 0.0 else 14.0  # lejos del cursor el giro se nota menos: se repinta menos
        if self._turned is None or abs((self._spin - self._turned + 180.0) % 360.0 - 180.0) > notice:
            self._turned = self._spin  # el filo solo se repinta cuando el giro ya se nota
            self.update(QRegion(self.rect()) - QRegion(self.rect().adjusted(3, 3, -3, -3)))
            return True
        return changed or abs(d) > 3.0

    _turned = None

    def _paint_rim(self, p: QPainter) -> None:
        """Brillo del filo: fuerte en el lado que mira al cursor, su reflejo en el opuesto y casi nada entre los dos."""
        g = QConicalGradient(QPointF(self.width() / 2, self.height() / 2), self._spin)
        for at, a in ((0.0, 205), (0.07, 120), (0.17, 26), (0.38, 14), (0.5, 105), (0.62, 14), (0.83, 26), (0.93, 120), (1.0, 205)):
            g.setColorAt(at, QColor(255, 255, 255, a))
        p.setRenderHint(QPainter.Antialiasing)
        self._stroke(p, QBrush(g), 1.3, QRectF(self.rect()))

    def paintEvent(self, e) -> None:
        key = self._key()
        if self._rest[0] != key:
            big = self.width() * self.height() > 60000
            if self._rest[1] is None or not big:
                self._rest = (key, _photo(self, self._paint_rest))
            else:
                self._later.start()
        p = QPainter(self)
        pm = self._rest[1]
        if self._rest[0][:2] == key[:2]:
            p.drawPixmap(0, 0, pm)
        else:
            p.drawPixmap(self.rect(), pm)  # a medio cambio de tamaño: la foto anterior estirada
        c = int(self.radius) + 2
        rim = not self.rect().adjusted(c, 3, -c, -3).contains(e.rect()) or not self.rect().adjusted(3, c, -3, -c).contains(e.rect())
        if rim and self.tint is None and not self.edge:  # un medidor que se mueve en medio del panel no toca el filo
            self._paint_rim(p)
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
