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


# Paleta del modo Fluent Blue (valores de su tema oscuro) con contorno de 2 px
FLUENT = dict(bg="#000000", panel="#141414", raised="#1f1f1f", border="#303030", text="#e6e6e6", sub="#a6a6a6",
              btn="#1f1f1f", btn_hover="#262626", btn_press="#141414", accent="#1668dc",
              danger="#ff5b4f", ok="#3fcf6e", field="#141414", meter_bg="#303030", video="#000000")


def colors(dark: bool, fluent: bool = False) -> dict:
    return FLUENT if fluent else (DARK if dark else LIGHT)


def build_qss(dark: bool, fluent: bool = False) -> str:
    c = colors(dark, fluent)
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
