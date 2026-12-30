"""Versículo en pantalla: dibuja cada estilo como una imagen transparente del tamaño del lienzo."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter

# clave -> nombre que ve el usuario. "clasico" es la caja de texto de libobs (core.tools), con sus ajustes propios.
LOOKS = {"franja": "Franja inferior", "tarjeta": "Tarjeta lateral", "completa": "Pantalla completa", "clasico": "Clásico"}
DEFAULT = "franja"
# familia, ancho del texto, alto máximo del texto, letra mayor, letra menor (sobre un lienzo de 1920x1080)
_FIT = {"franja": ("Segoe UI", 1600, 300, 46, 32),
        "tarjeta": ("Georgia", 620, 760, 54, 34),
        "completa": ("Georgia", 1400, 780, 76, 42)}
_WRAP = Qt.TextWordWrap


def _font(family: str, px: int, weight=QFont.Normal) -> QFont:
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def _fit(look: str, body: str) -> tuple[QFont, int] | None:
    """Letra más grande con la que el texto cabe, y su alto. None si ni con la menor (pasaje muy largo)."""
    family, width, max_h, big, small = _FIT[look]
    for px in range(big, small - 1, -2):
        f = _font(family, px, QFont.Medium if look == "franja" else QFont.Normal)
        h = QFontMetrics(f).boundingRect(0, 0, width, 20000, int(_WRAP), body).height()
        if h <= max_h:
            return f, h
    return None


def render(text: str, look: str, width: int, height: int) -> QImage | None:
    """`text` llega como lo arma Passage.overlay_text: cuerpo y, en la última línea, la cita."""
    body, _, ref = text.rpartition("\n")
    if not body:
        body, ref = ref, ""
    fit = _fit(look, body)
    if fit is None:
        return None
    font, h = fit
    img = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.scale(width / 1920, height / 1080)

    def box(rect: QRectF, color: str, alpha: int = 255, radius: float = 0) -> None:
        c = QColor(color)
        c.setAlpha(alpha)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(rect, radius, radius)

    def write(rect: QRectF, s: str, f: QFont, color: str, align=Qt.AlignLeft | Qt.AlignTop) -> None:
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(rect, int(align | _WRAP), s)

    if look == "franja":
        top = 1080 - 60 - (h + 96)
        box(QRectF(100, top, 1720, h + 96), "#0c0e14", 232, 18)
        if ref:
            tag = _font("Segoe UI", 32, QFont.Bold)
            w = max(270, QFontMetrics(tag).horizontalAdvance(ref) + 70)
            box(QRectF(150, top - 30, w, 60), "#e8b04a", radius=10)
            write(QRectF(150, top - 30, w, 60), ref, tag, "#17130a", Qt.AlignCenter)
        write(QRectF(160, top + 55, 1600, h + 10), body, font, "#ffffff")
    elif look == "tarjeta":
        top = (1080 - (h + 200)) / 2
        box(QRectF(1130, top, 720, h + 200), "#f8f4ec", 244, 16)
        write(QRectF(1180, top + 45, 620, 70), ref, _font("Segoe UI", 40, QFont.Bold), "#8a4b1f")
        box(QRectF(1180, top + 115, 90, 4), "#8a4b1f")
        write(QRectF(1180, top + 148, 620, h + 10), body, font, "#221a14")
    else:  # completa
        top = (1080 - h - 110) / 2
        box(QRectF(0, 0, 1920, 1080), "#080a10", 215)
        write(QRectF(260, top, 1400, h + 20), body, font, "#ffffff", Qt.AlignHCenter | Qt.AlignTop)
        box(QRectF(910, top + h + 40, 100, 4), "#e8b04a")
        write(QRectF(260, top + h + 68, 1400, 70), ref, _font("Segoe UI", 40, QFont.DemiBold), "#e8b04a",
              Qt.AlignHCenter | Qt.AlignTop)
    p.end()
    return img
