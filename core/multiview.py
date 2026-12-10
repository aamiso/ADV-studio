"""Qué se muestra en el Multiview (sin Qt, para poder probarlo)."""

from __future__ import annotations

COUNTS = (2, 4, 6, 8, 10, 12)
_SHAPES = {2: (1, 2), 4: (2, 2), 6: (2, 3), 8: (2, 4), 10: (2, 5), 12: (3, 4)}  # (filas, columnas)


def grid_shape(n: int) -> tuple[int, int]:
    return _SHAPES.get(n, (2, 2))


def plan_cells(n: int, scenes: list, inputs: list) -> list[tuple[str, object]]:
    """Primero Program y Preview, luego las escenas y después los inputs de video que quepan."""
    cells = [("program", None), ("preview", None)]
    cells += [("scene", s) for s in scenes]
    cells += [("input", i) for i in inputs if i.is_video and not getattr(i, "tool", False)]
    return cells[:n]


def signature(cells) -> tuple:
    return tuple((kind, id(obj)) for kind, obj in cells)
