"""
ADV Transmiter Studio
=====================
Programa sencillo, hecho a la medida, para transmitir los cultos de la iglesia.
Usa el motor de OBS (libobs) por dentro a través de pylibobs.

Todo lo que pasa se guarda en log.txt (junto al programa) para poder
encontrar fallas.
"""

from __future__ import annotations

import functools
import logging
import sys
import time
import traceback
from pathlib import Path

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).parent
else:
    APP_DIR = Path(__file__).parent

logging.basicConfig(
    filename=str(APP_DIR / "log.txt"),
    filemode="w",
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(name)s  %(message)s",
    encoding="utf-8",
)
log = logging.getLogger("adv")


def _excepthook(exc_type, exc, tb):
    log.error("Error no controlado:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))


sys.excepthook = _excepthook

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QActionGroup, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel,  # noqa: E402
                               QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QSpinBox, QToolButton, QVBoxLayout, QWidget)

import config  # noqa: E402
import theme  # noqa: E402
from dialogs import AddInputDialog, FiltersDialog, InputConfigDialog, SettingsDialog  # noqa: E402
from engine import N_OVERLAYS, Engine  # noqa: E402
from editor import PreviewEditor
from scenes_dialog import ScenesDialog
from icons import icon
from widgets import AudioStrip, InputTile, MasterStrip, NativeVideo, PlayerBar  # noqa: E402


def safe(fn):
    """Si algo falla dentro de un botón, se anota en el log y se avisa sin cerrar el programa."""

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            log.exception("Error en %s", fn.__name__)
            self.flash(str(exc), error=True)

    return wrapper


class AspectBox(QWidget):
    """Acomoda el marco de video (barra de título + video) y su reproductor con la proporción
    del lienzo, para que el borde de color abrace el video sin franjas negras de sobra."""

    BORDER, BAR = 4, 22  # 2 px de borde a cada lado + barra de título

    def __init__(self, frame: QWidget, player: QWidget) -> None:
        super().__init__()
        self.frame, self.player = frame, player
        frame.setParent(self)
        player.setParent(self)
        frame.show()
        player.show()
        self.ratio = 16 / 9
        self.setMinimumSize(320, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_ratio(self, ratio: float) -> None:
        self.ratio = ratio
        self._layout()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout()

    def _layout(self) -> None:
        ph = self.player.height()
        vw = max(min(self.width() - self.BORDER, (self.height() - self.BORDER - self.BAR - ph) * self.ratio), 40)
        vh = vw / self.ratio
        fw, fh = int(vw + self.BORDER), int(vh + self.BORDER + self.BAR)
        x, y = (self.width() - fw) // 2, max((self.height() - fh - ph) // 2, 0)
        self.frame.setGeometry(x, y, fw, fh)
        self.player.setGeometry(x, y + fh, fw, ph)


class MainWindow(QMainWindow):
    def __init__(self, cfg: dict, saved_inputs: list[dict], colors: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self.saved_inputs = saved_inputs
        self.colors = colors
        self.engine = Engine(cfg)
        self.tiles: dict[int, InputTile] = {}
        self.strips: dict[int, AudioStrip] = {}
        self.aspect_boxes: list = []
        self.effect_key = cfg.get("transition", "fade")
        self._engine_ok = False

        self.setWindowTitle("ADV Transmiter Studio")
        self.resize(1180, 760)
        self.setMinimumSize(860, 600)
        self._build_ui()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        QTimer.singleShot(150, self._start_engine)

    # ==================================================================
    # Construcción de la ventana
    # ==================================================================
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        outer = QWidget()
        ol = QHBoxLayout(outer)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(0)
        root.addWidget(outer, 1)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(14, 12, 8, 10)
        bl.setSpacing(10)
        ol.addWidget(body, 1)
        ol.addWidget(self._mixer_panel())

        # --- Vista previa | transición | En vivo ------------------------
        top = QHBoxLayout()
        top.setSpacing(12)
        self.preview_video = NativeVideo()
        self.program_video = NativeVideo()
        self.preview_title = QLabel("VISTA PREVIA")
        self.program_title = QLabel("EN VIVO")
        self.preview_player = PlayerBar(self.colors)
        self.program_player = PlayerBar(self.colors)
        top.addLayout(self._panel(self.preview_title, self.preview_video, "preview", self.preview_player), 1)
        top.addLayout(self._transition_column())
        top.addLayout(self._panel(self.program_title, self.program_video, "program", self.program_player), 1)
        bl.addLayout(top, 1)

        # --- Inputs -------------------------------------------------------
        head = QHBoxLayout()
        head.addWidget(self._label("Inputs", "panelTitle"))
        head.addStretch(1)
        hint = self._label("Clic: a vista previa · Espacio: transición · Enter: corte · 1 a 9: elegir input",
                           "sub")
        head.addWidget(hint)
        bl.addLayout(head)

        self.tiles_row = QHBoxLayout()
        self.tiles_row.setContentsMargins(2, 2, 2, 2)
        self.tiles_row.setSpacing(10)
        self.tiles_row.addStretch(1)
        holder = QWidget()
        holder.setLayout(self.tiles_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        scroll.setFixedHeight(168)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bl.addWidget(scroll)

        # --- Barra de abajo -------------------------------------------------
        bar = QFrame()
        bar.setObjectName("bottomBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(8)
        self.add_btn = self._button("Agregar input", self.on_add_input)
        self.scenes_btn = self._button("Escenas", lambda *_: self.open_scenes())
        self.rec_btn = self._button("Grabar", self.on_toggle_record, object_name="live")
        self.stream_btn = self._button("Transmitir", self.on_toggle_stream, object_name="live")
        self.status = QLabel("Iniciando el motor…")
        self.status.setObjectName("sub")
        self.info = QLabel("")
        self.info.setObjectName("sub")
        settings_btn = QToolButton()
        settings_btn.setObjectName("gear")
        settings_btn.setText("Configuración")
        settings_btn.setIcon(icon("gear", self.colors["sub"]))
        settings_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        settings_btn.setStyleSheet("QToolButton { font-size: 13px; }")
        settings_btn.setFocusPolicy(Qt.NoFocus)
        settings_btn.clicked.connect(self.on_settings)
        h.addWidget(self.add_btn)
        h.addWidget(self.scenes_btn)
        h.addWidget(self.rec_btn)
        h.addWidget(self.stream_btn)
        h.addSpacing(12)
        h.addWidget(self.status, 1)
        h.addWidget(self.info)
        h.addWidget(settings_btn)
        root.addWidget(bar)

        # --- Atajos de teclado (solo en la ventana principal) ---------------
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.on_effect)
        QShortcut(QKeySequence(Qt.Key_Return), self, activated=self.on_cut)
        QShortcut(QKeySequence(Qt.Key_Enter), self, activated=self.on_cut)
        for n in range(1, 10):
            QShortcut(QKeySequence(str(n)), self, activated=lambda n=n: self.on_number_key(n))

    def _label(self, text: str, name: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(name)
        return lab

    def _button(self, text: str, slot, object_name: str | None = None) -> QPushButton:
        b = QPushButton(text)
        b.setFocusPolicy(Qt.NoFocus)
        if object_name:
            b.setObjectName(object_name)
        b.clicked.connect(slot)
        return b

    def _mixer_panel(self) -> QWidget:
        outer = QFrame()
        outer.setObjectName("mixer")
        outer.setFixedWidth(330)
        ov = QVBoxLayout(outer)
        ov.setContentsMargins(0, 0, 0, 0)
        ov.setSpacing(0)
        panel = QWidget()
        panel.setFixedHeight(268)
        ov.addWidget(panel)
        bible = QFrame()
        bible.setObjectName("biblePanel")
        bl_ = QVBoxLayout(bible)
        bl_.setContentsMargins(12, 10, 12, 10)
        bl_.addWidget(self._label("Biblia", "panelTitle"))
        bl_.addStretch(1)
        ov.addWidget(bible, 1)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(8, 12, 12, 10)
        lay.setSpacing(6)
        lay.addWidget(self._label("Mezclador de audio", "panelTitle"))
        self.mixer_row = QHBoxLayout()
        self.mixer_row.setContentsMargins(2, 2, 2, 2)
        self.mixer_row.setSpacing(8)
        self.mixer_row.addStretch(1)
        holder = QWidget()
        holder.setLayout(self.mixer_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.master = None  # se crea cuando arranca el motor
        self.mixer_split = QHBoxLayout()
        self.mixer_split.setSpacing(8)
        self.mixer_split.addWidget(scroll, 1)
        lay.addLayout(self.mixer_split, 1)
        self.mixer_hint = self._label("Cada input con sonido aparece aquí. Agrega un micrófono o el audio de la computadora con «Agregar input».", "sub")
        self.mixer_hint.setWordWrap(True)
        lay.addWidget(self.mixer_hint)
        return outer

    def _panel(self, title: QLabel, video: NativeVideo, role: str, player=None) -> QVBoxLayout:
        title.setObjectName("paneBar")
        title.setProperty("role", role)
        title.setFixedHeight(AspectBox.BAR)
        frame = QFrame()
        frame.setObjectName("videoFrame")
        frame.setProperty("role", role)
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        fl.addWidget(title)
        fl.addWidget(video, 1)
        box = AspectBox(frame, player)
        self.aspect_boxes.append(box)
        col = QVBoxLayout()
        col.addWidget(box, 1)
        return col

    def _transition_column(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addStretch(1)

        cut = QPushButton("Corte")
        cut.setObjectName("transition")
        cut.setFocusPolicy(Qt.NoFocus)
        cut.setFixedWidth(112)
        cut.clicked.connect(self.on_cut)
        col.addWidget(cut)

        row = QHBoxLayout()
        row.setSpacing(0)
        self.effect_btn = QPushButton("Fundido")
        self.effect_btn.setObjectName("transition")
        self.effect_btn.setFocusPolicy(Qt.NoFocus)
        self.effect_btn.setFixedWidth(84)
        self.effect_btn.clicked.connect(self.on_effect)
        self.effect_menu_btn = QToolButton()
        self.effect_menu_btn.setIcon(icon("chevron", self.colors["text"]))
        self.effect_menu_btn.setToolTip("Más transiciones")
        self.effect_menu_btn.setFocusPolicy(Qt.NoFocus)
        self.effect_menu_btn.setFixedWidth(28)
        self.effect_menu_btn.setStyleSheet("QToolButton { padding: 10px 0; }")
        self.effect_menu = QMenu(self)
        self.effect_group = QActionGroup(self)
        self.effect_group.setExclusive(True)
        self.effect_menu_btn.clicked.connect(self._show_effect_menu)
        row.addWidget(self.effect_btn)
        row.addWidget(self.effect_menu_btn)
        col.addLayout(row)

        col.addSpacing(10)
        lab = QLabel("Capas")
        lab.setObjectName("sub")
        lab.setAlignment(Qt.AlignCenter)
        col.addWidget(lab)
        orow = QHBoxLayout()
        orow.setSpacing(4)
        self.overlay_btns = []
        for n in range(N_OVERLAYS):
            b = QPushButton(str(n + 1))
            b.setObjectName("live")
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedWidth(26)
            b.setStyleSheet("QPushButton { padding: 6px 0; }")
            b.setToolTip(f"Capa {n + 1}: clic = mostrar/ocultar · clic derecho = elegir imagen")
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.clicked.connect(lambda _=False, n=n: self.on_overlay(n))
            b.customContextMenuRequested.connect(lambda _p, n=n: self.overlay_menu(n))
            orow.addWidget(b)
            self.overlay_btns.append(b)
        col.addLayout(orow)

        self.duration = QSpinBox()
        self.duration.setRange(100, 3000)
        self.duration.setSingleStep(100)
        self.duration.setSuffix(" ms")
        self.duration.setValue(int(self.cfg.get("transition_ms", 500)))
        self.duration.setFixedWidth(112)
        self.duration.setToolTip("Duración de la transición")
        col.addSpacing(10)
        col.addWidget(self.duration)
        col.addStretch(1)
        return col

    # ==================================================================
    # Arranque del motor
    # ==================================================================
    def _start_engine(self) -> None:
        try:
            self.engine.start()
        except Exception as exc:  # noqa: BLE001
            log.exception("Falló el inicio del motor")
            QMessageBox.critical(
                self, "No se pudo iniciar el motor",
                f"{exc}\n\nRevisa el archivo log.txt que está junto al programa.")
            QApplication.quit()
            return
        self._engine_ok = True

        from pylibobs import render_main_texture_letterboxed
        from pylibobs.display import render_source_letterboxed

        e = self.engine
        self.program_video.set_draw_fn(lambda cx, cy: render_main_texture_letterboxed(e.W, e.H, cx, cy))

        def draw_preview(cx, cy):
            ptr = e.preview_ptr
            if ptr:
                render_source_letterboxed(ptr, e.W, e.H, cx, cy)
                if e.handles_ptr:
                    render_source_letterboxed(e.handles_ptr, e.W, e.H, cx, cy)

        self.preview_video.set_draw_fn(draw_preview)
        self.editor = PreviewEditor(e, self.preview_video)
        self.program_video.create_display()
        self.preview_video.create_display()

        for box in self.aspect_boxes:
            box.set_ratio(e.W / e.H)
        self.master = MasterStrip(e, self.colors)
        self.mixer_split.addWidget(self.master)
        self._fill_effect_menu()

        problems = e.import_inputs(self.saved_inputs)
        for inp in e.inputs:
            self._add_tile(inp)
        for n, name in enumerate(self.cfg.get("overlays") or []):
            if n < N_OVERLAYS and name:
                for inp in e.inputs:
                    if inp.name == name and inp.is_video:
                        e.set_overlay(n, inp)
        e.import_scenes(self.cfg.get("scenes"))
        for sc in e.scenes:
            self._add_scene_tile(sc)
        self._refresh_overlays()
        self._refresh()
        if problems:
            QMessageBox.warning(self, "Algunos inputs no se pudieron restaurar", "\n".join(problems))

        self.engine.sync_monitoring()
        self.info.setText(f"{e.W}×{e.H} · {e.fps} fps")
        self.flash("Listo")
        self.timer.start(100)

    def _fill_effect_menu(self) -> None:
        self.effect_menu.clear()
        options = self.engine.available_transition_list()
        keys = [k for k, _ in options if k != "cut"]
        if self.effect_key not in keys:
            self.effect_key = keys[0] if keys else "cut"
        for key, name in options:
            if key == "cut":
                continue
            act = self.effect_menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(key == self.effect_key)
            self.effect_group.addAction(act)
            act.triggered.connect(lambda _=False, k=key: self._set_effect(k))
        self._set_effect(self.effect_key)

    def _set_effect(self, key: str) -> None:
        self.effect_key = key
        self.cfg["transition"] = key
        names = dict(self.engine.available_transition_list())
        self.effect_btn.setText(names.get(key, "Fundido"))

    def _show_effect_menu(self, *_) -> None:
        self.effect_menu.exec(self.effect_menu_btn.mapToGlobal(QPoint(0, self.effect_menu_btn.height())))

    # ==================================================================
    # Inputs (mosaicos)
    # ==================================================================
    def _add_tile(self, inp) -> None:
        if inp.is_video:
            tile = InputTile(inp, sum(1 for i in self.engine.inputs if i.is_video and i.uid in self.tiles) + 1,
                             self.engine, self.colors)
            tile.selected.connect(self.on_select_input)
            tile.configure.connect(self.configure_input)
            tile.menu_requested.connect(self.on_tile_menu)
            self.tiles[inp.uid] = tile
            self.tiles_row.insertWidget(self.tiles_row.count() - 1, tile)
            if tile.video is not None:
                tile.video.create_display()
        if inp.has_audio:
            strip = AudioStrip(inp, self.engine, self.colors)
            strip.configure.connect(self.configure_input)
            strip.menu_requested.connect(self.on_tile_menu)
            self.strips[inp.uid] = strip
            self.mixer_row.insertWidget(self.mixer_row.count() - 1, strip)
        self.mixer_hint.setVisible(not self.strips)

    def _renumber(self) -> None:
        videos = [i for i in self.engine.inputs if i.is_video]
        for i, inp in enumerate(videos, start=1):
            self.tiles[inp.uid].set_index(i)

    def _refresh(self) -> None:
        e = self.engine
        for inp in list(e.inputs) + list(e.scenes):
            if inp.uid in self.tiles:
                state = "program" if inp is e.program else "preview" if inp is e.preview else ""
                self.tiles[inp.uid].set_state(state)
        if hasattr(self, "editor"):
            self.editor.refresh()
        self.preview_player.set_input(e.preview)
        self.program_player.set_input(e.program)
        self.preview_title.setText("VISTA PREVIA" + (f"  ·  {e.preview.name}" if e.preview else ""))
        self.program_title.setText("EN VIVO" + (f"  ·  {e.program.name}" if e.program else ""))

    @safe
    def on_add_input(self, *_) -> None:
        if not self._engine_ok:
            return
        dlg = AddInputDialog(self.engine, self)
        if dlg.exec() != QDialog.Accepted:
            return
        inp = self.engine.add_input(dlg.type_key, dlg.name)
        self._add_tile(inp)
        self._refresh()
        self.configure_input(inp)  # igual que en OBS: se abre la configuración del input nuevo
        self.save()

    # ==================================================================
    # Escenas
    # ==================================================================
    def _add_scene_tile(self, sc) -> None:
        tile = InputTile(sc, "Esc", self.engine, self.colors)
        tile.selected.connect(self.on_select_input)
        tile.configure.connect(lambda s: self.open_scenes(s))
        tile.menu_requested.connect(self.on_scene_menu)
        self.tiles[sc.uid] = tile
        self.tiles_row.insertWidget(self.tiles_row.count() - 1, tile)
        tile.video.create_display()

    # Los usa la ventana de escenas para avisar de sus cambios
    def scene_added(self, sc) -> None:
        self._add_scene_tile(sc)
        self._refresh()
        self.save()

    def scene_removing(self, sc) -> None:
        tile = self.tiles.pop(sc.uid, None)
        if tile is not None:
            tile.shutdown()
            self.tiles_row.removeWidget(tile)
            tile.deleteLater()

    def scenes_touched(self, save: bool = True, structure: bool = False) -> None:
        if structure:
            for sc in self.engine.scenes:
                if sc.uid in self.tiles:
                    self.tiles[sc.uid].set_name(sc.name)
        self._refresh()
        if save:
            self.save()

    @safe
    def open_scenes(self, sc=None) -> None:
        if not self._engine_ok:
            return
        dlg = getattr(self, "scenes_dlg", None)
        if dlg is None:
            dlg = self.scenes_dlg = ScenesDialog(self.engine, self, self)
        dlg.refresh()
        if sc is not None:
            dlg.select_scene(sc)
        dlg.show()
        dlg.raise_()

    @safe
    def on_scene_menu(self, sc, pos) -> None:
        menu = QMenu(self)
        menu.addAction("Enviar a vista previa", lambda: self.on_select_input(sc))
        menu.addAction("Editar escena…", lambda: self.open_scenes(sc))
        menu.exec(pos)

    @safe
    def configure_input(self, inp) -> None:
        dlg = InputConfigDialog(inp.source, inp.name, self, inp=inp, engine=self.engine)
        if dlg.exec() == QDialog.Accepted:
            if dlg.name and dlg.name != inp.name:
                self.engine.rename_input(inp, dlg.name)
                if inp.uid in self.tiles:
                    self.tiles[inp.uid].set_name(inp.name)
                if inp.uid in self.strips:
                    self.strips[inp.uid].set_name(inp.name)
                self._refresh()
        self.save()

    @safe
    def open_filters(self, inp) -> None:
        FiltersDialog(inp.source, inp.name, self).exec()
        self.save()

    @safe
    def on_select_input(self, inp) -> None:
        if inp.is_video:
            self.engine.set_preview(inp)
            self._refresh()
            if inp is self.engine.program:
                self.flash(f"«{inp.name}» está en vivo y también en vista previa")

    @safe
    def on_number_key(self, n: int) -> None:
        videos = [i for i in self.engine.inputs if i.is_video]
        if 1 <= n <= len(videos):
            self.on_select_input(videos[n - 1])

    @safe
    def on_tile_menu(self, inp, pos) -> None:
        menu = QMenu(self)
        if inp.is_video:
            menu.addAction("Enviar a vista previa", lambda: self.on_select_input(inp))
            sub = menu.addMenu("Poner en una capa")
            for n in range(N_OVERLAYS):
                sub.addAction(f"Capa {n + 1}", lambda n=n: self.assign_overlay(n, inp))
        menu.addAction("Configurar…", lambda: self.configure_input(inp))
        menu.addAction("Filtros y efectos…", lambda: self.open_filters(inp))
        menu.addSeparator()
        menu.addAction("Quitar input", lambda: self.remove_input(inp))
        menu.exec(pos)

    # -- capas (overlays) ---------------------------------------------------
    def _refresh_overlays(self) -> None:
        for n, b in enumerate(self.overlay_btns):
            inp = self.engine.overlay_input(n)
            on = self.engine.overlay_on(n)
            b.setProperty("on", "true" if on else "false")
            b.setToolTip(f"Capa {n + 1}: " + (inp.name if inp else "vacía")
                         + " · clic = mostrar/ocultar · clic derecho = elegir")
            b.style().unpolish(b)
            b.style().polish(b)

    @safe
    def assign_overlay(self, n: int, inp, show: bool = True) -> None:
        self.engine.set_overlay(n, inp)
        if inp is not None and show:
            self.engine.toggle_overlay(n)
        self._refresh_overlays()
        self.cfg["overlays"] = [self.engine.overlay_input(i).name if self.engine.overlay_input(i) else None
                                for i in range(N_OVERLAYS)]
        self.save()

    def overlay_menu(self, n: int) -> None:
        menu = QMenu(self)
        for inp in self.engine.inputs:
            if inp.is_video:
                menu.addAction(inp.name, lambda inp=inp: self.assign_overlay(n, inp))
        menu.addSeparator()
        menu.addAction("Vaciar esta capa", lambda: self.assign_overlay(n, None))
        menu.exec(self.overlay_btns[n].mapToGlobal(QPoint(0, self.overlay_btns[n].height())))

    @safe
    def on_overlay(self, n: int, *_) -> None:
        if self.engine.overlay_input(n) is None:
            self.overlay_menu(n)
            return
        self.engine.toggle_overlay(n)
        self._refresh_overlays()

    @safe
    def remove_input(self, inp) -> None:
        if self.engine.input_is_live(inp):
            QMessageBox.information(self, "No se puede quitar",
                                    "Ese input está en vivo. Cambia a otro antes de quitarlo.")
            return
        if QMessageBox.question(self, "Quitar input", f"¿Quitar «{inp.name}»?") != QMessageBox.Yes:
            return
        tile = self.tiles.pop(inp.uid, None)
        strip = self.strips.pop(inp.uid, None)
        if tile is not None:
            tile.shutdown()  # primero se suelta la pantalla, después el input
        self.engine.remove_input(inp)
        for w in (tile, strip):
            if w is None:
                continue
            parent = w.parentWidget()
            if parent is not None and parent.layout() is not None:
                parent.layout().removeWidget(w)
            w.deleteLater()
        self.mixer_hint.setVisible(not self.strips)
        self._refresh_overlays()
        self._renumber()
        if getattr(self, "scenes_dlg", None) is not None:
            self.scenes_dlg.refresh()
        self._refresh()
        self.save()

    # ==================================================================
    # Transiciones
    # ==================================================================
    @safe
    def on_cut(self, *_) -> None:
        self._take("cut")

    @safe
    def on_effect(self, *_) -> None:
        self._take(self.effect_key)

    def _take(self, key: str) -> None:
        if not self._engine_ok:
            return
        if self.engine.preview is None:
            self.flash("Elige primero un input para la vista previa")
            return
        self.cfg["transition_ms"] = self.duration.value()
        if self.engine.take(key, self.duration.value()):
            self._refresh()

    # ==================================================================
    # Grabar y transmitir
    # ==================================================================
    @safe
    def on_toggle_record(self, *_) -> None:
        e = self.engine
        if e.recording:
            e.stop_recording()
            self.flash("Grabación guardada en " + str(e.rec_path))
        else:
            path = e.start_recording()
            self.flash("Grabando en " + str(path))
        self._update_buttons()

    @safe
    def on_toggle_stream(self, *_) -> None:
        e = self.engine
        if e.streaming:
            ask = QMessageBox.question(self, "Detener transmisión",
                                       "¿Seguro que quieres terminar la transmisión en vivo?")
            if ask != QMessageBox.Yes:
                return
            e.stop_stream()
            self.flash("Transmisión terminada")
        else:
            e.start_stream()
            self.flash("Transmitiendo")
        self._update_buttons()

    def _update_buttons(self) -> None:
        for btn, on, off, on_text in (
            (self.rec_btn, self.engine.recording, "Grabar", "Detener grabación"),
            (self.stream_btn, self.engine.streaming, "Transmitir", "Detener transmisión"),
        ):
            btn.setText(on_text if on else off)
            btn.setProperty("on", "true" if on else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # ==================================================================
    # Configuración, guardado y mensajes
    # ==================================================================
    @safe
    def on_settings(self, *_) -> None:
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() != QDialog.Accepted:
            return
        old_video = (self.cfg["resolution"], self.cfg["fps"])
        self.cfg.update(dlg.values())
        self.save()
        if (self.cfg["resolution"], self.cfg["fps"]) != old_video:
            QMessageBox.information(self, "Configuración guardada",
                                    "La resolución y los fotogramas se aplicarán la próxima vez que abras el programa.")
        else:
            self.flash("Configuración guardada")

    def save(self) -> None:
        if self._engine_ok:
            self.cfg["schema"] = 2
            self.cfg["scenes"] = self.engine.export_scenes()
            self.cfg["overlays"] = [self.engine.overlay_input(i).name if self.engine.overlay_input(i) else None
                                    for i in range(N_OVERLAYS)]
            config.save(self.cfg, self.engine.export_inputs())

    def flash(self, text: str, error: bool = False) -> None:
        self._base_status = text
        self.status.setText(("Error: " if error else "") + text)

    def _tick(self) -> None:
        self.engine.poll_levels()
        self._diag_t = getattr(self, "_diag_t", 0) + 1
        if self._diag_t % 50 == 1:  # cada 5 s al log, para encontrar fallas de audio
            for line in self.engine.audio_report():
                log.info(line)
        for tile in self.tiles.values():
            tile.update_level()
        for strip in self.strips.values():
            strip.update_level()
        if self.master is not None:
            self.master.update_level()
        self.preview_player.refresh()
        self.program_player.refresh()
        e = self.engine
        parts = []
        if e.recording:
            parts.append(f"Grabando {self._fmt(time.time() - e.rec_started)}")
        if e.streaming:
            st = e.stream_stats()
            extra = " · reconectando…" if st.get("reconnecting") else ""
            dropped = st.get("dropped", 0)
            parts.append(f"EN VIVO {self._fmt(time.time() - e.stream_started)}"
                         + (f" · {dropped} cuadros perdidos" if dropped else "") + extra)
        if parts:
            self.status.setText("   ".join(parts))
        elif self.status.text().startswith(("Grabando", "EN VIVO")):
            self.status.setText(getattr(self, "_base_status", "Listo"))

    @staticmethod
    def _fmt(sec: float) -> str:
        sec = int(sec)
        return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"

    # ==================================================================
    # Cierre
    # ==================================================================
    def closeEvent(self, event) -> None:
        if self._engine_ok and (self.engine.streaming or self.engine.recording):
            ask = QMessageBox.question(
                self, "Cerrar el programa",
                "Se está transmitiendo o grabando. ¿Seguro que quieres cerrar?")
            if ask != QMessageBox.Yes:
                event.ignore()
                return
        self.timer.stop()
        try:
            self.save()
            for tile in self.tiles.values():
                tile.shutdown()
            self.preview_video.release_display()
            self.program_video.release_display()
            if self._engine_ok:
                self.engine.shutdown()
        except Exception:  # noqa: BLE001
            log.exception("Error al cerrar")
        log.info("Programa cerrado")
        event.accept()


def main() -> int:
    log.info("Arrancando. Python %s", sys.version)
    app = QApplication(sys.argv)
    app.setApplicationName("ADV Transmiter Studio")
    dark = theme.is_dark(app)
    app.setStyleSheet(theme.build_qss(dark))
    cfg, inputs = config.load()
    win = MainWindow(cfg, inputs, theme.colors(dark))
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
