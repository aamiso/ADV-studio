"""Página de ajustes de texto (Biblia o Títulos): editor visual de posición y tamaño, fuente, colores y fondo."""

from __future__ import annotations

import logging

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QColorDialog, QFileDialog, QFontComboBox, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from core.layers import overlay_rect
from core.tools import TEXT_TOOLS

log = logging.getLogger("adv.ui")
SRC_W, SRC_H = 1600, 260  # cuadro de texto de libobs (ver core.tools._STYLE)
SAMPLE = {"bible": "Porque de tal manera amó Dios al mundo...\nJuan 3:16", "title": "Nombre Apellido\nCargo"}


class PosCanvas(QWidget):
    """Pantalla 16:9 con una caja que se arrastra (mover) y se estira desde la esquina (tamaño)."""
    changed = Signal(float, float, float)  # x, y (centro, 0 a 1), tamaño (% del ancho)

    def __init__(self) -> None:
        super().__init__()
        self.x, self.y, self.size = 0.5, 0.85, 80.0
        self.face, self.px, self.fg, self.bg, self.bk = "Segoe UI", 56, QColor("white"), QColor("black"), 65
        self.text = ""
        self.plate: QPixmap | None = None
        self._drag = None
        self.setMinimumHeight(120)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        return int(w * 9 / 16)

    def _screen(self) -> QRectF:
        w = self.width() - 2.0
        return QRectF(1, 1, w, w * 9 / 16)

    def _box(self) -> QRectF:
        s = self._screen()
        w = s.width() * self.size / 100.0
        if self.plate and not self.plate.isNull():
            h = w * self.plate.height() / max(1, self.plate.width())
        else:
            h = w * SRC_H / SRC_W
        return QRectF(s.x() + self.x * s.width() - w / 2, s.y() + self.y * s.height() - h / 2, w, h)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s, b = self._screen(), self._box()
        p.fillRect(s, QColor("#1d1d1f"))
        if self.plate and not self.plate.isNull():
            p.drawPixmap(b.toRect(), self.plate)
        else:
            c = QColor(self.bg)
            c.setAlpha(int(255 * self.bk / 100))
            p.fillRect(b, c)
        f = QFont(self.face)
        f.setBold(True)
        f.setPixelSize(max(6, int(self.px * b.width() / SRC_W)))
        p.setFont(f)
        p.setPen(self.fg)
        p.drawText(b.adjusted(4, 2, -4, -2), Qt.AlignCenter | Qt.TextWordWrap, self.text)
        p.setPen(QPen(QColor("#0a84ff"), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(b)
        p.setBrush(QColor("#0a84ff"))
        p.drawRect(QRectF(b.right() - 5, b.bottom() - 5, 10, 10))
        p.setPen(QPen(QColor("#555"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(s)

    def mousePressEvent(self, e) -> None:
        b = self._box()
        pt = e.position()
        if QRectF(b.right() - 9, b.bottom() - 9, 18, 18).contains(pt):
            self._drag = ("size", pt)
        elif b.contains(pt):
            self._drag = ("move", pt - QPointF(self.x * self._screen().width() + 1, self.y * self._screen().height() + 1))

    def mouseMoveEvent(self, e) -> None:
        s, pt = self._screen(), e.position()
        if not self._drag:
            self.setCursor(Qt.SizeFDiagCursor if QRectF(self._box().right() - 9, self._box().bottom() - 9, 18, 18).contains(pt)
                           else Qt.OpenHandCursor if self._box().contains(pt) else Qt.ArrowCursor)
            return
        if self._drag[0] == "move":
            off = self._drag[1]
            self.x = min(1.0, max(0.0, (pt.x() - off.x() - 1) / s.width()))
            self.y = min(1.0, max(0.0, (pt.y() - off.y() - 1) / s.height()))
        else:  # el borde derecho sigue al ratón y el centro no se mueve
            half = abs(pt.x() - 1 - self.x * s.width())
            self.size = min(100.0, max(10.0, 200.0 * half / s.width()))
        self.update()
        self.changed.emit(self.x, self.y, self.size)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag = None


def _swatch(btn: QPushButton, color: QColor) -> None:
    btn.setStyleSheet(f"QPushButton {{ background: {color.name()}; border: 1px solid #666; min-height: 22px; }}")


class StylePage(QWidget):
    def __init__(self, panel, tool: str) -> None:
        super().__init__()
        self.panel, self.tool = panel, tool
        self.e = panel.e
        self.cfg = panel.host.cfg.setdefault("text_style", {}).setdefault(tool, {})
        self.e.text_style = panel.host.cfg["text_style"]
        name, ch, pos, size, _k, _m = TEXT_TOOLS[tool]
        x, y = 0.5, 0.85
        r = overlay_rect(pos, size, self.e.W, self.e.H, SRC_W, SRC_H)
        if r:
            x, y = r[0] / self.e.W, r[1] / self.e.H
        self.cv = PosCanvas()
        self.cv.x, self.cv.y = self.cfg.get("x", x), self.cfg.get("y", y)
        self.cv.size = float(self.cfg.get("size_pct", size))
        self.cv.text = SAMPLE.get(tool, "Texto")
        self.cv.face = self.cfg.get("face") or "Segoe UI"
        self.cv.px = int(self.cfg.get("size", 56))
        self.cv.fg = QColor(self.cfg.get("color") or "#ffffff")
        self.cv.bg = QColor(self.cfg.get("bk_color") or "#000000")
        self.cv.bk = int(self.cfg.get("bk_opacity", 65))
        self._timer = QTimer(self)  # aplica a libobs cuando se deja de mover, no en cada pixel
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.apply)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.addWidget(self.cv)
        if tool == "bible":
            note = QLabel("Estos ajustes son del estilo Clásico (y de los pasajes muy largos, que se desplazan solos).")
            note.setWordWrap(True)
            lay.addWidget(note)
        self.font = QFontComboBox()
        self.font.setCurrentFont(QFont(self.cv.face))
        self.font.currentFontChanged.connect(lambda f: self._set("face", f.family()))
        self.fsize = QSpinBox()
        self.fsize.setRange(10, 200)
        self.fsize.setValue(self.cv.px)
        self.fsize.valueChanged.connect(lambda v: self._set("size", v))
        self.fg_btn, self.bg_btn = QPushButton(), QPushButton()
        _swatch(self.fg_btn, self.cv.fg)
        _swatch(self.bg_btn, self.cv.bg)
        self.fg_btn.clicked.connect(lambda: self._pick("color", self.fg_btn))
        self.bg_btn.clicked.connect(lambda: self._pick("bk_color", self.bg_btn))
        self.op = QSlider(Qt.Horizontal)
        self.op.setRange(0, 100)
        self.op.setValue(self.cv.bk)
        self.op.valueChanged.connect(lambda v: self._set("bk_opacity", v))
        for label, w in (("Fuente", self.font), ("Tamaño del texto", self.fsize), ("Color del texto", self.fg_btn),
                         ("Color del fondo", self.bg_btn), ("Opacidad del fondo", self.op)):
            lay.addWidget(QLabel(label))
            lay.addWidget(w)
        if tool == "title":
            lay.addWidget(QLabel("Fondo (PNG, GIF o video)"))
            self.plate_lbl = QLabel("")
            self.plate_lbl.setWordWrap(True)
            row = QHBoxLayout()
            for t, f in (("Elegir…", self.pick_plate), ("Quitar fondo", self.clear_plate)):
                b = QPushButton(t)
                b.setObjectName("small")
                b.clicked.connect(lambda *_, f=f: f())
                row.addWidget(b)
            lay.addWidget(self.plate_lbl)
            lay.addLayout(row)
            self._plate_ui()
        row = QHBoxLayout()
        for t, f in (("Mostrar prueba", self.test), ("Ocultar", lambda: self.e.hide_text(tool)), ("Restablecer", self.reset)):
            b = QPushButton(t)
            b.setObjectName("small")
            b.clicked.connect(lambda *_, f=f: self.guard(f))
            row.addWidget(b)
        lay.addLayout(row)
        lay.addStretch(1)
        self.cv.changed.connect(self._moved)

    def guard(self, fn) -> None:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            log.exception("Error en los ajustes de texto")
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Ajustes de texto", str(exc))

    def _moved(self, x: float, y: float, size: float) -> None:
        self.cfg.update(x=round(x, 4), y=round(y, 4), size_pct=round(size, 1), pos="custom")
        self._timer.start()

    def _set(self, key: str, value) -> None:
        self.cfg[key] = value
        attr = {"face": "face", "size": "px", "bk_opacity": "bk"}[key]
        setattr(self.cv, attr, value)
        self.cv.update()
        self._timer.start()

    def _pick(self, key: str, btn: QPushButton) -> None:
        c = QColorDialog.getColor(QColor(self.cfg.get(key) or ("#ffffff" if key == "color" else "#000000")), self)
        if c.isValid():
            self.cfg[key] = c.name()
            setattr(self.cv, "fg" if key == "color" else "bg", c)
            _swatch(btn, c)
            self.cv.update()
            self._timer.start()

    def apply(self) -> None:
        self.panel.host.save()
        self.guard(lambda: self.e.apply_text_style(self.tool))

    def test(self) -> None:
        if self.tool == "bible":  # la prueba enseña lo que se edita aquí
            self.panel.voice_tab.look.setCurrentIndex(self.panel.voice_tab.look.findData("clasico"))
            self.panel.voice_tab.set_look()
        self.e.apply_text_style(self.tool)
        self.e.show_text(self.tool, SAMPLE.get(self.tool, "Texto"))

    def reset(self) -> None:
        look = self.cfg.get("look")
        self.cfg.clear()
        if look:
            self.cfg["look"] = look
        self.panel.host.save()
        self.panel.voice_tab.rebuild_style_pages()
        self.e.apply_text_style(self.tool)

    # fondo del título
    def _plate_ui(self) -> None:
        p = self.cfg.get("plate", "")
        self.plate_lbl.setText(p or "Sin fondo")
        pm = QPixmap(p) if p.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif")) else None
        self.cv.plate = pm if pm and not pm.isNull() else None
        self.cv.update()

    def pick_plate(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Fondo del título", "",
                                           "Imagen o video (*.png *.jpg *.jpeg *.gif *.mp4 *.webm *.mov *.mkv *.avi *.m4v)")
        if f:
            self.cfg["plate"] = f
            self._plate_ui()
            self.apply()

    def clear_plate(self) -> None:
        self.cfg.pop("plate", None)
        self._plate_ui()
        self.apply()
