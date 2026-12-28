"""Curva de los faders de volumen: la posición (0 a 1) se reparte en dB, no en amplitud lineal.

Con amplitud lineal casi todo el cambio de volumen queda en el tercio de abajo y arriba apenas se nota el movimiento.
Aquí se usa la misma curva que los faders de las consolas (la de la X Air): arriba cada paso son unas décimas de dB y
abajo los pasos son más grandes. El tope sigue siendo 0 dB (volumen 1.0) y el fondo es silencio."""

from __future__ import annotations

import math

from core import xair

_F0, _F1 = 0.0625, 0.75  # tramo de la curva de la consola: de -60 dB a 0 dB


def pos_to_vol(p: float) -> float:
    """Posición del fader (0 a 1) a volumen lineal para el motor (0 a 1)."""
    p = max(0.0, min(1.0, p))
    if p <= 0.0:
        return 0.0
    return min(1.0, 10 ** (xair.fader_db(_F0 + p * (_F1 - _F0)) / 20))


def vol_to_pos(v: float) -> float:
    """Lo inverso: volumen lineal a posición del fader."""
    if v <= 0.001:
        return 0.0
    return max(0.0, min(1.0, (xair.db_to_fader(20 * math.log10(v)) - _F0) / (_F1 - _F0)))


def slider_to_vol(value: int) -> float:
    return pos_to_vol(value / 100.0)


def vol_to_slider(v: float) -> int:
    return round(vol_to_pos(v) * 100)


def db_text(v: float) -> str:
    return "-inf" if v <= 0.001 else f"{20 * math.log10(v):+.1f} dB"
