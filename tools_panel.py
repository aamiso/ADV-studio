"""Panel de herramientas de producción: detección de voz con Biblia, Títulos y Lista de reproducción."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QSizePolicy,
                               QPlainTextEdit, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

import fluent_ui
from core.bible import chapter_jump, load_bible, lookup, neighbor
from voice_panel import VoiceController, VoiceTab

log = logging.getLogger("adv.tools")


def _row(*widgets) -> QHBoxLayout:
    r = QHBoxLayout()
    r.setSpacing(6)
    for w in widgets:
        r.addWidget(w)
    return r


def _btn(text: str, slot) -> QPushButton:
    b = fluent_ui.button(text, size="small")
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(lambda *_: slot())
    return b


def _tab(tabs: QTabWidget, name: str) -> QVBoxLayout:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(8, 8, 8, 8)
    lay.setSpacing(6)
    scroll = QScrollArea()  # en ventanas bajas se desplaza, en vez de empujar lo que tiene arriba
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setWidget(w)
    tabs.addTab(scroll, name)
    return lay


def _note(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sub")
    lab.setWordWrap(True)
    return lab


class ToolsPanel(QTabWidget):
    def __init__(self, host) -> None:
        super().__init__()
        self.host = host
        self.e = host.engine
        self.passage = None
        self.e.text_style = host.cfg.setdefault("text_style", {})
        self.setUsesScrollButtons(True)
        self._cred = QTimer(self)  # mueve los pasajes largos; sin créditos activos no hace casi nada
        self._cred.setInterval(40)
        self._cred.timeout.connect(self._poll_credits)
        self._cred.start()
        self._build_bible()
        self.ctl = VoiceController(host, self)
        self.voice_tab = VoiceTab(self, self.bible_box)
        self.addTab(self.voice_tab, "Detección de voz")
        self._build_titles()
        self._build_playlist()
        self._build_config()

    def _poll_credits(self) -> None:
        try:
            self.e.poll_credits()
        except Exception:  # noqa: BLE001
            log.exception("Falló el desplazamiento del pasaje")
            self.e._pages = None

    @property
    def voice(self):
        return self.ctl.session

    def show_in_bible(self, ref: str, focus: bool = False) -> None:
        """Carga una referencia en el visor de la Biblia (no la muestra en Program)."""
        self.ref.setText(ref)
        self.guard(self.bible_search)
        if focus:
            self.setCurrentWidget(self.voice_tab)
            self.voice_tab.open_settings("biblia")
            self.ref.setFocus()

    def guard(self, fn):
        """Los errores se muestran como aviso, nunca tumban la app."""
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            log.exception("Error en el panel de herramientas")
            QMessageBox.warning(self, "Herramientas", str(exc))

    # ---------------------------------------------------------------- Biblia
    def _build_bible(self) -> None:
        self.bible_box = QWidget()
        lay = QVBoxLayout(self.bible_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.bible_file = QLabel("Sin Biblia cargada")
        self.bible_file.setObjectName("sub")
        self.bible_file.setWordWrap(True)
        self.ref = QLineEdit()
        self.ref.setPlaceholderText("Juan 3:16  o  Salmos 23:1-3")
        self.ref.returnPressed.connect(lambda: self.guard(self.bible_search))
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.2, 2.0)
        self.speed.setSingleStep(0.1)
        self.speed.setSuffix(" líneas/s")
        self.speed.setValue(float(self.host.cfg.get("credits_speed", 0.7)))
        self.speed.valueChanged.connect(self._set_speed)
        self.e.credits_speed = self.speed.value()
        self.verse = QPlainTextEdit()
        self.verse.setReadOnly(True)
        self.verse.setFixedHeight(110)
        lay.addLayout(_row(_btn("Cargar Biblia…", lambda: self.guard(self.bible_pick)), self.bible_file))
        lay.addWidget(self.ref)
        lay.addWidget(self.verse)
        lay.addLayout(_row(_btn("Cap. -", lambda: self.guard(lambda: self.bible_step(-1, True))),
                           _btn("Cap. +", lambda: self.guard(lambda: self.bible_step(1, True))),
                           _btn("Vers. -", lambda: self.guard(lambda: self.bible_step(-1))),
                           _btn("Vers. +", lambda: self.guard(lambda: self.bible_step(1)))))
        lay.addLayout(_row(_btn("Mostrar en Program", lambda: self.guard(self.bible_show)),
                           _btn("Ocultar", lambda: self.e.hide_text("bible"))))
        path = self.host.cfg.get("bible_path")
        if path and Path(path).is_file():
            try:
                self._set_bible(path)
            except Exception:  # noqa: BLE001
                log.exception("No se pudo cargar la Biblia guardada")

    def _set_bible(self, path: str) -> None:
        self.e.bible = load_bible(path)
        self.host.cfg["bible_path"] = path
        n = len(self.e.bible)
        self.bible_file.setText(f"{Path(path).name}  ({n} libros)" + ("" if n == 66 else "  aviso: se esperaban 66"))

    def _set_speed(self, v: float) -> None:
        self.e.credits_speed = v
        self.host.cfg["credits_speed"] = v

    def bible_pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Archivo de la Biblia", "", "Biblia completa o archivo (*.zip *.json *.txt);;Todos (*)")
        if path:
            self._set_bible(path)
            self.host.save()

    def bible_search(self) -> None:
        if not self.e.bible:
            raise RuntimeError("Primero carga el archivo de la Biblia (botón «Cargar Biblia…»).")
        self.passage = lookup(self.e.bible, self.ref.text())
        if self.passage is None:
            self.verse.setPlainText("No se encontró ese pasaje. Escribe, por ejemplo: Juan 3:16")
            return
        self.verse.setPlainText(f"{self.passage.title}\n\n{self.passage.text}")

    def bible_step(self, step: int, chapter: bool = False) -> None:
        if self.passage is None:
            self.bible_search()
        if self.passage is None or not self.e.bible:
            return
        nxt = (chapter_jump if chapter else neighbor)(self.e.bible, self.passage, step)
        if nxt is not None:
            self.passage = nxt
            self.ref.setText(nxt.title)
            self.verse.setPlainText(f"{nxt.title}\n\n{nxt.text}")
            if self.e.text_visible("bible"):  # si ya está al aire, cambia de versículo en vivo
                self.bible_show()

    def bible_show(self) -> None:
        if self.passage is None:
            self.bible_search()
        if self.passage is not None:
            self.e.show_text("bible", self.passage.overlay_text)
            self.host.save()

    # --------------------------------------------------------------- Títulos
    def _build_titles(self) -> None:
        lay = _tab(self, "Títulos")
        self.t1, self.t2 = QLineEdit(), QLineEdit()
        self.t1.setPlaceholderText("Nombre")
        self.t2.setPlaceholderText("Cargo o información")
        for w in (self.t1, self.t2):
            w.returnPressed.connect(lambda: self.guard(self.title_show))
            lay.addWidget(w)
        show = _btn("Mostrar en Program", lambda: self.guard(self.title_show))
        show.setObjectName("primary")
        show.setMinimumHeight(36)
        lay.addWidget(show)
        lay.addLayout(_row(_btn("Ocultar", lambda: self.e.hide_text("title")),
                           _btn("Guardar", lambda: self.guard(self.title_save))))
        lay.addWidget(QLabel("GUARDADOS (doble clic para mostrar)", objectName="panelTitle"))
        self.t_list = QListWidget()
        for a, b in self.host.cfg.get("titles", []):
            self.t_list.addItem(f"{a}\n{b}" if b else a)
        self.t_list.itemDoubleClicked.connect(lambda *_: self.guard(self.title_from_list))
        lay.addWidget(self.t_list, 1)
        remove = _btn("Quitar", lambda: self.guard(self.title_remove))
        remove.setEnabled(False)
        self.t_list.itemSelectionChanged.connect(lambda: remove.setEnabled(bool(self.t_list.selectedItems())))
        lay.addLayout(_row(remove, _btn("Configuración", lambda: self.voice_tab.open_settings("titulos"))))
        for b in lay.parentWidget().findChildren(QPushButton):  # todos a lo ancho
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _title_text(self) -> str:
        return "\n".join(x for x in (self.t1.text().strip(), self.t2.text().strip()) if x)

    def title_show(self) -> None:
        self.e.show_text("title", self._title_text())
        self.host.save()

    def title_save(self) -> None:
        if not self.t1.text().strip():
            return
        self.host.cfg.setdefault("titles", []).append([self.t1.text().strip(), self.t2.text().strip()])
        self.t_list.addItem(f"{self.t1.text().strip()}\n{self.t2.text().strip()}" if self.t2.text().strip() else self.t1.text().strip())
        self.host.save()

    def title_remove(self) -> None:
        r = self.t_list.currentRow()
        if r >= 0:
            del self.host.cfg["titles"][r]
            self.t_list.takeItem(r)
            self.host.save()

    def title_from_list(self) -> None:
        r = self.t_list.currentRow()
        if r >= 0:
            self.t1.setText(self.host.cfg["titles"][r][0])
            self.t2.setText(self.host.cfg["titles"][r][1])
            self.title_show()

    # --------------------------------------------------------------- Lista
    def _build_playlist(self) -> None:
        self.pl_dlg = QDialog(self)  # antes era una pestaña; se abre desde Configuración
        self.pl_dlg.setWindowTitle("Lista de reproducción")
        self.pl_dlg.resize(420, 460)
        lay = QVBoxLayout(self.pl_dlg)
        self.pl = QListWidget()
        for p in self.host.cfg.get("playlist", []):
            if Path(p).is_file():
                self.e.playlist.items.append(p)
                self.pl.addItem(Path(p).name)
        self.pl.itemDoubleClicked.connect(lambda *_: self.guard(self.pl_play))
        self.loop = fluent_ui.switch("Repetir la lista")
        self.loop.toggled.connect(lambda on: setattr(self.e.playlist, "loop", on))
        self._last = -2
        lay.addWidget(self.pl, 1)
        lay.addLayout(_row(_btn("Agregar…", lambda: self.guard(self.pl_add)),
                           _btn("Quitar", lambda: self.guard(self.pl_remove)), self.loop))
        lay.addLayout(_row(_btn("Reproducir", lambda: self.guard(self.pl_play)),
                           _btn("Anterior", lambda: self.guard(lambda: self._pl_go(self.e.playlist_prev))),
                           _btn("Siguiente", lambda: self.guard(lambda: self._pl_go(self.e.playlist_next)))))
        lay.addWidget(_note("Se reproduce en el input «Lista de reproducción», que se agrega a la escena elegida."))

    # --------------------------------------------------------------- Configuración
    def _build_config(self) -> None:
        lay = _tab(self, "Ajustes")
        for title, items in (("BIBLIA Y VOZ", (("Biblia", "biblia"), ("Texto de la Biblia", "texto"),
                                               ("Opciones de voz", "opciones"))),
                             ("TÍTULOS", (("Diseño de títulos", "titulos"),))):
            lay.addWidget(QLabel(title, objectName="panelTitle"))
            for text, page in items:
                lay.addWidget(_btn(text, lambda p=page: self.voice_tab.open_settings(p)))
        lay.addWidget(QLabel("PROGRAMA", objectName="panelTitle"))
        lay.addWidget(_btn("Lista de reproducción", self.open_playlist))
        lay.addWidget(_btn("Ajustes generales", self.host.on_settings))
        lay.addStretch(1)
        for b in lay.parentWidget().findChildren(QPushButton):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(34)

    def open_playlist(self) -> None:
        self.pl_dlg.show()
        self.pl_dlg.raise_()
        self.pl_dlg.activateWindow()

    def pl_add(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Videos o audios", "",
                                                "Medios (*.mp4 *.mkv *.mov *.avi *.webm *.mp3 *.wav *.m4a);;Todos (*)")
        for f in files:
            self.e.playlist.items.append(f)
            self.pl.addItem(Path(f).name)
        self.host.cfg["playlist"] = list(self.e.playlist.items)
        self.host.save()

    def pl_remove(self) -> None:
        r = self.pl.currentRow()
        if r >= 0:
            self.e.playlist.remove(r)
            self.pl.takeItem(r)
            self.host.cfg["playlist"] = list(self.e.playlist.items)
            self.host.save()

    def pl_play(self) -> None:
        if not self.e.playlist.items:
            raise RuntimeError("La lista está vacía. Usa «Agregar…».")
        self.host.ensure_playlist_tile()
        self._pl_go(lambda: self.e.playlist_play(max(self.pl.currentRow(), 0)))

    def _pl_go(self, fn) -> None:
        self.host.ensure_playlist_tile()
        fn()
        self.host._refresh()

    def tick(self) -> None:
        """Una vez por segundo: marca en la lista el video que suena."""
        i = self.e.playlist.index if self.e.playlist.active else -1
        if i != self._last:
            self._last = i
            if i >= 0:
                self.pl.setCurrentRow(i)
