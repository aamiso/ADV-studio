"""Estilo limpio tipo app de Mac, en modo claro u oscuro según la computadora."""

from __future__ import annotations

from PySide6.QtCore import Qt

from icons import asset

LIGHT = dict(bg="#f3f3f4", panel="#ffffff", raised="#ececee", border="#d7d7db", text="#18181b", sub="#5f5f68",
             btn="#ffffff", btn_hover="#efeff1", btn_press="#e2e2e6", accent="#0a6cf5",
             danger="#d92d20", ok="#1a9f4b", field="#ffffff", meter_bg="#e3e3e7", video="#0d0d0f")
DARK = dict(bg="#151517", panel="#1d1d20", raised="#27272b", border="#34343a", text="#ececef", sub="#9a9aa3",
            btn="#2b2b30", btn_hover="#35353b", btn_press="#222226", accent="#4c9aff",
            danger="#ff5b4f", ok="#3fcf6e", field="#19191c", meter_bg="#2f2f35", video="#0d0d0f")


def is_dark(app) -> bool:
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return app.palette().window().color().lightness() < 128


# Diseño «Liquid Glass» (modo Fluent): negro, grises y blanco. El color queda solo para avisar: rojo es lo que está al
# aire (o silenciado) y los medidores de audio. Lo elegido y lo principal van en plata.
FLUENT = dict(bg="#0c0c0d", panel="#1a1a1c", raised="#2a2a2d", card="#1f1f21", border="#3a3a3e", text="#f5f5f7",
              sub="#a1a1a6", btn="#242427", btn_hover="#303033", btn_press="#1c1c1e", accent="#e3e3e6",
              on_accent="#121213", accent_dim="#3a3a3e", danger="#ff453a", ok="#e3e3e6", field="#111112",
              meter_bg="#2c2c2f", video="#000000")


def colors(dark: bool, fluent: bool = False) -> dict:
    return FLUENT if fluent else (DARK if dark else LIGHT)


def build_qss(dark: bool, fluent: bool = False) -> str:
    c = colors(dark, fluent)
    if fluent:
        return adv_qss(c)
    bw = "2px" if fluent else "1px"  # contorno de botones, campos, tarjetas y paneles
    w = "font-weight: 500;" if fluent else ""
    return f"""
QWidget {{ color: {c['text']}; font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 13px; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QLabel#sub {{ color: {c['sub']}; font-size: 12px; }}
QLabel#panelTitle {{ color: {c['sub']}; font-size: 12px; font-weight: 600; padding-left: 2px; }}
QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}

QPushButton, QToolButton {{
    background: {c['btn']}; border: {bw} solid {c['border']}; border-radius: 6px; padding: 6px 12px; min-height: 18px; {w}
}}
QPushButton:hover, QToolButton:hover {{ background: {c['btn_hover']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c['btn_press']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['accent']}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c['sub']}; background: {c['panel']}; }}
QPushButton:checked, QToolButton:checked {{ background: {c['accent']}; color: #ffffff; border-color: {c['accent']}; }}
QPushButton#primary {{ background: {c['accent']}; color: #ffffff; border: 1px solid {c['accent']}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {c['accent']}; }}
QPushButton#live[on="true"] {{ background: {c['danger']}; color: #ffffff; border-color: {c['danger']}; font-weight: 600; }}
QToolButton#gear {{ border: none; background: transparent; padding: 3px; }}
QToolButton#gear:hover {{ background: {c['btn_hover']}; }}
QPushButton#transition {{ padding: 12px 8px; font-weight: 600; }}
QPushButton#small {{ padding: 5px 6px; }}

QFrame#tile {{ background: {c['panel']}; border: {bw} solid {c['border']}; border-radius: 6px; }}
QFrame#card {{ background: {c['raised']}; border: {bw} solid {c['border']}; border-radius: 6px; }}
QFrame#card[kind="ref"] {{ border-color: {c['accent']}; }}
QFrame#card[kind="live"] {{ border-left: 3px solid {c['accent']}; }}
QFrame#card[kind="onair"] {{ border-color: {c['danger']}; }}
QLabel#cardTitle {{ font-weight: 600; }}
QLabel#badge {{ color: {c['accent']}; font-weight: 600; font-size: 12px; }}
QLabel#liveText {{ font-size: 15px; }}
QFrame#tile[state="preview"] {{ border: 2px solid {c['accent']}; }}
QFrame#tile[state="program"] {{ border: 2px solid {c['danger']}; }}
QFrame#videoFrame {{ background: {c['video']}; border: 2px solid {c['border']}; border-radius: 6px; }}
QFrame#videoFrame[role="preview"] {{ border-color: {c['accent']}; }}
QLabel#paneBar {{ color: #ffffff; font-weight: 600; font-size: 12px; padding-left: 8px; border-top-left-radius: 4px; border-top-right-radius: 4px; }}
QLabel#paneBar[role="preview"] {{ background: {c['accent']}; }}
QLabel#paneBar[role="program"] {{ background: {c['danger']}; }}
QFrame#videoFrame[role="program"] {{ border-color: {c['danger']}; }}
QFrame#mixer {{ background: {c['panel']}; border-left: 1px solid {c['border']}; }}
QFrame#biblePanel {{ background: transparent; border-top: 1px solid {c['border']}; }}
QFrame#bottomBar {{ background: {c['panel']}; border-top: 1px solid {c['border']}; }}
QFrame#productionBar {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
QMenuBar {{ background: {c['panel']}; color: {c['text']}; border-bottom: 1px solid {c['border']}; padding: 2px 6px; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; border-radius: 4px; }}
QMenuBar::item:selected {{ background: {c['raised']}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{
    background: {c['field']}; border: {bw} solid {c['border']}; border-radius: 6px; padding: 5px 8px; {w}
    selection-background-color: {c['accent']}; selection-color: #ffffff;
}}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']}; selection-background-color: {c['accent']}; selection-color: #ffffff; }}
QListWidget {{ background: {c['field']}; border: {bw} solid {c['border']}; border-radius: 6px; padding: 4px; }}
QListWidget::item {{ padding: 7px 8px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {c['accent']}; color: #ffffff; }}
QTabWidget::pane {{ border: {bw} solid {c['border']}; border-radius: 6px; background: {c['panel']}; top: -1px; }}
QTabBar::tab {{ padding: 7px 14px; border: none; color: {c['sub']}; font-weight: {'600' if fluent else 'normal'}; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QCheckBox {{ spacing: 8px; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['meter_bg']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['text']}; width: 12px; margin: -5px 0; border-radius: 6px; }}
QSlider::sub-page:horizontal {{ background: {c['sub']}; border-radius: 2px; }}
QSlider::groove:vertical {{ width: 4px; background: {c['meter_bg']}; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {c['text']}; height: 12px; margin: 0 -5px; border-radius: 6px; }}
QSlider::sub-page:vertical {{ background: {c['meter_bg']}; }}
QSlider::add-page:vertical {{ background: {c['sub']}; border-radius: 2px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 30px; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background: {c['panel']}; border: {bw} solid {c['border']}; border-radius: 6px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c['accent']}; color: #ffffff; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}
"""


def adv_qss(c: dict) -> str:
    """Hoja de estilo del diseño nuevo. El vidrio de los paneles lo pinta glass.py; aquí van los controles.
    En Qt, un radio mayor que la mitad del alto deja la esquina recta y min-height manda sobre setFixedHeight: por eso
    las cápsulas y los botones redondos fijan aquí su alto (sin contar el borde de 1 px)."""
    silver = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f7f7f8, stop:1 #c6c6cb)"
    silver_hover = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #dcdce0)"
    red = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #e5382e, stop:1 #cf2a22)"
    # lomo convexo: luz arriba, cuerpo casi transparente y un rebote abajo
    glass = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,58), stop:0.35 rgba(255,255,255,24), "
             "stop:0.7 rgba(255,255,255,16), stop:1 rgba(255,255,255,38))")
    glass_hover = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,78), stop:0.35 rgba(255,255,255,38), "
                   "stop:0.7 rgba(255,255,255,28), stop:1 rgba(255,255,255,56))")
    rim = "border: 1px solid rgba(255,255,255,34); border-top-color: rgba(255,255,255,96);"
    return f"""
QWidget {{ color: {c['text']}; font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; font-size: 13px; font-weight: 500; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QLabel#sub {{ color: {c['sub']}; font-size: 12px; }}
QLabel#panelTitle {{ color: {c['sub']}; font-size: 11px; font-weight: 600; }}
QLabel#heading {{ font-size: 15px; font-weight: 600; }}
QLabel#title {{ font-size: 18px; font-weight: 700; }}
QLabel#brandMark {{ background: transparent; }}
QLabel#brand {{ font-size: 15px; font-weight: 700; }}
QLabel#statusText {{ color: {c['sub']}; font-size: 12px; font-weight: 600; }}
QLabel#statusText[live="true"] {{ color: {c['text']}; }}
QLabel#chip {{ color: {c['sub']}; font-size: 11px; font-weight: 600; }}
QLabel#cardTitle {{ font-weight: 600; }}
QLabel#badge {{ color: #d6d6da; font-weight: 600; font-size: 12px; }}
QLabel#liveText {{ font-size: 15px; }}
QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 5px 8px; }}

QFrame#glass, QFrame#railPanel, QFrame#biblePanel {{ background: transparent; border: none; }}
QFrame#divider {{ background: rgba(255,255,255,26); border: none; }}
QFrame#tile, QFrame#strip, QFrame#card {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,30), stop:0.25 rgba(255,255,255,14), stop:1 rgba(255,255,255,20)); border: 1px solid rgba(255,255,255,28); border-top-color: rgba(255,255,255,66); border-radius: 12px; }}
QFrame#tile:hover, QFrame#strip:hover {{ background: rgba(255,255,255,26); border-color: rgba(255,255,255,64); }}
QFrame#tile[state="preview"] {{ background: rgba(255,255,255,40); border: 1px solid rgba(255,255,255,200); }}
QFrame#tile[state="program"] {{ border: 1px solid {c['danger']}; }}
QFrame#card[kind="ref"] {{ border-color: {c['accent']}; }}
QFrame#card[kind="live"] {{ border-left: 3px solid {c['accent']}; }}
QFrame#card[kind="onair"] {{ border-color: {c['danger']}; }}
QFrame#videoFrame {{ background: rgba(8,8,9,200); border: 2px solid {c['border']}; border-radius: 14px; }}
QFrame#videoFrame[role="preview"] {{ border-color: rgba(255,255,255,130); }}
QFrame#videoFrame[role="program"] {{ border-color: {c['danger']}; }}
QLabel#paneBar {{ font-weight: 700; font-size: 12px; padding: 0 8px; }}
QLabel#paneBar[role="preview"] {{ color: #e9e9ec; }}
QLabel#paneBar[role="program"] {{ color: #ff6961; }}

QPushButton, QToolButton {{ background: {glass}; {rim} border-radius: 10px; padding: 6px 12px; min-height: 18px; font-weight: 600; }}
QPushButton:hover, QToolButton:hover {{ background: {glass_hover}; border-color: rgba(255,255,255,80); }}
QPushButton:pressed, QToolButton:pressed {{ background: rgba(255,255,255,12); border-color: rgba(255,255,255,40); }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['accent']}; }}
QPushButton:checked, QToolButton:checked {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #cfcfd3, stop:1 #a9a9af); color: {c['on_accent']}; border-color: #e6e6ea; }}
QPushButton:disabled, QToolButton:disabled {{ background: rgba(255,255,255,8); color: rgba(245,245,247,95); border-color: rgba(255,255,255,18); }}
QPushButton#primary, QDialogButtonBox QPushButton:default {{ background: {silver}; color: {c['on_accent']}; border: 1px solid #ffffff; }}
QPushButton#primary:hover, QDialogButtonBox QPushButton:default:hover {{ background: {silver_hover}; }}
QPushButton#primary:pressed, QDialogButtonBox QPushButton:default:pressed {{ background: #b2b2b7; }}
QPushButton#primary:disabled {{ background: rgba(255,255,255,40); color: rgba(245,245,247,110); border-color: transparent; }}
QPushButton#small {{ padding: 5px 8px; }}
QPushButton#nav::menu-indicator, QPushButton#round::menu-indicator, QToolButton::menu-indicator {{ image: none; width: 0; }}
QPushButton#round {{ padding: 0; min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; border-radius: 17px; }}
QPushButton#rec, QPushButton#stream {{ padding: 0 15px; min-height: 34px; max-height: 34px; border-radius: 18px; }}
QPushButton#rec[on="true"], QPushButton#stream[on="true"] {{ background: {red}; color: #ffffff; border-color: #ff8a82; }}
QPushButton#live {{ padding: 0; min-height: 26px; max-height: 26px; border-radius: 9px; }}
QPushButton#live[empty="true"] {{ color: rgba(245,245,247,110); background: rgba(255,255,255,10); border-color: rgba(255,255,255,22); }}
QToolButton#mute:checked {{ background: {red}; color: #ffffff; border-color: #ff8a82; }}
QToolButton#solo:checked {{ background: #f2f2f4; color: #121213; border-color: #ffffff; }}
QPushButton#live[on="true"] {{ background: {red}; color: #ffffff; border-color: #ff8a82; }}
QPushButton#takeMain {{ background: {silver}; color: {c['on_accent']}; border: 1px solid #ffffff; border-right: none;
    border-radius: 0; border-top-left-radius: 11px; border-bottom-left-radius: 11px; padding: 0 4px; min-height: 34px; max-height: 34px; }}
QToolButton#takeMore {{ background: {silver}; border: 1px solid #ffffff; border-left-color: rgba(0,0,0,50);
    border-radius: 0; border-top-right-radius: 11px; border-bottom-right-radius: 11px; padding: 0; min-height: 34px; max-height: 34px; }}
QPushButton#takeMain:hover, QToolButton#takeMore:hover {{ background: {silver_hover}; }}
QPushButton#takeMain:pressed, QToolButton#takeMore:pressed {{ background: #b2b2b7; }}
QToolButton#gear {{ border: none; background: transparent; padding: 3px; border-radius: 8px; }}
QToolButton#gear:hover {{ background: rgba(255,255,255,36); }}
QFrame#segmented {{ background: rgba(0,0,0,70); border: 1px solid rgba(255,255,255,26); border-radius: 18px; }}
QPushButton#segment, QPushButton#segment:hover, QPushButton#segment:pressed, QPushButton#segment:checked {{ background: transparent;
    border: none; padding: 0 16px; min-height: 0; color: {c['sub']}; }}
QPushButton#segment:hover, QPushButton#segment:checked {{ color: {c['text']}; }}
QPushButton#segment:focus {{ color: #ffffff; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{
    background: rgba(0,0,0,76); border: 1px solid rgba(255,255,255,30); border-radius: 10px; padding: 6px 10px;
    selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: rgba(255,255,255,60); }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}
QSpinBox#stepValue {{ background: transparent; border: none; padding: 0; font-weight: 600; }}
QFrame#stepper {{ background: rgba(0,0,0,76); border: 1px solid rgba(255,255,255,30); border-radius: 10px; }}
QFrame#stepper QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 0; min-height: 0; font-size: 16px; }}
QFrame#stepper QToolButton:hover {{ background: rgba(255,255,255,40); }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']}; selection-background-color: {c['raised']}; selection-color: #ffffff; }}
QComboBox::drop-down, QFontComboBox::drop-down {{ border: none; background: transparent; width: 24px; }}
QComboBox::down-arrow, QFontComboBox::down-arrow {{ image: url("{asset('chevron.png').as_posix()}"); width: 12px; height: 12px; }}
QListWidget {{ background: rgba(0,0,0,56); border: 1px solid rgba(255,255,255,20); border-radius: 12px; padding: 4px; outline: none; }}
QListWidget::item {{ padding: 8px 10px; border-radius: 8px; border: 1px solid transparent; font-weight: 600; }}
QListWidget::item:hover {{ background: rgba(255,255,255,18); }}
QListWidget::item:selected {{ background: rgba(255,255,255,44); color: {c['text']}; border: 1px solid rgba(255,255,255,70); }}
QListWidget#scenes {{ background: transparent; border: none; padding: 0; }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabWidget::tab-bar {{ left: 0; }}
QTabBar::tab {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 6px 12px; margin: 0 2px 6px 0; color: {c['sub']}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {c['text']}; background: rgba(255,255,255,16); }}
QTabBar::tab:selected {{ color: {c['text']}; background: rgba(255,255,255,38); border-color: rgba(255,255,255,40); }}
QCheckBox {{ spacing: 8px; }}
QProgressBar {{ background: rgba(255,255,255,24); border: none; border-radius: 3px; }}
QProgressBar::chunk {{ background: #c9c9ce; border-radius: 3px; }}

QSlider::groove:horizontal {{ height: 4px; background: rgba(255,255,255,40); border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: #c9c9ce; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #ffffff; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QSlider::groove:vertical {{ width: 4px; background: rgba(255,255,255,40); border-radius: 2px; }}
QSlider::sub-page:vertical {{ background: rgba(255,255,255,40); border-radius: 2px; }}
QSlider::add-page:vertical {{ background: #c9c9ce; border-radius: 2px; }}
QSlider::handle:vertical {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #d4d7df); height: 14px; width: 22px; margin: 0 -9px; border-radius: 7px; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QWidget#qt_scrollarea_viewport {{ background: transparent; }}
QScrollBar:horizontal {{ height: 8px; background: transparent; }}
QScrollBar:vertical {{ width: 8px; background: transparent; }}
QScrollBar::handle {{ background: rgba(255,255,255,56); border-radius: 3px; margin: 1px; }}
QScrollBar::handle:hover {{ background: rgba(255,255,255,100); }}
QScrollBar::handle:horizontal {{ min-width: 30px; }}
QScrollBar::handle:vertical {{ min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; padding: 6px; }}
QMenu::item {{ padding: 7px 24px; border-radius: 7px; font-weight: 500; }}
QMenu::item:selected {{ background: rgba(255,255,255,34); color: #ffffff; }}
QMenu::item:disabled {{ color: {c['sub']}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
"""
