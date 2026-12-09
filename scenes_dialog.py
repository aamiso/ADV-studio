"""Ventana para armar escenas: varias fuentes por escena, orden de capas, ocultar y bloquear."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPushButton, QVBoxLayout)


class ScenesDialog(QDialog):
    """No bloquea la ventana principal: así se puede mover cada fuente en la Vista previa mientras está abierta.
    `host` es la ventana principal (avisa de los cambios para refrescar mosaicos, vista previa y guardado)."""

    def __init__(self, engine, host, parent=None) -> None:
        super().__init__(parent)
        self.e, self.host = engine, host
        self.setWindowTitle("Escenas")
        self.setMinimumSize(560, 380)

        self.scene_list = QListWidget()
        self.item_list = QListWidget()
        self.scene_list.currentRowChanged.connect(self._scene_picked)
        self.item_list.currentRowChanged.connect(self._item_picked)
        self.item_list.itemChanged.connect(self._item_checked)

        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(QLabel("Escenas"))
        left.addWidget(self.scene_list, 1)
        right.addWidget(QLabel("Fuentes de la escena (la de arriba se ve encima)"))
        right.addWidget(self.item_list, 1)
        self.hint = QLabel("")
        self.hint.setObjectName("sub")
        self.hint.setWordWrap(True)
        right.addWidget(self.hint)

        self._row(left, [("Nueva", self.on_new), ("Duplicar", self.on_dup),
                         ("Renombrar", self.on_rename), ("Eliminar", self.on_delete)])
        self.add_btn = QPushButton("Agregar fuente")
        self.add_btn.clicked.connect(self.on_add)
        self.lock_btn = QPushButton("Bloquear")
        self.lock_btn.clicked.connect(self.on_lock)
        self._row(right, [(None, self.add_btn), (None, self.lock_btn)])
        self._row(right, [("Subir", lambda: self.on_move(1)), ("Bajar", lambda: self.on_move(-1)),
                          ("Ajustar a pantalla", self.on_fit), ("Quitar", self.on_remove)])

        main = QHBoxLayout(self)
        main.addLayout(left, 1)
        main.addLayout(right, 2)
        self.refresh()

    def _row(self, lay, buttons) -> None:
        row = QHBoxLayout()
        for text, slot in buttons:
            b = slot if text is None else QPushButton(text)
            if text is not None:
                b.clicked.connect(lambda *_, s=slot: s())
            row.addWidget(b)
        lay.addLayout(row)

    # -- estado -----------------------------------------------------------------
    def scene(self):
        r = self.scene_list.currentRow()
        return self.e.scenes[r] if 0 <= r < len(self.e.scenes) else None

    def entry(self):
        sc, r = self.scene(), self.item_list.currentRow()
        if sc is None or not 0 <= r < len(sc.entries):
            return None
        return sc.entries[len(sc.entries) - 1 - r]  # la lista muestra primero lo de arriba

    def select_scene(self, sc) -> None:
        if sc in self.e.scenes:
            self.scene_list.setCurrentRow(self.e.scenes.index(sc))

    def refresh(self) -> None:
        keep_sc, keep_en = self.scene(), self.e.selected_entry
        self.scene_list.blockSignals(True)
        self.scene_list.clear()
        for s in self.e.scenes:
            self.scene_list.addItem(s.name)
        if keep_sc in self.e.scenes:
            self.scene_list.setCurrentRow(self.e.scenes.index(keep_sc))
        elif self.e.scenes:
            self.scene_list.setCurrentRow(0)
        self.scene_list.blockSignals(False)
        self._fill_items(keep_en)

    def _fill_items(self, select=None) -> None:
        sc = self.scene()
        self.item_list.blockSignals(True)
        self.item_list.clear()
        for e in reversed(sc.entries if sc else []):
            it = QListWidgetItem(e.name + ("   (bloqueado)" if e.locked else ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if e.visible else Qt.Unchecked)
            self.item_list.addItem(it)
        if sc and select in sc.entries:
            self.item_list.setCurrentRow(len(sc.entries) - 1 - sc.entries.index(select))
        self.item_list.blockSignals(False)
        en = self.entry()
        self.lock_btn.setText("Desbloquear" if en and en.locked else "Bloquear")
        self.add_btn.setEnabled(sc is not None)
        self.hint.setText("" if sc else "Crea una escena con «Nueva».")

    # -- eventos de las listas ------------------------------------------------------
    def _scene_picked(self, _row: int) -> None:
        sc = self.scene()
        self.e.selected_entry = None
        self._fill_items()
        if sc is not None:
            self.host.on_select_input(sc)  # la manda a Vista previa para poder moverle las fuentes

    def _item_picked(self, _row: int) -> None:
        self.e.selected_entry = self.entry()
        self.lock_btn.setText("Desbloquear" if self.e.selected_entry and self.e.selected_entry.locked else "Bloquear")
        self.host.scenes_touched(save=False)

    def _item_checked(self, item: QListWidgetItem) -> None:
        sc, row = self.scene(), self.item_list.row(item)
        if sc is not None and 0 <= row < len(sc.entries):
            self.e.scene_set_visible(sc, sc.entries[len(sc.entries) - 1 - row], item.checkState() == Qt.Checked)
            self.host.scenes_touched()

    # -- botones ------------------------------------------------------------------------
    def on_new(self) -> None:
        sc = self.e.new_scene()
        self.host.scene_added(sc)
        self.refresh()
        self.select_scene(sc)

    def on_dup(self) -> None:
        sc = self.scene()
        if sc is not None:
            new = self.e.duplicate_scene(sc)
            self.host.scene_added(new)
            self.refresh()
            self.select_scene(new)

    def on_rename(self) -> None:
        sc = self.scene()
        if sc is None:
            return
        name, ok = QInputDialog.getText(self, "Renombrar escena", "Nombre:", text=sc.name)
        if ok and name.strip():
            self.e.rename_scene(sc, name)
            self.host.scenes_touched(structure=True)
            self.refresh()

    def on_delete(self) -> None:
        sc = self.scene()
        if sc is None:
            return
        if sc is self.e.program or len(self.e.scenes) < 2:
            QMessageBox.information(self, "No se puede eliminar",
                                    "Esa escena está en vivo, o es la única. Cambia a otra o crea otra antes.")
            return
        if QMessageBox.question(self, "Eliminar escena", f"¿Eliminar «{sc.name}»? Las fuentes no se borran.") != QMessageBox.Yes:
            return
        self.host.scene_removing(sc)
        self.e.remove_scene(sc)
        self.refresh()
        self.host.scenes_touched(structure=True)

    def on_add(self) -> None:
        sc = self.scene()
        videos = [i for i in self.e.inputs if i.is_video]
        if sc is None:
            return
        if not videos:
            QMessageBox.information(self, "Sin fuentes", "Primero agrega un input de video con «Agregar input».")
            return
        menu = QMenu(self)
        for inp in videos:
            menu.addAction(inp.name, lambda inp=inp: self._add(sc, inp))
        menu.exec(self.add_btn.mapToGlobal(self.add_btn.rect().bottomLeft()))

    def _add(self, sc, inp) -> None:
        entry = self.e.scene_add(sc, inp)
        self._fill_items(entry)
        self.host.scenes_touched()

    def on_remove(self) -> None:
        sc, en = self.scene(), self.entry()
        if sc and en:
            self.e.scene_remove(sc, en)
            self._fill_items()
            self.host.scenes_touched()

    def on_move(self, delta: int) -> None:
        sc, en = self.scene(), self.entry()
        if sc and en:
            self.e.scene_move(sc, en, delta)
            self._fill_items(en)
            self.host.scenes_touched()

    def on_lock(self) -> None:
        sc, en = self.scene(), self.entry()
        if sc and en:
            self.e.scene_set_locked(sc, en, not en.locked)
            self._fill_items(en)
            self.host.scenes_touched()

    def on_fit(self) -> None:
        en = self.entry()
        if en:
            self.e.reset_transform(en)
            self.host.scenes_touched()
