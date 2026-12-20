"""Saca una captura de la ventana principal real. Uso: python tools/captura_ui.py <carpeta del código> <salida.png> [--motor]
Sirve para el código viejo y el nuevo: usa apply_style si existe, y si no, el estilo clásico de siempre."""
import os
import sys
import time

repo, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])  # antes del chdir
sys.argv = [sys.argv[0]] + sys.argv[3:]
os.chdir(repo)
sys.path.insert(0, repo)
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

import main as m
from PySide6.QtWidgets import QApplication

import config

app = QApplication([])
cfg, inputs = config.load()
if "--clasico" not in sys.argv:
    cfg["fluent_ui"] = True  # el diseño nuevo ya no es el predeterminado: se fuerza para medirlo
if hasattr(m, "apply_style"):
    colors, _ = m.apply_style(app, cfg)
else:
    import theme

    dark = theme.is_dark(app)
    app.setStyleSheet(theme.build_qss(dark))
    colors = theme.colors(dark)
win = m.MainWindow(cfg, inputs, colors)
win.resize(1280, 660)  # ventana baja, como la abre el usuario en modo ventana  # la ventana nueva exige mínimo 1180 de ancho
win.show()


def pump(sec: float) -> None:
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


pump(3.0)  # la ventana arranca el motor sola a los 150 ms
if "--motor" in sys.argv:  # agrega entradas de ejemplo para ver mosaicos y mezclador
    try:
        for t, n in (("image", "Logo"), ("mic", "Micrófono"), ("desktop_audio", "Audio PC")):
            try:
                inp = win.engine.add_input(t, n)
                win._add_tile(inp)
            except Exception as exc:  # noqa: BLE001
                print("no se pudo agregar", t, exc)
        win._refresh()
        pump(2.0)
    except Exception as exc:  # noqa: BLE001
        print("motor no disponible en esta máquina:", exc)
if "--hover" in sys.argv:  # fuerza la luz del cursor en un par de paneles para verla en la captura
    import glass as _g
    from PySide6.QtCore import QPointF

    for panel in win.findChildren(_g.GlassFrame):
        if panel.light and panel.width() > 200:
            panel.hover, panel.pos_ = 1.0, QPointF(panel.width() * 0.35, panel.height() * 0.3)
            panel.update()
    pump(0.3)
win.grab().save(out)
if "--estados" in sys.argv:  # estados reales: el cursor de verdad sobre un panel, un botón y un canal; canal silenciado
    import widgets as _w
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor

    def mover(wd, fx=0.5, fy=0.5):
        QCursor.setPos(wd.mapToGlobal(QPoint(int(wd.width() * fx), int(wd.height() * fy))))
        pump(0.9)

    base = out[:-4]
    panel = win.duration.parentWidget()
    while panel is not None and not hasattr(panel, "hover"):
        panel = panel.parentWidget()
    strips = win.findChildren(_w.AudioStrip)
    for nombre, wd, fx in (("hover_panel", panel, 0.2), ("hover_boton", win.effect_btn, 0.5), ("hover_canal", strips[0] if strips else None, 0.5)):
        if wd is not None:
            mover(wd, fx)
            win.grab().save(f"{base}_{nombre}.png")
    if strips:
        QCursor.setPos(win.mapToGlobal(QPoint(5, 5)))
        strips[0].mute.setChecked(True)
        pump(0.9)
        win.grab().save(f"{base}_mute.png")
print("captura guardada:", out, "| motor:", getattr(win, "_engine_ok", None), "| diseño nuevo:", hasattr(m, "apply_style"), flush=True)
os._exit(0)
# (se vuelve a lanzar la comparación)
# relanzar
# relanzar 2
# relanzar capturas
# relanzar
# relanzar 2
# r3
# r4
# r5
# r6
# r7
# r8
# r9
