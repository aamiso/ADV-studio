"""Versículo en pantalla: dibuja cada estilo como una imagen transparente del tamaño del lienzo."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter

# clave -> nombre que ve el usuario
LOOKS = {"franja": "Franja inferior", "tarjeta": "Tarjeta lateral", "completa": "Pantalla completa"}
DEFAULT = "franja"
# ancho del texto, alto máximo del texto, letra menor (sobre un lienzo de 1920x1080)
_FIT = {"franja": (1600, 300, 32), "tarjeta": (620, 760, 34), "completa": (1400, 780, 42)}
# lo que el usuario puede cambiar de cada diseño; "size" es la letra mayor, si no cabe se achica
STYLES = {
    "franja": dict(face="Segoe UI", size=46, text="#ffffff", box="#0c0e14", accent="#e8b04a", opacity=91),
    "tarjeta": dict(face="Georgia", size=54, text="#221a14", box="#f8f4ec", accent="#8a4b1f", opacity=96),
    "completa": dict(face="Georgia", size=76, text="#ffffff", box="#080a10", accent="#e8b04a", opacity=84),
}
_WRAP = Qt.TextWordWrap


def _font(family: str, px: int, weight=QFont.Normal) -> QFont:
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def style_for(look: str, saved: dict | None = None) -> dict:
    return {**STYLES[look], **(saved or {})}


def _fit(look: str, body: str, st: dict) -> tuple[QFont, int] | None:
    """Letra más grande con la que el texto cabe, y su alto. None si ni con la menor (pasaje muy largo)."""
    width, max_h, small = _FIT[look]
    big = int(st["size"])
    for px in [*range(big, small, -2), min(small, big)]:
        f = _font(st["face"], px, QFont.Medium if look == "franja" else QFont.Normal)
        h = QFontMetrics(f).boundingRect(0, 0, width, 20000, int(_WRAP), body).height()
        if h <= max_h:
            return f, h
    return None


def _split(text: str) -> tuple[str, str]:
    body, _, ref = text.rpartition("\n")
    return (body, ref) if body else (ref, "")


def paginate(text: str, look: str, saved: dict | None = None) -> list[str]:
    """Un pasaje que no cabe se reparte en páginas; cada una lleva la cita y su número."""
    st = style_for(look, saved)
    body, ref = _split(text)
    if _fit(look, body, st):
        return [text]
    width, max_h, _small = _FIT[look]
    fm = QFontMetrics(_font(st["face"], int(st["size"])))
    pages, chunk = [], ""
    for word in body.split():
        longer = f"{chunk} {word}".strip()
        if chunk and fm.boundingRect(0, 0, width, 20000, int(_WRAP), longer).height() > max_h:
            pages.append(chunk)
            chunk = word
        else:
            chunk = longer
    pages.append(chunk)
    return [f"{p}\n{ref} ({n}/{len(pages)})".lstrip() for n, p in enumerate(pages, 1)]


def render(text: str, look: str, width: int, height: int, saved: dict | None = None) -> QImage | None:
    """`text` llega como lo arma Passage.overlay_text: cuerpo y, en la última línea, la cita."""
    st = style_for(look, saved)
    body, ref = _split(text)
    fit = _fit(look, body, st)
    if fit is None:
        return None
    font, h = fit
    alpha = round(int(st["opacity"]) * 2.55)
    accent = st["accent"]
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
        box(QRectF(100, top, 1720, h + 96), st["box"], alpha, 18)
        if ref:
            tag = _font("Segoe UI", 32, QFont.Bold)
            w = max(270, QFontMetrics(tag).horizontalAdvance(ref) + 70)
            box(QRectF(150, top - 30, w, 60), accent, radius=10)
            write(QRectF(150, top - 30, w, 60), ref, tag,
                  "#17130a" if QColor(accent).lightnessF() > 0.45 else "#ffffff", Qt.AlignCenter)
        write(QRectF(160, top + 55, 1600, h + 10), body, font, st["text"])
    elif look == "tarjeta":
        top = (1080 - (h + 200)) / 2
        box(QRectF(1130, top, 720, h + 200), st["box"], alpha, 16)
        write(QRectF(1180, top + 45, 620, 70), ref, _font("Segoe UI", 40, QFont.Bold), accent)
        box(QRectF(1180, top + 115, 90, 4), accent)
        write(QRectF(1180, top + 148, 620, h + 10), body, font, st["text"])
    else:  # completa
        top = (1080 - h - 110) / 2
        box(QRectF(0, 0, 1920, 1080), st["box"], alpha)
        write(QRectF(260, top, 1400, h + 20), body, font, st["text"], Qt.AlignHCenter | Qt.AlignTop)
        box(QRectF(910, top + h + 40, 100, 4), accent)
        write(QRectF(260, top + h + 68, 1400, 70), ref, _font("Segoe UI", 40, QFont.DemiBold), accent,
              Qt.AlignHCenter | Qt.AlignTop)
    p.end()
    return img
