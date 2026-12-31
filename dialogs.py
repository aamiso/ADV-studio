"""Ventanas: agregar input, configurar un input (cualquier tipo) y configuración general."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QMessageBox, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

import fluent_ui
from config import STREAM_PRESETS
from engine import INPUT_TYPES

import net_audio
from remote import local_ips
log = logging.getLogger("adv.dialogs")


# ==========================================================================
# Agregar input
# ==========================================================================
class AddInputDialog(QDialog):
    """Como en vMix: la lista de tipos a la izquierda y sus opciones a la derecha."""

    def __init__(self, engine, parent=None) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox, QComboBox, QSpinBox, QStackedWidget

        from core.streams import PLACEHOLDER, STREAM_KINDS

        self.setWindowTitle("Agregar input")
        self.resize(900, 620)
        self.engine = engine
        self.type_key: str | None = None
        self.settings: dict | None = None
        self._name_touched = False

        self.list = QListWidget()
        self.list.setFixedWidth(220)
        header_done = False
        for key, spec in INPUT_TYPES.items():
            if spec.get("extra") and not header_done:
                header_done = True
                sep = QListWidgetItem("Más opciones del motor")
                sep.setFlags(Qt.NoItemFlags)
                self.list.addItem(sep)
            ok = engine.is_type_available(key)
            item = QListWidgetItem(spec["label"] + ("" if ok else "  (no disponible)"))
            item.setData(Qt.UserRole, key)
            if not ok:
                item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self._on_pick)
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())

        # página de «Stream / SRT»
        self.s_kind = QComboBox()
        for k, label in STREAM_KINDS:
            self.s_kind.addItem(label, k)
        self.s_url = QLineEdit()
        self.s_buf = QSpinBox()
        self.s_buf.setRange(1, 64)
        self.s_buf.setValue(2)
        self.s_buf.setSuffix(" MB")
        self.s_low = QCheckBox("Baja latencia")
        self.s_kind.currentIndexChanged.connect(
            lambda *_: self.s_url.setPlaceholderText(PLACEHOLDER[self.s_kind.currentData()]))
        self.s_kind.currentIndexChanged.emit(0)
        stream = QWidget()
        form = QFormLayout(stream)
        form.addRow("Tipo de stream", self.s_kind)
        form.addRow("Dirección (URL)", self.s_url)
        form.addRow("Buffer", self.s_buf)
        form.addRow("", self.s_low)
        note = QLabel("SRT: escribe la dirección que te da el otro equipo. Con «esperar la conexión», la app abre el "
                      "puerto y el otro equipo (por ejemplo la cámara o OBS) se conecta a ti.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        form.addRow(note)

        self.form_box = QVBoxLayout()
        self.form_box.setAlignment(Qt.AlignTop)
        holder = QWidget()
        holder.setLayout(self.form_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(holder)
        self._tmp = None  # (fuente temporal, formulario) del tipo elegido
        self.pages = QStackedWidget()
        self.pages.addWidget(scroll)
        self.pages.addWidget(stream)
        wifi = QLabel(wifi_help())
        wifi.setWordWrap(True)
        wifi.setAlignment(Qt.AlignTop)
        self.pages.addWidget(wifi)

        self.name_edit = QLineEdit()
        self.name_edit.textEdited.connect(lambda *_: setattr(self, "_name_touched", True))
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
        buttons.button(QDialogButtonBox.Ok).setText("Aceptar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        right = QVBoxLayout()
        right.addWidget(self.pages, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Nombre"))
        row.addWidget(self.name_edit, 1)
        right.addLayout(row)
        right.addWidget(buttons)
        main = QHBoxLayout(self)
        main.addWidget(self.list)
        main.addLayout(right, 1)

        for i in range(self.list.count()):
            if self.list.item(i).flags() & Qt.ItemIsEnabled:
                self.list.setCurrentRow(i)
                break

        fit_to_screen(self)

    def _on_pick(self, item, _prev) -> None:
        if item is None:
            return
        key = item.data(Qt.UserRole)
        if key is None:
            return
        self.type_key = key
        self.pages.setCurrentIndex({"stream": 1, "wifi": 2}.get(key, 0))
        self._drop_tmp()
        if key not in ("stream", "wifi"):
            self._load_form(key)
        if not self._name_touched:
            self.name_edit.setText(self.engine.unique_name(INPUT_TYPES[key]["base"]))

    def _load_form(self, key: str) -> None:
        """Opciones reales del tipo elegido (cámara, dispositivo, archivo...) usando una fuente temporal."""
        from pylibobs import Source

        try:
            src = Source.create(self.engine.resolve_kind(key), f"__nuevo_{key}", {})
        except Exception:
            log.exception("No se pudieron leer las opciones de %s", key)
            self.form_box.addWidget(QLabel("Al aceptar se abre la configuración de este input."))
            return
        form = PropertiesForm(src)
        self.form_box.addWidget(form)
        self._tmp = (src, form)

    def _drop_tmp(self) -> None:
        while self.form_box.count():
            w = self.form_box.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        if self._tmp is not None:
            try:
                self._tmp[0].release()
            except Exception:
                log.exception("Error liberando la fuente temporal")
            self._tmp = None

    def done(self, result: int) -> None:
        if result == QDialog.Accepted and self._tmp is not None:
            import json

            try:
                self._tmp[1].apply()
                self.settings = json.loads(self._tmp[0].get_settings().to_json())
            except Exception as exc:
                log.exception("No se pudieron aplicar las opciones del nuevo input")
                QMessageBox.critical(
                    self,
                    "No se pudo agregar el input",
                    "No se pudieron guardar las opciones de este dispositivo. "
                    "Revisa la configuración e inténtalo de nuevo.\n\n"
                    f"Detalle: {exc}",
                )
                return
        self._drop_tmp()
        super().done(result)

    def accept(self) -> None:
        if self.type_key is None:
            return
        if self.type_key == "stream":
            from core.streams import stream_settings

            if not self.s_url.text().strip():
                QMessageBox.information(self, "Falta la dirección", "Escribe la dirección (URL) del stream.")
                return
            self.settings = stream_settings(self.s_kind.currentData(), self.s_url.text(),
                                            self.s_buf.value(), self.s_low.isChecked())
        if self.type_key == "wifi":
            self.settings = {"port": net_audio.PORT}  # ya viene configurado: no se abre otra ventana
        super().accept()

    @property
    def name(self) -> str:
        return self.name_edit.text().strip()


def wifi_help() -> str:
    ips = ", ".join(local_ips()) or "(sin red)"
    return ("Recibe el audio de la consola que manda WiFi Audio Sender desde la otra PC. No hay que instalar "
            f"ningún plugin.\n\nEn el Sender escribe:\n  IP de la PC 2:  {ips}\n  Puerto:  {net_audio.PORT}"
            "\n\nSi Windows pregunta por el Firewall, presiona «Permitir acceso». La luz del Sender se pone verde "
            "cuando ADV Studio está recibiendo.")


# ==========================================================================
# Configurar un input (formulario generado desde las propiedades del motor)
# ==========================================================================
def fit_to_screen(dlg) -> None:
    """Que la ventana nunca quede más grande que la pantalla (ni tapada por la barra de tareas)."""
    from PySide6.QtGui import QGuiApplication

    scr = (dlg.screen() if hasattr(dlg, "screen") else None) or QGuiApplication.primaryScreen()
    area = scr.availableGeometry()
    h = min(dlg.height(), area.height() - 60)
    dlg.setMaximumHeight(area.height() - 40)
    dlg.resize(dlg.width(), h)
    g = dlg.frameGeometry()
    g.moveCenter(area.center())
    dlg.move(g.topLeft())


def _abgr_to_qcolor(v: int) -> QColor:
    v &= 0xFFFFFFFF
    return QColor(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF)


def _qcolor_to_abgr(c: QColor) -> int:
    return (c.alpha() << 24) | (c.blue() << 16) | (c.green() << 8) | c.red()


class PropertiesForm(QWidget):
    """Muestra las opciones de CUALQUIER input (cámara, audio, imagen, video, texto...)."""

    def __init__(self, source, parent=None) -> None:
        super().__init__(parent)
        self.source = source
        self._getters: dict[str, callable] = {}
        self._actual: dict = {}
        self._form = QFormLayout(self)
        self._form.setContentsMargins(0, 0, 0, 0)
        self._form.setVerticalSpacing(8)
        self.rebuild()

    def rebuild(self) -> None:
        from pylibobs import Properties, PropertyType

        while self._form.rowCount():
            self._form.removeRow(0)
        self._getters.clear()
        self._actual.clear()

        props = Properties.from_source(self.source)
        settings = self.source.get_settings()
        try:
            for prop in props:
                if not prop.visible:
                    continue
                try:
                    made = self._make(prop, settings)
                except Exception:
                    log.exception("No se pudo mostrar la opción %s", prop.name)
                    continue
                if made is None:
                    continue
                widget, getter = made
                widget.setEnabled(bool(prop.enabled))
                if prop.type == PropertyType.BOOL:
                    self._form.addRow(widget)
                else:
                    self._form.addRow(prop.description or prop.name, widget)
                self._getters[prop.name] = getter
        finally:
            props.release()

        if not self._getters:
            self._form.addRow(QLabel("Este input no tiene opciones para cambiar."))
        # Un combo puede mostrar su 1er item aunque el valor real sea "": se compara contra el real.
        self._initial = {k: self._actual.get(k, v) for k, v in self.collect().items()}

    # ------------------------------------------------------------------
    def _make(self, prop, s):
        from pylibobs import ComboFormat, PropertyType

        t, name = prop.type, prop.name

        if t == PropertyType.BOOL:
            w = QCheckBox(prop.description or name)
            w.setChecked(s.get_bool(name))
            return w, w.isChecked

        if t == PropertyType.INT:
            w = QSpinBox()
            r = prop.int_range
            w.setRange(int(r.min) if r else -2_000_000_000, int(r.max) if r else 2_000_000_000)
            if r and r.suffix:
                w.setSuffix(" " + r.suffix)
            w.setValue(s.get_int(name))
            return w, w.value

        if t == PropertyType.FLOAT:
            w = QDoubleSpinBox()
            r = prop.float_range
            w.setRange(r.min if r else -1e9, r.max if r else 1e9)
            if r and r.step:
                w.setSingleStep(r.step)
            if r and r.suffix:
                w.setSuffix(" " + r.suffix)
            w.setValue(s.get_double(name))
            return w, w.value

        if t == PropertyType.TEXT:
            info = prop.text_info
            kind = info.type if info else 0
            if kind == 3:  # solo informativo
                lab = QLabel(s.get_string(name) or prop.description or "")
                lab.setWordWrap(True)
                return lab, None
            if kind == 2:
                w = QPlainTextEdit()
                w.setPlainText(s.get_string(name))
                w.setFixedHeight(90)
                return w, w.toPlainText
            w = QLineEdit(s.get_string(name))
            if kind == 1:
                w.setEchoMode(QLineEdit.Password)
            return w, w.text

        if t == PropertyType.PATH:
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit(s.get_string(name))
            btn = QPushButton("Elegir…")
            info = prop.path_info
            kind = info.type if info else 0
            flt = info.filter if info and info.filter else "Todos los archivos (*.*)"

            def pick(*_):
                start = edit.text() or (info.default_path if info else "")
                if kind == 1:
                    chosen = QFileDialog.getExistingDirectory(self, "Elegir carpeta", start)
                elif kind == 2:
                    chosen, _f = QFileDialog.getSaveFileName(self, "Guardar como", start, flt)
                else:
                    chosen, _f = QFileDialog.getOpenFileName(self, "Elegir archivo", start, flt)
                if chosen:
                    edit.setText(chosen)

            btn.clicked.connect(pick)
            hl.addWidget(edit, 1)
            hl.addWidget(btn)
            return box, edit.text

        if t == PropertyType.LIST:
            w = QComboBox()
            fmt = prop.format
            if fmt == ComboFormat.INT:
                cur = s.get_int(name)
            elif fmt == ComboFormat.FLOAT:
                cur = s.get_double(name)
            elif fmt == ComboFormat.BOOL:
                cur = s.get_bool(name)
            else:
                cur = s.get_string(name)
            for it in prop.items:
                w.addItem(it.name, it.value)
                if it.disabled:
                    w.model().item(w.count() - 1).setEnabled(False)
            idx = w.findData(cur)
            if idx < 0 and cur not in ("", None):
                w.addItem(str(cur), cur)
                idx = w.count() - 1
            if idx >= 0:
                w.setCurrentIndex(idx)
            self._actual[name] = cur
            return w, w.currentData

        if t in (PropertyType.COLOR, PropertyType.COLOR_ALPHA):
            state = {"color": _abgr_to_qcolor(s.get_int(name, 0xFFFFFFFF))}
            btn = QPushButton("Elegir color")

            def paint():
                c = state["color"]
                btn.setStyleSheet(f"QPushButton {{ background: {c.name()}; "
                                  f"color: {'black' if c.lightness() > 140 else 'white'}; }}")

            def pick(*_):
                opts = QColorDialog.ShowAlphaChannel if t == PropertyType.COLOR_ALPHA else QColorDialog.ColorDialogOption(0)
                c = QColorDialog.getColor(state["color"], self, "Elegir color", opts)
                if c.isValid():
                    state["color"] = c
                    paint()

            paint()
            btn.clicked.connect(pick)
            return btn, lambda: _qcolor_to_abgr(state["color"])

        if t == PropertyType.FONT:
            obj = s.get_obj(name)
            face = obj.get_string("face", "Arial") if obj else "Arial"
            size = obj.get_int("size", 64) if obj else 64
            flags = obj.get_int("flags", 0) if obj else 0
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            fc = QFontComboBox()
            fc.setCurrentFont(QFont(face))
            sp = QSpinBox()
            sp.setRange(6, 400)
            sp.setValue(size or 64)
            bold = QCheckBox("Negrita")
            bold.setChecked(bool(flags & 1))
            ital = QCheckBox("Cursiva")
            ital.setChecked(bool(flags & 2))
            for x in (fc, sp, bold, ital):
                hl.addWidget(x)

            def get_font():
                f = (1 if bold.isChecked() else 0) | (2 if ital.isChecked() else 0)
                style = " ".join(x for x, on in (("Bold", bold.isChecked()), ("Italic", ital.isChecked())) if on)
                return {"face": fc.currentFont().family(), "size": sp.value(),
                        "flags": f, "style": style or "Regular"}

            return box, get_font

        return None  # botones, grupos y otros: por ahora no se muestran

    # ------------------------------------------------------------------
    def collect(self) -> dict:
        values = {}
        for name, getter in self._getters.items():
            if getter is None:
                continue
            value = getter()
            # OBSData no admite valores None.
            if value is not None:
                values[name] = value
        return values

    def apply(self) -> bool:
        """Solo manda al motor lo que cambió (re-aplicar todo reinicia cámaras y archivos y se pega)."""
        now = self.collect()
        changed = {k: v for k, v in now.items() if v != self._initial.get(k)}
        if changed:
            self.source.update(changed)
            self._initial = now
        return bool(changed)


class InputConfigDialog(QDialog):
    def __init__(self, source, name: str, parent=None, inp=None, engine=None) -> None:
        super().__init__(parent)
        self.inp, self.engine = inp, engine
        self.setWindowTitle(f"Configurar · {name}")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        top = QFormLayout()
        self.name_edit = QLineEdit(name)
        top.addRow("Nombre", self.name_edit)
        lay.addLayout(top)

        if inp is not None and engine is not None and inp.is_video:
            lay.addWidget(QLabel("Tamaño y posición: arrastra el input en la Vista previa "
                                 "(mueve con el centro, cambia el tamaño con los puntos)."))
            brow = QHBoxLayout()
            b1 = QPushButton("Ajustar a pantalla")
            b1.clicked.connect(lambda *_: engine.reset_transform(inp))
            b2 = QPushButton("Tamaño original")
            b2.clicked.connect(lambda *_: engine.reset_transform(inp, original_size=True))
            brow.addWidget(b1)
            brow.addWidget(b2)
            brow.addStretch(1)
            lay.addLayout(brow)
        fbtn = QPushButton("Filtros y efectos…")
        fbtn.clicked.connect(lambda *_: FiltersDialog(source, name, self).exec())
        lay.addWidget(fbtn, 0, Qt.AlignLeft)

        self.form = PropertiesForm(source)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.form)
        lay.addWidget(scroll, 1)

        buttons = QDialogButtonBox()
        self.apply_btn = buttons.addButton("Aplicar", QDialogButtonBox.ApplyRole)
        ok = buttons.addButton("Aceptar", QDialogButtonBox.AcceptRole)
        cancel = buttons.addButton("Cancelar", QDialogButtonBox.RejectRole)
        ok.setObjectName("primary")
        self.apply_btn.clicked.connect(self._apply)
        ok.clicked.connect(self._accept)
        cancel.clicked.connect(self.reject)
        lay.addWidget(buttons)

    def _apply(self, *_) -> None:
        try:
            if self.form.apply():
                self.form.rebuild()  # algunas opciones dependen de otras (p. ej. resoluciones)
        except Exception:
            log.exception("Error al aplicar la configuración")

    def _accept(self, *_) -> None:
        try:
            self.form.apply()
        except Exception:
            log.exception("Error al aplicar la configuración")
        self.accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_to_screen(self)

    @property
    def name(self) -> str:
        return self.name_edit.text().strip()


# ==========================================================================
# Filtros y efectos (corrección de color, croma, ruido de micrófono, etc.)
# ==========================================================================
class FiltersDialog(QDialog):
    def __init__(self, source, name: str, parent=None) -> None:
        super().__init__(parent)
        from pylibobs import enum_filter_types
        from pylibobs.enumeration import get_source_display_name
        from pylibobs._ffi import get_lib

        self.source = source
        self.setWindowTitle(f"Filtros · {name}")
        self.resize(760, 520)
        lib = get_lib()
        want = 2 if (lib.obs_get_source_output_flags(source.id.encode()) & 1) == 0 else 1  # 1 video, 2 audio
        by_name = {}
        for fid in sorted(enum_filter_types()):
            try:
                flags = lib.obs_get_source_output_flags(fid.encode())
            except Exception:
                continue
            if flags & want and not flags & 256:  # 256 = filtro obsoleto (OBS tampoco lo muestra)
                by_name[get_source_display_name(fid) or fid] = fid  # mismo nombre: gana la versión más nueva (_v2)
        self.types = sorted(by_name.items())
        self.filters = []
        self.form = None
        self.cur = None

        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("Filtros (se aplican de arriba a abajo)"))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._pick)
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        add = QPushButton("Agregar")
        add.setToolTip("Agregar filtro")
        add.clicked.connect(self._add)
        rem = QPushButton("Quitar")
        rem.setToolTip("Quitar filtro")
        rem.clicked.connect(self._remove)
        up = QPushButton("Subir")
        up.clicked.connect(lambda *_: self._move(-1))
        down = QPushButton("Bajar")
        down.clicked.connect(lambda *_: self._move(1))
        for b in (add, rem, up, down):
            row.addWidget(b)
        left.addLayout(row)
        lay.addLayout(left, 1)

        right = QVBoxLayout()
        self.enabled = QCheckBox("Activado")
        self.enabled.toggled.connect(self._toggle)
        right.addWidget(self.enabled)
        self.holder = QScrollArea()
        self.holder.setWidgetResizable(True)
        self.holder.setFrameShape(QFrame.NoFrame)
        right.addWidget(self.holder, 1)
        buttons = QHBoxLayout()
        apply_b = QPushButton("Aplicar")
        apply_b.clicked.connect(self._apply)
        close_b = QPushButton("Cerrar")
        close_b.setObjectName("primary")
        close_b.clicked.connect(self._close)
        buttons.addStretch(1)
        buttons.addWidget(apply_b)
        buttons.addWidget(close_b)
        right.addLayout(buttons)
        lay.addLayout(right, 2)
        self._reload()

    def _reload(self, select: int = 0) -> None:
        for f in self.filters:
            try:
                f.release()
            except Exception:
                pass
        self.filters = list(self.source.filters())
        self.list.blockSignals(True)
        self.list.clear()
        for f in self.filters:
            self.list.addItem(f.name)
        self.list.blockSignals(False)
        if self.filters:
            self.list.setCurrentRow(min(select, len(self.filters) - 1))
        else:
            self._pick(-1)

    def _pick(self, row: int) -> None:
        self.cur = self.filters[row] if 0 <= row < len(self.filters) else None
        old = self.holder.takeWidget()
        if old is not None:
            old.deleteLater()
        self.form = None
        self.enabled.setEnabled(self.cur is not None)
        if self.cur is None:
            self.holder.setWidget(QLabel("Agrega un filtro con «Agregar»."))
            return
        self.enabled.blockSignals(True)
        self.enabled.setChecked(self.cur.enabled)
        self.enabled.blockSignals(False)
        self.form = PropertiesForm(self.cur)
        self.holder.setWidget(self.form)

    def _add(self, *_) -> None:
        from pylibobs import Filter

        menu = QMenu(self)
        for label, fid in self.types:
            menu.addAction(label, lambda fid=fid, label=label: self._create(fid, label))
        menu.exec(self.mapToGlobal(self.rect().center()))

    def _create(self, fid: str, label: str) -> None:
        from pylibobs import Filter

        names = {f.name for f in self.filters}
        n, name = 1, label
        while name in names:
            n += 1
            name = f"{label} {n}"
        try:
            flt = Filter.create(fid, name, {})
            self.source.add_filter(flt)
            flt.release()
        except Exception:
            log.exception("No se pudo agregar el filtro %s", fid)
            return
        self._reload(len(self.filters))

    def _remove(self, *_) -> None:
        if self.cur is None:
            return
        row = self.list.currentRow()
        self.source.remove_filter(self.cur)
        self._reload(row)

    def _move(self, delta: int) -> None:
        if self.cur is None:
            return
        row = self.list.currentRow()
        new = row + delta
        if 0 <= new < len(self.filters):
            self.source.filter_set_index(self.cur, new)
            self._reload(new)

    def _toggle(self, on: bool) -> None:
        if self.cur is not None:
            self.cur.enabled = bool(on)

    def _apply(self, *_) -> None:
        try:
            if self.form is not None and self.form.apply():
                self.form.rebuild()
        except Exception:
            log.exception("Error al aplicar el filtro")

    def _close(self, *_) -> None:
        self._apply()
        self.accept()

    def done(self, r) -> None:
        for f in self.filters:
            try:
                f.release()
            except Exception:
                pass
        self.filters = []
        super().done(r)


# ==========================================================================
# Configuración general de la app
# ==========================================================================
class SettingsDialog(QDialog):
    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_to_screen(self)

    def __init__(self, cfg: dict, parent=None, mics: list[tuple[str, str]] | None = None) -> None:
        """`mics`: (clave, nombre) de las fuentes de voz posibles: «in:<input>» del mezclador o «dev:<n>» directo."""
        super().__init__(parent)
        self.start_voice = False
        self.setWindowTitle("Configuración")
        self.setMinimumWidth(500)
        self.cfg = dict(cfg)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # --- Video --------------------------------------------------------
        t1 = QWidget()
        f1 = QFormLayout(t1)
        self.res = QComboBox()
        for r in ("1280x720", "1920x1080", "3840x2160"):
            self.res.addItem(r.replace("x", " × "), r)
        self.res.setCurrentIndex(max(self.res.findData(cfg["resolution"]), 0))
        self.fps = QComboBox()
        for v in (25, 30, 60):
            self.fps.addItem(f"{v} fps", v)
        self.fps.setCurrentIndex(max(self.fps.findData(int(cfg["fps"])), 0))
        self.vbr = QSpinBox()
        self.vbr.setRange(500, 20000)
        self.vbr.setSingleStep(500)
        self.vbr.setSuffix(" kbps")
        self.vbr.setValue(int(cfg["video_bitrate"]))
        self.abr = QComboBox()
        for v in (96, 128, 160, 192, 256):
            self.abr.addItem(f"{v} kbps", v)
        self.abr.setCurrentIndex(max(self.abr.findData(int(cfg["audio_bitrate"])), 0))
        f1.addRow("Resolución", self.res)
        f1.addRow("Fotogramas", self.fps)
        f1.addRow("Calidad de video", self.vbr)
        self.venc = QComboBox()
        self.venc.addItem("Procesador (x264)", "x264")
        self.venc.addItem("Tarjeta gráfica si hay (usa menos CPU)", "gpu")
        self.venc.setCurrentIndex(max(self.venc.findData(cfg.get("video_encoder", "x264")), 0))
        self.x264 = QComboBox()
        for key, label in (("veryfast", "Normal"), ("superfast", "Rápido (menos CPU)"), ("ultrafast", "Muy rápido (mínimo CPU)")):
            self.x264.addItem(label, key)
        self.x264.setCurrentIndex(max(self.x264.findData(cfg.get("x264_preset", "veryfast")), 0))
        f1.addRow("Codificador de video", self.venc)
        f1.addRow("Velocidad del procesador", self.x264)
        f1.addRow("Calidad de audio", self.abr)
        self.stream_bus, self.rec_bus = QComboBox(), QComboBox()
        for box, key in ((self.stream_bus, "stream_bus"), (self.rec_bus, "rec_bus")):
            for bus, label in enumerate(("Master (M)", "Bus A", "Bus B")):
                box.addItem(label, bus)
            box.setCurrentIndex(max(box.findData(int(cfg.get(key, 0))), 0))
        f1.addRow("Audio de la transmisión", self.stream_bus)
        f1.addRow("Audio de la grabación", self.rec_bus)
        note = QLabel("La resolución y los fotogramas se aplican la próxima vez que abras el programa.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        f1.addRow(note)
        tabs.addTab(t1, "Video")

        # --- Transmisión --------------------------------------------------
        t2 = QWidget()
        f2 = QFormLayout(t2)
        self.preset = QComboBox()
        for name in STREAM_PRESETS:
            self.preset.addItem(name)
        self.preset.setCurrentText(cfg.get("stream_preset", "YouTube"))
        self.preset.currentTextChanged.connect(self._on_preset)
        self.url = QLineEdit(cfg.get("stream_url", ""))
        self.url.setPlaceholderText("rtmp://… o srt://…")
        self.key = QLineEdit(cfg.get("stream_key", ""))
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("Solo para YouTube o Facebook")
        f2.addRow("Destino", self.preset)
        f2.addRow("Dirección del servidor", self.url)
        f2.addRow("Clave de transmisión", self.key)
        tabs.addTab(t2, "Transmisión")

        # --- Grabación ----------------------------------------------------
        t3 = QWidget()
        f3 = QFormLayout(t3)
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(0, 0, 0, 0)
        self.rec_dir = QLineEdit(cfg.get("record_dir", ""))
        pick = QPushButton("Elegir…")
        pick.clicked.connect(self._pick_dir)
        hl.addWidget(self.rec_dir, 1)
        hl.addWidget(pick)
        f3.addRow("Guardar grabaciones en", row)
        tabs.addTab(t3, "Grabación")

        # --- Audio y voz --------------------------------------------------
        t4 = QWidget()
        f4 = QFormLayout(t4)
        self.voice_src = QComboBox()
        for key, name in (mics or []):
            self.voice_src.addItem(name, key)
        self.voice_src.setCurrentIndex(max(self.voice_src.findData(cfg.get("voice_input")), 0))
        f4.addRow("Micrófono para la voz", self.voice_src)
        self.voice_sens = QSlider(Qt.Horizontal)
        self.voice_sens.setRange(0, 100)
        self.voice_sens.setValue(int(cfg.get("voice_sens", 50)))
        f4.addRow("Sensibilidad", self.voice_sens)
        self.voice_confirm = fluent_ui.switch("Pedir confirmación antes de mostrar en Program")
        self.voice_confirm.setChecked(bool(cfg.get("voice_confirm", True)))
        f4.addRow("Biblia por voz", self.voice_confirm)
        go = QPushButton("Iniciar detección de voz")
        go.setObjectName("primary")
        go.setEnabled(self.voice_src.count() > 0)
        go.clicked.connect(self._start_voice)
        f4.addRow(go)
        hint = QLabel("Los micrófonos del mezclador se escuchan con su misma toma de audio, sin abrir el dispositivo "
                      "otra vez. «Dispositivo directo» abre el micrófono aparte.")
        hint.setObjectName("sub")
        hint.setWordWrap(True)
        f4.addRow(hint)
        tabs.addTab(t4, "Audio y voz")

        buttons = QDialogButtonBox()
        ok = buttons.addButton("Guardar", QDialogButtonBox.AcceptRole)
        cancel = buttons.addButton("Cancelar", QDialogButtonBox.RejectRole)
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        lay.addWidget(buttons)

    def _start_voice(self) -> None:
        self.start_voice = True
        self.accept()

    def _on_preset(self, name: str) -> None:
        url = STREAM_PRESETS.get(name, "")
        if name != "Otro" or not self.url.text():
            self.url.setText(url)

    def _pick_dir(self, *_) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta de grabaciones", self.rec_dir.text())
        if d:
            self.rec_dir.setText(d)

    def values(self) -> dict:
        return {
            "resolution": self.res.currentData(),
            "fps": self.fps.currentData(),
            "video_bitrate": self.vbr.value(),
            "video_encoder": self.venc.currentData(),
            "x264_preset": self.x264.currentData(),
            "audio_bitrate": self.abr.currentData(),
            "stream_bus": self.stream_bus.currentData(),
            "rec_bus": self.rec_bus.currentData(),
            "voice_confirm": self.voice_confirm.isChecked(),
            "voice_input": self.voice_src.currentData(),
            "voice_sens": self.voice_sens.value(),
            "stream_preset": self.preset.currentText(),
            "stream_url": self.url.text().strip(),
            "stream_key": self.key.text().strip(),
            "record_dir": str(Path(self.rec_dir.text().strip() or self.cfg["record_dir"])),
        }
