"""Transcripción en vivo: junta los resultados parciales y finales del reconocedor, sin repetir frases."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.bible import norm


@dataclass
class Segment:
    start: float
    end: float
    text: str


def _fmt(t: float) -> str:
    ms = round(max(t, 0.0) * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def format_srt(segments: list[Segment]) -> str:
    return "".join(f"{i}\n{_fmt(s.start)} --> {_fmt(max(s.end, s.start + 0.5))}\n{s.text}\n\n" for i, s in enumerate(segments, 1))


def split_words(words: list[dict], max_s: float = 6.0, max_chars: int = 84) -> list[Segment]:
    """Parte una frase larga en subtítulos cortos usando el tiempo de cada palabra ({word,start,end})."""
    out, cur = [], []
    for w in words:
        cur.append(w)
        text = " ".join(x["word"] for x in cur)
        if w["end"] - cur[0]["start"] >= max_s or len(text) >= max_chars:
            out.append(Segment(cur[0]["start"], w["end"], text))
            cur = []
    if cur:
        out.append(Segment(cur[0]["start"], cur[-1]["end"], " ".join(x["word"] for x in cur)))
    return out


@dataclass
class Transcript:
    segments: list[Segment] = field(default_factory=list)
    partial: str = ""

    def set_partial(self, text: str) -> bool:
        text = text.strip()
        changed = text != self.partial
        self.partial = text
        return changed

    def add_final(self, text: str, start: float = 0.0, end: float = 0.0, words: list[dict] | None = None) -> bool:
        """Agrega una frase terminada. Devuelve False si ya estaba (el reconocedor a veces la repite)."""
        text = re.sub(r"\s+", " ", text).strip()
        self.partial = ""
        if not text or self._dup(text):
            return False
        if words:
            self.segments.extend(split_words(words))
        else:
            self.segments.append(Segment(start, max(end, start), text))
        return True

    def _dup(self, text: str) -> bool:
        n = norm(text)
        return any(n == norm(s.text) or (len(n) > 12 and n in norm(s.text)) for s in self.segments[-2:])

    def text(self) -> str:
        return "\n".join(s.text for s in self.segments) + (("\n" + self.partial) if self.partial else "")

    def clear(self) -> None:
        self.segments.clear()
        self.partial = ""

    def srt(self) -> str:
        return format_srt(self.segments)
