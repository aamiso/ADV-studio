"""Pestañas Voz y Transcripción del panel de herramientas. El reconocimiento corre en hilos; aquí solo se lee su estado."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

import config
from core import speech
from core.voice import VoiceSession

log = logging.getLogger("adv.voice")


def _btn(text: str, slot) -> QPushButton:
    b = QPushButton(text)
    b.setFocusPolicy(Qt.NoFocus)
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
    return lab


class VoiceController:
    """Estado compartido entre las pestañas: sesión de voz, reloj de lectura y descarga del modelo."""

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

    def start(self) -> None:
        s = self.session
        s.detect = self.cfg.get("voice_detect", True)
        s.live_subs = self.cfg.get("voice_live_subs", False)
        s.start(speech.SpeechEngine(self.model_dir(), self.cfg.get("voice_device"), int(self.cfg.get("voice_sens", 50))))
        self.timer.start()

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
        self.panel.transcript_tab.refresh(changed)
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


class VoiceTab(QWidget):
    def __init__(self, panel) -> None:
        super().__init__()
        self.panel, self.c = panel, panel.ctl
        cfg = self.c.cfg
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        outer.addWidget(self.scroll)
        self.scroll.setWidget(content)
        self.model = QLabel()
        self.model.setObjectName("sub")
        self.model.setWordWrap(True)
        self.dl_bar = QProgressBar()
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setTextVisible(False)
        self.dl_bar.setFixedHeight(6)
        self.dl_bar.hide()
        lay.addWidget(self.model)
        lay.addWidget(self.dl_bar)
        lay.addLayout(_row(_btn("Descargar modelo", self.download), _btn("Elegir carpeta…", self.pick_model)))

        lay.addWidget(_note("MICRÓFONO"))
        self.mic = QComboBox()
        self.mic.setMinimumContentsLength(18)
        self.mic.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.fill_mics()
        self.mic.currentIndexChanged.connect(lambda *_: self.c.cfg.update(voice_device=self.mic.currentData()))
        lay.addLayout(_row(self.mic, _btn("Actualizar", self.fill_mics)))
        lay.addWidget(_note("SENSIBILIDAD"))
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(0, 100)
        self.sens.setValue(int(cfg.get("voice_sens", 50)))
        self.sens_value = QLabel(str(self.sens.value()))
        self.sens.valueChanged.connect(self._set_sensitivity)
        self.sens.sliderReleased.connect(self.panel.host.save)
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(6)
        lay.addLayout(_row(self.sens, self.sens_value))
        lay.addWidget(self.level)
        self.go = _btn("Iniciar escucha", self.toggle)
        self.status = QLabel("Detenido")
        lay.addLayout(_row(self.go, self.status))
        self.detect = QCheckBox("Buscar referencias bíblicas")
        self.detect.setChecked(bool(cfg.get("voice_detect", True)))
        self.detect.toggled.connect(self.set_detect)
        lay.addWidget(self.detect)

        lay.addWidget(_note("REFERENCIAS DETECTADAS"))
        self.found = QListWidget()
        self.found.setMinimumHeight(100)
        self.found.setMaximumHeight(155)
        self.found.itemSelectionChanged.connect(self.preview)
        lay.addWidget(self.found)
        lay.addLayout(_row(_btn("Confirmar y mostrar", self.confirm), _btn("Descartar", self.discard),
                           _btn("Corregir…", self.correct)))
        self.note = _note("")
        lay.addWidget(self.note)
        self.refresh(set())

    def _set_sensitivity(self, value: int) -> None:
        self.c.cfg["voice_sens"] = value
        self.sens_value.setText(str(value))

    def fill_mics(self) -> None:
        self.mic.blockSignals(True)
        self.mic.clear()
        self.mic.addItem("Micrófono predeterminado", None)
        for idx, name in speech.input_devices():
            self.mic.addItem(name, idx)
        self.mic.setCurrentIndex(max(self.mic.findData(self.c.cfg.get("voice_device")), 0))
        self.mic.blockSignals(False)

    def set_detect(self, on: bool) -> None:
        self.c.cfg["voice_detect"] = on
        self.c.session.detect = on

    # -- acciones ------------------------------------------------------------------
    def toggle(self) -> None:
        if self.c.session.listening:
            self.c.stop()
        elif speech.model_ready(self.c.model_dir()):
            self.panel.host.save()
            self.c.start()
        else:
            QMessageBox.information(self, "Voz", "Falta el modelo de voz. Pulsa «Descargar modelo» (unos 39 MB) "
                                    "o «Elegir carpeta…» si ya lo tienes.")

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

    def _selected(self) -> int:
        return self.found.currentRow()

    def preview(self) -> None:
        i = self._selected()
        if 0 <= i < len(self.c.session.suggestions.items):
            self.panel.show_in_bible(self.c.session.suggestions.items[i].ref)

    def confirm(self) -> None:
        i = self._selected() if self._selected() >= 0 else 0
        if self.c.session.confirm_index(i):
            self.refresh({"suggestions"})
            self.panel.host.save()

    def discard(self) -> None:
        i = self._selected()
        if i >= 0:
            self.c.session.suggestions.discard(i)
            self.refresh({"suggestions"})

    def correct(self) -> None:
        i = self._selected()
        if i >= 0:
            self.panel.show_in_bible(self.c.session.suggestions.items[i].ref, focus=True)

    # -- estado ----------------------------------------------------------------------
    def refresh(self, changed: set) -> None:
        s = self.c.session
        ready = speech.model_ready(self.c.model_dir())
        dl = self.c.dl_thread is not None and self.c.dl_thread.is_alive()
        self.dl_bar.setVisible(dl)
        self.dl_bar.setValue(int(self.c.dl_progress * 100))
        if self.c.dl_error:
            self.model.setText("No se pudo descargar: " + self.c.dl_error)
        else:
            self.model.setText(("Modelo listo: " if ready else "Sin modelo de voz. ") + str(self.c.model_dir()))
        self.go.setText("Detener escucha" if s.listening else "Iniciar escucha")
        self.status.setText(s.error or s.status)
        if "level" in changed:
            self.level.setValue(int(min(1.0, s.level * 3) * 100))
        if "suggestions" in changed or self.found.count() != len(s.suggestions.items):
            self.found.blockSignals(True)
            self.found.clear()
            for c in s.suggestions.items:
                word = "alta" if c.confidence >= 0.8 else "media" if c.confidence >= 0.6 else "baja"
                self.found.addItem(f"{c.ref}    {c.percent}% ({word})")
            self.found.blockSignals(False)
        self.note.setText("" if s.confirm else "La confirmación está desactivada en Configuración: las de confianza alta "
                                              "se muestran solas en Program.")


class TranscriptTab(QWidget):
    def __init__(self, panel) -> None:
        super().__init__()
        self.panel, self.c = panel, panel.ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.live = QCheckBox("Subtítulos automáticos en Program")
        self.live.setChecked(bool(self.c.cfg.get("voice_live_subs", False)))
        self.live.toggled.connect(self.set_live)
        lay.addWidget(self.view, 1)
        lay.addWidget(self.live)
        lay.addLayout(_row(_btn("Limpiar", self.clear), _btn("Copiar", self.copy)))
        lay.addLayout(_row(_btn("Guardar .txt", lambda: self.save("txt")), _btn("Guardar .srt", lambda: self.save("srt"))))
        lay.addWidget(_note("Funciona sin buscar versículos. Los subtítulos usan el overlay 7 (ver pestaña Subtítulos)."))

    def set_live(self, on: bool) -> None:
        self.c.cfg["voice_live_subs"] = on
        self.c.session.live_subs = on
        if not on:
            self.c.session._live_text = ""
            self.panel.host.engine.hide_text("subs")

    def refresh(self, changed: set) -> None:
        if "transcript" in changed:
            self.view.setPlainText(self.c.session.transcript.text())
            bar = self.view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def clear(self) -> None:
        self.c.session.transcript.clear()
        self.view.clear()

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.c.session.transcript.text())

    def save(self, kind: str) -> None:
        t = self.c.session.transcript
        if not t.segments:
            QMessageBox.information(self, "Transcripción", "Todavía no hay texto para guardar.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar transcripción", f"transcripcion.{kind}",
                                              "Subtítulos (*.srt)" if kind == "srt" else "Texto (*.txt)")
        if path:
            Path(path).write_text(t.srt() if kind == "srt" else "\n".join(s.text for s in t.segments),
                                  encoding="utf-8")
