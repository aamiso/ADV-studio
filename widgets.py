"""Piezas visuales: pantalla de video de libobs, medidor de audio y mosaico de input."""

from __future__ import annotations

import logging

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

log = logging.getLogger("adv.widgets")

TILE_VIDEO_W, TILE_VIDEO_H = 176, 99


class NativeVideo(QWidget):
    """Ventana nativa donde libobs dibuja el video directamente (sin copiar imágenes)."""

    clicked = Signal()
    context_requested = Signal(QPoint)
    pressed = Signal(float, float)
    moved = Signal(float, float, bool)
    released = Signal()
    resized = Signal()

    def __init__(self, draw_fn=None, parent=None) -> None:
        super().__init__(parent)
        for attr in (Qt.WA_NativeWindow, Qt.WA_PaintOnScreen, Qt.WA_OpaquePaintEvent,
                     Qt.WA_NoSystemBackground, Qt.WA_DontCreateNativeAncestors):
            self.setAttribute(attr, True)
        self._draw_fn = draw_fn
        self.display = None
        self.setMouseTracking(True)

    def paintEngine(self):  # libobs dibuja, Qt no
        return None

    def set_draw_fn(self, fn) -> None:
        self._draw_fn = fn

    def _pixel_size(self) -> tuple[int, int]:
        dpr = self.devicePixelRatioF()
        return max(int(self.width() * dpr), 1), max(int(self.height() * dpr), 1)

    def create_display(self) -> None:
        if self.display is not None or self._draw_fn is None:
            return
        from pylibobs import Display

        w, h = self._pixel_size()
        self.display = Display.from_window(int(self.winId()), w, h, background_color=0xFF111113)
        self.display.add_draw_callback(self._draw_fn)

    def release_display(self) -> None:
        if self.display is not None:
            try:
                self.display.release()
            except Exception:
                log.exception("Error liberando la pantalla")
            self.display = None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.display is not None:
            try:
                w, h = self._pixel_size()
                self.display.resize(w, h)
            except Exception:
                log.exception("Error al cambiar tamaño de la pantalla")
        self.resized.emit()

    def mouseMoveEvent(self, event) -> None:
        p = event.position()
        self.moved.emit(p.x(), p.y(), bool(event.buttons() & Qt.LeftButton))

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.released.emit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            p = event.position()
            self.pressed.emit(p.x(), p.y())
            self.clicked.emit()
        elif event.button() == Qt.RightButton:
            self.context_requested.emit(event.globalPosition().toPoint())


class LevelBar(QWidget):
    """Medidor de volumen horizontal (de -60 a 0 dB)."""

    def __init__(self, parent=None, vertical: bool = False) -> None:
        super().__init__(parent)
        self.db = -100.0
        self.bg = QColor("#e6e6ea")
        self.vertical = vertical
        if vertical:
            self.setFixedWidth(12)
        else:
            self.setFixedHeight(10)

    def set_db(self, db: float) -> None:
        # baja despacio para que se lea bien
        self.db = max(db, self.db - 3.0) if db < self.db else db
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(self.bg)
        p.drawRoundedRect(r, 5, 5)
        frac = min(max((self.db + 60.0) / 60.0, 0.0), 1.0)
        if frac > 0:
            color = QColor("#34c759") if self.db < -12 else QColor("#ffcc00") if self.db < -3 else QColor("#ff3b30")
            p.setBrush(color)
            if self.vertical:
                hh = r.height() * frac
                p.drawRoundedRect(QRectF(r.x(), r.bottom() - hh, r.width(), hh), 5, 5)
            else:
                p.drawRoundedRect(QRectF(r.x(), r.y(), r.width() * frac, r.height()), 5, 5)


class InputTile(QFrame):
    """Mosaico de un input: miniatura (o medidor de audio), nombre y engranaje de configuración."""

    selected = Signal(object)
    configure = Signal(object)
    menu_requested = Signal(object, QPoint)

    def __init__(self, inp, index: int, engine, colors: dict, parent=None) -> None:
        super().__init__(parent)
        self.inp = inp
        self.setObjectName("tile")
        self.setProperty("state", "")
        self.setFixedWidth(TILE_VIDEO_W + 14)
        self.video: NativeVideo | None = None
        self.bar: LevelBar | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel()
        self.title.setMinimumWidth(10)
        gear = QToolButton()
        gear.setObjectName("gear")
        gear.setText("⚙")
        gear.setToolTip("Configurar este input")
        gear.setFocusPolicy(Qt.NoFocus)
        gear.clicked.connect(lambda *_: self.configure.emit(self.inp))
        head.addWidget(self.title, 1)
        head.addWidget(gear)
        lay.addLayout(head)

        if inp.is_video:
            from pylibobs.display import render_source_letterboxed

            ptr, w, h = inp.scene_ptr, engine.W, engine.H
            self.video = NativeVideo(lambda cx, cy: render_source_letterboxed(ptr, w, h, cx, cy))
            self.video.setFixedSize(TILE_VIDEO_W, TILE_VIDEO_H)
            self.video.clicked.connect(lambda: self.selected.emit(self.inp))
            self.video.context_requested.connect(lambda pos: self.menu_requested.emit(self.inp, pos))
            lay.addWidget(self.video)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            self.mute = self._toggle("Silenciar", bool(inp.source.muted), self._on_mute)
            self.listen = self._toggle("🎧 Escuchar", bool(inp.source.monitoring_enabled), self._on_listen)
            row.addWidget(self.mute)
            row.addWidget(self.listen)
            lay.addLayout(row)
        else:
            box = QWidget()
            box.setFixedSize(TILE_VIDEO_W, TILE_VIDEO_H)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 8, 0, 0)
            bl.setSpacing(10)
            self.bar = LevelBar()
            self.bar.bg = QColor(colors["meter_bg"])
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setRange(0, 100)
            self.slider.setValue(int(round(inp.source.volume * 100)))
            self.slider.setToolTip("Volumen")
            self.slider.valueChanged.connect(self._on_volume)
            self.mute = self._toggle("Silenciar", bool(inp.source.muted), self._on_mute)
            self.listen = self._toggle("🎧 Escuchar", bool(inp.source.monitoring_enabled), self._on_listen)
            brow = QHBoxLayout()
            brow.setSpacing(4)
            brow.addWidget(self.mute)
            brow.addWidget(self.listen)
            bl.addWidget(self.bar)
            bl.addWidget(self.slider)
            bl.addLayout(brow)
            bl.addStretch(1)
            lay.addWidget(box)

        self.set_index(index)

    # -- audio ----------------------------------------------------------
    def _toggle(self, text, checked, slot):
        b = QToolButton()
        b.setText(text)
        b.setCheckable(True)
        b.setChecked(checked)
        b.setFocusPolicy(Qt.NoFocus)
        b.toggled.connect(slot)
        return b

    def _on_listen(self, on: bool) -> None:
        self.inp.source.monitoring_enabled = bool(on)

    def _on_volume(self, value: int) -> None:
        self.inp.source.volume = value / 100.0

    def _on_mute(self, on: bool) -> None:
        self.inp.source.muted = bool(on)

    def update_level(self) -> None:
        if self.bar is not None:
            self.bar.set_db(self.inp.level_db)

    # -- general ----------------------------------------------------------
    def set_index(self, index: int) -> None:
        self._index = index
        self.set_name(self.inp.name)

    def set_name(self, name: str) -> None:
        text = f"{self._index}  {name}"
        self.title.setText(text)
        self.title.setToolTip(text)

    def set_state(self, state: str) -> None:
        if self.property("state") != state:
            self.setProperty("state", state)
            self.style().unpolish(self)
            self.style().polish(self)

    def shutdown(self) -> None:
        if self.video is not None:
            self.video.release_display()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.inp)
        elif event.button() == Qt.RightButton:
            self.menu_requested.emit(self.inp, event.globalPosition().toPoint())


def _fmt_ms(ms: int) -> str:
    s = max(int(ms), 0) // 1000
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class PlayerBar(QWidget):
    """Reproductor para videos: línea de tiempo, Reiniciar y Play/Pausa."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.inp = None
        self._drag = False
        self.setFixedHeight(36)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(6)
        self.restart_btn = QPushButton("Reiniciar")
        self.restart_btn.setFocusPolicy(Qt.NoFocus)
        self.restart_btn.clicked.connect(self._restart)
        self.play_btn = QPushButton("▶")
        self.play_btn.setFixedWidth(40)
        self.play_btn.setFocusPolicy(Qt.NoFocus)
        self.play_btn.clicked.connect(self._play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_drag", True))
        self.slider.sliderReleased.connect(self._seek)
        self.label = QLabel("00:00:00 / 00:00:00")
        self.label.setObjectName("sub")
        for x in (self.restart_btn, self.play_btn, self.slider, self.label):
            lay.addWidget(x) if x is not self.slider else lay.addWidget(x, 1)
        self.set_input(None)

    def set_input(self, inp) -> None:
        self.inp = inp if (inp is not None and inp.type_key == "video") else None
        for x in (self.restart_btn, self.play_btn, self.slider, self.label):
            x.setVisible(self.inp is not None)
        if self.inp is not None:
            self.refresh()

    def _restart(self, *_) -> None:
        if self.inp is not None:
            self.inp.source.media_restart()

    def _play(self, *_) -> None:
        if self.inp is None:
            return
        state = self.inp.source.media_state
        if state == 1:        # reproduciendo -> pausa
            self.inp.source.media_play_pause(True)
        elif state == 4:      # en pausa -> sigue
            self.inp.source.media_play_pause(False)
        else:                 # detenido / terminó -> empieza
            self.inp.source.media_restart()

    def _seek(self) -> None:
        self._drag = False
        if self.inp is None:
            return
        dur = self.inp.source.media_duration
        if dur > 0:
            self.inp.source.media_time = int(dur * self.slider.value() / 1000)

    def refresh(self) -> None:
        if self.inp is None:
            return
        src = self.inp.source
        dur, cur = src.media_duration, src.media_time
        self.play_btn.setText("⏸" if src.media_state == 1 else "▶")
        if dur > 0:
            if not self._drag:
                self.slider.setValue(int(1000 * min(cur, dur) / dur))
            self.label.setText(f"{_fmt_ms(cur)} / {_fmt_ms(dur)}")
        else:
            self.label.setText("sin archivo")


class AudioStrip(QFrame):
    """Canal del mezclador de audio (vertical, como en OBS)."""

    selected = Signal(object)
    configure = Signal(object)
    menu_requested = Signal(object, QPoint)

    def __init__(self, inp, colors: dict, parent=None) -> None:
        super().__init__(parent)
        self.inp = inp
        self.video = None
        self.setObjectName("tile")
        self.setProperty("state", "")
        self.setFixedWidth(92)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel(inp.name)
        self.title.setMinimumWidth(10)
        gear = QToolButton()
        gear.setObjectName("gear")
        gear.setText("⚙")
        gear.setToolTip("Configurar este input")
        gear.setFocusPolicy(Qt.NoFocus)
        gear.clicked.connect(lambda *_: self.configure.emit(self.inp))
        head.addWidget(self.title, 1)
        head.addWidget(gear)
        lay.addLayout(head)

        mid = QHBoxLayout()
        mid.setSpacing(8)
        mid.setAlignment(Qt.AlignHCenter)
        self.slider = QSlider(Qt.Vertical)
        self.slider.setRange(0, 100)
        self.slider.setValue(int(round(inp.source.volume * 100)))
        self.slider.setToolTip("Volumen")
        self.slider.valueChanged.connect(self._on_volume)
        self.bar = LevelBar(vertical=True)
        self.bar.bg = QColor(colors["meter_bg"])
        mid.addWidget(self.slider)
        mid.addWidget(self.bar)
        lay.addLayout(mid, 1)

        self.vol = QLabel()
        self.vol.setObjectName("sub")
        self.vol.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.vol)
        self._on_volume(self.slider.value())

        self.mute = self._toggle("Silenciar", bool(inp.source.muted), self._on_mute)
        self.listen = self._toggle("🎧 Escuchar", bool(inp.source.monitoring_enabled), self._on_listen)
        lay.addWidget(self.mute)
        lay.addWidget(self.listen)

    def _toggle(self, text, checked, slot):
        b = QToolButton()
        b.setText(text)
        b.setCheckable(True)
        b.setChecked(checked)
        b.setFocusPolicy(Qt.NoFocus)
        b.setStyleSheet("QToolButton { padding: 4px 2px; font-size: 11px; }")
        b.toggled.connect(slot)
        return b

    def _on_volume(self, value: int) -> None:
        self.inp.source.volume = value / 100.0
        self.vol.setText(f"{value} %")

    def _on_mute(self, on: bool) -> None:
        self.inp.source.muted = bool(on)

    def _on_listen(self, on: bool) -> None:
        self.inp.source.monitoring_enabled = bool(on)

    def update_level(self) -> None:
        self.bar.set_db(self.inp.level_db)

    def set_index(self, index: int) -> None:
        pass

    def set_name(self, name: str) -> None:
        self.title.setText(name)
        self.title.setToolTip(name)

    def set_state(self, state: str) -> None:
        pass

    def shutdown(self) -> None:
        pass

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.RightButton:
            self.menu_requested.emit(self.inp, event.globalPosition().toPoint())
