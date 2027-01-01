"""Pantalla completa de Biblia: libros y capítulos, versículos del capítulo y salida al aire con vista previa.

Usa el mismo pasaje y los mismos métodos que el panel pequeño (ToolsPanel), así que los dos van a la par.
"""
from __future__ import annotations

from PySide6.QtCore import QMargins, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QStyledItemDelegate, QVBoxLayout, QWidget)

import glass
import verse_card
from core.bible import lookup, norm
from widgets import NativeVideo

LIVE_W, LIVE_H = 384, 216
PV_W, PV_H = 480, 270
SAMPLE = "Porque de tal manera amó Dios al mundo, que ha dado a su Hijo unigénito.\nJuan 3:16"


def _button(text: str, slot, name: str = "small") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(lambda *_: slot())
    return b


class _Wrapped(QStyledItemDelegate):
    """Alto real de un versículo en varias líneas: sin esto Qt los corta con puntos suspensivos."""

    def sizeHint(self, option, index) -> QSize:
        w = option.widget.viewport().width() - 8
        box = option.fontMetrics.boundingRect(0, 0, w - 40, 10000, int(Qt.TextWordWrap), index.data())
        return QSize(w, box.height() + 22)


class _DesignCombo(QComboBox):
    """Lista de diseños que, mientras está abierta, enseña al lado cómo se ve el que se señala."""

    def __init__(self, image_of) -> None:
        super().__init__()
        self.image_of = image_of  # diseño -> QPixmap
        self.peek = QLabel(self, Qt.ToolTip)  # ventanita aparte: queda por encima del video
        self.highlighted.connect(self._show_peek)

    def showPopup(self) -> None:
        super().showPopup()
        self._show_peek(self.currentIndex())

    def hidePopup(self) -> None:
        self.peek.hide()
        super().hidePopup()

    def _show_peek(self, i: int) -> None:
        if not self.view().isVisible() or i < 0:
            return
        self.peek.setPixmap(self.image_of(self.itemData(i)))
        self.peek.adjustSize()
        corner = self.mapToGlobal(self.rect().bottomLeft())
        self.peek.move(corner.x() - self.peek.width() - 12, corner.y() - self.peek.height())
        self.peek.show()


def _column(title: str) -> tuple[QWidget, QVBoxLayout]:
    box = glass.GlassFrame()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(10, 10, 10, 10)
    lay.setSpacing(6)
    lay.addWidget(QLabel(title, objectName="panelTitle"))
    return box, lay


class BibleScreen(QWidget):
    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
        self._bible = None   # la Biblia con la que se armó la lista de libros

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 20, 0)  # hueco para la solapa que lleva a la principal
        root.setSpacing(6)

        left, ll = _column("LIBROS")
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Buscar libro")
        self.filter.textChanged.connect(self._filter_books)
        self.books = QListWidget()
        self.books.currentRowChanged.connect(lambda *_: self._fill_chapters())
        self.chapters = QListWidget()
        self.chapters.setViewMode(QListWidget.IconMode)  # cuadrícula de números
        self.chapters.setResizeMode(QListWidget.Adjust)
        self.chapters.setMovement(QListWidget.Static)
        self.chapters.setGridSize(self.chapters.fontMetrics().size(0, "0000").grownBy(QMargins(10, 8, 10, 8)))
        self.chapters.currentRowChanged.connect(lambda *_: self._fill_verses())
        ll.addWidget(self.filter)
        ll.addWidget(self.books, 3)
        ll.addWidget(QLabel("CAPÍTULOS", objectName="panelTitle"))
        ll.addWidget(self.chapters, 2)
        ll.addWidget(_button("Cargar Biblia…", self._pick))
        left.setFixedWidth(250)

        mid, ml = _column("VERSÍCULOS")
        self.ref = QLineEdit()
        self.ref.setPlaceholderText("Ir a una cita: Juan 3:16  o  Salmos 23:1-3   (Enter)")
        self.ref.returnPressed.connect(self.go_to_ref)
        self.verses = QListWidget()
        self.verses.setWordWrap(True)
        self.verses.setItemDelegate(_Wrapped(self.verses))
        self.verses.setTextElideMode(Qt.ElideNone)
        self.verses.setResizeMode(QListWidget.Adjust)
        self.verses.setSpacing(2)
        self.verses.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.verses.setSelectionMode(QAbstractItemView.ContiguousSelection)
        self.verses.itemSelectionChanged.connect(self._selected)
        self.verses.itemActivated.connect(lambda *_: self.show_verse())  # doble clic o Enter
        ml.addWidget(self.ref)
        ml.addWidget(self.verses, 1)
        ml.addWidget(QLabel("Clic: elegir. Mayús + clic: varios seguidos. Doble clic: mostrar en Program.",
                            objectName="sub"))
        ml.addWidget(QLabel("YA MOSTRADOS (doble clic para volver)", objectName="panelTitle"))
        self.history = QListWidget()
        self.history.setFlow(QListWidget.LeftToRight)  # una tira de citas bajo los versículos
        self.history.setFixedHeight(52)
        self.history.itemActivated.connect(lambda it: self._open(it.text()))
        ml.addWidget(self.history)

        right, rl = _column("EN VIVO (PROGRAM)")
        self.live = NativeVideo()
        self.live.setFixedSize(LIVE_W, LIVE_H)
        rl.addWidget(self.live, 0, Qt.AlignHCenter)
        self.title = QLabel("Elige un versículo")
        self.title.setObjectName("cardTitle")
        self.look = _DesignCombo(self._design_image)
        for key, name in verse_card.LOOKS.items():
            self.look.addItem(name, key)
        self.look.activated.connect(lambda *_: self._set_look())
        show = _button("Mostrar en Program", self.show_verse, "primary")
        show.setMinimumHeight(40)
        steps = QHBoxLayout()
        steps.addWidget(_button("Versículo anterior", lambda: self._step(-1)))
        steps.addWidget(_button("Versículo siguiente", lambda: self._step(1)))
        rl.addWidget(self.title)
        rl.addWidget(self.look)
        rl.addWidget(show)
        rl.addWidget(_button("Ocultar", lambda: self.win.engine.hide_text("bible")))
        rl.addLayout(steps)
        rl.addStretch(1)
        right.setFixedWidth(LIVE_W + 24)

        root.addWidget(left)
        root.addWidget(mid, 1)
        root.addWidget(right)

    def set_live(self, on: bool) -> None:
        """Dibuja Program solo mientras esta pantalla está a la vista, para no gastar video de más."""
        if not on:
            self.live.release_display()
        elif self.win._engine_ok:
            from pylibobs import render_main_texture_letterboxed

            e = self.win.engine
            self.live.set_draw_fn(lambda cx, cy: render_main_texture_letterboxed(e.W, e.H, cx, cy))
            self.live.create_display()

    # -- llenar ---------------------------------------------------------
    def refresh(self) -> None:
        """Al entrar a la pantalla: la Biblia, el diseño y el pasaje pueden haber cambiado en la principal."""
        self.look.setCurrentIndex(self.look.findData(self.win.engine.verse_look()))
        bible = self.win.engine.bible
        if bible is not self._bible:
            self._bible = bible
            self.books.blockSignals(True)
            self.books.clear()
            self.books.addItems(list(bible or {}))
            self.books.blockSignals(False)
            self.chapters.clear()
            self.verses.clear()
            self.history.clear()
        p = self.win.tools.passage
        if bible and p is not None:
            self._select(p)
        elif bible and self.books.currentRow() < 0:
            self.books.setCurrentRow(0)
        if not bible:
            self.title.setText("Primero carga una Biblia (botón de abajo)")

    def _filter_books(self, text: str) -> None:
        for i in range(self.books.count()):
            it = self.books.item(i)
            it.setHidden(norm(text) not in norm(it.text()))

    def _book(self) -> str | None:
        it = self.books.currentItem()
        return it.text() if it else None

    def _fill_chapters(self) -> None:
        book = self._book()
        self.chapters.blockSignals(True)
        self.chapters.clear()
        for c in sorted(self._bible.get(book, {})) if book else []:
            it = QListWidgetItem(str(c))
            it.setTextAlignment(Qt.AlignCenter)
            self.chapters.addItem(it)
        self.chapters.blockSignals(False)
        self.chapters.setCurrentRow(0)

    def _fill_verses(self) -> None:
        book, c = self._book(), self.chapters.currentItem()
        self.verses.clear()
        if not book or not c:
            return
        for v, text in sorted(self._bible[book][int(c.text())].items()):
            it = QListWidgetItem(f"{v}   {text}")
            it.setData(Qt.UserRole, v)
            self.verses.addItem(it)

    # -- elegir y mostrar ----------------------------------------------
    def _select(self, p) -> None:
        found = self.books.findItems(p.book, Qt.MatchExactly)
        if not found:
            return
        self.books.setCurrentItem(found[0])
        chap = self.chapters.findItems(str(p.chapter), Qt.MatchExactly)
        if chap:
            self.chapters.setCurrentItem(chap[0])
        self.verses.blockSignals(True)
        for i in range(self.verses.count()):
            it = self.verses.item(i)
            if p.v1 <= it.data(Qt.UserRole) <= p.v2:
                if it.data(Qt.UserRole) == p.v1:
                    self.verses.setCurrentItem(it)
                    self.verses.scrollToItem(it, QAbstractItemView.PositionAtCenter)
                it.setSelected(True)
        self.verses.blockSignals(False)
        self._use(p)

    def _selected(self) -> None:
        nums = sorted(i.data(Qt.UserRole) for i in self.verses.selectedItems())
        if not nums:
            return
        end = f"-{nums[-1]}" if len(nums) > 1 else ""
        p = lookup(self._bible, f"{self._book()} {self.chapters.currentItem().text()}:{nums[0]}{end}")
        if p is not None:
            self._use(p)

    def _use(self, p) -> None:
        self.win.tools.passage = p
        self.win.tools.ref.setText(p.title)
        self.win.tools.verse.setPlainText(f"{p.title}\n\n{p.text}")
        self.title.setText(p.title)

    def _design_image(self, look: str) -> QPixmap:
        pm = QPixmap(PV_W, PV_H)
        pm.fill(QColor("#3a3f4a"))  # hace de video de fondo
        p, e = self.win.tools.passage, self.win.engine
        saved = ((e.text_style.get("bible") or {}).get("looks") or {}).get(look)
        text = p.overlay_text if p is not None else SAMPLE
        img = verse_card.render(verse_card.paginate(text, look, saved)[0], look, 1920, 1080, saved)
        if img is not None:
            painter = QPainter(pm)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawImage(pm.rect(), img)
            painter.end()
        return pm

    def go_to_ref(self) -> None:
        self._open(self.ref.text())

    def _open(self, ref: str) -> None:
        p = lookup(self._bible, ref) if self._bible else None
        if p is None:
            self.title.setText("No se encontró ese pasaje. Ejemplo: Juan 3:16")
            return
        self.filter.clear()
        self._select(p)

    def _step(self, step: int) -> None:
        if self.win.tools.passage is None:
            return
        self.win.tools.guard(lambda: self.win.tools.bible_step(step))  # si está al aire, cambia en vivo
        self._select(self.win.tools.passage)

    def show_verse(self) -> None:
        p = self.win.tools.passage
        if p is None:
            return
        self.win.tools.guard(self.win.tools.bible_show)
        if not self.history.findItems(p.title, Qt.MatchExactly):
            self.history.insertItem(0, p.title)

    def _set_look(self) -> None:
        tab = self.win.tools.voice_tab
        tab.look.setCurrentIndex(tab.look.findData(self.look.currentData()))
        self.win.tools.guard(tab.set_look)

    def _pick(self) -> None:
        self.win.tools.guard(self.win.tools.bible_pick)
        self.refresh()
