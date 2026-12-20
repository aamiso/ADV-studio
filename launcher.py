"""ADV Launcher: ventana sencilla para abrir ADV Studio y elegir tema y versión del diseño.

Guarda las dos opciones en la misma configuración que lee ADV Studio (config.json), así que no hay nada que sincronizar.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import config

# shortcut: solo hay una app; para agregar otra basta una fila más en APPS.
APPS = [("ADV Studio", "ADV-Transmiter-Studio")]


def studio_cmd(here: Path, frozen: bool, folder: str = "ADV-Transmiter-Studio") -> list[str]:
    """Programa instalado: apps/<carpeta>/<carpeta>.exe junto al launcher. En desarrollo: python main.py."""
    if frozen:
        return [str(here / "apps" / folder / f"{folder}.exe")]
    return [sys.executable, str(here / "main.py")]


def choices(cfg: dict) -> tuple[str, str]:
    """(tema, versión) guardados: tema 'dark'|'light'|'auto'; versión 'new'|'old'."""
    return cfg.get("theme", "auto"), "new" if cfg.get("fluent_ui", True) else "old"


def save_choice(key: str, value) -> None:
    cfg, inputs = config.load()
    cfg[key] = value
    config.save(cfg, inputs)


def run() -> int:
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QActionGroup
    from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QToolButton,
                                   QVBoxLayout, QWidget)

    from icons import icon

    app = QApplication(sys.argv)
    app.setApplicationName("ADV Launcher")
    app.setStyleSheet("""
        QWidget { background: #0e0e10; color: #ececee; font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; font-size: 14px; }
        QLabel#title { font-size: 26px; font-weight: 700; }
        QLabel#section { color: #8e8e96; font-size: 12px; font-weight: 600; }
        QFrame#row { background: #18181b; border: 1px solid #2a2a2f; border-radius: 14px; }
        QFrame#row QLabel { background: transparent; font-weight: 600; font-size: 15px; }
        QPushButton, QToolButton { background: #202024; border: 1px solid #34343a; border-radius: 12px; padding: 8px 18px; font-weight: 600; }
        QPushButton:hover, QToolButton:hover { background: #2a2a30; border-color: #55555e; }
        QPushButton#open { background: #ececee; color: #111113; border-color: #ececee; }
        QPushButton#open:hover { background: #ffffff; }
        QToolButton { padding: 8px; }
        QToolButton::menu-indicator { image: none; }
        QMenu { background: #18181b; border: 1px solid #34343a; border-radius: 12px; padding: 6px; }
        QMenu::item { padding: 7px 22px 7px 26px; border-radius: 8px; }
        QMenu::item:selected { background: #2a2a30; }
        QMenu::item:disabled { color: #5a5a62; }
        QMenu::separator { height: 1px; background: #2a2a2f; margin: 6px 8px; }
    """)
    win = QWidget()
    win.setWindowTitle("ADV Launcher")
    win.setFixedSize(460, 320)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(28, 26, 28, 26)
    lay.setSpacing(10)
    title = QLabel("ADV Launcher")
    title.setObjectName("title")
    lay.addWidget(title)
    lay.addSpacing(14)
    section = QLabel("Apps")
    section.setObjectName("section")
    lay.addWidget(section)

    here = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent

    for name, folder in APPS:
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(16, 12, 12, 12)
        h.addWidget(QLabel(name), 1)
        open_btn = QPushButton("OPEN")
        open_btn.setObjectName("open")
        gear = QToolButton()
        gear.setIcon(icon("gear", "#ececee"))
        gear.setIconSize(QSize(18, 18))
        gear.setToolTip("Opciones")
        gear.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(gear)
        theme, version = choices(config.load()[0])
        new_ver = QActionGroup(menu)
        new_ver.setExclusive(True)
        themes = QActionGroup(menu)
        themes.setExclusive(True)
        menu.addSection("Tema") if hasattr(menu, "addSection") else None
        theme_acts = {}
        for key, label in (("dark", "Oscuro"), ("light", "Claro")):
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(theme == key or (theme == "auto" and key == "dark"))
            themes.addAction(a)
            theme_acts[key] = a
            a.triggered.connect(lambda _=False, k=key: save_choice("theme", k))
        menu.addSeparator()
        menu.addSection("Versión") if hasattr(menu, "addSection") else None
        for key, label in (("old", "Antigua (diseño clásico)"), ("new", "Nueva (diseño nuevo, solo oscuro)")):
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(version == key)
            new_ver.addAction(a)

            def pick(_=False, k=key):
                save_choice("fluent_ui", k == "new")
                theme_acts["light"].setEnabled(k == "old")  # el diseño nuevo solo existe en oscuro
            a.triggered.connect(pick)
        theme_acts["light"].setEnabled(version == "old")
        menu.addSeparator()
        bench_act = menu.addAction("Registrar rendimiento (CSV)")
        bench_act.setCheckable(True)
        bench_act.setChecked(bool(config.load()[0].get("bench")))
        bench_act.triggered.connect(lambda on: save_choice("bench", bool(on)))
        gear.setMenu(menu)

        def launch(_=False, folder=folder):
            cmd = studio_cmd(here, bool(getattr(sys, "frozen", False)), folder)
            try:
                subprocess.Popen(cmd, cwd=str(Path(cmd[0]).parent) if getattr(sys, "frozen", False) else str(here))
            except OSError as exc:
                QMessageBox.warning(win, "ADV Launcher", f"No se pudo abrir {name}.\n{exc}")
        open_btn.clicked.connect(launch)
        h.addWidget(open_btn)
        h.addWidget(gear)
        lay.addWidget(row)
    lay.addStretch(1)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
