"""Panel de la consola Behringer X Air dentro de la pantalla de Audio, con el mismo estilo que el mezclador de la app.

Vista «Principal»: el fader de cada canal hacia el master. Vista «Bus 1..6»: cuánto manda cada canal a ese bus
(las mezclas de monitores) y el volumen del bus. Los cambios hechos en la consola se reflejan aquí al instante."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSlider, QToolButton, QVBoxLayout,
                               QWidget)

import glass
from core import xair


def _btn(text: str, tip: str = "", checkable: bool = True) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.NoFocus)
    b.setStyleSheet("QToolButton { padding: 3px 8px; font-size: 11px; min-width: 26px; }")
    return b


class _Strip(QFrame):
    """Un fader vertical con nombre, dB y mute. `fader` y `mute` son las direcciones OSC que mueve."""

    def __init__(self, panel: "XAirPanel", width: int = 92) -> None:
        super().__init__()
        self.panel, self.fader, self.mute = panel, "", ""
        self.setObjectName("strip")
        self.setFixedWidth(width)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)
        self.name = QLabel()
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.slider = QSlider(Qt.Vertical)
        self.slider.setRange(0, 1000)
        self.slider.setMinimumHeight(200)
        self.db = QLabel("")
        self.db.setObjectName("sub")
        self.db.setAlignment(Qt.AlignCenter)
        self.btn = _btn("Mute", "Silencia este canal en la consola")
        v.addWidget(self.name)
        v.addWidget(self.slider, 1, Qt.AlignHCenter)
        v.addWidget(self.db)
        v.addWidget(self.btn)
        self.slider.valueChanged.connect(self._moved)
        self.btn.toggled.connect(self._muted)

    def bind(self, fader: str, mute: str) -> None:
        self.fader, self.mute = fader, mute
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
        self.db.setText(xair.db_text(float(f)) if f is not None else "")


class XAirPanel(QWidget):
    changed = Signal(str, object)  # llega desde el hilo de red; Qt la entrega en el hilo de la ventana

    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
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
        self.views: list[QToolButton] = []
        for i, t in enumerate(["Principal"] + [f"Bus {b}" for b in range(1, xair.N_BUS + 1)]):
            b = _btn(t, "Volumen de cada canal hacia el master" if i == 0 else f"Cuánto manda cada canal al {t}")
            b.setAutoExclusive(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _c=False, i=i: self._set_view(i))
            self.views.append(b)
            bl.addWidget(b)
        outer.addWidget(bar)

        body = QHBoxLayout()
        body.setSpacing(14)
        outer.addLayout(body, 1)
        chans = glass.GlassFrame()
        cl = QVBoxLayout(chans)
        cl.setContentsMargins(14, 12, 14, 12)
        self.title = win._label("Canales", "sub")
        cl.addWidget(self.title)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(8)
        self.strips = [_Strip(self) for _ in range(xair.N_CH)]
        for s in self.strips:
            row.addWidget(s)
        row.addStretch(1)
        sc.setWidget(holder)
        cl.addWidget(sc, 1)
        body.addWidget(chans, 1)

        mfr = glass.GlassFrame()
        mfr.setFixedWidth(150)
        ml = QVBoxLayout(mfr)
        ml.setContentsMargins(14, 12, 14, 12)
        self.mtitle = win._label("Master", "sub")
        ml.addWidget(self.mtitle)
        self.master = _Strip(self, 110)
        ml.addWidget(self.master, 1)
        body.addWidget(mfr)
        self._rebind()

    def _bus(self) -> int:
        return next((i for i, b in enumerate(self.views) if b.isChecked()), 0)  # 0 = principal

    def _set_view(self, _i: int) -> None:
        self._rebind()

    def _name(self, addr: str, default: str) -> str:
        return str(self.cl.state.get(addr) or default)

    def _rebind(self) -> None:
        b = self._bus()
        for n, s in enumerate(self.strips, 1):
            s.bind(xair.ch(n, "mix/fader") if b == 0 else xair.send_addr(n, b), xair.ch(n, "mix/on"))
            s.name.setText(self._name(xair.ch(n, "config/name"), f"Canal {n}"))
        if b == 0:
            self.master.bind(xair.MAIN + "/fader", xair.MAIN + "/on")
            self.mtitle.setText("Master")
            self.master.name.setText("Main")
            self.title.setText("Canales")
        else:
            self.master.bind(xair.bus(b, "mix/fader"), xair.bus(b, "mix/on"))
            self.mtitle.setText(f"Bus {b}")
            self.master.name.setText(self._name(xair.bus(b, "config/name"), f"Bus {b}"))
            self.title.setText(f"Lo que cada canal manda al Bus {b}")

    def _on_change(self, addr: str, _v) -> None:
        for s in (*self.strips, self.master):
            if addr in (s.fader, s.mute):
                s.refresh()
        if addr.endswith("/config/name"):
            self._rebind()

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
