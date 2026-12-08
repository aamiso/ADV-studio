"""Estilo limpio tipo app de Mac, en modo claro u oscuro según la computadora."""

from __future__ import annotations

from PySide6.QtCore import Qt

LIGHT = dict(bg="#f2f2f4", panel="#ffffff", border="#d9d9de", text="#1d1d1f", sub="#6e6e73",
             btn="#ffffff", btn_hover="#f0f0f3", btn_press="#e4e4e8", accent="#0a84ff",
             danger="#ff3b30", field="#ffffff", meter_bg="#e6e6ea")
DARK = dict(bg="#1e1e20", panel="#2a2a2d", border="#3d3d42", text="#f5f5f7", sub="#98989f",
            btn="#3a3a3e", btn_hover="#46464b", btn_press="#2f2f33", accent="#0a84ff",
            danger="#ff453a", field="#232326", meter_bg="#3a3a3e")


def is_dark(app) -> bool:
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return app.palette().window().color().lightness() < 128


def colors(dark: bool) -> dict:
    return DARK if dark else LIGHT


def build_qss(dark: bool) -> str:
    c = colors(dark)
    return f"""
QWidget {{ color: {c['text']}; font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 13px; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QLabel#sub {{ color: {c['sub']}; font-size: 12px; }}
QLabel#panelTitle {{ color: {c['sub']}; font-size: 12px; padding-left: 2px; }}

QPushButton, QToolButton {{
    background: {c['btn']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 6px 14px;
}}
QPushButton:hover, QToolButton:hover {{ background: {c['btn_hover']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c['btn_press']}; }}
QPushButton:checked, QToolButton:checked {{ background: {c['accent']}; color: white; border-color: {c['accent']}; }}
QPushButton#primary {{ background: {c['accent']}; color: white; border: 1px solid {c['accent']}; }}
QPushButton#primary:hover {{ background: #2b95ff; }}
QPushButton#live[on="true"] {{ background: {c['danger']}; color: white; border-color: {c['danger']}; }}
QToolButton#gear {{ border: none; background: transparent; padding: 2px 6px; font-size: 15px; color: {c['sub']}; }}
QToolButton#gear:hover {{ color: {c['text']}; }}
QPushButton#transition {{ padding: 10px 8px; font-weight: 500; }}

QFrame#tile {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 6px; }}
QFrame#tile[state="preview"] {{ border: 2px solid {c['accent']}; }}
QFrame#tile[state="program"] {{ border: 2px solid {c['danger']}; }}
QFrame#videoFrame {{ background: #111113; border: 2px solid {c['border']}; border-radius: 6px; }}
QFrame#videoFrame[role="preview"] {{ border-color: {c['accent']}; }}
QFrame#videoFrame[role="program"] {{ border-color: {c['danger']}; }}
QFrame#mixer {{ background: transparent; border-left: 1px solid {c['border']}; }}
QFrame#biblePanel {{ background: transparent; border-top: 1px solid {c['border']}; }}
QFrame#bottomBar {{ background: {c['panel']}; border-top: 1px solid {c['border']}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{
    background: {c['field']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 4px 8px;
    selection-background-color: {c['accent']}; selection-color: white;
}}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']}; selection-background-color: {c['accent']}; selection-color: white; }}
QListWidget {{ background: {c['field']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {c['accent']}; color: white; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 6px; background: {c['panel']}; top: -1px; }}
QTabBar::tab {{ padding: 6px 14px; border: none; color: {c['sub']}; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QCheckBox {{ spacing: 6px; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['meter_bg']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['text']}; width: 12px; margin: -5px 0; border-radius: 6px; }}
QSlider::sub-page:horizontal {{ background: {c['sub']}; border-radius: 2px; }}
QSlider::groove:vertical {{ width: 4px; background: {c['meter_bg']}; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {c['text']}; height: 12px; margin: 0 -5px; border-radius: 6px; }}
QSlider::sub-page:vertical {{ background: {c['meter_bg']}; }}
QSlider::add-page:vertical {{ background: {c['sub']}; border-radius: 2px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 6px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent']}; color: white; }}
"""
