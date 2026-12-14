"""Estilo limpio tipo app de Mac, en modo claro u oscuro según la computadora."""

from __future__ import annotations

from PySide6.QtCore import Qt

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


# Diseño nuevo de ADV Studio (modo Fluent): grafito azulado, contorno de 2 px, letra Medium y Semibold
FLUENT = dict(bg="#0e0e10", panel="#141416", raised="#202024", card="#18181b", border="#2a2a2f", text="#ececee",
              sub="#8e8e96", btn="#1c1c20", btn_hover="#26262b", btn_press="#161619", accent="#ececee",
              on_accent="#111113", accent_dim="#2c2c32", danger="#ff4d5e", ok="#35d07f", field="#111113",
              meter_bg="#26262b", video="#000000")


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


# Escala única del diseño nuevo (la usan glass.py y la hoja de estilo). Opacidades en 0-255, sobre blanco.
TOKENS = {
    "fill": {"flat": 10, "raised": 16, "hover": 26, "pressed": 8},      # relleno de controles sobre el vidrio
    "line": {"rest": 32, "hover": 70, "active": 200, "focus": 120},      # bordes: reposo, hover, estado fuerte, foco
    "radius": {"sm": 10, "md": 12, "lg": 16},  # lg: todo marco (paneles, tarjetas, listas); md: controles; sm: elementos dentro de listas y menús
    "glow": {"ambient": 22, "spot": 34, "rim": 120},                     # luz al pasar el cursor
    "text": {"caption": 11, "body": 13, "title": 16},                    # tamaños de letra
}


def adv_qss(c: dict) -> str:
    """Hoja de estilo del diseño nuevo. Bordes de 2 px (los marcos de video también, AspectBox cuenta con eso)."""
    T_fill, T_line = TOKENS["fill"], TOKENS["line"]
    return f"""
QWidget {{ color: {c['text']}; font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; font-size: 13px; font-weight: 500; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QLabel#sub {{ color: {c['sub']}; font-size: 12px; }}
QLabel#panelTitle {{ color: {c['sub']}; font-size: 11px; font-weight: 600; padding-left: 2px; }}
QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 2px solid {c['border']}; border-radius: 12px; padding: 4px 8px; }}

QFrame#topBar {{ background: {c['panel']}; border: none; border-bottom: 2px solid {c['border']}; }}
QLabel#brandMark {{ background: {c['accent']}; color: {c['on_accent']}; border-radius: 12px; font-size: 16px; font-weight: 700; }}
QLabel#brand {{ font-size: 16px; font-weight: 700; }}
QLabel#crumb {{ color: {c['sub']}; font-size: 12px; font-weight: 600; background: {c['field']}; border: 2px solid {c['border']};
    border-radius: 12px; padding: 3px 12px; }}
QLabel#statusText {{ color: {c['sub']}; font-size: 12px; font-weight: 600; }}
QLabel#chip {{ color: {c['sub']}; font-size: 12px; font-weight: 600; background: {c['card']}; border: 2px solid {c['border']};
    border-radius: 12px; padding: 3px 10px; }}

QFrame#rail {{ background: {c['panel']}; border: none; border-right: 2px solid {c['border']}; }}
QFrame#railPanel {{ background: transparent; border: none; }}
QPushButton#nav {{ background: transparent; border: 2px solid transparent; border-radius: 12px; padding: 8px 12px;
    text-align: left; font-weight: 600; min-height: 20px; }}
QPushButton#nav:hover {{ background: {c['raised']}; }}
QPushButton#nav:pressed {{ background: {c['card']}; }}

QFrame#dock {{ background: {c['panel']}; border: none; border-left: 2px solid {c['border']}; }}
QFrame#mixerCard {{ background: {c['card']}; border: 2px solid {c['border']}; border-radius: 16px; }}
QFrame#biblePanel {{ background: transparent; border: none; }}
QFrame#bar {{ background: {c['card']}; border: 2px solid {c['border']}; border-radius: 16px; }}
QFrame#tile {{ background: {c['card']}; border: 2px solid {c['border']}; border-radius: 16px; }}
QFrame#strip {{ background: {c['raised']}; border: 2px solid {c['border']}; border-radius: 16px; }}
QFrame#card {{ background: {c['raised']}; border: 2px solid {c['border']}; border-radius: 16px; }}
QFrame#card[kind="ref"] {{ border-color: {c['accent']}; }}
QFrame#card[kind="live"] {{ border-left: 4px solid {c['accent']}; }}
QFrame#card[kind="onair"] {{ border-color: {c['danger']}; }}
QLabel#cardTitle {{ font-weight: 600; }}
QLabel#badge {{ color: {c['accent']}; font-weight: 600; font-size: 12px; }}
QLabel#liveText {{ font-size: 15px; }}
QFrame#videoFrame {{ background: {c['video']}; border: 2px solid {c['border']}; border-radius: 10px; }}
QFrame#videoFrame[role="preview"] {{ border-color: {c['sub']}; }}
QFrame#videoFrame[role="program"] {{ border-color: {c['danger']}; }}
QLabel#paneBar {{ color: #ffffff; font-weight: 700; font-size: 12px; padding-left: 10px; border-top-left-radius: 7px; border-top-right-radius: 7px; }}
QLabel#paneBar[role="preview"] {{ background: {c['raised']}; color: {c['text']}; }}
QLabel#paneBar[role="program"] {{ background: {c['danger']}; }}

QPushButton, QToolButton {{ background: {c['btn']}; border: 2px solid {c['border']}; border-radius: 12px; padding: 6px 12px;
    min-height: 18px; font-weight: 600; }}
QPushButton:hover, QToolButton:hover {{ background: {c['btn_hover']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c['btn_press']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['accent']}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c['sub']}; background: {c['panel']}; }}
QPushButton:checked, QToolButton:checked {{ background: {c['accent']}; color: {c['on_accent']}; border-color: {c['accent']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; border: 2px solid {c['accent']}; }}
QPushButton#live {{ background: {c['card']}; padding: 6px 0; }}
QPushButton#live[on="true"] {{ background: {c['danger']}; color: #ffffff; border-color: {c['danger']}; }}
QPushButton#transition {{ padding: 10px 8px; font-weight: 700; }}
QToolButton#gear {{ border: none; background: transparent; padding: 3px; }}
QToolButton#gear:hover {{ background: {c['btn_hover']}; }}
QPushButton#small {{ padding: 5px 6px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}
QPushButton#rec, QPushButton#stream {{ padding: 7px 16px; border-radius: 12px; min-height: 22px; }}
QPushButton#rec[on="true"], QPushButton#stream[on="true"] {{ background: {c['danger']}; color: #ffffff; border-color: {c['danger']}; }}
QPushButton#stream {{ background: {c['accent']}; border-color: {c['accent']}; color: {c['on_accent']}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{
    background: {c['field']}; border: 2px solid {c['border']}; border-radius: 12px; padding: 6px 12px;
    selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 2px solid {c['border']}; selection-background-color: {c['raised']}; selection-color: {c['text']}; }}
QListWidget {{ background: {c['field']}; border: 2px solid {c['border']}; border-radius: 16px; padding: 4px; outline: none; }}
QListWidget::item {{ padding: 8px 12px; border-radius: 12px; font-weight: 600; }}
QListWidget::item:hover {{ background: {c['raised']}; }}
QListWidget::item:selected {{ background: {c['raised']}; color: {c['text']}; }}
QTabWidget::pane {{ border: 2px solid {c['border']}; border-radius: 16px; background: {c['card']}; top: -2px; }}
QTabBar::tab {{ padding: 8px 14px; border: none; color: {c['sub']}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {c['text']}; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 3px solid {c['accent']}; }}
QCheckBox {{ spacing: 8px; }}
QSlider::groove:horizontal {{ height: 6px; background: {c['meter_bg']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {c['text']}; width: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 3px; }}
QSlider::groove:vertical {{ width: 6px; background: {c['meter_bg']}; border-radius: 3px; }}
QSlider::handle:vertical {{ background: {c['text']}; height: 18px; margin: 0 -6px; border-radius: 5px; border: 2px solid {c['border']}; }}
QSlider::sub-page:vertical {{ background: {c['meter_bg']}; }}
QSlider::add-page:vertical {{ background: {c['accent']}; border-radius: 3px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QWidget#qt_scrollarea_viewport {{ background: transparent; }}
QFrame#strip QToolButton {{ padding: 3px 2px; min-height: 14px; font-size: 10px; border-radius: 10px; }}
QPushButton#nav::menu-indicator {{ image: none; width: 0; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 30px; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background: {c['panel']}; border: 2px solid {c['border']}; border-radius: 16px; padding: 5px; }}
QMenu::item {{ padding: 7px 20px; border-radius: 10px; font-weight: 600; }}
QMenu::item:selected {{ background: {c['raised']}; }}
QFrame#divider {{ background: {c['border']}; border: none; border-radius: 1px; }}
QMenu::separator {{ height: 2px; background: {c['border']}; margin: 5px 6px; }}
QFrame#glass, QFrame#strip, QFrame#tile {{ background: transparent; border: none; }}
QPushButton, QToolButton {{ background: rgba(255,255,255,{T_fill['flat']+2}); border: 1px solid rgba(255,255,255,{T_line['rest']+6}); }}
QPushButton:hover, QToolButton:hover {{ background: rgba(255,255,255,{T_fill['hover']}); border-color: rgba(255,255,255,{T_line['hover']+10}); }}
QPushButton:pressed, QToolButton:pressed {{ background: rgba(255,255,255,{T_fill['pressed']}); }}
QPushButton:checked, QToolButton:checked {{ background: {c['accent']}; color: {c['on_accent']}; border-color: {c['accent']}; }}
QPushButton:checked:hover, QToolButton:checked:hover {{ background: #ffffff; }}
QPushButton:disabled, QToolButton:disabled {{ background: rgba(255,255,255,5); color: {c['sub']}; border-color: rgba(255,255,255,18); }}
QPushButton#nav {{ border: 1px solid transparent; background: transparent; }}
QPushButton#nav:hover {{ background: rgba(255,255,255,{T_fill['raised']}); border-color: rgba(255,255,255,{T_line['hover']-30}); }}
QToolButton#gear {{ border: none; background: transparent; }}
QToolButton#gear:hover {{ background: rgba(255,255,255,{T_fill['hover']}); border-radius: 10px; }}
QToolButton#mute:checked {{ background: {c['danger']}; color: #ffffff; border-color: {c['danger']}; }}
QToolButton#mute:checked:hover {{ background: #ff6b7a; }}
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{ background: rgba(0,0,0,80); border: 1px solid rgba(255,255,255,{T_line['rest']+2}); }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: rgba(255,255,255,{T_line['hover']-20}); }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: rgba(255,255,255,{T_line['focus']}); }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {c['sub']}; background: rgba(0,0,0,40); }}
QListWidget {{ background: rgba(0,0,0,80); border: 1px solid rgba(255,255,255,30); }}
QListWidget::item:hover {{ background: rgba(255,255,255,{T_fill['raised']}); }}
QListWidget::item:selected {{ background: rgba(255,255,255,34); color: {c['text']}; border: 1px solid rgba(255,255,255,70); }}
QTabWidget::pane {{ background: rgba(0,0,0,55); border: 1px solid rgba(255,255,255,28); }}
QFrame#card {{ background: rgba(255,255,255,{T_fill['flat']}); border: 1px solid rgba(255,255,255,{T_line['rest']}); }}
QSlider::handle:vertical:hover, QSlider::handle:horizontal:hover {{ background: #ffffff; }}
QSlider::handle:vertical:disabled, QSlider::handle:horizontal:disabled {{ background: {c['sub']}; }}
QMenu {{ background: rgba(26,26,32,248); border: 1px solid rgba(255,255,255,44); }}
QMenu::item:selected {{ background: rgba(255,255,255,26); }}
"""
