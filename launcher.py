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
import updater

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


from version import VERSION  # versión del programa; se compara con la última publicada en GitHub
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


STYLE = """
QWidget { background: #0f1013; color: #eceef2; font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; font-size: 14px; }
QLabel { background: transparent; }
QFrame#side { background: #15171b; border: none; border-right: 1px solid #262930; }
QFrame#side QLabel { font-weight: 700; font-size: 16px; }
QFrame#side QLabel#ver { color: #7d828c; font-weight: 400; font-size: 12px; }
QPushButton#nav { text-align: left; border: none; border-radius: 8px; padding: 10px 14px; background: transparent; color: #a9aeb8; font-weight: 600; }
QPushButton#nav:hover { background: #1e2127; color: #eceef2; }
QPushButton#nav:checked { background: #23272f; color: #ffffff; }
QLabel#title { font-size: 24px; font-weight: 700; }
QLabel#sub, QLabel#section { color: #8b909b; font-size: 12px; }
QLabel#section { font-weight: 700; padding-top: 10px; }
QFrame#card { background: #17191e; border: 1px solid #272b33; border-radius: 16px; }
QFrame#card:hover { border-color: #3a404c; }
QFrame#banner { background: #13233d; border: 1px solid #25457a; border-radius: 12px; }
QLabel#name { font-size: 18px; font-weight: 700; }
QLabel#chip { border-radius: 9px; padding: 2px 10px; font-size: 12px; font-weight: 700; background: #153a26; color: #5fe0a0; }
QLabel#chip[state="new"] { background: #163560; color: #8cc2ff; }
QLabel#chip[state="off"] { background: #2a2d34; color: #9aa0ab; }
QPushButton { background: #22252c; border: 1px solid #333844; border-radius: 10px; padding: 9px 18px; font-weight: 600; }
QPushButton:hover { background: #2b2f38; }
QPushButton:focus, QCheckBox:focus, QRadioButton:focus { outline: none; border: 1px solid #4c9aff; }
QPushButton#primary { background: #1f6fe0; border-color: #1f6fe0; color: #ffffff; }
QPushButton#primary:hover { background: #2b7cf0; }
QPushButton:disabled { background: #1b1d22; color: #5d626c; border-color: #262930; }
QCheckBox, QRadioButton { padding: 4px; spacing: 10px; border: 1px solid transparent; }
QCheckBox:disabled, QRadioButton:disabled { color: #5d626c; }
QCheckBox::indicator, QRadioButton::indicator { width: 14px; height: 14px; border: 2px solid #6b7180; background: #15171b; }
QCheckBox::indicator { border-radius: 4px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:checked { border-color: #4c9aff; background: #1f6fe0; }
QRadioButton::indicator:checked { width: 8px; height: 8px; border: 5px solid #1f6fe0; background: #ffffff; }
QRadioButton::indicator:disabled { border-color: #3a3e47; }
"""


def run() -> int:
    from PySide6.QtCore import QObject, Qt, Signal, Slot
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                                   QMessageBox, QPushButton, QRadioButton, QStackedWidget, QVBoxLayout, QWidget)

    from icons import logo_icon, asset

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ADV.Launcher")
    app = QApplication(sys.argv)
    app.setApplicationName("ADV Launcher")
    app.setWindowIcon(logo_icon())
    app.setStyleSheet(STYLE)

    frozen = bool(getattr(sys, "frozen", False))
    here = Path(sys.executable).parent if frozen else Path(__file__).parent
    cfg = config.load()[0]  # se lee una sola vez; las opciones que se cambien aquí se anotan también en memoria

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

    def label(text: str, name: str = "") -> QLabel:
        lb = QLabel(text)
        lb.setObjectName(name)
        return lb

    def logo(height: int) -> QLabel:
        lb = QLabel()
        lb.setPixmap(QPixmap(str(asset("logo.png"))).scaledToHeight(height, Qt.SmoothTransformation))
        return lb

    def button(text: str, slot=None, name: str = "") -> QPushButton:
        b = QPushButton(text)
        b.setObjectName(name)
        b.setCursor(Qt.PointingHandCursor)
        if slot:
            b.clicked.connect(lambda *_: slot())
        return b

    win = QWidget()
    win.setWindowTitle("ADV Launcher")
    win.setMinimumSize(700, 440)
    win.resize(860, 540)
    root = QHBoxLayout(win)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)

    # --- barra lateral ---
    side = QFrame()
    side.setObjectName("side")
    side.setFixedWidth(190)
    sl = QVBoxLayout(side)
    sl.setContentsMargins(14, 20, 14, 14)
    sl.setSpacing(4)
    brand = QHBoxLayout()
    brand.setSpacing(10)
    brand.addWidget(logo(28))
    brand.addWidget(label("ADV Launcher"), 1)
    sl.addLayout(brand)
    sl.addSpacing(18)
    pages = QStackedWidget()
    nav = QButtonGroup(win)
    for i, text in enumerate(("Apps", "Ajustes")):
        b = button(text, name="nav")
        b.setCheckable(True)
        b.setChecked(i == 0)
        nav.addButton(b, i)
        sl.addWidget(b)
    nav.idClicked.connect(pages.setCurrentIndex)
    sl.addStretch(1)
    sl.addWidget(label(f"Versión {VERSION}", "ver"))
    root.addWidget(side)
    root.addWidget(pages, 1)

    def page(title: str, subtitle: str) -> QVBoxLayout:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(10)
        lay.addWidget(label(title, "title"))
        lay.addWidget(label(subtitle, "sub"))
        lay.addSpacing(8)
        pages.addWidget(w)
        return lay

    # --- página Apps ---
    apps = page("Apps", "Tus programas ADV en un solo lugar")
    banner = QFrame()
    banner.setObjectName("banner")
    banner.setVisible(False)
    bl = QHBoxLayout(banner)
    bl.setContentsMargins(16, 10, 10, 10)
    update = QLabel()
    update.setOpenExternalLinks(True)
    update.setWordWrap(True)
    bl.addWidget(update, 1)
    upd_btn = button("Actualizar ahora", name="primary")
    upd_btn.setVisible(False)
    bl.addWidget(upd_btn)
    apps.addWidget(banner)

    grid = QGridLayout()
    grid.setSpacing(14)
    chips = []
    for n, (name, folder) in enumerate(APPS):
        cmd = studio_cmd(here, frozen, folder)
        installed = Path(cmd[-1]).exists()

        def launch(cmd=cmd, name=name):
            try:
                subprocess.Popen(cmd, cwd=str(Path(cmd[0]).parent) if frozen else str(here))
            except OSError as exc:
                QMessageBox.warning(win, "ADV Launcher", f"No se pudo abrir {name}.\n{exc}")
                return
            if close_on_launch(cfg):  # libera la memoria del launcher mientras ADV Studio trabaja
                app.quit()

        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(280)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 18, 18, 18)
        cl.setSpacing(8)
        top = QHBoxLayout()
        top.addWidget(logo(46))
        top.addStretch(1)
        chip = label("Instalado" if installed else "No instalado", "chip")
        chip.setProperty("state", "ok" if installed else "off")
        chips.append(chip)
        top.addWidget(chip, 0, Qt.AlignTop)
        cl.addLayout(top)
        cl.addSpacing(6)
        cl.addWidget(label(name, "name"))
        desc = label("Transmisión en vivo: cámaras, audio, textos y versículos.", "sub")
        desc.setWordWrap(True)
        cl.addWidget(desc)
        info = label(f"Versión {VERSION}", "sub")
        cl.addWidget(info)
        cl.addSpacing(8)
        open_btn = button("Abrir", launch, "primary")
        open_btn.setEnabled(installed)
        cl.addWidget(open_btn)
        row = QHBoxLayout()
        row.addWidget(button("Ver log", lambda folder=folder: safe_open(log_path(here, frozen, folder))))
        row.addWidget(button("Carpeta", lambda: safe_open(config.config_dir())))
        cl.addLayout(row)
        grid.addWidget(card, n // 2, n % 2)
    grid.setColumnStretch(2, 1)
    apps.addLayout(grid)
    apps.addStretch(1)

    # --- página Ajustes ---
    opts = page("Ajustes", "Se guardan solos y ADV Studio los usa la próxima vez que abra")
    theme, version = choices(cfg)

    def radios(title: str, items, current: str, pick) -> dict:
        opts.addWidget(label(title, "section"))
        group = QButtonGroup(win)
        out = {}
        for key, text in items:
            r = QRadioButton(text)
            r.setChecked(key == current)
            r.clicked.connect(lambda _=False, k=key: pick(k))
            group.addButton(r)
            opts.addWidget(r)
            out[key] = r
        return out

    def pick_version(key: str) -> None:
        set_opt("fluent_ui", key == "new")
        themes["light"].setEnabled(key == "old")  # el diseño nuevo solo existe en oscuro

    themes = radios("Tema de ADV Studio", (("dark", "Oscuro"), ("light", "Claro")),
                    "dark" if theme == "auto" else theme, lambda k: set_opt("theme", k))
    radios("Diseño de ADV Studio", (("new", "Nuevo (solo oscuro)"), ("old", "Clásico")), version, pick_version)
    themes["light"].setEnabled(version == "old")
    opts.addWidget(label("Launcher", "section"))
    for key, text, value in (("launcher_close", "Cerrar el launcher al abrir la app", close_on_launch(cfg)),
                             ("check_updates", "Buscar versión nueva al abrir", bool(cfg.get("check_updates", True))),
                             ("bench", "Registrar rendimiento (CSV)", bool(cfg.get("bench")))):
        c = QCheckBox(text)
        c.setChecked(value)
        c.toggled.connect(lambda on, k=key: set_opt(k, bool(on)))
        opts.addWidget(c)
    opts.addStretch(1)

    class Found(QObject):  # los hilos emiten; todo lo que se dibuja pasa en el hilo de la ventana
        got = Signal(str, str, str)  # etiqueta, enlace, archivo de actualización ("" si no hay)
        progress = Signal(float)
        done = Signal(str, str)  # instalador descargado, error

        @Slot(str, str, str)
        def show_update(self, tag: str, url: str, asset: str) -> None:
            update.setText(f'Hay una versión nueva: {tag}. <a href="{url}" style="color:#8cc2ff">Ver novedades</a>')
            banner.setVisible(True)
            for chip in chips:
                chip.setText("Actualización")
                chip.setProperty("state", "new")
                chip.style().polish(chip)
            if asset and updater.install_dir():  # solo si está instalado y se puede escribir en su carpeta
                upd_btn.setProperty("asset", asset)
                upd_btn.setProperty("tag", tag)
                upd_btn.setVisible(True)

        @Slot(float)
        def show_progress(self, f: float) -> None:
            update.setText(f"Descargando la actualización... {int(f * 100)} %")

        @Slot(str, str)
        def finished(self, setup: str, error: str) -> None:
            if not error and updater.studio_running():
                error = "cierra ADV Studio y vuelve a intentarlo."
            if error:
                upd_btn.setEnabled(True)
                update.setText(f"No se pudo actualizar: {error}")
                return
            update.setText("Instalando... el launcher se reiniciará solo.")
            try:
                updater.start_install(Path(setup), updater.install_dir())
            except OSError as ex:
                upd_btn.setEnabled(True)
                update.setText(f"No se pudo iniciar la instalación: {ex}")
                return
            app.quit()

    found = Found()
    win.found = found  # lo mantiene vivo mientras la ventana exista
    found.got.connect(found.show_update)
    found.progress.connect(found.show_progress)
    found.done.connect(found.finished)

    def do_update() -> None:
        tag = str(upd_btn.property("tag"))
        ok = QMessageBox.question(win, "ADV Launcher", f"Se descargará la versión {tag} (unos 100 MB) y el launcher se "
                                  "reiniciará.\n\nGuarda tu trabajo y cierra ADV Studio antes de seguir. ¿Actualizar ahora?")
        if ok != QMessageBox.Yes:
            return
        url, sha, size = str(upd_btn.property("asset")).split("|")
        upd_btn.setEnabled(False)
        update.setText("Descargando la actualización... 0 %")

        def work() -> None:
            try:
                found.done.emit(str(updater.prepare(url, sha, int(size), found.progress.emit)), "")
            except Exception as ex:  # noqa: BLE001  cualquier fallo se le muestra al usuario; no se instala nada
                found.done.emit("", str(ex) or ex.__class__.__name__)
        threading.Thread(target=work, daemon=True).start()
    upd_btn.clicked.connect(do_update)

    def check() -> None:  # en un hilo aparte: la ventana no espera a internet
        rel = updater.fetch_release()
        try:
            tag, url = str(rel["tag_name"]), str(rel["html_url"])
        except (TypeError, KeyError):
            return
        if not url.startswith("https://github.com/") or not is_newer(tag):
            return
        a = updater.pick_asset(rel)
        found.got.emit(tag, url, "|".join((a[0], a[1], str(a[2]))) if a else "")
    if cfg.get("check_updates", True):
        threading.Thread(target=check, daemon=True).start()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
