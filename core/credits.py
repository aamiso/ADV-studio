"""Cálculo del desplazamiento tipo "créditos finales" para pasajes largos. Solo matemáticas: no usa libobs."""

from __future__ import annotations

import math
from dataclasses import dataclass

from core.voice import wrap_lines

MAX_STATIC_LINES = 3   # hasta aquí el texto cabe quieto en el cuadro normal
HOLD_S = 2.5           # tiempo quieto al empezar, para que se lea el título
CHARS = 44             # caracteres por línea (con la letra de 56 px y 1600 px de ancho, con margen)


@dataclass
class Plan:
    lines: list[str]
    text_h: int          # alto del texto en píxeles de la fuente
    win_h: int           # alto de lo que se ve a la vez
    line_h: float
    speed: float         # píxeles por segundo
    scrolls: bool

    @property
    def distance(self) -> float:
        return max(0.0, self.text_h - self.win_h)


def make_plan(text: str, size: int = 56, win_h: int = 600, lines_per_s: float = 0.7) -> Plan:
    """El título (última línea del texto, tal como lo arma Passage.overlay_text) pasa al principio."""
    body, _, title = text.rpartition("\n")
    lines = ([title] if title and body else []) + wrap_lines(body or text, CHARS)
    line_h = size * 1.3
    text_h = math.ceil(len(lines) * line_h * 1.08) + 24
    return Plan(lines, text_h, win_h, line_h, line_h * max(0.1, lines_per_s), text_h > win_h)


def offset(plan: Plan, elapsed: float) -> float:
    """Cuánto se ha desplazado el texto (px) a los `elapsed` segundos. Se detiene al llegar al final."""
    if not plan.scrolls:
        return 0.0
    return min(plan.distance, max(0.0, (elapsed - HOLD_S) * plan.speed))


def wants_credits(text: str) -> bool:
    return len(wrap_lines(text.replace("\n", " "), CHARS)) > MAX_STATIC_LINES
