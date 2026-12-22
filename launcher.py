"""ADV Launcher: ventana sencilla para abrir ADV Studio y elegir tema y versión del diseño.

Guarda las dos opciones en la misma configuración que lee ADV Studio (config.json), así que no hay nada que sincronizar.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request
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


VERSION = "1.0.0"  # versión del programa; se compara con la última publicada en GitHub
RELEASES_API = "https://api.github.com/repos/aamiso/ADV-studio/releases/latest"


def log_path(here: Path, frozen: bool, folder: str = "ADV-Transmiter-Studio") -> Path:
    """log.txt de ADV Studio: junto a su .exe si está instalado, junto a main.py en desarrollo (igual que main.py)."""
    return (here / "apps" / folder if frozen else here) / "log.txt"


def version_tuple(tag: str) -> tuple[int, ...]:
    """'v1.2.0' -> (1, 2, 0). Una etiqueta que no es número da () y nunca cuenta como más nueva."""
    try:
        return tuple(int(p) for p in tag.lstrip("vV").split("."))
    except ValueError:
        return ()


def is_newer(tag: str, current: str = VERSION) -> bool:
    t = version_tuple(tag)
    return bool(t) and t > version_tuple(current)


def latest_release(timeout: float = 5.0) -> tuple[str, str] | None:
    """(etiqueta, enlace) de la última versión publicada, o None si no hay internet o la respuesta no sirve."""
    try:
        req = urllib.request.Request(RELEASES_API, headers={"Accept": "application/vnd.github+json", "User-Agent": "ADV-Launcher"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # solo lectura; no se envía nada del usuario
            data = json.load(r)
        tag, url = str(data["tag_name"]), str(data["html_url"])
    except Exception:  # noqa: BLE001  sin internet, límite de GitHub, JSON raro: el launcher sigue igual
        return None
    return (tag, url) if url.startswith("https://github.com/") else None  # solo se enseña un enlace de GitHub


def open_path(path: Path) -> None:
    """Abre un archivo o carpeta con el programa del sistema."""
    if hasattr(os, "startfile"):
        os.startfile(str(path))  # noqa: S606  solo Windows
    else:
        subprocess.Popen(["xdg-open", str(path)])


def close_on_launch(cfg: dict) -> bool:
    """Si el launcher se cierra al abrir la app (por defecto sí)."""
    return bool(cfg.get("launcher_close", True))


def save_choice(key: str, value) -> None:
    cfg, inputs = config.load()
    cfg[key] = value
    config.save(cfg, inputs)


def run() -> int:
    from PySide6.QtCore import QObject, QSize, Qt, Signal, Slot
    from PySide6.QtGui import QActionGroup, QPixmap
    from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QToolButton,
                                   QVBoxLayout, QWidget)

    from icons import icon, logo_icon, asset

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ADV.Launcher")
    app = QApplication(sys.argv)
    app.setApplicationName("ADV Launcher")
    app.setWindowIcon(logo_icon())
    app.setStyleSheet("""
        QWidget { background: #0e0e10; color: #ececee; font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; font-size: 14px; }
        QLabel#title { font-size: 26px; font-weight: 700; }
        QLabel#section { color: #8e8e96; font-size: 12px; font-weight: 600; }
        QFrame#row { background: #18181b; border: 2px solid #2a2a2f; border-radius: 14px; }
        QFrame#row QLabel { background: transparent; font-weight: 600; font-size: 15px; }
        QPushButton, QToolButton { background: #202024; border: 2px solid #34343a; border-radius: 12px; padding: 8px 18px; font-weight: 600; }
        QPushButton:hover, QToolButton:hover { background: #2a2a30; border-color: #55555e; }
        QPushButton#open { background: #ececee; color: #111113; border-color: #ececee; }
        QPushButton#open:hover { background: #ffffff; }
        QToolButton { padding: 8px; }
        QLabel#update { color: #7fd3ff; font-weight: 600; }
        QLabel#update a { color: #7fd3ff; }
        QToolButton::menu-indicator { image: none; }
        QMenu { background: #18181b; border: 1px solid #34343a; border-radius: 12px; padding: 6px; }
        QMenu::item { padding: 7px 22px 7px 26px; border-radius: 8px; }
        QMenu::item:selected { background: #2a2a30; }
        QMenu::item:disabled { color: #5a5a62; }
        QMenu::separator { height: 1px; background: #2a2a2f; margin: 6px 8px; }
    """)
    win = QWidget()
    win.setWindowTitle("ADV Launcher")
    win.setMinimumSize(460, 320)  # se puede agrandar
    win.resize(520, 360)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(28, 26, 28, 26)
    lay.setSpacing(10)
    def logo(height: int) -> QLabel:
        lb = QLabel()
        lb.setPixmap(QPixmap(str(asset("logo.png"))).scaledToHeight(height, Qt.SmoothTransformation))
        return lb
    head = QHBoxLayout()
    head.setSpacing(12)
    head.addWidget(logo(36))
    title = QLabel("ADV Launcher")
    title.setObjectName("title")
    head.addWidget(title, 1)
    lay.addLayout(head)
    lay.addSpacing(14)
    section = QLabel("Apps")
    section.setObjectName("section")
    lay.addWidget(section)

    here = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
    cfg = config.load()[0]  # se lee una sola vez; las opciones que cambie el menú se anotan aquí también

    def set_opt(key: str, value) -> None:
        cfg[key] = value
        save_choice(key, value)

    def safe_open(path: Path) -> None:
        if not path.exists():
            QMessageBox.information(win, "ADV Launcher", f"Todavía no existe:\n{path}\n\nAbre ADV Studio una vez para crearlo.")
            return
        try:
            open_path(path)
        except OSError as exc:
            QMessageBox.warning(win, "ADV Launcher", f"No se pudo abrir:\n{path}\n{exc}")

    for name, folder in APPS:
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(16, 12, 12, 12)
        h.addWidget(logo(26))
        h.addWidget(QLabel(name), 1)
        open_btn = QPushButton("OPEN")
        open_btn.setObjectName("open")
        gear = QToolButton()
        gear.setIcon(icon("gear", "#ececee"))
        gear.setIconSize(QSize(18, 18))
        gear.setToolTip("Opciones")
        gear.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(gear)
        gear.setMenu(menu)

        def build_menu(menu=menu):
            """El menú se arma al abrirlo por primera vez, no al arrancar: la ventana aparece antes."""
            if menu.actions():
                return
            theme, version = choices(cfg)
            new_ver = QActionGroup(menu)
            new_ver.setExclusive(True)
            themes = QActionGroup(menu)
            themes.setExclusive(True)
            menu.addSection("Tema")
            theme_acts = {}
            for key, label in (("dark", "Oscuro"), ("light", "Claro")):
                a = menu.addAction(label)
                a.setCheckable(True)
                a.setChecked(theme == key or (theme == "auto" and key == "dark"))
                themes.addAction(a)
                theme_acts[key] = a
                a.triggered.connect(lambda _=False, k=key: set_opt("theme", k))
            menu.addSeparator()
            menu.addSection("Versión")
            for key, label in (("old", "Antigua (diseño clásico)"), ("new", "Nueva (diseño nuevo, solo oscuro)")):
                a = menu.addAction(label)
                a.setCheckable(True)
                a.setChecked(version == key)
                new_ver.addAction(a)

                def pick(_=False, k=key):
                    set_opt("fluent_ui", k == "new")
                    theme_acts["light"].setEnabled(k == "old")  # el diseño nuevo solo existe en oscuro
                a.triggered.connect(pick)
            theme_acts["light"].setEnabled(version == "old")
            menu.addSeparator()
            close_act = menu.addAction("Cerrar el launcher al abrir la app")
            close_act.setCheckable(True)
            close_act.setChecked(close_on_launch(cfg))
            close_act.triggered.connect(lambda on: set_opt("launcher_close", bool(on)))
            upd_act = menu.addAction("Buscar versión nueva al abrir")
            upd_act.setCheckable(True)
            upd_act.setChecked(bool(cfg.get("check_updates", True)))
            upd_act.triggered.connect(lambda on: set_opt("check_updates", bool(on)))
            bench_act = menu.addAction("Registrar rendimiento (CSV)")
            bench_act.setCheckable(True)
            bench_act.setChecked(bool(cfg.get("bench")))
            bench_act.triggered.connect(lambda on: set_opt("bench", bool(on)))
            menu.addSeparator()
            menu.addSection("Ayuda")
            menu.addAction("Abrir carpeta de configuración").triggered.connect(lambda: safe_open(config.config_dir()))
            menu.addAction("Ver log.txt").triggered.connect(
                lambda: safe_open(log_path(here, bool(getattr(sys, "frozen", False)), folder)))
        menu.aboutToShow.connect(build_menu)

        def launch(_=False, folder=folder, name=name):
            cmd = studio_cmd(here, bool(getattr(sys, "frozen", False)), folder)
            try:
                subprocess.Popen(cmd, cwd=str(Path(cmd[0]).parent) if getattr(sys, "frozen", False) else str(here))
            except OSError as exc:
                QMessageBox.warning(win, "ADV Launcher", f"No se pudo abrir {name}.\n{exc}")
                return
            if close_on_launch(cfg):  # libera la memoria del launcher mientras ADV Studio trabaja
                app.quit()
        open_btn.clicked.connect(launch)
        h.addWidget(open_btn)
        h.addWidget(gear)
        lay.addWidget(row)
    update = QLabel()
    update.setObjectName("update")
    update.setOpenExternalLinks(True)
    update.setVisible(False)
    lay.addWidget(update)
    lay.addStretch(1)

    class Found(QObject):  # el hilo de internet emite; el aviso se dibuja en el hilo de la ventana
        got = Signal(str, str)

        @Slot(str, str)
        def show_update(self, tag: str, url: str) -> None:
            update.setText(f'Hay una versión nueva: {tag}. <a href="{url}" style="color:#7fd3ff">Descargar</a>')
            update.setVisible(True)

    found = Found()
    win.found = found  # lo mantiene vivo mientras la ventana exista
    found.got.connect(found.show_update)

    def check() -> None:  # en un hilo aparte: la ventana no espera a internet
        rel = latest_release()
        if rel and is_newer(rel[0]):
            found.got.emit(*rel)
    if cfg.get("check_updates", True):
        threading.Thread(target=check, daemon=True).start()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
