"""Multiview (varias ventanas de video reales en una cuadrícula) y salida limpia de Program."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from core.multiview import COUNTS, grid_shape, plan_cells, signature
from widgets import NativeVideo

log = logging.getLogger("adv.multiview")


def screen_list() -> list[tuple[str, object]]:
    return [(f"Pantalla {i + 1} ({s.geometry().width()}×{s.geometry().height()})", s)
            for i, s in enumerate(QApplication.screens())]


def go_fullscreen(w: QWidget, screen) -> None:
    try:
        w.setScreen(screen)
    except Exception:
        pass
    w.move(screen.geometry().topLeft())
    w.showFullScreen()


class _Cell(QFrame):
    """Una ventana del Multiview: título con estado y el video real de libobs."""

    def __init__(self, kind: str, obj, engine, on_click) -> None:
        super().__init__()
        self.kind, self.obj, self.e = kind, obj, engine
        self.setObjectName("videoFrame")
        self.setProperty("role", "")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bar = QLabel("")
        self.bar.setObjectName("paneBar")
        self.bar.setProperty("role", "")
        self.bar.setFixedHeight(22)
        lay.addWidget(self.bar)
        self.video = NativeVideo(self._draw)
        self.video.clicked.connect(lambda: on_click(self))
        lay.addWidget(self.video, 1)

    def _draw(self, cx, cy) -> None:
        from pylibobs import render_main_texture_letterboxed
        from pylibobs.display import render_source_letterboxed

        e = self.e
        if self.kind == "program":
            render_main_texture_letterboxed(e.W, e.H, cx, cy)
            return
        if self.kind == "preview":
            ptr = e.preview_ptr
        elif self.kind == "scene":
            ptr = self.obj.scene_ptr if self.obj in e.scenes else None  # la escena pudo borrarse
        else:
            ptr = self.obj.scene_ptr if self.obj in e.inputs else None
        if ptr:
            render_source_letterboxed(ptr, e.W, e.H, cx, cy)

    def target(self):
        return self.e.preview if self.kind == "preview" else self.obj

    def update_state(self) -> None:
        e = self.e
        role, text = "", ""
        if self.kind == "program":
            role, text = "program", "PROGRAM  ·  " + (e.program.name if e.program else "-")
        elif self.kind == "preview":
            role, text = "preview", "PREVIEW  ·  " + (e.preview.name if e.preview else "-")
        elif self.kind == "scene":
            s = self.obj
            role = "program" if s is e.program else "preview" if s is e.preview else ""
            tag = "EN VIVO" if role == "program" else "PREVIEW" if role == "preview" else ("VACÍA" if not s.entries else "")
            text = f"{s.name}  ·  {tag}" if tag else s.name
        else:
            i = self.obj
            tags = []
            if e.input_is_live(i) or any(ov and ov["on"] and ov["inp"] is i for ov in e.overlays):
                tags.append("EN VIVO")
            if e._src_size(i) == (0, 0):
                tags.append("SIN SEÑAL")
            role = "program" if "EN VIVO" in tags else ""
            text = i.name + ("  ·  " + " · ".join(tags) if tags else "")
        if self.bar.text() != text:
            self.bar.setText(text)
        if self.property("role") != role:
            for w in (self, self.bar):
                w.setProperty("role", role)
                w.style().unpolish(w)
                w.style().polish(w)


class MultiviewWindow(QWidget):
    def __init__(self, host) -> None:
        super().__init__(host, Qt.Window)
        self.host, self.e = host, host.engine
        self.setWindowTitle("Multiview")
        self.resize(1100, 640)
        self.cells: list[_Cell] = []
        self._sig = None

        self.count = QComboBox()
        for n in COUNTS:
            self.count.addItem(f"{n} ventanas", n)
        self.count.setCurrentIndex(max(self.count.findData(int(host.cfg.get("mv_count", 4))), 0))
        self.count.currentIndexChanged.connect(self._count_changed)
        self.screens = QComboBox()
        for label, scr in screen_list():
            self.screens.addItem(label, scr)
        self.screens.setCurrentIndex(self.screens.count() - 1)  # por defecto, el último monitor
        full = QPushButton("Pantalla completa")
        full.clicked.connect(self.toggle_fullscreen)
        clean = QPushButton("Salida limpia de Program")
        clean.clicked.connect(host.open_clean_output)
        self.bar = QWidget()
        h = QHBoxLayout(self.bar)
        h.setContentsMargins(8, 6, 8, 6)
        for w in (self.count, QLabel("Monitor"), self.screens, full, clean):
            h.addWidget(w)
        h.addStretch(1)
        hint = QLabel("Clic en una ventana = enviar a Preview · Esc sale de pantalla completa")
        hint.setObjectName("sub")
        h.addWidget(hint)

        self.grid = QGridLayout()
        self.grid.setContentsMargins(8, 0, 8, 8)
        self.grid.setSpacing(8)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.bar)
        lay.addLayout(self.grid, 1)

        QShortcut(QKeySequence("Esc"), self, activated=self._leave_fullscreen)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)
        self.timer = QTimer(self)
        self.timer.setInterval(500)  # solo etiquetas: el video lo dibuja libobs
        self.timer.timeout.connect(self.refresh)

    def _count_changed(self, *_) -> None:
        self.host.cfg["mv_count"] = self.count.currentData()
        self.refresh()

    def _clicked(self, cell: _Cell) -> None:
        t = cell.target()
        if t is not None and cell.kind != "program":
            self.host.on_select_input(t)

    def refresh(self) -> None:
        e = self.e
        cells = plan_cells(self.count.currentData(), e.scenes, e.inputs)
        sig = signature(cells)
        if sig != self._sig:
            self._rebuild(cells)
            self._sig = sig
        for c in self.cells:
            c.update_state()

    def _rebuild(self, specs) -> None:
        self._free()
        rows, cols = grid_shape(self.count.currentData())
        for k, (kind, obj) in enumerate(specs):
            c = _Cell(kind, obj, self.e, self._clicked)
            self.grid.addWidget(c, k // cols, k % cols)
            self.cells.append(c)
        for r in range(rows):
            self.grid.setRowStretch(r, 1)
        for col in range(cols):
            self.grid.setColumnStretch(col, 1)
        for c in self.cells:
            c.show()
            c.video.create_display()

    def _free(self) -> None:
        for c in self.cells:
            c.video.release_display()
            self.grid.removeWidget(c)
            c.deleteLater()
        self.cells = []

    def toggle_fullscreen(self, *_) -> None:
        if self.isFullScreen():
            self._leave_fullscreen()
        else:
            self.bar.setVisible(False)
            go_fullscreen(self, self.screens.currentData())

    def _leave_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.bar.setVisible(True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sig = None
        self.refresh()
        self.timer.start()

    def closeEvent(self, event) -> None:
        self.timer.stop()
        self._free()
        self._sig = None
        super().closeEvent(event)


class CleanOutput(QWidget):
    """Program solo, sin ningún texto ni borde, para un proyector o un segundo monitor."""

    def __init__(self, host) -> None:
        super().__init__(None, Qt.Window)
        e = host.engine
        self.setWindowTitle("Salida de Program")
        self.setStyleSheet("background: #000;")
        self.setCursor(Qt.BlankCursor)
        from pylibobs import render_main_texture_letterboxed

        self.video = NativeVideo(lambda cx, cy: render_main_texture_letterboxed(e.W, e.H, cx, cy), self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.video)
        QShortcut(QKeySequence("Esc"), self, activated=self.close)
        self.resize(960, 540)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.video.create_display()

    def closeEvent(self, event) -> None:
        self.video.release_display()
        super().closeEvent(event)
