"""Panel de herramientas de producción: Biblia, Títulos, Subtítulos y Lista de reproducción."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QSlider, QSpinBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
                               QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from core.bible import chapter_jump, load_bible, lookup, neighbor
from core.layers import OVERLAY_POSITIONS
from core.types import TOOL_INPUT_NAMES
from voice_panel import TranscriptTab, VoiceController, VoiceTab

log = logging.getLogger("adv.tools")


def _row(*widgets) -> QHBoxLayout:
    r = QHBoxLayout()
    r.setSpacing(6)
    for w in widgets:
        r.addWidget(w)
    return r


def _btn(text: str, slot) -> QPushButton:
    b = QPushButton(text)
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(lambda *_: slot())
    return b


def _tab(tabs: QTabWidget, name: str) -> QVBoxLayout:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(8, 8, 8, 8)
    lay.setSpacing(6)
    tabs.addTab(w, name)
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
        self.voice_tab, self.transcript_tab = VoiceTab(self), TranscriptTab(self)
        self.addTab(self.voice_tab, "Voz")
        self.addTab(self.transcript_tab, "Dictado")
        self._build_titles()
        self._build_subs()
        self._build_playlist()

    def _poll_credits(self) -> None:
        try:
            self.e.poll_credits()
        except Exception:  # noqa: BLE001
            log.exception("Falló el desplazamiento del pasaje")
            self.e._credits.clear()

    @property
    def voice(self):
        return self.ctl.session

    def show_in_bible(self, ref: str, focus: bool = False) -> None:
        """Carga una referencia en el visor de la pestaña Biblia (no la muestra en Program)."""
        self.ref.setText(ref)
        self.guard(self.bible_search)
        if focus:
            self.setCurrentIndex(0)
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
        lay = _tab(self, "Biblia")
        self.bible_file = QLabel("Sin Biblia cargada")
        self.bible_file.setObjectName("sub")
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
        lay.addLayout(_row(_btn("Cargar Biblia…", lambda: self.guard(self.bible_pick)), self.bible_file))
        lay.addWidget(_note("Biblia completa compatible: descarga Spanish-json.zip de BibleAquifer y selecciónalo aquí sin extraerlo."))
        lay.addWidget(self.ref)
        lay.addWidget(self.verse, 1)
        lay.addLayout(_row(QLabel("Velocidad si el pasaje es largo"), self.speed))
        lay.addLayout(_row(_btn("Cap. -", lambda: self.guard(lambda: self.bible_step(-1, True))),
                           _btn("Cap. +", lambda: self.guard(lambda: self.bible_step(1, True))),
                           _btn("Vers. -", lambda: self.guard(lambda: self.bible_step(-1))),
                           _btn("Vers. +", lambda: self.guard(lambda: self.bible_step(1)))))
        lay.addLayout(_row(_btn("Mostrar", lambda: self.guard(self.bible_show)),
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
        self.t_list = QListWidget()
        for a, b in self.host.cfg.get("titles", []):
            self.t_list.addItem(f"{a}  |  {b}" if b else a)
        self.t_list.itemDoubleClicked.connect(lambda *_: self.guard(self.title_from_list))
        lay.addWidget(self.t1)
        lay.addWidget(self.t2)
        lay.addLayout(_row(_btn("Mostrar", lambda: self.guard(self.title_show)),
                           _btn("Ocultar", lambda: self.e.hide_text("title")),
                           _btn("Guardar", lambda: self.guard(self.title_save)),
                           _btn("Quitar", lambda: self.guard(self.title_remove))))
        lay.addWidget(self.t_list, 1)
        lay.addWidget(_note("Doble clic en uno guardado lo muestra. Sale abajo a la izquierda sobre Program."))

    def _title_text(self) -> str:
        return "\n".join(x for x in (self.t1.text().strip(), self.t2.text().strip()) if x)

    def title_show(self) -> None:
        self.e.show_text("title", self._title_text())
        self.host.save()

    def title_save(self) -> None:
        if not self.t1.text().strip():
            return
        self.host.cfg.setdefault("titles", []).append([self.t1.text().strip(), self.t2.text().strip()])
        self.t_list.addItem(f"{self.t1.text().strip()}  |  {self.t2.text().strip()}" if self.t2.text().strip() else self.t1.text().strip())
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

    # ------------------------------------------------------------ Subtítulos
    def _build_subs(self) -> None:
        lay = _tab(self, "Subtítulos")
        self.subs_file = QLabel("Sin archivo .srt")
        self.subs_file.setObjectName("sub")
        self.subs_clock = QLabel("00:00")
        self.manual = QLineEdit()
        self.manual.setPlaceholderText("Texto suelto para mostrar ahora")
        lay.addLayout(_row(_btn("Cargar .srt…", lambda: self.guard(self.subs_pick)), self.subs_file))
        lay.addLayout(_row(_btn("Iniciar", lambda: self.guard(self.e.subs_start)),
                           _btn("Pausar", self.e.subs_pause), _btn("Detener", self.e.subs_stop), self.subs_clock))
        lay.addWidget(self.manual)
        lay.addLayout(_row(_btn("Mostrar", lambda: self.guard(lambda: self.e.show_text("subs", self.manual.text()))),
                           _btn("Ocultar", lambda: self.e.hide_text("subs"))))
        st = self.host.cfg.setdefault("text_style", {}).setdefault("subs", {})
        self.sz = QSpinBox()
        self.sz.setRange(20, 120)
        self.sz.setValue(int(st.get("size", 56)))
        self.face = QFontComboBox()
        self.face.setCurrentFont(QFont(st.get("face", "Segoe UI")))
        self.bk = QSlider(Qt.Horizontal)
        self.bk.setRange(0, 100)
        self.bk.setValue(int(st.get("bk_opacity", 65)))
        self.pos = QComboBox()
        for key, label in OVERLAY_POSITIONS:
            self.pos.addItem(label, key)
        self.pos.setCurrentIndex(max(self.pos.findData(st.get("pos", "b")), 0))
        for w, sig in ((self.sz, self.sz.valueChanged), (self.face, self.face.currentFontChanged),
                       (self.bk, self.bk.valueChanged), (self.pos, self.pos.currentIndexChanged)):
            sig.connect(lambda *_: self.guard(self.subs_style))
        lay.addLayout(_row(QLabel("Tamaño"), self.sz, self.face))
        lay.addLayout(_row(QLabel("Fondo"), self.bk, self.pos))
        lay.addStretch(1)
        lay.addWidget(_note("El archivo .srt se reproduce con su propio reloj: pulsa Iniciar cuando empiece el audio. "
                            "Los subtítulos automáticos desde la voz todavía no existen."))

    def subs_style(self) -> None:
        """Tamaño, tipografía, fondo y posición del overlay de subtítulos (sirven para .srt y para voz)."""
        self.e.text_style["subs"] = {"size": self.sz.value(), "face": self.face.currentFont().family(),
                                     "bk_opacity": self.bk.value(), "pos": self.pos.currentData()}
        if any(i.name == TOOL_INPUT_NAMES[1] for i in self.e.inputs):  # si aún no existe, toma la posición al crearse
            self.e.set_overlay_options(6, pos=self.pos.currentData())
        if self.e.text_visible("subs"):  # se ve el cambio al instante
            inp = self.e._text_input("subs")
            inp.source.update(self.e._style_settings("subs"))
        self.host.save()

    def subs_pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Archivo de subtítulos", "", "Subtítulos (*.srt);;Todos (*)")
        if path:
            n = self.e.subs_load(path)
            self.subs_file.setText(f"{Path(path).name}  ({n} líneas)")

    # --------------------------------------------------------------- Lista
    def _build_playlist(self) -> None:
        lay = _tab(self, "Lista")
        self.pl = QListWidget()
        for p in self.host.cfg.get("playlist", []):
            if Path(p).is_file():
                self.e.playlist.items.append(p)
                self.pl.addItem(Path(p).name)
        self.pl.itemDoubleClicked.connect(lambda *_: self.guard(self.pl_play))
        self.loop = QCheckBox("Repetir la lista")
        self.loop.toggled.connect(lambda on: setattr(self.e.playlist, "loop", on))
        self._last = -2
        lay.addWidget(self.pl, 1)
        lay.addLayout(_row(_btn("Agregar…", lambda: self.guard(self.pl_add)),
                           _btn("Quitar", lambda: self.guard(self.pl_remove)), self.loop))
        lay.addLayout(_row(_btn("Reproducir", lambda: self.guard(self.pl_play)),
                           _btn("Anterior", lambda: self.guard(lambda: self._pl_go(self.e.playlist_prev))),
                           _btn("Siguiente", lambda: self.guard(lambda: self._pl_go(self.e.playlist_next)))))
        lay.addWidget(_note("Se reproduce en el input «Lista de reproducción», que se agrega a la escena elegida."))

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
        """Una vez por segundo: reloj de subtítulos y fila que suena."""
        if self.e.subs_running() or self._last == -2:
            c = int(self.e.subs_clock())
            self.subs_clock.setText(f"{c // 60:02d}:{c % 60:02d}")
        i = self.e.playlist.index if self.e.playlist.active else -1
        if i != self._last:
            self._last = i
            if i >= 0:
                self.pl.setCurrentRow(i)
