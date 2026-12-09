"""Ajustes de un canal de overlay: fuente, posición, tamaño, transición y duración."""

from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QSpinBox, QVBoxLayout)

from core.layers import OVERLAY_POSITIONS


class OverlayDialog(QDialog):
    def __init__(self, engine, n: int, parent=None) -> None:
        super().__init__(parent)
        self.e, self.n = engine, n
        self.setWindowTitle(f"Overlay {n + 1}")
        self.setMinimumWidth(360)
        s = engine.overlay_settings[n]

        self.source = QComboBox()
        self.source.addItem("(vacío)", None)
        for inp in engine.inputs:
            if inp.is_video:
                self.source.addItem(inp.name, inp)
        cur = engine.overlay_input(n)
        self.source.setCurrentIndex(max(0, self.source.findData(cur)) if cur else 0)

        self.pos = QComboBox()
        for key, label in OVERLAY_POSITIONS:
            self.pos.addItem(label, key)
        self.pos.setCurrentIndex(self.pos.findData(s["pos"]))

        self.size = QSpinBox()
        self.size.setRange(5, 100)
        self.size.setSuffix(" % del ancho")
        self.size.setValue(s["size"])

        self.trans = QComboBox()
        for key, name in engine.available_transition_list():
            self.trans.addItem(name, key)
        self.trans.setCurrentIndex(max(0, self.trans.findData(s["key"])))

        self.ms = QSpinBox()
        self.ms.setRange(0, 5000)
        self.ms.setSingleStep(100)
        self.ms.setSuffix(" ms")
        self.ms.setValue(s["ms"])

        form = QFormLayout()
        form.addRow("Fuente", self.source)
        form.addRow("Posición", self.pos)
        form.addRow("Tamaño", self.size)
        form.addRow("Transición", self.trans)
        form.addRow("Duración", self.ms)
        note = QLabel("La posición y el tamaño no afectan a las escenas. "
                      "El tamaño no se usa en «Pantalla completa». Entrada y salida usan la misma transición.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(note)
        lay.addWidget(box)

    def apply(self) -> None:
        e, n = self.e, self.n
        e.set_overlay_options(n, pos=self.pos.currentData(), size=self.size.value(),
                              key=self.trans.currentData() or "cut", ms=self.ms.value())
        e.set_overlay(n, self.source.currentData())
