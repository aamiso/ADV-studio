"""Opciones avanzadas del audio: a qué bus va cada canal y qué mezcla se graba o se transmite."""

from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QLabel,
                               QVBoxLayout)

from audio import BUS_NAMES


class BusesDialog(QDialog):
    def __init__(self, engine, parent=None) -> None:
        super().__init__(parent)
        self.e = engine
        self.setWindowTitle("Buses de audio")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)

        grid = QGridLayout()
        grid.addWidget(QLabel("Canal"), 0, 0)
        for bus, name in enumerate(BUS_NAMES):
            grid.addWidget(QLabel(name), 0, bus + 1)
        chans = [i for i in engine.inputs if i.audio_enabled]
        for r, inp in enumerate(chans, 1):
            grid.addWidget(QLabel(inp.name), r, 0)
            mask = inp.buses if inp.buses is not None else 1
            for bus in range(len(BUS_NAMES)):
                cb = QCheckBox()
                cb.setChecked(bool(mask & (1 << bus)))
                cb.toggled.connect(lambda on, inp=inp, bus=bus: engine.set_route(inp, bus, on))
                grid.addWidget(cb, r, bus + 1)
        if not chans:
            grid.addWidget(QLabel("Todavía no hay canales con sonido."), 1, 0, 1, 4)
        lay.addLayout(grid)

        form = QFormLayout()
        self.stream = self._combo("stream_bus")
        self.rec = self._combo("rec_bus")
        form.addRow("Audio de la transmisión", self.stream)
        form.addRow("Audio de la grabación", self.rec)
        lay.addLayout(form)
        note = QLabel("M es el Master: lo que sale por defecto. Manda un canal solo a A para grabarlo aparte de "
                      "lo que se transmite. Los cambios de salida se aplican al empezar a grabar o transmitir.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        lay.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(self.accept)
        box.accepted.connect(self.accept)
        box.button(QDialogButtonBox.Close).clicked.connect(self.accept)
        lay.addWidget(box)

    def _combo(self, key: str) -> QComboBox:
        c = QComboBox()
        for bus, label in enumerate(("Master (M)", "Bus A", "Bus B")):
            c.addItem(label, bus)
        c.setCurrentIndex(max(c.findData(int(self.e.cfg.get(key, 0))), 0))
        c.currentIndexChanged.connect(lambda _i, key=key, c=c: self.e.cfg.__setitem__(key, c.currentData()))
        return c
