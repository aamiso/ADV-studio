"""Piezas visuales: pantalla de video de libobs, medidor de audio y mosaico de input."""

from __future__ import annotations

import logging

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QPainter

import fluent_ui
import time

import glass
from icons import TYPE_ICON, icon
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

log = logging.getLogger("adv.widgets")

TILE_VIDEO_W, TILE_VIDEO_H = 112, 63
METER_W = 10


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
    """Medidor de volumen (de -60 a 0 dB). Mantiene el pico un instante y solo se repinta si se mueve un segmento."""

    def __init__(self, parent=None, vertical: bool = False) -> None:
        super().__init__(parent)
        self.db = -100.0
        self.peak, self._peak_t = -100.0, 0.0
        self._key = None
        self.bg = QColor("#e6e6ea")
        self.vertical = vertical
        if vertical:
            self.setFixedWidth(12 if fluent_ui.on() else 10)
            if fluent_ui.on():  # opaco: repintar el medidor no obliga a repintar el vidrio de detrás
                self.setAttribute(Qt.WA_OpaquePaintEvent)
        else:
            self.setFixedHeight(10)

    @staticmethod
    def _steps(db: float) -> int:
        return int(min(max((db + 60.0) / 60.0, 0.0), 1.0) * 48 + 0.5)

    def set_db(self, db: float) -> None:
        # baja despacio para que se lea bien
        self.db = max(db, self.db - 3.0) if db < self.db else db
        now = time.monotonic()
        if self.db >= self.peak:
            self.peak, self._peak_t = self.db, now
        elif now - self._peak_t > 1.2:  # el pico se queda 1,2 s y luego cae
            self.peak = max(self.db, self.peak - 4.0)
        key = (self._steps(self.db), self._steps(self.peak))
        if key != self._key:  # sin cambio visible, sin repintar
            self._key = key
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        if self.vertical and fluent_ui.on():  # medidor por segmentos, como en una consola de audio
            p.fillRect(self.rect(), QColor(16, 16, 20))
            n = 24
            h = r.height() / n
            lit_n, peak_n = self._steps(self.db) // 2, self._steps(self.peak) // 2
            for i in range(n):
                db = -60.0 + (i + 1) * 60.0 / n
                zone = QColor("#35d07f") if db <= -12 else QColor("#ffc233") if db <= -3 else QColor("#ff4d5e")
                if i < lit_n:
                    col = zone
                elif i == peak_n - 1 and peak_n > lit_n:  # marca de pico
                    col = QColor(zone.red(), zone.green(), zone.blue(), 200)
                else:
                    col = QColor(255, 255, 255, 16)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(r.x(), r.bottom() - (i + 1) * h + 1, r.width(), h - 1), 1.5, 1.5)
            return
        p.setBrush(self.bg)
        p.drawRoundedRect(r, 2, 2)
        frac = min(max((self.db + 60.0) / 60.0, 0.0), 1.0)
        if frac > 0:
            color = QColor("#34c759") if self.db < -12 else QColor("#ffcc00") if self.db < -3 else QColor("#ff3b30")
            p.setBrush(color)
            if self.vertical:
                hh = r.height() * frac
                p.drawRoundedRect(QRectF(r.x(), r.bottom() - hh, r.width(), hh), 2, 2)
            else:
                p.drawRoundedRect(QRectF(r.x(), r.y(), r.width() * frac, r.height()), 2, 2)


class InputTile(glass.GlassFrame):
    """Mosaico de un input: miniatura (o medidor de audio), nombre y engranaje de configuración."""

    selected = Signal(object)
    configure = Signal(object)
    menu_requested = Signal(object, QPoint)

    def __init__(self, inp, index: int, engine, colors: dict, parent=None) -> None:
        new = fluent_ui.on()
        super().__init__(parent, radius=glass.CARD_RADIUS, alpha=110, name="tile", plain=not new)
        self.inp = inp
        self.setProperty("state", "")
        self.setFixedWidth(TILE_VIDEO_W + METER_W + 24)
        self.video: NativeVideo | None = None
        self.bar: LevelBar | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel()
        self.title.setMinimumWidth(10)
        if fluent_ui.on():  # icono del tipo de input, mismo trazo que el resto
            ti = QLabel()
            ti.setPixmap(icon(TYPE_ICON.get(inp.type_key, "film"), colors["sub"]).pixmap(16, 16))
            head.addWidget(ti)
        gear = QToolButton()
        gear.setObjectName("gear")
        gear.setIcon(icon("gear", colors["sub"]))
        gear.setIconSize(QSize(16, 16))
        gear.setToolTip("Ajustes de este input")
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
            vrow = QHBoxLayout()
            vrow.setContentsMargins(0, 0, 0, 0)
            vrow.setSpacing(6)
            vrow.addWidget(self.video)
            self.bar = LevelBar(vertical=True)
            self.bar.bg = QColor(colors["meter_bg"])
            self.bar.setFixedWidth(METER_W)
            self.bar.setToolTip("Sonido de este input. El volumen está en el mezclador de audio.")
            self.bar.setVisible(bool(inp.audio_enabled))
            vrow.addWidget(self.bar)
            lay.addLayout(vrow)
        self.set_index(index)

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
            self.setKind(state if state in ("preview", "program") else "")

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

    def __init__(self, colors: dict, parent=None) -> None:
        super().__init__(parent)
        self.inp = None
        self._drag = False
        self._ic = {n: icon(n, colors["text"]) for n in ("play", "pause", "restart")}
        self.setFixedHeight(36)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(6)
        self.restart_btn = QPushButton("Reiniciar")
        self.restart_btn.setIcon(self._ic["restart"])
        self.restart_btn.setFocusPolicy(Qt.NoFocus)
        self.restart_btn.clicked.connect(self._restart)
        self.play_btn = QPushButton()
        self.play_btn.setIcon(self._ic["play"])
        self.play_btn.setToolTip("Reproducir / pausar")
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
        self.play_btn.setIcon(self._ic["pause" if src.media_state == 1 else "play"])
        if dur > 0:
            if not self._drag:
                self.slider.setValue(int(1000 * min(cur, dur) / dur))
            self.label.setText(f"{_fmt_ms(cur)} / {_fmt_ms(dur)}")
        else:
            self.label.setText("sin archivo")


class _StripBase(glass.GlassFrame):
    """Canal vertical del mezclador: volumen, medidor, silenciar."""

    def __init__(self, title: str, volume: float, muted: bool, colors: dict, parent=None) -> None:
        new = fluent_ui.on()
        super().__init__(parent, radius=glass.CARD_RADIUS, alpha=110, name="strip" if new else "tile", plain=not new)
        self.setProperty("state", "")
        self.setFixedWidth(78 if fluent_ui.on() else 68)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(4, 5, 4, 5)
        self.lay.setSpacing(3)
        self.title = QLabel(title)
        self.title.setMinimumWidth(10)
        self.title.setStyleSheet("font-size: 11px;")
        self.title.setToolTip(title)
        self.lay.addWidget(self.title)

        mid = QHBoxLayout()
        mid.setSpacing(6)
        mid.setAlignment(Qt.AlignHCenter)
        self.slider = QSlider(Qt.Vertical)
        self.slider.setRange(0, 100)
        self.slider.setValue(int(round(volume * 100)))
        self.slider.setToolTip("Volumen")
        self.bar = LevelBar(vertical=True)
        self.bar.bg = QColor(colors["meter_bg"])
        mid.addWidget(self.slider)
        mid.addWidget(self.bar)
        self.slider.setMinimumHeight(110)
        self.lay.addLayout(mid, 1)

        self.vol = QLabel(f"{self.slider.value()} %")
        self.vol.setObjectName("sub")
        self.vol.setStyleSheet("font-size: 11px;")
        self.vol.setAlignment(Qt.AlignCenter)
        self.lay.addWidget(self.vol)
        self.mute = QToolButton()
        self.mute.setText("Silenciar")
        self.mute.setCheckable(True)
        self.mute.setObjectName("mute")
        self.mute.setChecked(muted)
        self.mute.toggled.connect(lambda on: self.setKind("mute" if on else ""))  # el canal silenciado se marca en rojo
        if muted:
            self.setKind("mute")
        self.mute.setFocusPolicy(Qt.NoFocus)
        self.mute.setStyleSheet("QToolButton { padding: 3px 0; font-size: 10px; }")
        self.lay.addWidget(self.mute)

    def set_name(self, name: str) -> None:
        self.title.setText(name)
        self.title.setToolTip(name)


class AudioStrip(_StripBase):
    """Un canal por cada input que tenga sonido (micrófono, audio de la PC, videos...)."""

    configure = Signal(object)
    menu_requested = Signal(object, QPoint)

    def __init__(self, inp, engine, colors: dict, parent=None) -> None:
        super().__init__(inp.name, inp.vol, bool(inp.source.muted), colors, parent)
        self.inp, self.engine = inp, engine
        self.slider.valueChanged.connect(self._on_volume)
        self.mute.toggled.connect(lambda on: engine.set_muted(inp, on))

        self.lay.removeWidget(self.mute)
        self.mute.setText("Mute")
        self.solo = QToolButton()
        self.solo.setText("Solo")
        self.solo.setCheckable(True)
        self.solo.setFocusPolicy(Qt.NoFocus)
        self.solo.setToolTip("Oír solo este canal por tus audífonos. No cambia lo que se graba ni se transmite.")
        self.solo.setStyleSheet("QToolButton { padding: 3px 0; font-size: 10px; }")
        self.solo.toggled.connect(lambda on: engine.set_solo(inp, on))
        row = QHBoxLayout()
        row.setSpacing(2)
        row.addWidget(self.mute)
        row.addWidget(self.solo)
        self.lay.addLayout(row)

    def _on_volume(self, value: int) -> None:
        self.engine.set_input_volume(self.inp, value / 100.0)
        self.vol.setText(f"{value} %")

    def update_level(self) -> None:
        self.bar.set_db(self.inp.level_db)

    def shutdown(self) -> None:
        pass

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.RightButton:
            self.menu_requested.emit(self.inp, event.globalPosition().toPoint())


class MasterStrip(_StripBase):
    """Volumen master: lo que sale de la app. Lo que escuchas con «Escuchar» es esto."""

    def __init__(self, engine, colors: dict, parent=None) -> None:
        super().__init__("Master", engine.master_volume, False, colors, parent)
        self.engine = engine
        self.mute.setVisible(False)
        self.slider.setRange(0, 100)
        self.slider.valueChanged.connect(self._on_volume)
        self.listen = QToolButton()
        self.listen.setText("Escuchar")
        self.listen.setCheckable(True)
        self.listen.setFocusPolicy(Qt.NoFocus)
        self.listen.setToolTip("Oír por tus bocinas lo que sale de la app. Usa audífonos si el micrófono está abierto.")
        self.listen.setStyleSheet("QToolButton { padding: 3px 0; font-size: 10px; }")
        self.listen.toggled.connect(engine.set_listen)
        self.lay.addWidget(self.listen)
        self.buses = QToolButton()
        self.buses.setText("Buses…")
        self.buses.setFocusPolicy(Qt.NoFocus)
        self.buses.setToolTip("Opciones avanzadas: a qué bus va cada canal y qué mezcla se graba o se transmite.")
        self.buses.setStyleSheet("QToolButton { padding: 3px 0; font-size: 10px; }")
        self.lay.addWidget(self.buses)

    def _on_volume(self, value: int) -> None:
        self.engine.set_master_volume(value / 100.0)
        self.vol.setText(f"{value} %")

    def update_level(self) -> None:
        self.bar.set_db(self.engine.master_level_db())

