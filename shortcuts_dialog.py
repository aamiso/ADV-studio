"""Ventana para cambiar los atajos de teclado."""

from __future__ import annotations

from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QGridLayout, QKeySequenceEdit, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

import shortcuts


class ShortcutsDialog(QDialog):
    def __init__(self, current: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Atajos de teclado")
        self.resize(460, 520)
        self.edits: dict[str, QKeySequenceEdit] = {}
        grid = QGridLayout()
        for r, (key, label, _default) in enumerate(shortcuts.ACTIONS):
            grid.addWidget(QLabel(label), r, 0)
            ed = QKeySequenceEdit()
            ed.setKeySequence(current.get(key, ""))
            self.edits[key] = ed
            clear = QPushButton("Quitar")
            clear.clicked.connect(lambda *_, ed=ed: ed.clear())
            grid.addWidget(ed, r, 1)
            grid.addWidget(clear, r, 2)
        holder = QWidget()
        holder.setLayout(grid)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        note = QLabel("Clic en la casilla y pulsa la combinación nueva. Los números 1 a 9 siguen eligiendo inputs.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        reset = QPushButton("Restablecer todos")
        reset.clicked.connect(self._reset)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self._ok)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(scroll, 1)
        lay.addWidget(note)
        lay.addWidget(reset)
        lay.addWidget(box)

    def _reset(self) -> None:
        for k, ed in self.edits.items():
            ed.setKeySequence(shortcuts.DEFAULTS[k])

    def mapping(self) -> dict[str, str]:
        return {k: ed.keySequence().toString() for k, ed in self.edits.items()}

    def _ok(self) -> None:
        dup = shortcuts.conflicts(self.mapping())
        if dup:
            names = dict((k, label) for k, label, _ in shortcuts.ACTIONS)
            QMessageBox.warning(self, "Teclas repetidas",
                                "\n".join(f"«{names[a]}» y «{names[b]}» usan la misma tecla." for a, b in dup))
            return
        self.accept()
