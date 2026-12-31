"""Panel de la consola Behringer X Air dentro de la pantalla de Audio, con el mismo estilo que el mezclador de la app.

Vista «Principal»: el fader de cada canal hacia el master. Vista «Bus 1..6»: cuánto manda cada canal a ese bus
(las mezclas de monitores) y el volumen del bus. Los cambios hechos en la consola se reflejan aquí al instante."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSlider, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

import glass
from core import xair


def _btn(text: str, tip: str = "", checkable: bool = True) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.NoFocus)
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    b.setStyleSheet("QToolButton { padding: 3px 8px; font-size: 11px; min-width: 26px; }")
    return b


class DbScale(QWidget):
    """Números de dB junto al fader, en las posiciones de la curva de la consola."""
    MARKS = (10, 0, -10, -20, -30, -40, -60)
    PAD = 15  # lo que sobra arriba y abajo en el recorrido del fader (mitad de la perilla)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(22)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setFont(QFont(self.font().family(), 7))
        col = QColor(self.palette().color(self.foregroundRole()))
        col.setAlpha(120)
        p.setPen(col)
        h = self.height() - 2 * self.PAD
        for d in self.MARKS:
            y = self.PAD + (1 - xair.db_to_fader(d)) * h
            p.drawText(QRectF(0, y - 6, self.width() - 2, 12), Qt.AlignRight | Qt.AlignVCenter, str(d) if d <= 0 else f"+{d}")
        p.drawText(QRectF(0, self.height() - 12, self.width() - 2, 12), Qt.AlignRight | Qt.AlignVCenter, "-inf")


# Colores de canal de la consola (0 = sin color, 1..7 = RD GN YE BL MG CY WH; 8..15 = los mismos con el fondo negro)
CH_COLORS = ("", "#ff2d2d", "#18e018", "#ffe600", "#2d5bff", "#ff00ff", "#00e5e5", "#ffffff")


def tile_style(color_idx: int) -> str:
    base, inv = color_idx & 7, color_idx >= 8
    col = CH_COLORS[base]
    if not col:
        return "QToolButton { font-size: 12px; font-weight: 700; padding: 6px 0; }"
    bg, fg = ("#000000", col) if inv else (col, "#000000")
    return (f"QToolButton {{ background: {bg}; color: {fg}; border: 1px solid {col}; border-radius: 4px; "
            "font-size: 12px; font-weight: 700; padding: 6px 0; }")


# Fader como el de la app X Air: ranura delgada, perilla plateada con raya al centro y escala en dB al lado
FADER_QSS = ("QSlider::groove:vertical { background: #08080a; border: 1px solid #3a3a42; width: 6px; border-radius: 3px; } "
             "QSlider::sub-page:vertical, QSlider::add-page:vertical { background: #08080a; border-radius: 3px; } "
             "QSlider::handle:vertical { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:0.2 #c4c6cc, "
             "stop:0.45 #eceef2, stop:0.46 #1b1b1f, stop:0.54 #1b1b1f, stop:0.55 #e4e6ea, stop:0.8 #aeb1b8, stop:1 #82858d); "
             "border: 1px solid #0c0c0e; height: 52px; margin: 0 -14px; border-radius: 4px; }")
FADER_W = 66


class Fader(QSlider):
    """Slider vertical con marcas de dB. `marks` son (posición de 0 a 1, texto)."""

    def __init__(self, marks) -> None:
        super().__init__(Qt.Vertical)
        self.marks = marks
        self.setStyleSheet(FADER_QSS)
        self.setFixedWidth(FADER_W)

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        travel, mid = self.height() - 54.0, self.width() / 2  # 54 = perilla con su borde
        f = QFont(self.font())
        f.setPixelSize(10)
        p.setFont(f)
        for pos, text in self.marks:
            y = round(27 + (1.0 - pos) * travel)
            p.setPen(QColor(255, 255, 255, 80))
            p.drawLine(int(mid) - 13, y, int(mid) - 6, y)
            p.drawLine(int(mid) + 6, y, int(mid) + 13, y)
            p.setPen(QColor(200, 204, 214, 200))
            p.drawText(QRectF(0, y - 7, mid - 17, 14), Qt.AlignRight | Qt.AlignVCenter, text)
        p.end()
        super().paintEvent(ev)  # la ranura y la perilla van encima de las marcas


MUTE_STYLE = ("QToolButton { padding: 8px 0; font-size: 11px; font-weight: 700; } "
              "QToolButton:checked { background: #e53935; color: #ffffff; border-color: #e53935; }")


class _Strip(QFrame):
    """Canal como en la app de Behringer: nombre con su color, SOLO, dB, fader con escala, número y MUTE."""

    def __init__(self, panel: "XAirPanel", n: int = 0) -> None:
        super().__init__()
        self.panel, self.fader, self.mute, self.n, self.color_addr = panel, "", "", n, ""
        self.setObjectName("strip")
        self.setMinimumWidth(70)
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 6, 4, 6)
        v.setSpacing(4)
        self.name = QToolButton()
        self.name.setFocusPolicy(Qt.NoFocus)
        self.name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.name.setToolTip("Tócalo para abrir el ecualizador de este canal" if n else "")
        self.name.setStyleSheet(tile_style(0))
        self.name.clicked.connect(lambda: n and panel.open_eq(n))
        self.solo = _btn("SOLO", "Oírlo solo en los audífonos de la consola. No cambia lo que se transmite." if n else "")
        self.solo.setVisible(bool(n))
        self.solo.toggled.connect(lambda on: self.panel.cl.set(xair.solo_addr(self.n), int(on)))
        self.db = QLabel("")
        self.db.setAlignment(Qt.AlignCenter)
        self.db.setStyleSheet("font-size: 12px; font-weight: 700;")
        self.slider = Fader([(xair.db_to_fader(d), str(d)) for d in (10, 5, 0, -5, -10, -20, -30, -50)])
        self.slider.setRange(0, 1000)
        self.slider.setMinimumHeight(120)
        self.num = QLabel(f"CH {n:02d}" if n else "MAIN")
        self.num.setObjectName("sub")
        self.num.setAlignment(Qt.AlignCenter)
        self.btn = QToolButton()
        self.btn.setText("MUTE")
        self.btn.setCheckable(True)
        self.btn.setFocusPolicy(Qt.NoFocus)
        self.btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn.setStyleSheet(MUTE_STYLE)
        mid = QHBoxLayout()
        mid.setSpacing(2)
        mid.addStretch(1)
        mid.addWidget(DbScale())
        mid.addWidget(self.slider)
        mid.addStretch(1)
        v.addWidget(self.name)
        v.addWidget(self.solo)
        v.addWidget(self.db)
        v.addLayout(mid, 1)
        v.addWidget(self.num)
        v.addWidget(self.btn)
        self.slider.valueChanged.connect(self._moved)
        self.btn.toggled.connect(self._muted)

    def bind(self, fader: str, mute: str, color: str) -> None:
        self.fader, self.mute, self.color_addr = fader, mute, color
        self.refresh()

    def _moved(self, v: int) -> None:
        self.db.setText(xair.db_text(v / 1000))
        if self.fader:
            self.panel.cl.set(self.fader, v / 1000)

    def _muted(self, on: bool) -> None:
        if self.mute:
            self.panel.cl.set(self.mute, 0 if on else 1)  # en la consola «on» = suena

    def refresh(self) -> None:
        st = self.panel.cl.state
        f = st.get(self.fader)
        self.slider.setEnabled(f is not None)
        self.btn.setEnabled(st.get(self.mute) is not None)
        for w in (self.slider, self.btn):
            w.blockSignals(True)
        if f is not None:
            self.slider.setValue(round(float(f) * 1000))
        self.btn.setChecked(st.get(self.mute, 1) == 0)
        for w in (self.slider, self.btn):
            w.blockSignals(False)
        self.db.setText(xair.db_text(float(f)).replace(" dB", "") if f is not None else "")
        c = st.get(self.color_addr)
        self.name.setStyleSheet(tile_style(int(c) if isinstance(c, (int, float)) else 0))


LOW_COLOR = "#e53935"
BAND_COLORS = ("#26d7e8", "#e040fb", "#9be52b", "#ffd23f")


class EqCurve(QWidget):
    """Ecualizador como en la app de Behringer: fondo oscuro con rejilla, cada banda con su color y su área rellena,
    puntos grandes para arrastrar (frecuencia y ganancia) y la rueda del mouse para el Q. La banda 0 es el corte de graves."""

    info = Signal(str)
    L, R, T, B = 40, 12, 10, 24  # márgenes: a la izquierda y abajo van los números

    def __init__(self, panel: "XAirPanel") -> None:
        super().__init__()
        self.panel, self.n, self.drag = panel, 0, -1
        self.setMinimumHeight(200)
        self.setMouseTracking(True)

    def set_channel(self, n: int) -> None:
        self.n = n
        self.update()

    def lowcut(self) -> tuple[float, bool] | None:
        st = self.panel.cl.state
        x = st.get(xair.ch(self.n, "preamp/hpf"))
        return None if x is None else (xair.x_to_lowcut(float(x)), st.get(xair.ch(self.n, "preamp/hpon"), 0) == 1)

    def bands(self) -> list[tuple[int, int, float, float, float]]:
        """(número de banda, tipo, Hz, dB, Q) de las bandas que la consola ya mandó."""
        st, out = self.panel.cl.state, []
        for b in range(1, xair.EQ_BANDS + 1):
            f, g, q, t = (st.get(xair.eq_addr(self.n, b, k)) for k in ("f", "g", "q", "type"))
            if None not in (f, g, q, t):
                out.append((b, int(t), xair.x_to_hz(float(f)), xair.x_to_gain(float(g)), xair.x_to_q(float(q))))
        return out

    def _plot(self) -> QRectF:
        return QRectF(self.L, self.T, self.width() - self.L - self.R, self.height() - self.T - self.B)

    def _pos(self, hz: float, db: float) -> QPointF:
        r = self._plot()
        return QPointF(r.left() + xair.hz_to_x(hz) * r.width(), r.bottom() - xair.gain_to_x(db) * r.height())

    def handles(self) -> list[tuple[int, QPointF, QColor]]:
        out = []
        lc = self.lowcut()
        if lc:
            out.append((0, self._pos(lc[0], 0.0), QColor(LOW_COLOR)))
        for b, t, hz, g, _q in self.bands():
            out.append((b, self._pos(hz, 0.0 if t in (0, 5) else g), QColor(BAND_COLORS[b - 1])))
        return out

    def _hit(self, pt) -> int:
        best, bd = -1, 22.0
        for b, c, _col in self.handles():
            d = math.hypot(c.x() - pt.x(), c.y() - pt.y())
            if d < bd:
                best, bd = b, d
        return best

    def _curve(self, resp: list[float], freqs: list[float]) -> QPainterPath:
        path = QPainterPath()
        for i, (f, d) in enumerate(zip(freqs, resp)):
            pt = self._pos(f, max(-15.0, min(15.0, d)))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        return path

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._plot()
        p.fillRect(self.rect(), QColor("#0b2327"))
        p.fillRect(r, QColor("#0f3a40"))
        # rejilla y números
        p.setFont(QFont(self.font().family(), 8))
        for hz, t in ((20, "20"), (50, "50"), (100, "100"), (200, "200"), (500, "500"), (1000, "1k"), (2000, "2k"),
                      (5000, "5k"), (10000, "10k"), (20000, "20k")):
            x = self._pos(hz, 0).x()
            p.setPen(QPen(QColor(255, 255, 255, 36), 1))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(QColor(255, 255, 255, 150))
            p.drawText(QRectF(x - 20, r.bottom() + 4, 40, 14), Qt.AlignCenter, t)
        for db in range(-15, 16, 5):
            y = self._pos(20, db).y()
            p.setPen(QPen(QColor(255, 255, 255, 110 if db == 0 else 36), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(255, 255, 255, 150))
            p.drawText(QRectF(0, y - 7, self.L - 6, 14), Qt.AlignRight | Qt.AlignVCenter, f"{db:+d}" if db else "0")
        if not self.n:
            p.setPen(QColor(255, 255, 255, 170))
            p.drawText(r, Qt.AlignCenter, "Elige un canal")
            return
        bands, lc = self.bands(), self.lowcut()
        if not bands and lc is None:
            p.setPen(QColor(255, 255, 255, 170))
            p.drawText(r, Qt.AlignCenter, "Esperando los datos del ecualizador...")
            return
        on = self.panel.cl.state.get(xair.ch(self.n, "eq/on"), 1) != 0
        freqs = [20.0 * 1000.0 ** (i / 300) for i in range(301)]
        zero = self._pos(20, 0).y()
        parts = []  # (color, respuesta propia de la banda)
        if lc is not None and lc[1]:
            parts.append((QColor(LOW_COLOR), [xair.band_db(0, lc[0], 0.0, 0.7, f) for f in freqs]))
        if on:
            for b, t, hz, g, q in bands:
                parts.append((QColor(BAND_COLORS[b - 1]), [xair.band_db(t, hz, g, q, f) for f in freqs]))
        for col, resp in parts:  # áreas de color entre cada banda y la línea de 0 dB
            area = self._curve(resp, freqs)
            first, last = self._pos(freqs[0], 0), self._pos(freqs[-1], 0)
            area.lineTo(last.x(), zero)
            area.lineTo(first.x(), zero)
            area.closeSubpath()
            fill = QColor(col)
            fill.setAlpha(95)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawPath(area)
        total = [sum(x) for x in zip(*[rp for _c, rp in parts])] if parts else [0.0] * len(freqs)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#fff7b0" if on else "#8e8e96"), 2.4))
        p.drawPath(self._curve(total, freqs))
        for b, c, col in self.handles():
            live = (b == 0 and lc is not None and lc[1]) or (b and on)
            col = col if live else QColor("#6b7f83")
            big = 15 if b == self.drag else 13
            halo = QColor(col)
            halo.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(c, big + 5, big + 5)
            p.setBrush(col)
            p.setPen(QPen(QColor("#ffffff") if b == self.drag else QColor("#0b2327"), 2))
            p.drawEllipse(c, big, big)
            p.setPen(QColor("#0b2327"))
            p.setFont(QFont(self.font().family(), 9, QFont.Bold))
            p.drawText(QRectF(c.x() - 10, c.y() - 10, 20, 20), Qt.AlignCenter, "LC" if b == 0 else str(b))
        if self.drag >= 0:  # globo con el valor, como en la app
            h = next((x for x in self.handles() if x[0] == self.drag), None)
            txt = self._text(self.drag)
            if h and txt:
                w = 150
                box = QRectF(min(h[1].x() + 20, self.width() - w - 4), max(4, h[1].y() - 44), w, 34)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 215))
                p.drawRoundedRect(box, 4, 4)
                p.setPen(QColor("#ffffff"))
                p.setFont(QFont(self.font().family(), 9))
                p.drawText(box.adjusted(8, 2, -4, -2), Qt.AlignVCenter | Qt.AlignLeft, txt)

    def _band(self, b: int):
        return next((x for x in self.bands() if x[0] == b), None)

    def _text(self, b: int) -> str:
        if b == 0:
            lc = self.lowcut()
            return f"Corte de graves\nFreq: {lc[0]:.0f} Hz" if lc else ""
        x = self._band(b)
        if not x:
            return ""
        _b, t, hz, g, q = x
        f = f"{hz / 1000:.2f} kHz" if hz >= 1000 else f"{hz:.1f} Hz"
        return f"Freq: {f}\n" + ("" if t in (0, 5) else f"Gain: {g:+.1f} dB  ") + f"Q: {q:.1f}"

    def mousePressEvent(self, e) -> None:
        self.drag = self._hit(e.position())
        if self.drag >= 0:
            if self.drag == 0 and self.panel.cl.state.get(xair.ch(self.n, "preamp/hpon"), 0) != 1:
                self.panel.cl.set(xair.ch(self.n, "preamp/hpon"), 1)
                self.panel.sync_eq_buttons()
            self._move(e.position())
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.drag >= 0:
            self._move(e.position())
        else:
            b = self._hit(e.position())
            self.info.emit(self._text(b).replace("\n", "   ") if b >= 0 else "")

    def _move(self, pt) -> None:
        r = self._plot()
        x = max(0.0, min(1.0, (pt.x() - r.left()) / r.width()))
        y = max(0.0, min(1.0, (r.bottom() - pt.y()) / r.height()))
        if self.drag == 0:
            hz = xair.x_to_hz(x)
            self.panel.cl.set(xair.ch(self.n, "preamp/hpf"), xair.lowcut_to_x(hz))
        else:
            self.panel.cl.set(xair.eq_addr(self.n, self.drag, "f"), x)
            if self._band(self.drag)[1] not in (0, 5):  # los cortes no tienen ganancia
                self.panel.cl.set(xair.eq_addr(self.n, self.drag, "g"), y)
        self.info.emit(self._text(self.drag).replace("\n", "   "))
        self.update()

    def mouseReleaseEvent(self, _e) -> None:
        self.drag = -1
        self.update()

    def wheelEvent(self, e) -> None:
        b = self._hit(e.position())
        x = self._band(b) if b > 0 else None
        if not x:
            return
        step = 0.03 if e.angleDelta().y() > 0 else -0.03
        self.panel.cl.set(xair.eq_addr(self.n, b, "q"), max(0.0, min(1.0, xair.q_to_x(x[4]) + step)))
        self.info.emit(self._text(b).replace("\n", "   "))
        self.update()


class XAirPanel(QWidget):
    changed = Signal(str, object)  # llega desde el hilo de red; Qt la entrega en el hilo de la ventana

    def __init__(self, win) -> None:
        super().__init__()
        self.win, self.sel, self.bank = win, 0, 0
        self.cl = xair.XAir(lambda a, v: self.changed.emit(a, v))
        self.changed.connect(self._on_change)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)

        bar = glass.GlassFrame()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(10)
        bl.addWidget(win._label("Consola X Air", "sub"))
        self.ip = QLineEdit(win.cfg.get("xair_ip", ""))
        self.ip.setPlaceholderText("IP de la consola, por ejemplo 192.168.1.50")
        self.ip.setFixedWidth(260)
        self.ip.returnPressed.connect(self._toggle)
        self.go = win._button("Conectar", self._toggle)
        self.status = QLabel("Sin conexión")
        self.status.setObjectName("sub")
        bl.addWidget(self.ip)
        bl.addWidget(self.go)
        bl.addWidget(self.status, 1)
        outer.addWidget(bar)

        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)
        self.pages.addWidget(self._mixer_page())
        self.pages.addWidget(self._eq_page())
        self._rebind()

    # --- mezclador: 8 canales grandes por banco, el master y los botones de la derecha ---
    def _mixer_page(self) -> QWidget:
        page = QWidget()
        body = QHBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        chans = glass.GlassFrame()
        cl = QVBoxLayout(chans)
        cl.setContentsMargins(14, 12, 14, 12)
        self.title = self.win._label("Mezcla principal (LR)", "sub")
        cl.addWidget(self.title)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.strips = [_Strip(self, n) for n in range(1, xair.N_CH + 1)]
        for s in self.strips:
            row.addWidget(s, 1)
        self.master = _Strip(self, 0)
        self.master.setMinimumWidth(90)
        row.addSpacing(10)
        row.addWidget(self.master, 1)
        cl.addLayout(row, 1)
        body.addWidget(chans, 1)

        side = glass.GlassFrame()
        side.setFixedWidth(150)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 12, 10, 12)
        sl.setSpacing(6)
        sl.addWidget(self.win._label("Canales", "sub"))
        self.banks: list[QToolButton] = []
        for i, t in enumerate(("CH 1-8", "CH 9-16")):
            b = _btn(t, "Los canales que se ven en pantalla")
            b.setAutoExclusive(True)
            b.setChecked(i == 0)
            b.setStyleSheet("QToolButton { font-size: 13px; font-weight: 600; }")
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            b.clicked.connect(lambda _c=False, i=i: self._set_bank(i))
            self.banks.append(b)
            sl.addWidget(b, 2)
        sl.addSpacing(8)
        sl.addWidget(self.win._label("Mezcla", "sub"))
        self.views: list[QToolButton] = []
        for i, t in enumerate(["Principal"] + [f"Bus {b}" for b in range(1, xair.N_BUS + 1)]):
            b = _btn(t, "Volumen de cada canal hacia el master" if i == 0 else f"Cuánto manda cada canal al {t}")
            b.setAutoExclusive(True)
            b.setChecked(i == 0)
            b.setStyleSheet("QToolButton { font-size: 13px; font-weight: 600; }")
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            b.clicked.connect(lambda _c=False: self._rebind())
            self.views.append(b)
            sl.addWidget(b, 1)
        body.addWidget(side)
        self._set_bank(0)
        return page

    def _set_bank(self, i: int) -> None:
        self.bank = i
        for n, s in enumerate(self.strips, 1):
            s.setVisible((n - 1) // 8 == i)

    # --- ecualizador de un canal, a pantalla completa ---
    def _eq_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        left = glass.GlassFrame()
        left.setFixedWidth(130)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 12, 10, 12)
        ll.setSpacing(8)
        back = self.win._button("‹ Mezclador", lambda *_: self.pages.setCurrentIndex(0))
        self.eq_on = _btn("ON", "Enciende o apaga el ecualizador de este canal en la consola")
        self.lc_on = _btn("Lowcut", "Corte de graves del canal (filtro pasa altos)")
        self.eq_on.toggled.connect(lambda on: self.sel and self.cl.set(xair.ch(self.sel, "eq/on"), int(on)))
        self.lc_on.toggled.connect(lambda on: self.sel and self.cl.set(xair.ch(self.sel, "preamp/hpon"), int(on)))
        for b in (self.eq_on, self.lc_on):
            b.setStyleSheet("QToolButton { padding: 12px 0; font-size: 13px; font-weight: 700; }")
        reset = _btn("Restablecer", "Pone la ganancia de las 4 bandas en 0 dB", checkable=False)
        reset.clicked.connect(self._eq_reset)
        reset.setStyleSheet("QToolButton { padding: 8px 0; font-size: 11px; }")
        ll.addWidget(back)
        ll.addSpacing(10)
        ll.addWidget(self.eq_on)
        ll.addWidget(self.lc_on)
        ll.addWidget(reset)
        ll.addStretch(1)
        lay.addWidget(left)

        main = glass.GlassFrame()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(14, 10, 14, 12)
        top = QHBoxLayout()
        prev = _btn("‹", "Canal anterior", checkable=False)
        nxt = _btn("›", "Canal siguiente", checkable=False)
        prev.clicked.connect(lambda: self.open_eq(self.sel - 1 if self.sel > 1 else xair.N_CH))
        nxt.clicked.connect(lambda: self.open_eq(self.sel + 1 if self.sel < xair.N_CH else 1))
        self.eq_title = QLabel("")
        self.eq_title.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.eq_info = QLabel("")
        self.eq_info.setObjectName("sub")
        top.addWidget(prev)
        top.addWidget(nxt)
        top.addWidget(self.eq_title)
        top.addWidget(self.eq_info, 1)
        ml.addLayout(top)
        self.eq = EqCurve(self)
        self.eq.info.connect(self.eq_info.setText)
        ml.addWidget(self.eq, 1)
        lay.addWidget(main, 1)
        return page

    def open_eq(self, n: int) -> None:
        """Muestra el ecualizador del canal n y le pide sus valores a la consola."""
        self.sel = n
        name = self._name(xair.ch(n, "config/name"), "")
        self.eq_title.setText(f"CH {n:02d}  {name}  ·  EQ" if name else f"CH {n:02d}  ·  EQ")
        self.eq_info.setText("")
        self.eq.set_channel(n)
        self.sync_eq_buttons()
        self.pages.setCurrentIndex(1)
        for q in xair.eq_queries(n):
            self.cl.send(q)

    def sync_eq_buttons(self) -> None:
        for b, addr in ((self.eq_on, "eq/on"), (self.lc_on, "preamp/hpon")):
            b.blockSignals(True)
            b.setChecked(self.cl.state.get(xair.ch(self.sel, addr), 0) == 1)
            b.blockSignals(False)

    def _eq_reset(self) -> None:
        for b in range(1, xair.EQ_BANDS + 1):
            self.cl.set(xair.eq_addr(self.sel, b, "g"), 0.5)  # 0.5 = 0 dB
        self.eq.update()

    def _bus(self) -> int:
        return next((i for i, b in enumerate(self.views) if b.isChecked()), 0)  # 0 = principal

    def _name(self, addr: str, default: str) -> str:
        return str(self.cl.state.get(addr) or default)

    def _rebind(self) -> None:
        b = self._bus()
        for n, s in enumerate(self.strips, 1):
            s.bind(xair.ch(n, "mix/fader") if b == 0 else xair.send_addr(n, b), xair.ch(n, "mix/on"),
                   xair.ch(n, "config/color"))
            s.name.setText(self._name(xair.ch(n, "config/name"), f"Canal {n}"))
        if b == 0:
            self.master.bind(xair.MAIN + "/fader", xair.MAIN + "/on", "")
            self.master.name.setText("LR")
            self.title.setText("Mezcla principal (LR)")
        else:
            self.master.bind(xair.bus(b, "mix/fader"), xair.bus(b, "mix/on"), xair.bus(b, "config/color"))
            self.master.name.setText(self._name(xair.bus(b, "config/name"), f"Bus {b}"))
            self.title.setText(f"Lo que cada canal manda al Bus {b}")
        self.master.num.setText("MAIN" if b == 0 else f"BUS {b}")

    def _on_change(self, addr: str, _v) -> None:
        for s in (*self.strips, self.master):
            if addr in (s.fader, s.mute, s.color_addr):
                s.refresh()
        if addr.endswith("/config/name"):
            self._rebind()
        if self.sel and addr.startswith(xair.ch(self.sel, "")):
            self.sync_eq_buttons()
            self.eq.update()

    def _toggle(self, *_a) -> None:
        if self.cl.connected:
            self.cl.close()
            self.go.setText("Conectar")
            self.status.setText("Sin conexión")
            return
        ip = self.ip.text().strip()
        self.status.setText("Conectando...")
        self.go.setEnabled(False)
        self.repaint()  # connect espera hasta 2 s a la consola
        try:
            model = self.cl.connect(ip)
        except (TimeoutError, OSError, ValueError) as ex:
            self.status.setText(str(ex))
        else:
            self.status.setText(f"Conectado: {model}")
            self.go.setText("Desconectar")
            self.win.cfg["xair_ip"] = ip
            self.win.save()
        self.go.setEnabled(True)

    def stop(self) -> None:
        self.cl.close()
