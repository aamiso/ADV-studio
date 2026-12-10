"""Subtítulos sincronizados desde un archivo .srt."""

from __future__ import annotations

import bisect
import re

_TIME = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def _secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0


def parse_srt(text: str) -> list[tuple[float, float, str]]:
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        for i, ln in enumerate(lines):
            m = _TIME.search(ln)
            if m:
                body = re.sub(r"<[^>]+>", "", "\n".join(lines[i + 1:])).strip()
                if body:
                    cues.append((_secs(*m.groups()[:4]), _secs(*m.groups()[4:]), body))
                break
    return sorted(cues)


def cue_at(cues: list, starts: list[float], t: float) -> str:
    """Texto que toca en el segundo t ('' si no hay ninguno)."""
    i = bisect.bisect_right(starts, t) - 1
    return cues[i][2] if i >= 0 and t < cues[i][1] else ""
