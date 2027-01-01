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

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QActionGroup, QGuiApplication, QColor, QKeySequence, QPainter, QPen, QPixmap, QShortcut  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,  # noqa: E402
                               QInputDialog, QLineEdit, QListWidget, QPlainTextEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QSpinBox, QToolButton, QVBoxLayout, QWidget)

import bench  # noqa: E402
import bible_screen  # noqa: E402
import config  # noqa: E402
import fluent_ui  # noqa: E402
import glass  # noqa: E402
import sysmon  # noqa: E402
import remote  # noqa: E402
import screens  # noqa: E402
import theme  # noqa: E402
import volume  # noqa: E402
from dialogs import wifi_help, AddInputDialog, FiltersDialog, InputConfigDialog, SettingsDialog  # noqa: E402
from engine import N_OVERLAYS, Composition, Engine  # noqa: E402
from editor import PreviewEditor
from buses_dialog import BusesDialog
from multiview import CleanOutput, MultiviewWindow, go_fullscreen, screen_list
from overlay_dialog import OverlayDialog
from scenes_dialog import ScenesDialog
import shortcuts
from core import presets
from shortcuts_dialog import ShortcutsDialog
from tools_panel import ToolsPanel
from icons import asset, icon, logo_icon
from widgets import AudioStrip, ElidedLabel, InputTile, MasterStrip, NativeVideo, PlayerBar, TileArea  # noqa: E402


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
    GLASS_BORDER, GLASS_BAR = 12, 28  # diseño nuevo: 6 px de bisel, para que la esquina recta del video quepa en la curva

    def __init__(self, frame: QWidget, player: QWidget) -> None:
        super().__init__()
        if fluent_ui.on():
            self.BORDER, self.BAR = self.GLASS_BORDER, self.GLASS_BAR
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
        self.updateGeometry()
        self._layout()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        # alto exacto para ese ancho: el layout no deja franjas vacías arriba ni abajo del video
        return int((w - self.BORDER) / self.ratio) + self.BORDER + self.BAR + self.player.height()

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


class WinButton(QPushButton):
    """Botón de ventana dibujado con líneas: el símbolo queda siempre en el centro exacto, sin depender de la fuente."""

    def __init__(self, kind: str, tip: str) -> None:
        super().__init__()
        self.kind = kind
        self.setObjectName("winButton")
        self.setToolTip(tip)
        self.setFixedSize(40, 32)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.ArrowCursor)

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse()
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#c42b1c") if self.kind == "close" else QColor(255, 255, 255, 40))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        p.setPen(QPen(QColor("#ffffff") if hover and self.kind == "close" else QColor(230, 232, 238), 1.4))
        cx, cy, r = self.width() / 2, self.height() / 2, 5.0
        if self.kind == "min":
            p.drawLine(QRectF(cx - r, cy, 2 * r, 0).topLeft(), QRectF(cx - r, cy, 2 * r, 0).topRight())
        elif self.kind == "max":
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(cx - r, cy - r, 2 * r, 2 * r), 1.5, 1.5)
        else:
            p.drawLine(QRectF(cx - r, cy - r, 0, 0).topLeft(), QRectF(cx + r, cy + r, 0, 0).topLeft())
            p.drawLine(QRectF(cx + r, cy - r, 0, 0).topLeft(), QRectF(cx - r, cy + r, 0, 0).topLeft())


class TitleBar(QWidget):
    """Barra superior que también mueve la ventana (la ventana no tiene barra de Windows)."""

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton and self.window().windowHandle():
            if self.window()._max:
                self.window().toggle_max()  # arrastrar una ventana maximizada la devuelve a su tamaño normal
            self.window().windowHandle().startSystemMove()  # Windows también ajusta a los bordes (snap)

    def mouseDoubleClickEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self.window().toggle_max()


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
        self._max, self._normal_geo = False, None
        self.remote = remote.RemoteControl(self)
        self.setMinimumSize(860, 600)
        self._build_ui()

        self.bench = None  # medición de rendimiento: solo existe si se activa (bench.py)
        self._sampler = sysmon.Sampler()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        QTimer.singleShot(150, self._start_engine)

    # ==================================================================
    # Construcción de la ventana
    # ==================================================================
    def _build_menus(self) -> None:
        """Menús de escritorio con acciones que ya existen en ADV Studio."""
        menu = self.menuBar()

        file_menu = menu.addMenu("File")
        file_menu.addAction("Configuración…", self.on_settings)
        file_menu.addSeparator()
        file_menu.addAction("Salir", self.close)

        edit_menu = menu.addMenu("Edit")
        edit_menu.addAction("Atajos de teclado…", self.edit_shortcuts)

        view_menu = menu.addMenu("View")
        view_menu.addAction("Multiview", self.open_multiview)
        view_menu.addAction("Salida limpia", self.open_clean_output)

    def _production_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("productionBar")
        bar.setFixedHeight(48)
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 5, 14, 5)
        h.setSpacing(10)

        self.status = QLabel("Iniciando el motor…")
        self.status.setObjectName("sub")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status.setMinimumWidth(80)
        h.addWidget(self.status, 1)

        self.perf = QLabel("")
        self.perf.setObjectName("sub")
        h.addWidget(self.perf)

        self.info = QLabel("")
        self.info.setObjectName("sub")
        h.addWidget(self.info)

        h.addSpacing(8)
        self.rec_btn = self._button("Grabar", self.on_toggle_record, object_name="live")
        self.stream_btn = self._button("Transmitir", self.on_toggle_stream, object_name="live")
        h.addWidget(self.rec_btn)
        h.addWidget(self.stream_btn)
        return bar

    def toggle_max(self) -> None:
        # Maximizar a mano (el estado nativo de una ventana sin marco falla en Windows): se guarda el tamaño y se restaura igual.
        if self._max or self.isMaximized():
            self._max = False
            self.showNormal()
            if self._normal_geo is not None:
                self.setGeometry(self._normal_geo)
            return
        self._normal_geo = self.geometry()
        self._max = True
        self.setGeometry((self.screen() or QGuiApplication.primaryScreen()).availableGeometry())

    def _edges(self, pos) -> Qt.Edges:
        w, h, m = self.centralWidget().width(), self.centralWidget().height(), 5
        e = Qt.Edges()
        if pos.x() < m: e |= Qt.LeftEdge
        if pos.x() >= w - m: e |= Qt.RightEdge
        if pos.y() < m: e |= Qt.TopEdge
        if pos.y() >= h - m: e |= Qt.BottomEdge
        return e

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.centralWidget() and not (self._max or self.isMaximized()) and ev.type() in (QEvent.MouseMove, QEvent.MouseButtonPress):
            ed = self._edges(ev.position().toPoint())
            if ev.type() == QEvent.MouseMove:
                diag = ed in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge)
                anti = ed in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge)
                horiz, vert = bool(ed & (Qt.LeftEdge | Qt.RightEdge)), bool(ed & (Qt.TopEdge | Qt.BottomEdge))
                shape = (Qt.SizeFDiagCursor if diag else Qt.SizeBDiagCursor if anti else
                         Qt.SizeHorCursor if horiz and not vert else Qt.SizeVerCursor if vert and not horiz else None)
                obj.setCursor(shape) if shape is not None else obj.unsetCursor()
            elif ed and ev.button() == Qt.LeftButton and self.windowHandle():
                self.windowHandle().startSystemResize(ed)
                return True
        return super().eventFilter(obj, ev)

    def _build_ui(self) -> None:
        if fluent_ui.on():
            self._build_ui_new()  # sin menú File/Edit/View: todo está en Herramientas, Configuración y Multiview
            return
        self._build_menus()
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
        mid = QHBoxLayout()
        mid.setSpacing(10)
        mid.addWidget(self._scene_panel())
        right = QVBoxLayout()
        head = QHBoxLayout()
        self.inputs_title = self._label("Inputs", "panelTitle")
        head.addWidget(self.inputs_title)
        head.addStretch(1)
        hint = self._label("Clic: a vista previa · Espacio: transición · Enter: corte · 1 a 9: elegir input",
                           "sub")
        head.addWidget(hint)
        right.addLayout(head)

        self.tiles_row = QGridLayout()  # dos filas de inputs, se llenan de arriba abajo y luego a la derecha
        self.tiles_row.setContentsMargins(2, 2, 2, 2)
        self.tiles_row.setSpacing(8)
        self._grid_cols = 0
        self.empty_hint = self._label("Esta escena está vacía. Usa «Agregar input» o el clic derecho en un input de otra escena.", "sub")
        self.tiles_row.addWidget(self.empty_hint, 0, 0, 1, 6)
        holder = QWidget()
        holder.setLayout(self.tiles_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        scroll.setFixedHeight(226)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right.addWidget(scroll)
        mid.addLayout(right, 1)
        bl.addLayout(mid)

        # --- Barra de abajo -------------------------------------------------
        bar = QFrame()
        bar.setObjectName("bottomBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(8)
        self.add_btn = self._button("Agregar input", self.on_add_input)
        settings_btn = QToolButton()
        settings_btn.setObjectName("gear")
        settings_btn.setText("Configuración")
        settings_btn.setIcon(icon("gear", self.colors["sub"]))
        settings_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        settings_btn.setStyleSheet("QToolButton { font-size: 13px; }")
        settings_btn.setFocusPolicy(Qt.NoFocus)
        settings_btn.clicked.connect(self.on_settings)
        h.addWidget(self.add_btn)
        h.addWidget(self._button("Multiview", self.open_multiview))
        tools_btn = self._button("Herramientas", lambda *_: None)
        tools_btn.setMenu(self._tools_menu())
        h.addWidget(tools_btn)
        h.addWidget(settings_btn)
        root.addWidget(bar)
        root.insertWidget(0, self._production_bar())

        self._shortcuts_setup()

    # ------------------------------------------------------------------
    # Diseño nuevo: barra superior, barra lateral de escenas y acciones, centro, y mezclador con herramientas a la derecha
    # ------------------------------------------------------------------
    def _nav(self, text: str, slot, icon_name: str) -> QPushButton:
        b = fluent_ui.button(text, "ghost", icon=icon_name)
        b.setObjectName("nav")
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(slot)
        return b

    def _icon_btn(self, icon_name: str, tip: str, slot=None) -> QPushButton:
        """Botón redondo solo con icono; el nombre sale al pasar el mouse y lo leen los lectores de pantalla."""
        b = QPushButton()
        b.setObjectName("round")
        b.setIcon(icon(icon_name, self.colors["text"]))
        b.setFixedSize(34, 34)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setFocusPolicy(Qt.NoFocus)
        if slot is not None:
            b.clicked.connect(slot)
        return b

    def _icon_text_btn(self, icon_name: str, text: str, slot, name: str = "", color: str = "") -> QPushButton:
        b = QPushButton(text)
        b.setIcon(icon(icon_name, color or self.colors["text"]))
        b.setObjectName(name)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(slot)
        return b

    def _top_bar(self) -> QWidget:
        """Izquierda: marca y estado. Centro: las pantallas. Derecha: lo de toda la app, grabar y transmitir."""
        bar = TitleBar()  # sin fondo ni línea: se ve el fondo común
        bar.setFixedHeight(56)
        h = QHBoxLayout(bar)
        h.setContentsMargins(13, 8, 9, 8)
        h.setSpacing(12)
        left, right = QHBoxLayout(), QHBoxLayout()
        left.setSpacing(8)
        right.setSpacing(8)
        mark = QLabel()
        mark.setObjectName("brandMark")
        mark.setAlignment(Qt.AlignCenter)
        mark.setFixedSize(30, 30)
        mark.setPixmap(QPixmap(str(asset("logo.png"))).scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        left.addWidget(mark)
        self.brand = self._label("ADV Studio", "brand")
        left.addWidget(self.brand)
        self.status = QLabel("Iniciando el motor…")
        self.status.setObjectName("statusText")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # un texto largo no ensancha la ventana
        left.addSpacing(6)
        left.addWidget(self.status, 1)
        self.perf = self._label("", "chip")
        self.info = self._label("", "chip")
        left.addWidget(self.perf)
        left.addWidget(self.info)
        self.nav = glass.Segmented(("Biblia", "Producción", "Audio"))
        right.addStretch(1)
        tools_btn = self._icon_btn("sliders", "Herramientas: presets, atajos y control remoto")
        tools_btn.setMenu(self._tools_menu())
        right.addWidget(tools_btn)
        right.addWidget(self._icon_btn("gear", "Configuración", self.on_settings))
        right.addSpacing(4)
        self.rec_btn = self._icon_text_btn("record", "Grabar", self.on_toggle_record, "rec", self.colors["danger"])
        self.stream_btn = self._icon_text_btn("broadcast", "Transmitir", self.on_toggle_stream, "stream")
        for b in (self.rec_btn, self.stream_btn):
            b.setFixedHeight(36)
            right.addWidget(b)
        wins = QHBoxLayout()
        wins.setSpacing(0)
        for kind, tip, slot in (("min", "Minimizar", self.showMinimized),
                                ("max", "Maximizar o restaurar", self.toggle_max),
                                ("close", "Cerrar", self.close)):
            b = WinButton(kind, tip)
            b.clicked.connect(slot)
            wins.addWidget(b, 0, Qt.AlignVCenter)
        right.addLayout(wins)
        h.addLayout(left, 1)
        h.addWidget(self.nav, 0, Qt.AlignVCenter)
        h.addLayout(right, 1)
        return bar

    def _fit_top_bar(self) -> None:
        """En ventanas angostas se guarda primero lo que solo informa; los botones nunca se esconden."""
        w = self.width()
        busy = self._engine_ok and (self.engine.recording or self.engine.streaming)
        self.perf.setVisible(w >= (1560 if busy else 1300))
        self.info.setVisible(w >= (1800 if busy else 1540))
        self.brand.setVisible(w >= (1400 if busy else 1180))
        if self._engine_ok and w < 1400:  # el cuadro de «detener» ya lo dice; el texto completo queda en la ayuda
            if self.engine.recording:
                self.rec_btn.setText("Grabación")
            if self.engine.streaming:
                self.stream_btn.setText("Transmisión")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if fluent_ui.on():
            if self._engine_ok:
                self._update_buttons()  # también ajusta la barra
            else:
                self._fit_top_bar()

    def _transition_panel(self) -> QWidget:
        """Entre las dos pantallas: la transición elegida es el botón principal; debajo, corte, duración y overlays."""
        panel = glass.GlassFrame()
        panel.setFixedWidth(146)
        col = QVBoxLayout(panel)
        col.setContentsMargins(12, 12, 12, 12)
        col.setSpacing(8)
        take = QHBoxLayout()
        take.setSpacing(0)
        self.effect_btn = QPushButton("Fundido")
        self.effect_btn.setObjectName("takeMain")
        self.effect_btn.setToolTip("Pasa la vista previa a En vivo con esta transición (Espacio)")
        self.effect_btn.clicked.connect(self.on_effect)
        self.effect_menu_btn = QToolButton()
        self.effect_menu_btn.setObjectName("takeMore")
        self.effect_menu_btn.setIcon(icon("chevron", self.colors["on_accent"]))
        self.effect_menu_btn.setToolTip("Elegir otra transición")
        self.effect_menu_btn.setFixedWidth(28)
        self.effect_menu = QMenu(self)
        self.effect_group = QActionGroup(self)
        self.effect_group.setExclusive(True)
        self.effect_menu_btn.clicked.connect(self._show_effect_menu)
        take.addWidget(self.effect_btn, 1)
        take.addWidget(self.effect_menu_btn)
        col.addLayout(take)
        cut = QPushButton("Corte")
        cut.setToolTip("Cambia de golpe, sin transición (Enter)")
        cut.clicked.connect(self.on_cut)
        col.addWidget(cut)
        for b in (self.effect_btn, self.effect_menu_btn, cut):
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedHeight(36)

        self.duration = QSpinBox()
        self.duration.setObjectName("stepValue")
        self.duration.setRange(100, 3000)
        self.duration.setSingleStep(100)
        self.duration.setSuffix(" ms")
        self.duration.setValue(int(self.cfg.get("transition_ms", 500)))
        self.duration.setAlignment(Qt.AlignCenter)
        self.duration.setToolTip("Duración de la transición")
        step = QFrame()
        step.setObjectName("stepper")
        step.setFixedHeight(32)
        sl = QHBoxLayout(step)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(0)
        for text, tip, slot in (("−", "Más corta", self.duration.stepDown), ("+", "Más larga", self.duration.stepUp)):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRepeat(True)
            b.setFixedSize(26, 26)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(slot)
            sl.addWidget(b)
        sl.insertWidget(1, self.duration, 1)
        col.addWidget(step)

        col.addStretch(1)
        self.overlay_info = self._label("Overlays", "sub")
        col.addWidget(self.overlay_info)
        grid = QGridLayout()
        grid.setSpacing(5)
        self.overlay_btns = []
        for n in range(N_OVERLAYS):
            b = QPushButton(str(n + 1))
            b.setObjectName("live")
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedHeight(28)
            b.setMinimumWidth(20)
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.clicked.connect(lambda _=False, n=n: self.on_overlay(n))
            b.customContextMenuRequested.connect(lambda _p, n=n: self.overlay_menu(n))
            grid.addWidget(b, n // 4, n % 4)
            self.overlay_btns.append(b)
        col.addLayout(grid)
        return panel

    def _scenes_glass(self) -> QWidget:
        """Lista de escenas con su botón + arriba. Un punto rojo marca la que está al aire y uno verde la vista previa."""
        panel = glass.GlassFrame()
        panel.setFixedWidth(232)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(self._label("Escenas", "heading"), 1)
        head.addWidget(self._icon_btn("plus", "Agregar escena", self.on_new_scene))
        lay.addLayout(head)
        self.scene_list = QListWidget()
        self.scene_list.setObjectName("scenes")
        self.scene_list.setSpacing(1)
        self.scene_list.setIconSize(QSize(14, 14))
        self.scene_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scene_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.scene_list.itemClicked.connect(self._scene_clicked)
        self.scene_list.customContextMenuRequested.connect(self._scene_menu_at)
        lay.addWidget(self.scene_list, 1)
        return panel

    def _inputs_glass(self) -> QWidget:
        """Los inputs de la escena y, en la misma fila del título, lo que se hace con ellos."""
        panel = glass.GlassFrame()
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(14, 12, 8, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 6, 0)
        head.setSpacing(8)
        self.inputs_title = ElidedLabel("Inputs")
        self.inputs_title.setObjectName("heading")
        head.addWidget(self.inputs_title, 1)
        head.addWidget(self._icon_text_btn("grid", "Multiview", self.open_multiview))
        self.add_btn = self._icon_text_btn("plus", "Agregar input", self.on_add_input)
        head.addWidget(self.add_btn)
        for i in range(1, head.count()):
            head.itemAt(i).widget().setFixedHeight(34)
        lay.addLayout(head)
        self.tiles_row = QGridLayout()
        self.tiles_row.setContentsMargins(0, 2, 2, 2)
        self.tiles_row.setSpacing(10)
        self._grid_cols = (0, 0)
        self.empty_hint = self._label("Esta escena está vacía. Usa «Agregar input» o el clic derecho en un input de otra escena.", "sub")
        self.empty_hint.setWordWrap(True)
        self.tiles_row.addWidget(self.empty_hint, 0, 0, 1, 6)
        holder = QWidget()
        holder.setLayout(self.tiles_row)
        self.tiles_scroll = TileArea()
        self.tiles_scroll.setWidgetResizable(True)
        self.tiles_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tiles_scroll.setWidget(holder)
        self.tiles_scroll.setMinimumHeight(140)  # al menos una fila completa en ventanas bajas
        self.tiles_scroll.resized.connect(self._tiles_resized)
        lay.addWidget(self.tiles_scroll, 1)
        return panel

    def _build_ui_new(self) -> None:
        self.setMinimumSize(1100, 600)  # el diseño se adapta a ventanas bajas: el mínimo real lo marca el contenido
        self.setWindowFlag(Qt.FramelessWindowHint, True)  # sin barra de Windows: los botones están en la barra superior
        central = glass.Backdrop()
        central.setMouseTracking(True)
        central.installEventFilter(self)  # el borde de 5 px de la ventana sirve para cambiar su tamaño
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(5, 5, 5, 5)
        root.setSpacing(0)
        root.addWidget(self._top_bar())
        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(11, 4, 11, 11)
        bl.setSpacing(12)
        self.screens = screens.SlideStack(tabs=False)  # se cambia con el selector de la barra superior
        self.bible_screen = bible_screen.BibleScreen(self)
        self.screens.add_page("Biblia", self.bible_screen)
        self.screens.add_page("Producción", body)
        self.audio_screen = screens.AudioScreen(self)
        self.screens.add_page("Audio", self.audio_screen)
        self._wanted = 1
        self.screens.go(1, animate=False)  # se abre en la principal
        self.nav.setCurrent(1)
        self.screens.settled.connect(self._screen_settled)
        self.screens.changed.connect(lambda i: self.bible_screen.refresh() if i == 0 else None)
        self.screens.changed.connect(lambda i: self.audio_screen.rebuild() if i == 2 else None)
        self.nav.chosen.connect(self.go_screen)
        root.addWidget(self.screens, 1)

        center = QVBoxLayout()
        center.setSpacing(12)
        bl.addLayout(center, 1)

        # Vista previa | transición y overlays | En vivo
        top = QHBoxLayout()
        top.setSpacing(12)
        self.preview_video = NativeVideo()
        self.program_video = NativeVideo()
        self.preview_title = ElidedLabel("VISTA PREVIA")
        self.program_title = ElidedLabel("EN VIVO")
        self.preview_player = PlayerBar(self.colors)
        self.program_player = PlayerBar(self.colors)
        top.addLayout(self._panel(self.preview_title, self.preview_video, "preview", self.preview_player), 1)
        top.addWidget(self._transition_panel(), 0, Qt.AlignTop)
        top.addLayout(self._panel(self.program_title, self.program_video, "program", self.program_player), 1)
        center.addLayout(top, 0)

        low = QHBoxLayout()
        low.setSpacing(12)
        low.addWidget(self._scenes_glass())
        low.addWidget(self._inputs_glass(), 1)
        center.addLayout(low, 1)  # el espacio que sobra es para escenas e inputs

        bl.addWidget(self._mixer_panel())
        self._shortcuts_setup()

    def go_screen(self, i: int) -> None:
        """Cambia de pantalla. Si aún se estaba deslizando, termina y sigue hacia la última que se pidió."""
        self._wanted = i
        self.nav.setCurrent(i)
        self.screens.go(i)

    def _screen_settled(self, i: int) -> None:
        if self._wanted != i:
            QTimer.singleShot(0, lambda: self.screens.go(self._wanted))

    def _shortcuts_setup(self) -> None:
        # --- Atajos de teclado (solo en la ventana principal) ---------------
        QShortcut(QKeySequence(Qt.Key_Enter), self, activated=lambda: self.run_action("cut"))  # Enter del teclado numérico
        self._shortcuts: list[QShortcut] = []
        self._install_shortcuts()
        for n in range(1, 10):
            QShortcut(QKeySequence(str(n)), self, activated=lambda n=n: self.on_number_key(n))

    # -- atajos configurables y presets ---------------------------------------
    def _install_shortcuts(self) -> None:
        for sc in self._shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts = []
        for key, seq in shortcuts.merged(self.cfg.get("shortcuts")).items():
            if seq:
                self._shortcuts.append(QShortcut(QKeySequence(seq), self,
                                                 activated=lambda k=key, s=seq: self.run_action(k, s)))

    @safe
    def run_action(self, key: str, seq: str = "") -> None:
        if not self._engine_ok:
            return
        # Una tecla sin Ctrl/Alt (Enter, Espacio) no debe disparar un corte mientras se escribe en un cuadro de texto
        if not ("Ctrl" in seq or "Alt" in seq) and isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit, QSpinBox)):
            return
        e = self.engine
        if key == "cut":
            self.on_cut()
        elif key == "effect":
            self.on_effect()
        elif key.startswith("overlay"):
            self.on_overlay(int(key[7:]) - 1)
        elif key == "record":
            self.on_toggle_record()
        elif key == "stream":
            self.on_toggle_stream()
        elif key == "multiview":
            self.open_multiview()
        elif key in ("title", "bible"):
            if e.text_visible(key):
                e.hide_text(key)
            elif key == "title":
                self.tools.title_show()
            else:
                self.tools.bible_show()
        elif key == "subs":
            e.subs_stop() if e.subs_running() else e.subs_start()
        elif key == "playlist_next":
            self.tools._pl_go(e.playlist_next)

    def _tools_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction("Atajos de teclado…", self.edit_shortcuts)
        m.addAction("Control remoto desde el celular…", lambda *_: remote.open_dialog(self))
        m.addSeparator()
        fl = m.addAction("Diseño Liquid Glass (reiniciar para aplicar)")
        fl.setCheckable(True)
        fl.setChecked(bool(self.cfg.get("fluent_ui", True)))
        fl.toggled.connect(self._set_fluent)
        m.addSeparator()
        m.addAction("Guardar preset…", self.preset_save)
        self._load_menu = m.addMenu("Cargar preset")
        self._del_menu = m.addMenu("Eliminar preset")
        m.aboutToShow.connect(self._fill_presets)
        return m

    @safe
    def _set_fluent(self, on: bool, *_) -> None:
        self.cfg["fluent_ui"] = bool(on)
        self.save()
        QMessageBox.information(self, "Diseño", "Cierra y abre el programa para ver el cambio.")

    def _presets_dir(self) -> Path:
        return config.config_dir() / "presets"

    def _fill_presets(self) -> None:
        for menu, fn in ((self._load_menu, self.preset_load), (self._del_menu, self.preset_delete)):
            menu.clear()
            for n in presets.names(self._presets_dir()):
                menu.addAction(n, lambda n=n, fn=fn: fn(n))
            menu.setEnabled(not menu.isEmpty())

    @safe
    def edit_shortcuts(self, *_) -> None:
        dlg = ShortcutsDialog(shortcuts.merged(self.cfg.get("shortcuts")), self)
        if dlg.exec() == QDialog.Accepted:
            self.cfg["shortcuts"] = dlg.mapping()
            self._install_shortcuts()
            self.save()

    @safe
    def preset_save(self, *_) -> None:
        if not self._engine_ok:
            return
        name, ok = QInputDialog.getText(self, "Guardar preset", "Nombre del preset:")
        if ok and name.strip():
            presets.save(self._presets_dir(), name.strip(), presets.snapshot(self.engine))
            self.flash(f"Preset «{name.strip()}» guardado")

    @safe
    def preset_load(self, name: str) -> None:
        notes = presets.apply(self.engine, presets.load(self._presets_dir(), name))
        for uid, strip in self.strips.items():  # los controles se ponen como quedó el motor
            inp = next((i for i in self.engine.inputs if i.uid == uid), None)
            if inp is not None:
                strip.slider.setValue(volume.vol_to_slider(inp.vol))
                strip.mute.setChecked(bool(inp.source.muted))
        if self.master is not None:
            self.master.slider.setValue(volume.vol_to_slider(self.engine.master_volume))
        self._refresh_overlays()
        self.save()
        if notes:
            QMessageBox.information(self, "Preset cargado", "Se aplicó lo que existe. Faltó:\n" + "\n".join(notes))
        else:
            self.flash(f"Preset «{name}» cargado")

    @safe
    def preset_delete(self, name: str) -> None:
        if QMessageBox.question(self, "Eliminar preset", f"¿Eliminar «{name}»?") == QMessageBox.Yes:
            presets.delete(self._presets_dir(), name)

    def ensure_playlist_tile(self) -> None:
        inp, created = self.engine.playlist_input()
        if created:
            self._add_tile(inp)
            if self.current_scene() is not None:
                self.engine.scene_add(self.current_scene(), inp)
            self._refresh()
            self.save()

    def _label(self, text: str, name: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(name)
        return lab

    def _button(self, text: str, slot, object_name: str | None = None) -> QPushButton:
        b = fluent_ui.button(text)
        b.setFocusPolicy(Qt.NoFocus)
        if object_name:
            b.setObjectName(object_name)
        b.clicked.connect(slot)
        return b

    def _mixer_panel(self) -> QWidget:
        new = fluent_ui.on()
        outer = QWidget() if new else QFrame()
        if not new:
            outer.setObjectName("mixer")
        outer.setFixedWidth(346 if new else 330)
        ov = QVBoxLayout(outer)
        ov.setContentsMargins(0, 0, 0, 0)
        ov.setSpacing(12 if new else 0)
        panel = glass.GlassFrame() if new else QWidget()
        if new:
            panel.setMinimumHeight(236)  # en ventanas bajas cede sitio a las herramientas
            panel.setMaximumHeight(300)
        else:
            panel.setFixedHeight(268)
        ov.addWidget(panel, 3 if new else 0)
        bible = QFrame()
        bible.setObjectName("biblePanel")
        bl_ = QVBoxLayout(bible)
        bl_.setContentsMargins(0, 0, 0, 0)
        self.tools = ToolsPanel(self)
        bl_.addWidget(self.tools)
        ov.addWidget(bible, 4 if new else 1)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(8, 12, 12, 10)
        lay.setSpacing(6)
        if new:
            lay.setContentsMargins(12, 12, 12, 10)
            head = QHBoxLayout()
            head.addWidget(self._label("Mezclador", "heading"), 1)
            head.addWidget(self._icon_btn("expand", "Abrir el mezclador completo", lambda *_: self.go_screen(2)))
            lay.addLayout(head)
        else:
            lay.addWidget(self._label("Mezclador de audio", "panelTitle"))
        self.mixer_row = QHBoxLayout()
        self.mixer_row.setContentsMargins(*((0, 0, 0, 2) if new else (2, 2, 2, 2)))
        self.mixer_row.setSpacing(6 if new else 8)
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
        title.setFixedHeight(AspectBox.GLASS_BAR if fluent_ui.on() else AspectBox.BAR)
        frame = QFrame()
        frame.setObjectName("videoFrame")
        frame.setProperty("role", role)
        fl = QVBoxLayout(frame)
        m = 4 if fluent_ui.on() else 0  # bisel de vidrio alrededor del video
        fl.setContentsMargins(m, m, m, m)
        fl.setSpacing(0)
        fl.addWidget(title)
        fl.addWidget(video, 1)
        box = AspectBox(frame, player)
        if fluent_ui.on():
            box.setMinimumSize(280, 204)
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
        lab = QLabel("Overlays")
        lab.setObjectName("sub")
        lab.setAlignment(Qt.AlignCenter)
        col.addWidget(lab)
        ogrid = QGridLayout()
        ogrid.setSpacing(4)
        self.overlay_btns = []
        for n in range(N_OVERLAYS):
            b = QPushButton(str(n + 1))
            b.setObjectName("live")
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedWidth(26)
            b.setStyleSheet("QPushButton { padding: 6px 0; }")
            b.setToolTip(f"Overlay {n + 1}: clic = mostrar/ocultar · clic derecho = elegir fuente y ajustes")
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.clicked.connect(lambda _=False, n=n: self.on_overlay(n))
            b.customContextMenuRequested.connect(lambda _p, n=n: self.overlay_menu(n))
            ogrid.addWidget(b, n // 4, n % 4)
            self.overlay_btns.append(b)
        col.addLayout(ogrid)
        self.overlay_info = QLabel("Ninguno activo")
        self.overlay_info.setObjectName("sub")
        self.overlay_info.setAlignment(Qt.AlignCenter)
        col.addWidget(self.overlay_info)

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
        if self.cfg.get("remote_enabled") and self.cfg.get("remote_pin"):
            try:
                self.remote.start(int(self.cfg.get("remote_port", remote.DEFAULT_PORT)), self.cfg["remote_pin"])
            except (OSError, ValueError) as exc:
                log.warning("Control remoto no iniciado: %s", exc)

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
        self.master.buses.clicked.connect(self.open_buses)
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
        e.ensure_default_scene()
        self._refresh_overlays()
        self._refresh()
        if problems:
            QMessageBox.warning(self, "Algunos inputs no se pudieron restaurar", "\n".join(problems))

        self.engine.sync_monitoring()
        self.info.setText(f"{e.W}×{e.H} · {e.fps} fps")
        self.flash("Listo")
        self.timer.start(100)
        if bench.enabled(self.cfg):
            try:
                self.bench = bench.Bench(self, APP_DIR / "mediciones")
                self.bench.start()
            except Exception:
                log.exception("No se pudo iniciar la medición de rendimiento")
                self.bench = None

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
        if inp.is_video and not inp.tool:  # los textos de Biblia, títulos y subtítulos no tienen mosaico
            tile = InputTile(inp, sum(1 for i in self.engine.inputs if i.is_video and i.uid in self.tiles) + 1,
                             self.engine, self.colors)
            tile.selected.connect(self.on_select_input)
            tile.configure.connect(self.configure_input)
            tile.menu_requested.connect(self.on_tile_menu)
            self.tiles[inp.uid] = tile
            self.tiles_row.addWidget(tile, 0, 0)  # _layout_tiles lo coloca
            if tile.video is not None:
                tile.video.create_display()
        if inp.audio_enabled:
            strip = AudioStrip(inp, self.engine, self.colors)
            strip.configure.connect(self.configure_input)
            strip.menu_requested.connect(self.on_tile_menu)
            self.strips[inp.uid] = strip
            self.mixer_row.insertWidget(self.mixer_row.count() - 1, strip)
        self.mixer_hint.setVisible(not self.strips)

    def _layout_tiles(self, cur) -> None:
        """Acomoda solo los inputs de la escena elegida: en el diseño nuevo, por filas según el ancho; en el clásico, en dos filas."""
        e, g = self.engine, self.tiles_row
        for i in reversed(range(g.count())):
            g.takeAt(i)
        for c in range(64):
            g.setColumnStretch(c, 0)
        shown = [i for i in e.inputs if i.uid in self.tiles and e.entry_for(cur, i) is not None]
        if fluent_ui.on():
            cols, width = self._tile_cols()
            for r in range(g.rowCount()):
                g.setRowStretch(r, 0)
            for k, inp in enumerate(shown):
                self.tiles[inp.uid].fit(width)
                g.addWidget(self.tiles[inp.uid], k // cols, k % cols)
            g.addWidget(self.empty_hint, 0, 0, 1, cols + 1)
            self._grid_cols = (cols, width)
            g.setColumnStretch(cols, 1)
            g.setRowStretch((len(shown) + cols - 1) // cols or 1, 1)
            return
        for k, inp in enumerate(shown):
            g.addWidget(self.tiles[inp.uid], k % 2, k // 2)
        g.addWidget(self.empty_hint, 0, 0, 1, 6)
        self._grid_cols = (len(shown) + 1) // 2
        g.setColumnStretch(max(self._grid_cols, 6), 1)
        g.setRowStretch(2, 1)

    def _tile_cols(self) -> tuple[int, int]:
        """(columnas, ancho de cada mosaico) para llenar la fila sin dejar hueco a la derecha."""
        w = self.tiles_scroll.viewport().width() - 4
        gap = self.tiles_row.spacing()
        cols = max((w + gap) // (InputTile.width_for() + gap), 1)
        return cols, min((w + gap) // cols - gap, InputTile.width_for() * 3 // 2)

    def _tiles_resized(self) -> None:
        if self._engine_ok and self._tile_cols() != self._grid_cols:
            self._layout_tiles(self.current_scene())

    def _renumber(self) -> None:
        videos = [i for i in self.engine.inputs if i.is_video and i.uid in self.tiles]
        for i, inp in enumerate(videos, start=1):
            self.tiles[inp.uid].set_index(i)

    def _refresh(self) -> None:
        e = self.engine
        cur = self.current_scene()
        sel = e.selected_entry if cur is not None and e.selected_entry in cur.entries else None
        for inp in e.inputs:
            if inp.uid in self.tiles:
                tile = self.tiles[inp.uid]
                tile.setVisible(e.entry_for(cur, inp) is not None)  # solo los inputs de la escena elegida
                tile.set_state("preview" if sel is not None and sel.inp is inp else "")
        self._layout_tiles(cur)
        self.empty_hint.setVisible(cur is not None and not cur.entries)
        self.inputs_title.setText("Inputs" + (f"  ·  {cur.name}" if cur is not None else ""))
        self._fill_scene_list()
        if hasattr(self, "editor"):
            self.editor.refresh()
        self.preview_player.set_input(e.media_input(e.preview))
        self.program_player.set_input(e.media_input(e.program))
        self.preview_title.setText("VISTA PREVIA" + (f"  ·  {e.preview.name}" if e.preview else ""))
        self.program_title.setText("EN VIVO" + (f"  ·  {e.program.name}" if e.program else ""))

    @safe
    def on_add_input(self, *_) -> None:
        if not self._engine_ok:
            return
        dlg = AddInputDialog(self.engine, self)
        if dlg.exec() != QDialog.Accepted:
            return
        inp = self.engine.add_input(dlg.type_key, dlg.name, dlg.settings)
        self._add_tile(inp)
        if inp.is_video and self.current_scene() is not None:
            self.engine.scene_add(self.current_scene(), inp)
        self._refresh()
        if not dlg.settings:  # un stream ya viene configurado desde la ventana de agregar
            self.configure_input(inp)  # igual que en OBS: se abre la configuración del input nuevo
        self.save()

    # ==================================================================
    # Escenas
    # ==================================================================
    def current_scene(self):
        p = self.engine.preview
        return p if isinstance(p, Composition) else None

    def _scene_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("tile")
        panel.setFixedWidth(176)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(6)
        lay.addWidget(self._label("Escenas", "panelTitle"))
        self.scene_list = QListWidget()
        self.scene_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.scene_list.itemClicked.connect(self._scene_clicked)
        self.scene_list.customContextMenuRequested.connect(self._scene_menu_at)
        lay.addWidget(self.scene_list, 1)
        lay.addWidget(self._button("Capas", lambda *_: self.open_scenes(self.current_scene())))
        return panel

    def _scene_clicked(self, it) -> None:
        r = self.scene_list.row(it)
        if r >= len(self.engine.scenes):  # el último elemento es «Agregar escena», como la pestaña + de un navegador
            self.on_new_scene()
        else:
            self.on_select_input(self.engine.scenes[r])

    def _fill_scene_list(self) -> None:
        e = self.engine
        self.scene_list.blockSignals(True)
        self.scene_list.clear()
        new = fluent_ui.on()
        for sc in e.scenes:
            self.scene_list.addItem(sc.name + ("   (en vivo)" if sc is e.program else ""))
            if new:
                color = self.colors["danger" if sc is e.program else "ok"] if sc in (e.program, e.preview) else "#50ffffff"
                self.scene_list.item(self.scene_list.count() - 1).setIcon(icon("dot", color))
        if not new:  # en el diseño nuevo se agrega con el botón + de arriba
            self.scene_list.addItem("+  Agregar escena")
        if self.current_scene() in e.scenes:
            self.scene_list.setCurrentRow(e.scenes.index(self.current_scene()))
        self.scene_list.blockSignals(False)

    def _scene_menu_at(self, pos) -> None:
        it = self.scene_list.itemAt(pos)
        if it is not None and self.scene_list.row(it) < len(self.engine.scenes):
            self.on_scene_menu(self.engine.scenes[self.scene_list.row(it)], self.scene_list.mapToGlobal(pos))

    @safe
    def on_new_scene(self, *_) -> None:
        if self._engine_ok:
            self.on_select_input(self.engine.new_scene())
            self.save()

    @safe
    def remove_from_scene(self, sc, inp) -> None:
        en = self.engine.entry_for(sc, inp)
        if en is not None:
            self.engine.scene_remove(sc, en)
            self.scenes_touched()

    @safe
    def add_to_scene(self, sc, inp) -> None:
        self.engine.scene_add(sc, inp)
        self.scenes_touched()

    # Los usa la ventana de escenas para avisar de sus cambios
    def scene_added(self, sc) -> None:
        self._refresh()
        self.save()

    def scene_removing(self, sc) -> None:
        pass  # la escena no tiene mosaico propio; la lista se rehace en _refresh

    def scenes_touched(self, save: bool = True, structure: bool = False) -> None:
        self._refresh()
        if save:
            self.save()

    @safe
    def open_multiview(self, *_) -> None:
        if not self._engine_ok:
            return
        if getattr(self, "mv", None) is None:
            self.mv = MultiviewWindow(self)
        self.mv.show()
        self.mv.raise_()

    @safe
    def open_clean_output(self, *_) -> None:
        """Ventana con solo Program (sin textos). Va a pantalla completa en el monitor elegido en el Multiview."""
        if not self._engine_ok:
            return
        old = getattr(self, "clean", None)
        if old is not None and old.isVisible():
            old.close()
            return
        self.clean = CleanOutput(self)
        mv = getattr(self, "mv", None)
        screens = screen_list()
        scr = mv.screens.currentData() if mv is not None else screens[-1][1]
        self.clean.show()
        go_fullscreen(self.clean, scr)

    @safe
    def open_buses(self, *_) -> None:
        BusesDialog(self.engine, self).exec()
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
    def rename_scene(self, sc) -> None:
        name, ok = QInputDialog.getText(self, "Renombrar escena", "Nombre:", text=sc.name)
        if ok and name.strip():
            self.engine.rename_scene(sc, name)
            self.scenes_touched(structure=True)

    @safe
    def delete_scene(self, sc) -> None:
        e = self.engine
        if sc is e.program or len(e.scenes) < 2:
            QMessageBox.information(self, "No se puede eliminar",
                                    "Esa escena está en vivo, o es la única. Cambia a otra o crea otra antes.")
            return
        if QMessageBox.question(self, "Eliminar escena", f"¿Eliminar «{sc.name}»? Los inputs no se borran.") != QMessageBox.Yes:
            return
        e.remove_scene(sc)
        if getattr(self, "scenes_dlg", None) is not None:
            self.scenes_dlg.refresh()
        self.scenes_touched(structure=True)

    @safe
    def on_scene_menu(self, sc, pos) -> None:
        menu = QMenu(self)
        menu.addAction("Enviar a vista previa", lambda: self.on_select_input(sc))
        menu.addAction("Capas de esta escena…", lambda: self.open_scenes(sc))
        menu.addAction("Renombrar…", lambda: self.rename_scene(sc))
        menu.addAction("Duplicar", lambda: self.scene_added(self.engine.duplicate_scene(sc)))
        menu.addAction("Eliminar", lambda: self.delete_scene(sc))
        menu.exec(pos)

    @safe
    def configure_input(self, inp) -> None:
        if inp.type_key == "wifi":  # no tiene opciones del motor: solo los datos para el Sender
            QMessageBox.information(self, inp.name, wifi_help())
            return
        target = self.engine.entry_for(self.current_scene(), inp) or inp  # mover/ajustar actúa sobre la escena elegida
        dlg = InputConfigDialog(inp.source, inp.name, self, inp=target, engine=self.engine)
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
    def restore_camera(self, inp) -> None:
        """Reabre la cámara: la apaga y la vuelve a encender medio segundo después."""
        self.engine.set_camera_active(inp, False)
        QTimer.singleShot(500, lambda: self._camera_on(inp))
        self.flash(f"Restaurando la señal de «{inp.name}»…")

    @safe
    def _camera_on(self, inp) -> None:
        if inp in self.engine.inputs:  # por si la quitaron en esos 500 ms
            self.engine.set_camera_active(inp, True)
            self.flash(f"Señal de «{inp.name}» restaurada")

    @safe
    def open_filters(self, inp) -> None:
        FiltersDialog(inp.source, inp.name, self).exec()
        self.save()

    @safe
    def on_select_input(self, inp) -> None:
        e = self.engine
        if isinstance(inp, Composition):          # una escena: se ve en vista previa con todas sus fuentes
            e.set_preview(inp)
            e.selected_entry = None
        elif inp.is_video:
            en = e.entry_for(self.current_scene(), inp)
            if en is not None:                     # un input de la escena: se elige para moverlo
                e.selected_entry = en
            else:
                e.set_preview(inp)
        if inp.is_video:
            self._refresh()
            if inp is self.engine.program:
                self.flash(f"«{inp.name}» está en vivo y también en vista previa")

    @safe
    def on_number_key(self, n: int) -> None:
        cur = self.current_scene()
        videos = [i for i in self.engine.inputs if i.is_video and self.engine.entry_for(cur, i)]
        if 1 <= n <= len(videos):
            self.on_select_input(videos[n - 1])

    @safe
    def on_tile_menu(self, inp, pos) -> None:
        menu = QMenu(self)
        if inp.audio_enabled:
            act = menu.addAction("Audio en mono (igual en los dos oídos)")
            act.setCheckable(True)
            act.setChecked(inp.mono)
            act.toggled.connect(lambda on: self.engine.set_mono(inp, on))
        if inp.is_video and inp.has_audio:
            if inp.audio_enabled:
                menu.addAction("Quitar audio del mezclador", lambda: self.set_input_audio_enabled(inp, False))
            else:
                menu.addAction("Restaurar audio al mezclador", lambda: self.set_input_audio_enabled(inp, True))
        if inp.is_video:
            cur = self.current_scene()
            if cur is not None and self.engine.entry_for(cur, inp):
                menu.addAction("Quitar de esta escena", lambda: self.remove_from_scene(cur, inp))
            others = [s for s in self.engine.scenes if self.engine.entry_for(s, inp) is None]
            if others:
                sc_menu = menu.addMenu("Agregar a otra escena")
                for s in others:
                    sc_menu.addAction(s.name, lambda s=s: self.add_to_scene(s, inp))
            sub = menu.addMenu("Poner en un overlay")
            for n in range(N_OVERLAYS):
                sub.addAction(f"Overlay {n + 1}", lambda n=n: self.assign_overlay(n, inp))
        if inp.type_key == "camera":
            menu.addAction("Restaurar señal de video", lambda: self.restore_camera(inp))
        menu.addAction("Configurar…", lambda: self.configure_input(inp))
        menu.addAction("Filtros y efectos…", lambda: self.open_filters(inp))
        menu.addSeparator()
        menu.addAction("Quitar input (de todas las escenas)", lambda: self.remove_input(inp))
        menu.exec(pos)

    @safe
    def set_input_audio_enabled(self, inp, enabled: bool) -> None:
        """Quita o restaura el canal de audio de una cámara sin quitar su video."""
        self.engine.set_input_audio_enabled(inp, enabled)
        if enabled and inp.uid not in self.strips:
            strip = AudioStrip(inp, self.engine, self.colors)
            strip.configure.connect(self.configure_input)
            strip.menu_requested.connect(self.on_tile_menu)
            self.strips[inp.uid] = strip
            self.mixer_row.insertWidget(self.mixer_row.count() - 1, strip)
        elif not enabled:
            strip = self.strips.pop(inp.uid, None)
            if strip is not None:
                self.mixer_row.removeWidget(strip)
                strip.deleteLater()
        tile = self.tiles.get(inp.uid)
        if tile is not None and tile.bar is not None:
            tile.bar.setVisible(bool(enabled))
        self.mixer_hint.setVisible(not self.strips)
        self.save()

    # -- capas (overlays) ---------------------------------------------------
    def _refresh_overlays(self) -> None:
        for n, b in enumerate(self.overlay_btns):
            inp = self.engine.overlay_input(n)
            on = self.engine.overlay_on(n)
            b.setProperty("on", "true" if on else "false")
            b.setProperty("empty", "false" if inp else "true")
            b.setToolTip(f"Overlay {n + 1}: " + (inp.name if inp else "vacío")
                         + (" (activo)" if on else "") + " · clic = mostrar/ocultar · clic derecho = ajustes")
            b.style().unpolish(b)
            b.style().polish(b)
        act = [str(n + 1) for n in range(N_OVERLAYS) if self.engine.overlay_on(n)]
        if fluent_ui.on():
            self.overlay_info.setText("Overlays" + (f"  ·  {len(act)} al aire" if act else ""))
        else:
            self.overlay_info.setText("Activos: " + ", ".join(act) if act else "Ninguno activo")

    @safe
    def assign_overlay(self, n: int, inp, show: bool = True) -> None:
        self.engine.set_overlay(n, inp)
        if inp is not None and show:
            self.engine.toggle_overlay(n)
        self._refresh_overlays()
        self.cfg["overlays"] = [self.engine.overlay_input(i).name if self.engine.overlay_input(i) else None
                                for i in range(N_OVERLAYS)]
        self.save()

    @safe
    def overlay_settings(self, n: int) -> None:
        dlg = OverlayDialog(self.engine, n, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply()
            self._refresh_overlays()
            self.save()

    def overlay_menu(self, n: int) -> None:
        menu = QMenu(self)
        for inp in self.engine.inputs:
            if inp.is_video:
                menu.addAction(inp.name, lambda inp=inp: self.assign_overlay(n, inp, show=False))
        menu.addSeparator()
        menu.addAction("Ajustes del overlay…", lambda: self.overlay_settings(n))
        menu.addAction("Vaciar este overlay", lambda: self.assign_overlay(n, None))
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
            btn.setToolTip(on_text if on else off)
            btn.setProperty("on", "true" if on else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if fluent_ui.on():
            rec, live = self.engine.recording, self.engine.streaming
            self.rec_btn.setIcon(icon("stop", "#ffffff") if rec else icon("record", self.colors["danger"]))
            self.stream_btn.setIcon(icon("stop" if live else "broadcast", "#ffffff"))
            glass.set_live(rec or live)
            self.status.setProperty("live", "true" if rec or live else "false")
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            self._fit_top_bar()

    # ==================================================================
    # Configuración, guardado y mensajes
    # ==================================================================
    @safe
    def on_settings(self, *_) -> None:
        dlg = SettingsDialog(self.cfg, self, self.tools.ctl.sources())
        if dlg.exec() != QDialog.Accepted:
            return
        old_video = (self.cfg["resolution"], self.cfg["fps"])
        self.cfg.update(dlg.values())
        self.save()
        if dlg.start_voice:
            self.start_voice()
        if (self.cfg["resolution"], self.cfg["fps"]) != old_video:
            QMessageBox.information(self, "Configuración guardada",
                                    "La resolución y los fotogramas se aplicarán la próxima vez que abras el programa.")
        else:
            self.flash("Configuración guardada")

    @safe
    def start_voice(self) -> None:
        """Iniciar detección de voz (desde Configuración): empieza a escuchar y abre la pestaña Voz."""
        self.tools.setCurrentWidget(self.tools.voice_tab)
        self.tools.voice_tab.fill_sources()
        self.tools.ctl.start()
        self.tools.voice_tab.refresh({"level"})

    def save(self) -> None:
        if self._engine_ok:
            self.cfg["schema"] = 2
            self.cfg["scenes"] = self.engine.export_scenes()
            self.cfg["overlays"] = [self.engine.overlay_input(i).name if self.engine.overlay_input(i) else None
                                    for i in range(N_OVERLAYS)]
            self.cfg["overlay_cfg"] = self.engine.overlay_settings
            config.save(self.cfg, self.engine.export_inputs())

    def flash(self, text: str, error: bool = False) -> None:
        self._base_status = text
        self.status.setText(("Error: " if error else "") + text)

    def _tick(self) -> None:
        if self.bench is None:
            self._tick_body()
            return
        t0 = time.perf_counter()
        self._tick_body()
        self.bench.note_tick(time.perf_counter() - t0)

    def _tick_body(self) -> None:
        self.engine.poll_levels()
        self.engine.poll_overlays()
        self.engine.poll_subs()
        self._diag_t = getattr(self, "_diag_t", 0) + 1
        if self._diag_t % 50 == 1:  # cada 5 s al log, para encontrar fallas de audio
            for line in self.engine.audio_report():
                log.info(line)
        scr = getattr(self, "screens", None)
        if scr is not None and scr.cur == 2 and not scr.sliding and self.isVisible() and not self.isMinimized():
            self.audio_screen.update_levels()
        main_seen = scr is None or (scr.cur == 1 and not scr.sliding)  # mientras desliza no se repinta nada más
        if self.isVisible() and not self.isMinimized() and main_seen:  # con la ventana minimizada nadie ve las barras: se ahorra el dibujo
            for tile in self.tiles.values():
                tile.update_level()
            for strip in self.strips.values():
                strip.update_level()
            if self.master is not None:
                self.master.update_level()
            if self._diag_t % 2 == 0:  # los reproductores se mueven despacio: 5 veces por segundo bastan
                self.preview_player.refresh()
                self.program_player.refresh()
        if self._diag_t % 10 == 0:  # una vez por segundo
            self.engine.poll_playlist()
            self.tools.tick()
            self.perf.setText(sysmon.label(self._sampler.sample(), *self.engine.perf_stats()))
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
        self.remote.stop()
        getattr(getattr(self, "audio_screen", None), "xair", None) and self.audio_screen.xair.stop()
        self.hide()  # la ventana desaparece al instante; apagar el motor puede tardar y no debe verse como un bloqueo
        t0 = time.monotonic()
        self.timer.stop()
        if self.bench is not None:
            self.bench.stop()
        self.tools.voice.stop()
        for w in (getattr(self, "mv", None), getattr(self, "clean", None)):
            if w is not None:
                w.close()  # sueltan sus pantallas de libobs antes de apagar el motor
        try:
            self.save()
            for tile in self.tiles.values():
                tile.shutdown()
            self.preview_video.release_display()
            self.program_video.release_display()
            log.info("Cierre: pantallas sueltas a los %.1f s", time.monotonic() - t0)
            if self._engine_ok:
                self.engine.shutdown()
        except Exception:  # noqa: BLE001
            log.exception("Error al cerrar")
        log.info("Programa cerrado (motor apagado en %.1f s)", time.monotonic() - t0)
        event.accept()


def apply_style(app, cfg: dict):
    """Pone el estilo de la aplicación. El diseño clásico se usa por defecto; Fluent Blue queda como opción
    explícita. Devuelve (colores, hoja de estilo)."""
    fluent = bool(cfg.get("fluent_ui", True)) and "--clasico" not in sys.argv and fluent_ui.enable()
    pref = cfg.get("theme", "auto")  # lo elige ADV Launcher; el diseño nuevo siempre es oscuro
    dark = True if fluent else (pref == "dark" or (pref != "light" and theme.is_dark(app)))
    qss = theme.build_qss(dark, fluent)
    if fluent:
        qss += "\n" + fluent_ui.qss(app.styleSheet())  # las reglas de Switch y Sidebar que acaba de poner Fluent Blue
    app.setStyleSheet(qss)
    if fluent:
        app.installEventFilter(glass.DialogBackdrop(app))
        glass.enable_lights()
    return theme.colors(dark, fluent), qss


def main() -> int:
    log.info("Arrancando. Python %s", sys.version)
    if sys.platform == "win32":  # identidad propia en la barra de tareas: sin esto Windows puede agrupar la app como "Python" y perder el icono
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ADV.TransmiterStudio")
    app = QApplication(sys.argv)
    app.setWindowIcon(logo_icon())
    app.setApplicationName("ADV Transmiter Studio")
    cfg, inputs = config.load()
    colors, qss = apply_style(app, cfg)
    fluent = fluent_ui.on()
    win = MainWindow(cfg, inputs, colors)
    win.setWindowIcon(logo_icon())
    log.info("Icono de ventana: %s", "VACIO" if logo_icon().isNull() else "cargado")  # el icono de la barra de tareas sale de la ventana, no solo de la aplicación
    win.show()
    app.processEvents()
    if app.styleSheet() != qss:  # Fluent Blue puede volver a poner el suyo al crear sus widgets
        log.warning("Fluent Blue cambió el estilo de la aplicación; se vuelve a poner el de ADV Studio")
        app.setStyleSheet(qss)
    log.info("Diseño: %s", "Fluent Blue" if fluent else "clásico")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
