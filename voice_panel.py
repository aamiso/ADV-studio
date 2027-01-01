"""Pestañas Voz y Transcripción del panel de herramientas. El reconocimiento corre en hilos; aquí solo se lee su estado."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QTabWidget, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QListWidget, QProgressBar, QPushButton, QStackedWidget, QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget)

import config
import fluent_ui
import verse_card
import glass
from core import speech
from core.voice import VoiceSession

log = logging.getLogger("adv.voice")


class _SideTabs(QWidget):
    """Menú de secciones a la izquierda y la página a la derecha, en dos paneles como el resto de la app."""

    def __init__(self) -> None:
        super().__init__()
        self.stack = QStackedWidget()
        self.menu = QListWidget()
        self.menu.setFixedWidth(170)
        self.menu.currentRowChanged.connect(self.stack.setCurrentIndex)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        for w, stretch in ((self.menu, 0), (self.stack, 1)):
            box = glass.GlassFrame() if fluent_ui.on() else QFrame()
            inner = QVBoxLayout(box)
            inner.setContentsMargins(6, 6, 6, 6)
            inner.addWidget(w)
            lay.addWidget(box, stretch)

    def addTab(self, w, label: str) -> None:
        self.stack.addWidget(w)
        self.menu.addItem(label)
        if self.stack.count() == 1:
            self.menu.setCurrentRow(0)

    def setCurrentIndex(self, i: int) -> None:
        self.menu.setCurrentRow(i)


def _btn(text: str, slot) -> QPushButton:
    b = fluent_ui.button(text, size="small")
    b.setObjectName("small")
    b.setFocusPolicy(Qt.NoFocus)
    b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # el botón se ajusta al panel; nunca lo ensancha
    b.clicked.connect(lambda *_: slot())
    return b


def _row(*ws) -> QHBoxLayout:
    r = QHBoxLayout()
    r.setSpacing(6)
    for w in ws:
        r.addWidget(w)
    return r


def _note(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sub")
    lab.setWordWrap(True)
    lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
    return lab


class VoiceController:
    """Estado compartido: sesión de voz, reloj de lectura y descarga del modelo. La captura la inicia Configuración."""

    def __init__(self, host, panel) -> None:
        self.host, self.panel = host, panel
        self.session = VoiceSession(host.engine)
        self.timer = QTimer(panel)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.poll)
        self.dl_progress, self.dl_error, self.dl_thread = 0.0, "", None
        self.dl_cancel = threading.Event()

    @property
    def cfg(self) -> dict:
        return self.host.cfg

    def model_dir(self) -> Path:
        custom = self.cfg.get("voice_model_dir")
        return Path(custom) if custom else config.config_dir() / "models" / speech.MODEL_NAME

    # -- de dónde se escucha ---------------------------------------------------------
    def sources(self) -> list[tuple[str, str]]:
        """(clave, nombre): micrófonos del mezclador (sin abrir nada más) y dispositivos directos."""
        out = [(f"in:{i.name}", i.name) for i in self.host.engine.inputs
               if i.is_audio and i.audio_enabled and not i.tool] if self.host._engine_ok else []
        out += [(f"dev:{idx}", f"Dispositivo directo: {name}") for idx, name in speech.input_devices()]
        return out

    def source_key(self) -> str | None:
        keys = [k for k, _ in self.sources()]
        cur = self.cfg.get("voice_input")
        if cur in keys:
            return cur
        old = self.cfg.get("voice_device")  # configuración de la versión anterior
        if old is not None and f"dev:{old}" in keys:
            return f"dev:{old}"
        return keys[0] if keys else None

    def source_name(self) -> str:
        key = self.source_key()
        return dict(self.sources()).get(key, "Ninguno") if key else "Ninguno"

    def start(self) -> bool:
        """Empieza a escuchar el micrófono elegido. Devuelve False (con aviso) si no se puede."""
        s = self.session
        key = self.source_key()
        if key is None:
            QMessageBox.information(self.panel, "Voz", "No hay micrófono. Agrega un input de audio o conecta un dispositivo.")
            return False
        if not speech.model_ready(self.model_dir()):
            QMessageBox.information(self.panel, "Voz", "Falta el modelo de voz. En la pestaña Voz, abajo, pulsa "
                                    "«Descargar modelo» (unos 39 MB) o «Elegir carpeta…».")
            return False
        s.detect = self.cfg.get("voice_detect", True)
        s.live_subs = self.cfg.get("voice_live_subs", False)
        sens = int(self.cfg.get("voice_sens", 50))
        if s.listening:
            s.stop()  # un solo reconocedor a la vez: nunca dos capturas
            s.speech._thread.join(2)
        if key.startswith("in:"):
            inp = next((i for i in self.host.engine.inputs if i.name == key[3:]), None)
            engine = speech.SpeechEngine(self.model_dir(), sensitivity=sens, source=inp.source, gate=True)
        else:
            engine = speech.SpeechEngine(self.model_dir(), int(key[4:]), sens, gate=True)
        s.start(engine)
        self.timer.start()
        return True

    def stop(self) -> None:
        self.session.stop()

    def poll(self) -> None:
        s = self.session
        s.confirm = bool(self.cfg.get("voice_confirm", True))
        if s.speech is not None:
            s.speech.sensitivity = int(self.cfg.get("voice_sens", 50))
        was_listening = s.listening
        changed = s.poll()
        self.panel.voice_tab.refresh(changed)
        downloading = self.dl_thread is not None and self.dl_thread.is_alive()
        if not was_listening and not s.listening and not downloading:  # un último turno recoge "Detenido"
            self.timer.stop()

    # -- descarga del modelo (solo si el usuario lo pide) ------------------------------
    def download(self) -> None:
        if self.dl_thread is not None and self.dl_thread.is_alive():
            return
        self.dl_progress, self.dl_error = 0.0, ""
        self.dl_cancel.clear()

        def work() -> None:
            try:
                speech.download_model(config.config_dir() / "models", lambda f: setattr(self, "dl_progress", f),
                                      cancel=self.dl_cancel)
                self.dl_progress = 1.0
            except Exception as exc:  # noqa: BLE001
                log.warning("No se pudo descargar el modelo: %s", exc)
                self.dl_error = str(exc)

        self.dl_thread = threading.Thread(target=work, name="modelo", daemon=True)
        self.dl_thread.start()
        self.timer.start()


def _card(kind: str = "") -> tuple[QFrame, QVBoxLayout]:
    if fluent_ui.on():
        f = glass.GlassFrame(radius=10.0, alpha=150)
        f.setKind(kind)
    else:
        f = QFrame()
        f.setObjectName("card")
    f.setProperty("kind", kind)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(8, 6, 8, 6)
    lay.setSpacing(4)
    return f, lay


def _title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("panelTitle")
    return lab


def _wrapped(text: str, name: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    if name:
        lab.setObjectName(name)
    return lab


class VoiceTab(QScrollArea):
    """Detección de voz: micrófono y estado arriba, texto en reconocimiento, referencias, Biblia y textos ya
    reconocidos. Lo que sobra queda abajo, en Opciones, y se llega con el desplazamiento vertical."""

    def __init__(self, panel, bible_box: QWidget) -> None:
        super().__init__()
        self.panel, self.c = panel, panel.ctl
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        # 1. estado del micrófono y el botón principal
        head, hl = _card()
        self.status = QLabel("Detenido")
        self.status.setObjectName("cardTitle")
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.mic = _wrapped("", "sub")
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(6)
        self.go = QPushButton("Iniciar escucha")
        self.go.setObjectName("primary")
        self.go.setMinimumHeight(36)
        self.go.setFocusPolicy(Qt.NoFocus)
        self.go.clicked.connect(lambda *_: self.toggle())
        hl.addWidget(self.status)
        hl.addWidget(self.mic)
        hl.addWidget(self.level)
        hl.addWidget(self.go)
        lay.addWidget(head)

        self.look = QComboBox()
        for key, name in verse_card.LOOKS.items():
            self.look.addItem(name, key)
        self.look.setCurrentIndex(self.look.findData(panel.e.verse_look()))
        self.look.activated.connect(lambda *_: self.set_look())
        row = QHBoxLayout()
        row.addWidget(_title("DISEÑO"))
        row.addWidget(self.look, 1)
        lay.addLayout(row)

        # 2. lo que está al aire y lo que se está oyendo
        self.onair, ol = _card("onair")
        self.onair_text = _wrapped("")
        ol.addWidget(_title("EN PROGRAM (TEXTO DE VOZ)"))
        ol.addWidget(self.onair_text)
        ol.addWidget(_btn("Quitar de Program", self.unpin))
        self.onair.hide()
        lay.addWidget(self.onair)
        live, ll = _card("live")
        ll.addWidget(_title("RECONOCIENDO AHORA"))
        self.now = _wrapped("…", "liveText")
        self.now.setMinimumHeight(40)  # dos líneas: la lista de abajo no salta mientras se habla
        self.now.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ll.addWidget(self.now)
        lay.addWidget(live)

        # 3. referencias detectadas
        lay.addLayout(self._section("REFERENCIAS DETECTADAS", "Limpiar todo", self.clear_refs))
        self.refs = QVBoxLayout()
        self.refs.setSpacing(6)
        lay.addLayout(self.refs)

        # Configuración (Biblia y opciones): ventana aparte, para no llenar el panel
        self.dlg = QDialog(panel)
        self.dlg.setWindowTitle("Configuración de voz y Biblia")
        self.dlg.setModal(False)  # se puede seguir usando la Biblia mientras está abierta
        self.dlg.resize(720, 660)
        self.dlg_tabs = _SideTabs()  # menú vertical a la izquierda, como vMix
        dlay = QVBoxLayout(self.dlg)
        dlay.setContentsMargins(8, 8, 8, 8)
        dlay.addWidget(self.dlg_tabs)
        bible_page = QWidget()
        bl = QVBoxLayout(bible_page)
        bl.setContentsMargins(10, 10, 10, 10)
        bl.addWidget(bible_box)
        bl.addStretch(1)
        self.dlg_tabs.addTab(bible_page, "Biblia")
        opts_page = QScrollArea()
        opts_page.setFrameShape(QFrame.NoFrame)
        opts_page.setWidgetResizable(True)
        opts = QWidget()
        opts_page.setWidget(opts)
        opl = QVBoxLayout(opts)
        opl.setContentsMargins(10, 10, 10, 10)
        opl.setSpacing(6)
        self.src = QComboBox()
        self.src.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.src.setMinimumContentsLength(8)
        self.src.activated.connect(self.pick_source)
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(0, 100)
        self.sens.setValue(int(self.c.cfg.get("voice_sens", 50)))
        self.sens.valueChanged.connect(lambda v: self.c.cfg.update(voice_sens=v))
        self.sens.sliderReleased.connect(self.panel.host.save)
        self.detect = fluent_ui.switch("Buscar referencias bíblicas")
        self.detect.setChecked(bool(self.c.cfg.get("voice_detect", True)))
        self.detect.toggled.connect(self.set_detect)
        self.live = fluent_ui.switch("Subtítulos automáticos en Program")
        self.live.setChecked(bool(self.c.cfg.get("voice_live_subs", False)))
        self.live.toggled.connect(self.set_live)
        self.model = _note("")
        self.dl_bar = QProgressBar()
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setTextVisible(False)
        self.dl_bar.setFixedHeight(5)
        self.dl_bar.hide()
        opl.addWidget(QLabel("Micrófono"))
        opl.addWidget(self.src)
        opl.addWidget(QLabel("Sensibilidad"))
        opl.addWidget(self.sens)
        opl.addWidget(self.detect)
        opl.addWidget(self.live)
        opl.addWidget(QLabel("Velocidad de pasajes largos"))
        opl.addWidget(panel.speed)
        opl.addWidget(_title("TRANSCRIPCIÓN"))
        opl.addLayout(_row(_btn("Copiar todo", self.copy), _btn("Limpiar", self.clear)))
        opl.addLayout(_row(_btn("Guardar .txt", lambda: self.save("txt")), _btn("Guardar .srt", lambda: self.save("srt"))))
        opl.addWidget(_title("MODELO DE VOZ"))
        opl.addWidget(self.model)
        opl.addWidget(self.dl_bar)
        opl.addLayout(_row(_btn("Descargar", self.download), _btn("Elegir carpeta…", self.pick_model)))
        opl.addStretch(1)
        self._style_hosts = []
        for label in ("Texto de la Biblia", "Títulos"):  # páginas fijas; su contenido se rehace al restablecer
            sc = QScrollArea()
            sc.setFrameShape(QFrame.NoFrame)
            sc.setWidgetResizable(True)
            self._style_hosts.append(sc)
            self.dlg_tabs.addTab(sc, label)
        self.dlg_tabs.addTab(opts_page, "Opciones")
        self.rebuild_style_pages()
        lay.addStretch(1)
        self.fill_sources()
        self.refresh({"phrases", "suggestions", "transcript"})

    def _section(self, title: str, label: str, slot) -> QHBoxLayout:
        """Título de sección con un botón pequeño a la derecha."""
        b = QPushButton(label)
        b.setObjectName("small")
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(lambda *_: slot())
        row = QHBoxLayout()
        row.addWidget(_title(title), 1)
        row.addWidget(b)
        return row

    def rebuild_style_pages(self) -> None:
        """Contenido de las páginas de texto de la Biblia y de los títulos."""
        from text_style_page import BibleStylePage, StylePage

        self._style_hosts[0].setWidget(BibleStylePage(self.panel))
        self._style_hosts[1].setWidget(StylePage(self.panel, "title"))

    def open_settings(self, tab: str = "") -> None:
        i = {"biblia": 0, "texto": 1, "titulos": 2, "opciones": 3}.get(tab)
        if i is not None:
            self.dlg_tabs.setCurrentIndex(i)
        self.dlg.show()
        self.dlg.raise_()
        self.dlg.activateWindow()

    def clear_refs(self) -> None:
        self.c.session.suggestions.clear()
        self.refresh({"suggestions"})

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.widget().setMaximumWidth(self.viewport().width())  # el contenido nunca es más ancho que el panel

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.fill_sources()  # los micrófonos del mezclador pueden haber cambiado
        self.refresh(set())

    # -- fuentes --------------------------------------------------------------------
    def fill_sources(self) -> None:
        self.src.clear()
        for key, name in self.c.sources():
            self.src.addItem(name, key)
        self.src.setCurrentIndex(max(self.src.findData(self.c.source_key()), 0))

    def pick_source(self) -> None:
        self.c.cfg["voice_input"] = self.src.currentData()
        self.panel.host.save()
        if self.c.session.listening:  # cambiar de micrófono reinicia el reconocimiento, sin abrir dos a la vez
            self.c.start()

    def set_detect(self, on: bool) -> None:
        self.c.cfg["voice_detect"] = on
        self.c.session.detect = on

    # -- acciones ---------------------------------------------------------------------
    def set_look(self) -> None:
        self.panel.guard(lambda: self.panel.e.set_verse_look(self.look.currentData()))
        self.panel.host.save()
        page = self._style_hosts[0].widget()  # la pestaña de ajustes muestra el mismo diseño
        if page is not None and page.design.currentData() != self.look.currentData():
            page.design.setCurrentIndex(page.design.findData(self.look.currentData()))
            page._load()

    def toggle(self) -> None:
        if self.c.session.listening:
            self.c.stop()
        else:
            self.c.start()

    def download(self) -> None:
        ask = QMessageBox.question(self, "Descargar modelo de voz",
                                   f"Se descargará {speech.MODEL_NAME} (unos 39 MB, ocupa unos 50 MB en disco) desde "
                                   f"alphacephei.com y se guardará en:\n{config.config_dir() / 'models'}\n\n¿Continuar?")
        if ask == QMessageBox.Yes:
            self.c.download()

    def pick_model(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta del modelo Vosk (la que contiene «am» y «conf»)")
        if d:
            if not speech.model_ready(Path(d)):
                QMessageBox.warning(self, "Voz", "Esa carpeta no parece un modelo de Vosk (falta am/final.mdl).")
                return
            self.c.cfg["voice_model_dir"] = d
            self.panel.host.save()
            self.refresh(set())

    def _do(self, fn) -> None:
        self.panel.guard(lambda: (fn(), self.panel.host._refresh(), self.refresh({"pinned"})))

    def set_live(self, on: bool) -> None:
        self.c.cfg["voice_live_subs"] = on
        self.c.session.live_subs = on
        if not on:
            self.c.session._live_text = ""
            self.panel.host.engine.hide_text("subs")

    def copy(self) -> None:
        QGuiApplication.clipboard().setText("\n".join(p.text for p in reversed(self.c.session.phrases)))

    def clear(self) -> None:
        self.c.session.transcript.clear()
        self.c.session.phrases.clear()
        self.refresh({"phrases", "transcript"})

    def save(self, kind: str) -> None:
        t = self.c.session.transcript
        if not t.segments:
            QMessageBox.information(self, "Transcripción", "Todavía no hay texto para guardar.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar transcripción", f"transcripcion.{kind}",
                                              "Subtítulos (*.srt)" if kind == "srt" else "Texto (*.txt)")
        if path:
            Path(path).write_text(t.srt() if kind == "srt" else "\n".join(x.text for x in t.segments), encoding="utf-8")

    def unpin(self) -> None:
        self._do(self.c.session.unpin)

    # -- tarjetas -------------------------------------------------------------------------
    def _clear(self, layout) -> None:
        while layout.count():
            w = layout.takeAt(0).widget()
            if w is not None:
                w.hide()  # si no, se sigue viendo encima de lo nuevo hasta que Qt lo borra
                w.deleteLater()

    def _ref_card(self, cand) -> QFrame:
        card, cl = _card("ref")
        word, color = (("alta", "#35d07f") if cand.confidence >= 0.8 else
                       ("media", "#e8b04a") if cand.confidence >= 0.6 else ("baja", "#8e8e96"))
        title = _wrapped(f"{cand.ref}", "liveText")
        badge = QLabel(f"{word} {cand.percent}%")
        badge.setToolTip(f"Confianza {word}")
        badge.setStyleSheet(f"color: {color}; border: 1px solid {color}; border-radius: 8px; "
                            "padding: 1px 6px; font-size: 11px; font-weight: 700;")
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(badge, 0, Qt.AlignTop)
        cl.addLayout(top)
        preview = cand.passage.text
        cl.addWidget(_wrapped(preview if len(preview) < 120 else preview[:117] + "…", "sub"))
        s = self.c.session
        send = _btn("Pasar a Program", lambda c=cand: self._do(lambda: s.show(c)))
        send.setObjectName("primary")
        cl.addWidget(send)
        cl.addLayout(_row(_btn("Ocultar", lambda: self._do(s.hide_ref)),
                          _btn("Corregir…", lambda c=cand: self.panel.show_in_bible(c.ref, focus=True)),
                          _btn("Descartar", lambda c=cand: self.discard(c))))
        return card

    def discard(self, cand) -> None:
        items = self.c.session.suggestions.items
        if cand in items:
            self.c.session.suggestions.discard(items.index(cand))
            self.refresh({"suggestions"})

    # -- estado -------------------------------------------------------------------------
    def refresh(self, changed: set) -> None:
        s = self.c.session
        if not changed or "status" in changed or self.c.dl_thread is not None:  # lo pesado (disco, textos) solo si hace falta
            ready = speech.model_ready(self.c.model_dir())
            dl = self.c.dl_thread is not None and self.c.dl_thread.is_alive()
            self.dl_bar.setVisible(dl)
            self.dl_bar.setValue(int(self.c.dl_progress * 100))
            self.model.setText(("No se pudo descargar: " + self.c.dl_error) if self.c.dl_error
                               else ("Modelo listo: " if ready else "Sin modelo de voz. ") + str(self.c.model_dir()))
            self.mic.setText("Micrófono: " + self.c.source_name())
            self.go.setText("Detener escucha" if s.listening else "Iniciar escucha")
            name = "live" if s.listening else "primary"  # rojo mientras escucha
            if self.go.objectName() != name:
                self.go.setObjectName(name)
                self.go.setProperty("on", "true" if s.listening else "false")
                self.go.style().unpolish(self.go)
                self.go.style().polish(self.go)
            self.status.setText(s.error or s.status)
        if "level" in changed:
            self.level.setValue(int(min(1.0, s.level * 3) * 100))
        if "transcript" in changed:
            self.now.setText(s.transcript.partial or "…")
        self.onair.setVisible(s.pinned)
        self.onair_text.setText(s.pinned_text)
        if "suggestions" in changed:
            self._clear(self.refs)
            for c in s.suggestions.items:
                self.refs.addWidget(self._ref_card(c))
            if not s.suggestions.items:
                self.refs.addWidget(_note("Sin referencias todavía. Cuando se mencione una cita, aparece aquí."))

