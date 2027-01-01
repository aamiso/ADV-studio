"""Capa opcional de Fluent Blue. Si no se puede cargar o está apagada, todo vuelve al diseño clásico de ADV Studio.

Fluent Blue pinta solo sus propias clases (Button, Switch, Sidebar...): sus reglas de estilo usan el nombre de la clase,
así que conviven con el QSS de ADV. Se filtran sus reglas genéricas de Qt (QWidget, QMainWindow...) para no pisar
el resto de la interfaz."""

from __future__ import annotations

import logging
import re

log = logging.getLogger("adv.ui")
_fb = None  # módulo fluent_blue cuando está activo

_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_SEMI = re.compile(r"(?<![-\w])border:\s*1px")  # solo el borde completo; los separadores de una línea no cambian


def on() -> bool:
    return _fb is not None


def enable() -> bool:
    """Activa el tema oscuro de Fluent Blue. Necesita que QApplication ya exista."""
    global _fb
    try:
        import fluent_blue as fb

        fb.ThemeManager.set_theme("dark")
        _fb = fb
        return True
    except Exception:  # noqa: BLE001
        log.exception("Fluent Blue no se pudo cargar; se usa el diseño clásico")
        _fb = None
        return False


def qss(app_qss: str, only=("Switch", "Sidebar", "SidebarItem")) -> str:
    """Reglas de Fluent Blue (ya puestas por set_theme en la aplicación) solo para las clases de `only`, con contorno
    de 2 px y letra Medium/Semibold. Los botones los pinta el estilo de ADV, para que todo tenga los mismos colores."""
    out = []
    for sel, body in _RULE.findall(re.sub(r"/\*.*?\*/", "", app_qss, flags=re.S)):
        parts = [s.strip() for s in sel.split(",")]
        if not all(re.match(r"(%s)\b" % "|".join(only), p) for p in parts):  # descarta QWidget, Button, Card...
            continue
        body = _SEMI.sub("border: 2px", body)
        if re.search(r"\b(Button|SidebarItem)\b|QTabBar::tab", sel):
            body += " font-weight: 600;"
        elif re.search(r"\b(Input|Select|SpinBox|Card|Panel|Switch)\b", sel):
            body += " font-weight: 500;"
        out.append(f"{sel.strip()} {{{body}}}")
    return "\n".join(out)


def button(text: str = "", variant: str = "secondary", size: str = "medium", icon: str | None = None):
    """Botón de Fluent Blue (con icono opcional por nombre) o QPushButton normal si no está activo."""
    from PySide6.QtWidgets import QPushButton

    if not _fb:
        return QPushButton(text)
    try:
        return _fb.Button(text, variant=variant, size=size, **({"icon": icon} if icon else {}))
    except Exception:  # noqa: BLE001  icono o variante que no existen: botón normal
        log.warning("Botón de Fluent Blue no creado (variant=%s, icon=%s)", variant, icon)
        return QPushButton(text)


def icon_button(icon: str, tooltip: str):
    """Botón cuadrado solo con icono (Fluent Blue) o QPushButton con texto corto si no está activo."""
    from PySide6.QtWidgets import QPushButton

    if _fb:
        try:
            return _fb.IconButton(icon, tooltip=tooltip)
        except Exception:  # noqa: BLE001
            log.warning("IconButton de Fluent Blue no creado (icon=%s)", icon)
    b = QPushButton(tooltip)
    b.setToolTip(tooltip)
    return b


def switch(text: str = "", checked: bool = False):
    """Interruptor de Fluent Blue; sin él, la casilla normal. Misma API: isChecked, setChecked, toggled."""
    if not _fb:
        from PySide6.QtWidgets import QCheckBox

        c = QCheckBox(text)
        c.setChecked(checked)
        return c
    return _silver_switch()(text, checked=checked)


_switch_cls = None


def _silver_switch():
    """El interruptor de Fluent Blue con su animación, pintado en plata y gris en vez de azul."""
    global _switch_cls
    if _switch_cls is not None:
        return _switch_cls
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen

    class Switch(_fb.Switch):
        def paintEvent(self, _event) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            if not self.isEnabled():
                p.setOpacity(0.4)
            t, top = self._position, (self.height() - self.TRACK_H) / 2
            v = round(62 + (222 - 62) * t) + (10 if self.underMouse() else 0)
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.5) if self.hasFocus() else QPen(QColor(255, 255, 255, 50), 1))
            p.setBrush(QColor(v, v, min(v + 3, 255)))
            track = QRectF(2, top, self.TRACK_W, self.TRACK_H).adjusted(0.5, 0.5, -0.5, -0.5)
            p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
            knob = self.TRACK_H - 6
            k = round(255 - (255 - 28) * t)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(k, k, k))
            p.drawEllipse(QRectF(5 + (self.TRACK_W - 6 - knob) * t, top + 3, knob, knob))
            if self.text():
                p.setPen(QColor("#f5f5f7"))
                p.drawText(self.rect().adjusted(self.TRACK_W + 12, 0, 0, 0), int(Qt.AlignVCenter | Qt.AlignLeft), self.text())

    _switch_cls = Switch
    return Switch
