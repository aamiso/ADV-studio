"""Lista de reproducción: orden y avance (la reproducción la hace un origen de medios de libobs)."""

from __future__ import annotations


class Playlist:
    def __init__(self) -> None:
        self.items: list[str] = []
        self.index = -1
        self.loop = False
        self.active = False

    def current(self) -> str | None:
        return self.items[self.index] if 0 <= self.index < len(self.items) else None

    def play(self, index: int) -> str | None:
        if not 0 <= index < len(self.items):
            return None
        self.index, self.active = index, True
        return self.items[index]

    def advance(self) -> str | None:
        """Pasa al siguiente. None = se acabó la lista (y se desactiva)."""
        nxt = self.index + 1
        if nxt >= len(self.items):
            if self.loop and self.items:
                nxt = 0
            else:
                self.active = False
                return None
        return self.play(nxt)

    def previous(self) -> str | None:
        return self.play(max(self.index - 1, 0)) if self.items else None

    def remove(self, i: int) -> None:
        if 0 <= i < len(self.items):
            del self.items[i]
            if i < self.index:
                self.index -= 1
            elif i == self.index:
                self.index, self.active = min(self.index, len(self.items)) - 1, False
