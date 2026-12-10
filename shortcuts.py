"""Atajos de teclado: acciones, teclas por defecto y las que cambia el usuario."""

from __future__ import annotations

ACTIONS = [
    ("cut", "Corte", "Return"),
    ("effect", "Transición", "Space"),
    *[(f"overlay{n}", f"Overlay {n}", f"Ctrl+{n}") for n in range(1, 9)],
    ("record", "Grabar / detener", "Ctrl+R"),
    ("stream", "Transmitir / detener", ""),
    ("multiview", "Abrir Multiview", "Ctrl+M"),
    ("title", "Mostrar / ocultar título", "Ctrl+L"),
    ("bible", "Mostrar / ocultar Biblia", "Ctrl+B"),
    ("subs", "Iniciar / detener subtítulos", "Ctrl+U"),
    ("playlist_next", "Lista: siguiente", "Ctrl+Right"),
]
DEFAULTS = {k: key for k, _, key in ACTIONS}


def merged(overrides: dict | None) -> dict[str, str]:
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k in out and isinstance(v, str):
            out[k] = v
    return out


def conflicts(mapping: dict[str, str]) -> list[tuple[str, str]]:
    """Pares de acciones que usan la misma tecla."""
    seen: dict[str, str] = {}
    dup = []
    for k, key in mapping.items():
        if not key:
            continue
        if key in seen:
            dup.append((seen[key], k))
        seen[key] = k
    return dup
