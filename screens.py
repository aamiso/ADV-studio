"""Pantallas separadas y una animación de deslizar entre ellas.

Se cambia con el selector de la barra superior (o, con `tabs=True`, con pestañas en los bordes):
la pantalla actual sale hacia un lado y la nueva entra desde el otro."""

from __future__ import annotations

import time

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRect, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (QAbstractButton, QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QProgressBar, QScrollArea,
                               QPushButton, QSizePolicy, QSlider, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import glass
import volume
from xair_dialog import Fader
from audio import BUS_NAMES, FLOOR_DB
from core import audiofx
from widgets import LitFrame, MasterStrip, NativeVideo

SLIDE_MS = 520
TAB_W, TAB_H = 22, 132


class ScaleMeter(QWidget):
    """Medidor vertical con escala en dB, línea de pico que se queda un momento y luz roja si se saturó."""

    MARKS = (0, -6, -12, -20, -40, -60)
    HOLD_S, CLIP_S, FALL_DB = 1.5, 3.0, 3.0
    CLIP_BOX = 12

    def __init__(self, parent=None, labels: bool = True) -> None:
        super().__init__(parent)
        self.labels = labels
        self.db, self.peak, self.peak_t, self.clip_until = -100.0, -100.0, 0.0, 0.0
        self.setFixedWidth(36 if labels else 14)
        self.setMinimumHeight(120)
        self.setToolTip("Clic para apagar la luz roja")

    def set_db(self, db: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        before = (round(self.db), round(self.peak), self.clipping(now))
        self.db = max(db, self.db - self.FALL_DB) if db < self.db else db  # baja despacio, como las demás barras
        if db >= self.peak:
            self.peak, self.peak_t = db, now
        elif now - self.peak_t > self.HOLD_S:
            self.peak = max(db, self.peak - self.FALL_DB)
        if db >= -0.5:
            self.clip_until = now + self.CLIP_S
        if before != (round(self.db), round(self.peak), self.clipping(now)):
            self.update()

    def clipping(self, now: float | None = None) -> bool:
        return (time.monotonic() if now is None else now) < self.clip_until

    def mousePressEvent(self, ev) -> None:
        self.clip_until = 0.0
        self.update()

    def _y(self, db: float, top: float, h: float) -> float:
        return top + h * (1.0 - min(max((db + 60.0) / 60.0, 0.0), 1.0))

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top, h = self.CLIP_BOX + 4.0, self.height() - self.CLIP_BOX - 8.0
        bar = QRectF(self.width() - 12, top, 10, h)  # delgado, como en la app X Air
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 77, 94) if self.clipping() else QColor(255, 255, 255, 30))
        p.drawRoundedRect(QRectF(bar.x(), 0, bar.width(), self.CLIP_BOX), 2, 2)  # luz de saturación
        n = 30
        sh = h / n
        for i in range(n):
            db = -60.0 + (i + 1) * 60.0 / n
            lit = self.db >= db - 1.0
            col = (QColor("#35d07f") if db <= -12 else QColor("#ffc233") if db <= -3 else QColor("#ff4d5e")) if lit else QColor(255, 255, 255, 22)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(bar.x(), bar.bottom() - (i + 1) * sh + 1, bar.width(), sh - 1), 1.5, 1.5)
        if self.peak > -60:
            y = self._y(self.peak, top, h)
            p.setPen(QPen(QColor(255, 255, 255, 230), 2))
            p.drawLine(int(bar.x()), int(y), int(bar.right()), int(y))
        f = QFont(self.font())
        f.setPixelSize(9)
        p.setFont(f)
        p.setPen(QColor(200, 204, 214, 190))
        for m in self.MARKS if self.labels else ():
            y = self._y(m, top, h)
            p.drawLine(int(bar.x()) - 4, int(y), int(bar.x()) - 1, int(y))
            p.drawText(QRectF(0, y - 6, bar.x() - 6, 12), Qt.AlignRight | Qt.AlignVCenter, str(m))


class EdgeTab(QAbstractButton):
    """Pestaña pegada al borde: una flecha hacia el lado al que lleva y el nombre de la pantalla, en vertical."""

    def __init__(self, side: str, parent=None) -> None:
        super().__init__(parent)
        self.side, self.name = side, ""
        self.setFixedSize(TAB_W, TAB_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def set_name(self, name: str) -> None:
        self.name = name
        self.setToolTip(name)
        self.update()

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hot = self.underMouse()
        w, h, r = float(self.width()), float(self.height()), 12.0
        if self.side == "right":  # se dibuja la solapa izquierda y para la derecha se refleja
            p.translate(w, 0)
            p.scale(-1, 1)
        shape = QPainterPath(QPointF(0, 0))  # pegada al borde, redonda solo hacia el centro
        shape.lineTo(w - r, 0)
        shape.quadTo(w, 0, w, r)
        shape.lineTo(w, h - r)
        shape.quadTo(w, h, w - r, h)
        shape.lineTo(0, h)
        p.setPen(QPen(QColor(255, 255, 255, 110 if hot else 60), 1))
        p.setBrush(QColor("#3a3a44" if hot else "#26262d"))  # sólida: lo de atrás no se transparenta
        p.drawPath(shape)
        p.resetTransform()
        d = 1 if self.side == "right" else -1  # la flecha apunta hacia donde se va a deslizar
        cx = w / 2
        ink = QColor(255, 255, 255, 255 if hot else 200)
        p.setPen(QPen(ink, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(cx - 2.5 * d, 12), QPointF(cx + 2.5 * d, 18), QPointF(cx - 2.5 * d, 24)])
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        p.translate(cx, (h + 26) / 2)
        p.rotate(90 if self.side == "right" else -90)
        p.drawText(QRectF(-(h - 34) / 2, -w / 2, h - 34, w), Qt.AlignCenter, self.name.upper())


class _Slide(QWidget):
    """La animación: pinta dos fotos ya hechas sobre el fondo quieto. Una sale y se apaga mientras la otra entra y se enciende."""

    GAP = 48  # aire entre las dos pantallas

    def __init__(self, parent: QWidget, old: QPixmap, new: QPixmap, d: int) -> None:
        super().__init__(parent)
        self.old, self.new, self.d, self.x = old, new, d, 0.0
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.bg = _background(parent)
        self.setGeometry(0, 0, parent.width(), parent.height())

    def move_to(self, t: float) -> None:
        self.x = t
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.drawPixmap(0, 0, self.bg)  # el fondo queda quieto
        span = self.width() + self.GAP
        shift = self.x * span * self.d
        p.setRenderHint(QPainter.SmoothPixmapTransform)  # posiciones con decimales: el final del recorrido no va a saltos
        for pm, x, glow in ((self.old, -shift, 1.0 - self.x), (self.new, self.d * span - shift, self.x)):
            if abs(x) < self.width() and glow > 0.0:
                p.setOpacity(min(0.15 + glow, 1.0))
                p.drawPixmap(QPointF(self.inset + x, 0), pm)

    inset = 0


def _curve() -> QEasingCurve:
    """Arranca rápido y frena largo y suave, como las pantallas de un teléfono."""
    c = QEasingCurve(QEasingCurve.BezierSpline)
    c.addCubicBezierSegment(QPointF(0.26, 0.9), QPointF(0.32, 1.0), QPointF(1.0, 1.0))
    return c


class SlideStack(QWidget):
    """Varias pantallas en fila. Solo se ve una; cambiar de pantalla las desliza como una página."""

    changed = Signal(int)
    settled = Signal(int)  # terminó de deslizar

    def __init__(self, parent=None, inset: int = 0, tabs: bool = True) -> None:
        super().__init__(parent)
        self.tabs = tabs  # False: sin pestañas en los bordes, las pantallas se cambian desde fuera
        self.inset = inset  # las pantallas dejan este margen a los lados; las solapas van hasta el borde
        self.setMouseTracking(True)  # para que el borde siga sirviendo para cambiar el tamaño de la ventana
        self.pages: list[QWidget] = []
        self.names: list[str] = []
        self.cur = 0
        self._group: QVariantAnimation | None = None
        self.left, self.right = EdgeTab("left", self), EdgeTab("right", self)
        self.left.clicked.connect(lambda: self.go(self.cur - 1))
        self.right.clicked.connect(lambda: self.go(self.cur + 1))
        self._tabs()

    def add_page(self, name: str, page: QWidget) -> None:
        page.setParent(self)
        self.pages.append(page)
        self.names.append(name)
        page.setVisible(len(self.pages) == 1)
        page.setGeometry(self._page_rect())
        self._tabs()

    def _page_rect(self) -> QRect:
        return QRect(self.inset, 0, self.width() - 2 * self.inset, self.height())

    @property
    def sliding(self) -> bool:
        return self._group is not None

    def _tabs(self) -> None:
        for tab, i in ((self.left, self.cur - 1), (self.right, self.cur + 1)):
            ok = 0 <= i < len(self.pages)
            tab.setVisible(ok and self.tabs)
            if ok:
                tab.set_name(self.names[i])
            tab.raise_()
        self._place_tabs()

    def _place_tabs(self) -> None:
        y = (self.height() - TAB_H) // 2
        self.left.move(0, y)
        self.right.move(self.width() - TAB_W, y)

    def resizeEvent(self, ev) -> None:
        if not self.sliding:
            for i, p in enumerate(self.pages):
                p.setGeometry(self._page_rect())
        self._place_tabs()

    def go(self, i: int, animate: bool = True) -> None:
        if self.sliding or i == self.cur or not 0 <= i < len(self.pages):
            return
        old, new = self.pages[self.cur], self.pages[i]
        d = 1 if i > self.cur else -1
        self.cur = i
        new.setGeometry(self._page_rect())
        self.changed.emit(i)  # antes de deslizar: la pantalla entra ya armada, no se llena al llegar
        slide: list[_Slide] = []

        def done() -> None:
            old.hide()
            new.setGeometry(self._page_rect())
            new.show()
            for s in slide:
                s.hide()
                s.deleteLater()
            self._group = None
            self._tabs()
            self.settled.emit(i)

        if not animate:
            done()
            return
        # Se deslizan dos fotos, no las pantallas: mover los widgets reales (y las ventanas de video) va a tirones.
        view = _Slide(self, _snapshot(old), _snapshot(new), d)
        view.inset = self.inset
        slide.append(view)
        view.show()
        old.hide()
        new.hide()
        a = QVariantAnimation(self)
        a.setDuration(SLIDE_MS)
        a.setEasingCurve(_curve())
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.valueChanged.connect(view.move_to)
        a.finished.connect(done)
        self._group = a
        self._tabs()
        a.start()


def _background(stack: QWidget) -> QPixmap:
    """El fondo de la ventana que queda detrás de las pantallas, pintado una sola vez."""
    ratio = stack.devicePixelRatioF()
    pm = QPixmap(stack.size() * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(QColor("#0c0c10"))
    back = stack.parentWidget()
    while back is not None and not isinstance(back, glass.Backdrop):
        back = back.parentWidget()
    if back is not None:
        back.render(pm, QPoint(), QRegion(QRect(stack.mapTo(back, QPoint()), stack.size())), QWidget.RenderFlag(0))
    return pm


def _snapshot(page: QWidget) -> QPixmap:
    """La pantalla dibujada sobre transparente, para que el fondo de la ventana se siga viendo al deslizar."""
    ratio = page.devicePixelRatioF()
    pm = QPixmap(page.size() * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    page.render(pm, QPoint(), QRegion(), QWidget.DrawChildren)
    _paint_videos(page, pm)
    return pm


def _paint_videos(page: QWidget, pm: QPixmap) -> None:
    """El video lo dibuja libobs y Qt no lo ve: en la foto saldría negro. Se toma de la pantalla y se recuerda para el regreso."""
    if QGuiApplication.platformName() != "windows":
        return
    p = QPainter(pm)
    for v in page.findChildren(NativeVideo):
        r = v.visibleRegion().boundingRect()
        if v.isVisible() and not r.isEmpty():
            scr, at = v.screen(), v.mapToGlobal(r.topLeft())
            o = scr.geometry().topLeft()
            still = scr.grabWindow(0, at.x() - o.x(), at.y() - o.y(), r.width(), r.height())
            v.still = None if still.isNull() else (QRect(v.mapTo(page, r.topLeft()), r.size()), still)
        if v.still is not None:
            p.drawPixmap(v.still[0], v.still[1])
    p.end()


def _marks() -> list[tuple[float, str]]:
    return [(volume.vol_to_pos(10 ** (d / 20)), str(d)) for d in (0, -5, -10, -20, -30, -50)]


def vol_db(v: float) -> str:
    """Volumen lineal (0 a 1) como texto en dB."""
    import math

    return "−∞ dB" if v <= 0.001 else f"{20 * math.log10(v):+.1f} dB".replace("-", "−")


SILENT_S = 30.0  # un canal abierto y sin sonido por tanto tiempo se marca


def _small_btn(text: str, tip: str, checkable: bool = True, name: str = "") -> QToolButton:
    b = QToolButton()
    b.setObjectName(name)  # antes del estilo: Qt elige las reglas al ponerlo
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    b.setText(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.NoFocus)
    b.setStyleSheet("QToolButton { padding: 5px 0; font-size: 12px; min-width: 26px; }")
    return b


class ChannelStrip(LitFrame):
    """Canal grande de la pantalla de Audio: volumen en dB, medidor con picos, Mute/Solo/Mono, mezclas y efectos."""

    menu_requested = Signal(object, QPoint)

    def __init__(self, inp, win) -> None:
        super().__init__()
        self.inp, self.win = inp, win
        e = win.engine
        self.setObjectName("strip")
        self.setMinimumWidth(132)
        self.setMaximumWidth(240)
        self._quiet_since: float | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        self.title = QLabel(inp.name)
        self.title.setStyleSheet("font-size: 17px; font-weight: 700;")
        self.title.setToolTip(inp.name)
        self.title.setWordWrap(True)  # los nombres largos pasan a la segunda línea en vez de cortarse
        self.title.setMinimumHeight(46)  # dos líneas, para que todos los canales queden alineados
        self.title.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.title.setMinimumWidth(10)
        lay.addWidget(self.title)
        mid = QHBoxLayout()
        mid.setSpacing(4)
        self.slider = Fader(_marks())
        self.slider.setRange(0, 100)
        self.slider.setValue(volume.vol_to_slider(inp.vol))
        self.slider.setMinimumHeight(200)
        self.slider.setToolTip("Volumen")
        self.meter = ScaleMeter(labels=False)  # la escala ya la trae el fader
        mid.addWidget(self.slider, 1, Qt.AlignHCenter)
        mid.addWidget(self.meter)
        lay.addLayout(mid, 1)
        self.db = QLabel(vol_db(inp.vol))
        self.db.setAlignment(Qt.AlignCenter)
        self.db.setObjectName("sub")
        lay.addWidget(self.db)
        self.mute = _small_btn("Mute", "Silencia este canal en todas las mezclas", name="mute")
        self.mute.setChecked(bool(inp.source.muted))
        self.solo = _small_btn("Solo", "Oír solo este canal por tus audífonos. No cambia lo que se graba ni se transmite.", name="solo")
        self.solo.setChecked(bool(inp.solo))
        self.mono = _small_btn("Mono", "Mezcla izquierdo y derecho: suena igual en los dos oídos")
        self.mono.setChecked(bool(inp.mono))
        row = QHBoxLayout()
        row.setSpacing(2)
        for b in (self.mute, self.solo, self.mono):
            row.addWidget(b)
        lay.addLayout(row)
        mask = inp.buses if inp.buses is not None else e.get_buses(inp)
        self.buses: list[QToolButton] = []
        brow = QHBoxLayout()
        brow.setSpacing(2)
        for i, name in enumerate(BUS_NAMES):
            b = _small_btn(name, "Manda este canal a la mezcla " + ("Master (lo que se transmite y graba)" if i == 0 else name))
            b.setChecked(bool(mask & (1 << i)))
            b.toggled.connect(lambda on, i=i: e.set_route(inp, i, on))
            self.buses.append(b)
            brow.addWidget(b)
        lay.addLayout(brow)
        self.fx = QToolButton()
        self.fx.setText("Efectos")
        self.fx.setPopupMode(QToolButton.InstantPopup)
        self.fx.setFocusPolicy(Qt.NoFocus)
        self.fx.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.fx.setStyleSheet("QToolButton { padding: 3px 4px; font-size: 11px; }")
        self.fx_menu = QMenu(self)
        self.fx_menu.aboutToShow.connect(self._build_fx_menu)
        self.fx.setMenu(self.fx_menu)
        lay.addWidget(self.fx)

        self.slider.valueChanged.connect(self._on_volume)
        self.mute.toggled.connect(lambda on: e.set_muted(inp, on))
        self.solo.toggled.connect(lambda on: e.set_solo(inp, on))
        self.mono.toggled.connect(lambda on: e.set_mono(inp, on))
        self._count_fx()

    def _on_volume(self, value: int) -> None:
        v = volume.slider_to_vol(value)
        self.win.engine.set_input_volume(self.inp, v)
        self.db.setText(vol_db(v))

    def set_name(self, name: str) -> None:
        self.title.setText(name)
        self.title.setToolTip(name)

    def sync_from_engine(self) -> None:
        """Pone los controles como está el canal (después de aplicar un preajuste), sin volver a mandar órdenes."""
        inp, e = self.inp, self.win.engine
        mask = inp.buses if inp.buses is not None else e.get_buses(inp)
        for b, on in [(self.mono, inp.mono), (self.solo, inp.solo)] + [(x, bool(mask & (1 << i))) for i, x in enumerate(self.buses)]:
            b.blockSignals(True)
            b.setChecked(bool(on))
            b.blockSignals(False)

    # ------------------------------------------------------------------ efectos
    def _count_fx(self) -> None:
        try:
            n = sum(audiofx.is_on(self.inp.source, k) for k in audiofx.available() if k not in ("delay", "eq"))
            n += audiofx.get_delay(self.inp.source) > 0
            n += any(audiofx.get_eq(self.inp.source).values())
            n += audiofx.get_duck(self.inp.source) is not None
        except Exception:  # noqa: BLE001  (sin libobs real no se puede leer)
            n = 0
        self.fx.setText(f"Efectos ({n})" if n else "Efectos")

    def _build_fx_menu(self) -> None:
        m, src = self.fx_menu, self.inp.source
        m.clear()
        ok = audiofx.available()
        for key, (label, _k, _d) in audiofx.FX.items():
            if key in ("delay", "eq"):
                continue
            a = m.addAction(label)
            a.setCheckable(True)
            if key not in ok:
                a.setEnabled(False)
                a.setToolTip("Tu libobs no trae este filtro")
                continue
            a.setChecked(audiofx.is_on(src, key))
            a.toggled.connect(lambda on, k=key: self._fx(k, on))
        m.addSeparator()
        m.addAction("Ecualizador…", self._eq).setEnabled("eq" in ok)
        m.addAction(f"Retraso de audio: {audiofx.get_delay(src)} ms…", self._delay).setEnabled("delay" in ok)
        duck = m.addMenu("Bajar cuando hable…")
        duck.setEnabled("compressor" in ok)
        cur = audiofx.get_duck(src) if "compressor" in ok else None
        none = duck.addAction("Ninguno")
        none.setCheckable(True)
        none.setChecked(cur is None)
        none.triggered.connect(lambda *_: self._duck(None))
        for uid, other in self.win.strips.items():
            if other.inp is not self.inp:
                a = duck.addAction(other.inp.name)
                a.setCheckable(True)
                a.setChecked(cur == other.inp.name)
                a.triggered.connect(lambda _c=False, n=other.inp.name: self._duck(n))
        m.addSeparator()
        m.addAction("Ajustes de filtros…", lambda: self.win.open_filters(self.inp))

    def _fx(self, key: str, on: bool) -> None:
        try:
            audiofx.set_on(self.inp.source, key, on)
        except Exception as ex:  # noqa: BLE001
            self.win.flash(f"No se pudo cambiar el efecto: {ex}")
        self._count_fx()
        self.win.save()

    def _delay(self) -> None:
        cur = audiofx.get_delay(self.inp.source)
        ms, ok = QInputDialog.getInt(self.win, "Retraso de audio", "Milisegundos (0 = sin retraso):", cur, 0, 5000, 10)
        if ok:
            try:
                audiofx.set_delay(self.inp.source, ms)
            except Exception as ex:  # noqa: BLE001
                self.win.flash(f"No se pudo poner el retraso: {ex}")
            self._count_fx()
            self.win.save()

    def _eq(self) -> None:
        d = QDialog(self.win)
        d.setWindowTitle(f"Ecualizador: {self.inp.name}")
        lay = QVBoxLayout(d)
        cur = audiofx.get_eq(self.inp.source)
        sl: list[QSlider] = []
        for band, name in zip(audiofx.EQ_BANDS, ("Graves", "Medios", "Agudos")):
            row = QHBoxLayout()
            lbl = QLabel()
            s = QSlider(Qt.Horizontal)
            s.setRange(-20, 20)
            s.setValue(round(cur[band]))
            s.valueChanged.connect(lambda v, l=lbl, n=name: l.setText(f"{n}: {v:+d} dB"))
            s.valueChanged.connect(lambda _v: self._apply_eq(sl))
            lbl.setText(f"{name}: {s.value():+d} dB")
            lbl.setMinimumWidth(110)
            row.addWidget(lbl)
            row.addWidget(s, 1)
            lay.addLayout(row)
            sl.append(s)
        reset = QPushButton("Restablecer")
        reset.clicked.connect(lambda: [x.setValue(0) for x in sl])
        lay.addWidget(reset)
        d.setMinimumWidth(360)
        d.exec()
        self.win.save()

    def _apply_eq(self, sl) -> None:
        try:
            audiofx.set_eq(self.inp.source, *(x.value() for x in sl))
        except Exception as ex:  # noqa: BLE001
            self.win.flash(f"No se pudo ecualizar: {ex}")
        self._count_fx()

    def _duck(self, trigger: str | None) -> None:
        try:
            audiofx.set_duck(self.inp.source, trigger)
        except Exception as ex:  # noqa: BLE001
            self.win.flash(f"No se pudo activar: {ex}")
        self._count_fx()
        self.win.save()

    # ------------------------------------------------------------------ cada tick
    def update_level(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.meter.set_db(self.inp.level_db, now)
        quiet = self.inp.level_db <= FLOOR_DB + 1 and not self.mute.isChecked() and self.slider.value() > 0
        if not quiet:
            self._quiet_since = None
        elif self._quiet_since is None:
            self._quiet_since = now
        silent = self._quiet_since is not None and now - self._quiet_since >= SILENT_S
        if silent != bool(self.property("silent")):
            self.setProperty("silent", silent)
            self.title.setStyleSheet("font-size: 17px; font-weight: 700;" + (" color: #ffb340;" if silent else ""))
            self.title.setToolTip(self.inp.name + (f"\nSin señal hace más de {int(SILENT_S)} s" if silent else ""))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.RightButton:
            self.menu_requested.emit(self.inp, event.globalPosition().toPoint())


class AudioScreen(QWidget):
    """Pantalla solo de audio: canales grandes, master con mezclas A y B, preajustes y la detección de voz.
    Mueve los mismos volúmenes que la pantalla principal."""

    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
        self.big: dict[int, ChannelStrip] = {}
        self._muted_before: dict[int, bool] | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(11, 4, 11, 11)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(win._label("Audio", "title"))
        head.addWidget(win._label("Canales, master y detección de voz", "sub"))
        head.addStretch(1)
        self.mute_all = win._nav("Silenciar todo", lambda *_: None, "volume")
        self.mute_all.setCheckable(True)
        self.mute_all.toggled.connect(self._mute_all)
        self.presets_btn = win._nav("Preajustes", lambda *_: None, "sliders")
        self.presets_menu = QMenu(self)
        self.presets_menu.aboutToShow.connect(self._build_presets_menu)
        self.presets_btn.setMenu(self.presets_menu)
        self.chan_btn = win._nav("Canales", lambda *_: None, "eye")
        self.chan_menu = QMenu(self)
        self.chan_menu.aboutToShow.connect(self._build_channels_menu)
        self.chan_btn.setMenu(self.chan_menu)
        self.mode_adv = _small_btn("Mezclador ADV", "Los canales de esta app", checkable=True)
        self.mode_xair = _small_btn("Consola X Air", "Controlar la consola Behringer X Air por la red")
        for i, m in enumerate((self.mode_adv, self.mode_xair)):
            m.setAutoExclusive(True)
            m.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            m.setStyleSheet("QToolButton { padding: 5px 12px; font-size: 12px; }")
            m.clicked.connect(lambda _c=False, i=i: self._set_mode(i))
        self.mode_adv.setChecked(True)
        head.insertWidget(2, self.mode_adv)
        head.insertWidget(3, self.mode_xair)
        for b in (self.mute_all, self.presets_btn, self.chan_btn):
            head.addWidget(b)
        lay.addLayout(head)
        self.stack = QStackedWidget()
        page = QWidget()
        body = QHBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        self.stack.addWidget(page)
        from xair_dialog import XAirPanel

        self.xair = XAirPanel(win)
        self.stack.addWidget(self.xair)
        lay.addWidget(self.stack, 1)

        chans = glass.GlassFrame()
        cl = QVBoxLayout(chans)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.addWidget(win._label("Canales", "heading"))
        self.empty = win._label("No hay entradas de audio. Agrega un micrófono o el audio de la computadora.", "sub")
        self.empty.setWordWrap(True)
        cl.addWidget(self.empty)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        holder = QWidget()
        self.row = QHBoxLayout(holder)
        self.row.setContentsMargins(0, 4, 0, 4)
        self.row.setSpacing(10)
        self.row.addStretch(0)
        sc.setWidget(holder)
        cl.addWidget(sc, 1)
        body.addWidget(chans, 1)

        # Master: volumen y medidores de las tres mezclas (M = lo que se transmite y graba; A y B, mezclas extra)
        mfr = glass.GlassFrame()
        mfr.setFixedWidth(270)
        ml = QVBoxLayout(mfr)
        ml.setContentsMargins(14, 12, 14, 12)
        ml.addWidget(win._label("Master y mezclas", "heading"))
        mrow = QHBoxLayout()
        mrow.setSpacing(6)
        self.mslider = Fader(_marks())
        self.mslider.setRange(0, 100)
        self.mslider.setMinimumHeight(200)
        self.mslider.setToolTip("Volumen master")
        mrow.addWidget(self.mslider, 1, Qt.AlignHCenter)
        self.bus_meters: list[ScaleMeter] = []
        for name in ("Master", "A", "B"):
            col = QVBoxLayout()
            col.setSpacing(2)
            m = ScaleMeter(labels=False)
            self.bus_meters.append(m)
            col.addWidget(m, 1)
            cap = QLabel(name)
            cap.setAlignment(Qt.AlignCenter)
            cap.setStyleSheet("font-size: 11px;")
            col.addWidget(cap)
            mrow.addLayout(col)
        ml.addLayout(mrow, 1)
        self.mdb = QLabel("")
        self.mdb.setAlignment(Qt.AlignCenter)
        ml.addWidget(self.mdb)
        brow = QHBoxLayout()
        self.listen = _small_btn("Escuchar", "Oír el master por tus audífonos")
        self.buses_btn = _small_btn("Buses…", "Elegir a qué mezclas va cada canal", checkable=False)
        brow.addWidget(self.listen)
        brow.addWidget(self.buses_btn)
        ml.addLayout(brow)
        body.addWidget(mfr)

        # Detección de voz: estado, qué micrófono, iniciar y detener, y lo que está entendiendo ahora
        vfr = glass.GlassFrame()
        vfr.setFixedWidth(300)
        vl = QVBoxLayout(vfr)
        vl.setContentsMargins(14, 12, 14, 12)
        vl.setSpacing(8)
        vl.addWidget(win._label("Detección de voz", "heading"))
        self.vmic = QLabel("")
        self.vmic.setWordWrap(True)
        self.vstatus = QLabel("Detenido")
        self.vstatus.setWordWrap(True)
        self.vlevel = QProgressBar()
        self.vlevel.setRange(0, 100)
        self.vlevel.setTextVisible(False)
        self.vlevel.setFixedHeight(6)
        self.vgo = win._button("Iniciar escucha", lambda *_: win.tools.voice_tab.toggle(), object_name="primary")
        self.vgo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        vl.addWidget(self.vmic)
        vl.addWidget(self.vgo)
        vl.addWidget(self.vstatus)
        vl.addWidget(self.vlevel)
        vl.addWidget(win._label("Reconociendo ahora", "sub"))
        self.vnow = QLabel("")
        self.vnow.setWordWrap(True)
        self.vnow.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.vnow.setMinimumHeight(60)
        vl.addWidget(self.vnow)
        vl.addStretch(1)
        vset = win._button("Ajustes de detección de voz…", lambda *_: win.tools.voice_tab.open_settings(""))
        vset.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        vl.addWidget(vset)
        body.addWidget(vfr)
        self._master_ready = False

    # ------------------------------------------------------------------ canales
    def _hidden(self) -> list[str]:
        return self.win.cfg.setdefault("audio_hidden", [])

    def rebuild(self) -> None:
        """Crea los canales grandes que faltan y quita los que ya no existen. Cada uno sigue a su canal de la principal."""
        w = self.win
        if not w._engine_ok:
            return
        for uid in [u for u in self.big if u not in w.strips]:
            s = self.big.pop(uid)
            self.row.removeWidget(s)
            s.deleteLater()
        for uid, small in w.strips.items():
            if uid in self.big:
                continue
            s = ChannelStrip(small.inp, w)
            s.menu_requested.connect(w.on_tile_menu)
            _link(small, s)
            self.big[uid] = s
            self.row.insertWidget(self.row.count() - 1, s, 1)
        for uid, s in self.big.items():
            s.set_name(w.strips[uid].inp.name)  # por si el input cambió de nombre
            s.setVisible(s.inp.name not in self._hidden())
        self.empty.setVisible(not self.big)
        if not self._master_ready and w.master is not None:
            self._master_ready = True
            _link_slider(w.master, _Alias(self.mslider))
            self.mslider.valueChanged.connect(lambda v: w.engine.set_master_volume(volume.slider_to_vol(v)))
            self.listen.toggled.connect(w.master.listen.setChecked)
            w.master.listen.toggled.connect(self.listen.setChecked)
            self.buses_btn.clicked.connect(w.open_buses)

    def _build_channels_menu(self) -> None:
        m = self.chan_menu
        m.clear()
        for s in self.big.values():
            a = m.addAction(s.inp.name)
            a.setCheckable(True)
            a.setChecked(s.inp.name not in self._hidden())
            a.toggled.connect(lambda on, n=s.inp.name: self._show_channel(n, on))
        if not self.big:
            m.addAction("No hay canales").setEnabled(False)

    def _show_channel(self, name: str, on: bool) -> None:
        hidden = self._hidden()
        if on and name in hidden:
            hidden.remove(name)
        elif not on and name not in hidden:
            hidden.append(name)
        self.rebuild()
        self.win.save()

    # ------------------------------------------------------------------ silenciar todo y preajustes
    def _set_mode(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        for b in (self.mute_all, self.presets_btn, self.chan_btn):
            b.setVisible(i == 0)  # esos tres botones son del mezclador de esta app

    def _mute_all(self, on: bool) -> None:
        strips = self.win.strips
        if on:
            self._muted_before = {u: s.mute.isChecked() for u, s in strips.items()}
            for s in strips.values():
                s.mute.setChecked(True)
        else:  # vuelve cada canal a como estaba antes, no a «todos con sonido»
            for u, s in strips.items():
                s.mute.setChecked((self._muted_before or {}).get(u, False))
            self._muted_before = None

    def _presets(self) -> dict:
        return self.win.cfg.setdefault("audio_presets", {})

    def snapshot(self) -> dict:
        return {s.inp.name: {"vol": s.slider.value(), "muted": s.mute.isChecked(), "mono": bool(s.inp.mono),
                             "buses": self.win.engine.get_buses(s.inp)}
                for s in self.big.values()}

    def apply_preset(self, name: str) -> int:
        """Aplica un preajuste a los canales que existen con ese nombre. Devuelve cuántos cambió."""
        n = 0
        data = self._presets().get(name, {})
        for uid, small in self.win.strips.items():
            d = data.get(small.inp.name)
            if d is None:
                continue
            small.slider.setValue(int(d["vol"]))
            small.mute.setChecked(bool(d["muted"]))
            self.win.engine.set_mono(small.inp, bool(d["mono"]))
            self.win.engine.set_buses(small.inp, int(d["buses"]))
            big = self.big.get(uid)
            if big is not None:
                big.sync_from_engine()
            n += 1
        return n

    def _build_presets_menu(self) -> None:
        m = self.presets_menu
        m.clear()
        for name in sorted(self._presets()):
            m.addAction(name, lambda _c=False, n=name: self._apply(n))
        if self._presets():
            m.addSeparator()
        m.addAction("Guardar los ajustes actuales…", self._save_preset)
        if self._presets():
            rm = m.addMenu("Borrar")
            for name in sorted(self._presets()):
                rm.addAction(name, lambda _c=False, n=name: self._delete_preset(n))

    def _apply(self, name: str) -> None:
        n = self.apply_preset(name)
        self.win.flash(f"Preajuste «{name}»: {n} canal(es) ajustados")
        self.win.save()

    def _save_preset(self) -> None:
        name, ok = QInputDialog.getText(self.win, "Guardar preajuste", "Nombre (por ejemplo: Servicio, Ensayo):")
        name = name.strip()
        if ok and name:
            self._presets()[name] = self.snapshot()
            self.win.save()
            self.win.flash(f"Preajuste «{name}» guardado")

    def _delete_preset(self, name: str) -> None:
        self._presets().pop(name, None)
        self.win.save()

    # ------------------------------------------------------------------ cada tick
    def update_levels(self) -> None:
        """Cada tick mientras esta pantalla se ve: medidores, y lo que dice la detección de voz."""
        w = self.win
        if set(self.big) != set(w.strips) or (not self._master_ready and w.master is not None):
            self.rebuild()
        for s in self.big.values():
            if s.isVisible():
                s.update_level()
        if self._master_ready:
            for i, m in enumerate(self.bus_meters):
                m.set_db(w.engine.bus_level_db(i))
            self.mdb.setText(vol_db(volume.slider_to_vol(self.mslider.value())))
        vt = w.tools.voice_tab
        self.vstatus.setText(vt.status.text())
        self.vlevel.setValue(vt.level.value())
        self.vgo.setText(vt.go.text())
        self.vnow.setText(vt.now.text())
        self.vmic.setText("Micrófono: " + _mic_name(vt))


def _mic_name(vt) -> str:
    try:
        key = vt.c.source_key()
        return next((n for k, n in vt.c.sources() if k == key), "ninguno")
    except Exception:  # se llama en cada tick: un fallo aqui no debe tumbar la interfaz
        return "ninguno"


class _Alias:
    """Para enlazar el volumen master: el otro lado solo necesita un `.slider`."""

    def __init__(self, slider) -> None:
        self.slider = slider


def _link_slider(a, b) -> None:
    """Dos controles de volumen del mismo canal: lo que se mueve en uno se ve en el otro (Qt no repite un valor igual)."""
    a.slider.valueChanged.connect(b.slider.setValue)
    b.slider.valueChanged.connect(a.slider.setValue)
    b.slider.setValue(a.slider.value())


def _link(a, b) -> None:
    _link_slider(a, b)
    for x, y in ((a, b), (b, a)):
        x.mute.toggled.connect(y.mute.setChecked)
        x.solo.toggled.connect(y.solo.setChecked)
    b.mute.setChecked(a.mute.isChecked())
    b.solo.setChecked(a.solo.isChecked())
