"""Ventana de prueba de Fluent Blue (independiente: no usa ni modifica ADV Studio)."""
import sys

import fluent_blue as fb
from fluent_blue import (Button, Card, DangerButton, GhostButton, IconButton, PrimaryButton, Sidebar, Slider, Switch,
                         Tabs, Text, ThemeManager)
from fluent_blue.compatibility.qt import QApplication
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

BG = "#151517"  # fondo de ADV Studio (theme.DARK["bg"])


def safe(build, name):
    """Si un componente falla, la ventana igual abre y muestra el error en su lugar."""
    try:
        return build()
    except Exception as exc:  # noqa: BLE001
        lab = QLabel(f"{name}: {type(exc).__name__}: {exc}")
        lab.setWordWrap(True)
        lab.setStyleSheet("color: #ff5b4f;")
        return lab


def row(*ws):
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    for w in ws:
        lay.addWidget(w)
    lay.addStretch(1)
    return box


def controls_tab():
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(16, 16, 16, 16)

    def buttons():
        c = Card(title="Botones", subtitle="Variantes y tamaños")
        c.add(row(PrimaryButton("Iniciar transmisión"), Button("Secundario"), GhostButton("Fantasma"),
                  DangerButton("Detener"), Button("Con icono", icon="play"), Button("Cargando", loading=True)))
        c.add(row(Button("Pequeño", size="small"), Button("Mediano"), Button("Grande", size="large"),
                  Button("Desactivado", disabled=True)))
        return c

    def switches():
        c = Card(title="Switches")
        c.add(Switch("Grabar en disco", checked=True))
        c.add(Switch("Monitor de audio"))
        c.add(Switch("Multiview", checked=True))
        c.add(Switch("Desactivado", disabled=True))
        return c

    def sliders():
        c = Card(title="Sliders")
        for t, v in (("Volumen micrófono", 70), ("Volumen música", 35), ("Sensibilidad de voz", 50)):
            c.add(Text(t))
            c.add(Slider(v))
        return c

    for name, build in (("Botones", buttons), ("Switches", switches), ("Sliders", sliders)):
        lay.addWidget(safe(build, name))
    lay.addStretch(1)
    return page


def cards_tab():
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(16, 16, 16, 16)

    def make():
        out = QWidget()
        g = QGridLayout(out)
        for i, (t, s, tone) in enumerate((("En vivo", "Program: Cámara 1", "default"), ("Grabando", "00:42:10", "default"),
                                          ("Voz", "Escuchando", "default"), ("Hover", "Pasa el mouse", "default"))):
            c = Card(title=t, subtitle=s, hoverable=(i == 3), elevation=1 if i else 0)
            c.add(Text("Texto de ejemplo dentro de la tarjeta."))
            g.addWidget(c, i // 2, i % 2)
        return out

    lay.addWidget(safe(make, "Cards"))
    lay.addStretch(1)
    return page


def icons_tab():
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(16, 16, 16, 16)

    def make():
        names = ["play", "pause", "stop", "volume", "volume-off", "monitor", "layers", "settings", "sliders", "eye",
                 "eye-off", "save", "folder", "image", "type", "search", "trash", "edit", "plus", "minus", "check",
                 "close", "download", "upload", "bell", "clock", "user", "users", "key", "lock", "refresh", "zap"]
        out = QWidget()
        g = QGridLayout(out)
        for i, n in enumerate(names):
            cell = QWidget()
            cl = QVBoxLayout(cell)
            cl.setAlignment(Qt.AlignHCenter)
            cl.addWidget(IconButton(n, tooltip=n), 0, Qt.AlignHCenter)
            lab = QLabel(n)
            lab.setAlignment(Qt.AlignHCenter)
            lab.setStyleSheet("color: #9a9aa3; font-size: 10px;")
            cl.addWidget(lab)
            g.addWidget(cell, i // 8, i % 8)
        return out

    lay.addWidget(safe(make, "Iconos"))
    lay.addStretch(1)
    return page


class Demo(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Fluent Blue: prueba visual para ADV Studio")
        self.resize(1000, 640)
        self.setStyleSheet(f"Demo {{ background: {BG}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        def side():
            s = Sidebar(width=200)
            for key, text, icon in (("live", "Transmisión", "monitor"), ("audio", "Audio", "volume"),
                                    ("scenes", "Escenas", "layers"), ("voice", "Voz", "type"),
                                    ("cfg", "Configuración", "settings")):
                s.add_item(text, key=key, icon=icon)
            s.set_current("live")
            return s

        lay.addWidget(safe(side, "Sidebar"))

        def tabs():
            t = Tabs()
            t.add_tab(controls_tab(), "Controles")
            t.add_tab(cards_tab(), "Cards")
            t.add_tab(icons_tab(), "Iconos")
            return t

        lay.addWidget(safe(tabs, "Tabs"), 1)


def main(shot: str | None = None) -> int:
    app = QApplication(sys.argv)
    ThemeManager.set_theme("dark")
    w = Demo()
    w.show()
    if shot:  # modo captura (para la revisión automática en GitHub)
        app.processEvents()
        w.grab().save(shot)
        return 0
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
