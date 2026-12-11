"""Detecta referencias bíblicas habladas ("Juan tres dieciséis") en el texto que devuelve el reconocedor de voz.

Solo da una referencia cuando hay un libro y después un capítulo y un versículo que existen en la Biblia
cargada. Un número suelto nunca cuenta. Siempre es una sugerencia: quien decide es el operador.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from core.bible import BOOKS, Passage, find_book, lookup, norm

_UNITS = {w: i for i, w in enumerate(
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete "
    "dieciocho diecinueve veinte veintiuno veintidos veintitres veinticuatro veinticinco veintiseis veintisiete "
    "veintiocho veintinueve".split())}
_UNITS.update({"un": 1, "una": 1, "veintiun": 21})
_TENS = {w: 10 * i for i, w in enumerate("x x veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()) if w != "x"}
_HUNDREDS = {"cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300, "trescientas": 300,
             "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500, "seiscientos": 600,
             "seiscientas": 600, "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800,
             "novecientos": 900, "novecientas": 900}

_FILL_CH = {"capitulo", "capitulos", "cap", "numero"}
_FILL_VS = {"versiculo", "versiculos", "verso", "versos", "vers", "vs", "punto", "puntos"}
_RANGE = {"al", "a", "hasta"}
_TRIGGER = {"busquemos", "busquen", "vamos", "abramos", "abran", "leamos", "lean", "vayamos", "dirijamos", "lee", "lea",
            "pasemos", "turn"}

_ORD = {"primera": 1, "primero": 1, "primer": 1, "segunda": 2, "segundo": 2, "tercera": 3, "tercero": 3,
        "1": 1, "2": 2, "3": 3, "i": 1, "ii": 2, "iii": 3}
_CONNECT = [(), ("de",), ("libro", "de"), ("carta", "de"), ("carta", "a"), ("carta", "a", "los"), ("epistola", "de"),
            ("epistola", "a", "los")]

# nombre hablado (sin acentos) -> libro. Los numerados se escriben sin el número.
_BASE = {
    "genesis": "Génesis", "exodo": "Éxodo", "levitico": "Levítico", "numeros": "Números", "deuteronomio": "Deuteronomio",
    "josue": "Josué", "jueces": "Jueces", "rut": "Rut", "ester": "Ester", "esdras": "Esdras", "nehemias": "Nehemías",
    "job": "Job", "salmos": "Salmos", "salmo": "Salmos", "proverbios": "Proverbios", "eclesiastes": "Eclesiastés",
    "cantares": "Cantares", "cantar de los cantares": "Cantares", "isaias": "Isaías", "jeremias": "Jeremías",
    "lamentaciones": "Lamentaciones", "ezequiel": "Ezequiel", "daniel": "Daniel", "oseas": "Oseas", "joel": "Joel",
    "amos": "Amós", "abdias": "Abdías", "jonas": "Jonás", "miqueas": "Miqueas", "nahum": "Nahúm", "habacuc": "Habacuc",
    "sofonias": "Sofonías", "hageo": "Hageo", "zacarias": "Zacarías", "malaquias": "Malaquías", "mateo": "Mateo",
    "marcos": "Marcos", "lucas": "Lucas", "juan": "Juan", "hechos": "Hechos", "hechos de los apostoles": "Hechos",
    "romanos": "Romanos", "galatas": "Gálatas", "efesios": "Efesios", "filipenses": "Filipenses",
    "colosenses": "Colosenses", "tito": "Tito", "filemon": "Filemón", "hebreos": "Hebreos", "santiago": "Santiago",
    "judas": "Judas", "apocalipsis": "Apocalipsis", "revelacion": "Apocalipsis", "revelaciones": "Apocalipsis",
}
_NUMBERED = {"samuel": "Samuel", "reyes": "Reyes", "cronicas": "Crónicas", "corintios": "Corintios",
             "tesalonicenses": "Tesalonicenses", "timoteo": "Timoteo", "pedro": "Pedro", "juan": "Juan"}


def _patterns() -> dict[tuple, str]:
    pats: dict[tuple, str] = {}
    for spoken, book in _BASE.items():
        pats[tuple(spoken.split())] = book
    for spoken, base in _NUMBERED.items():
        for word, n in _ORD.items():
            for conn in _CONNECT:
                pats[(word,) + conn + (spoken,)] = f"{n} {base}"
    return pats


_PATS = _patterns()
_MAXLEN = max(len(k) for k in _PATS)


def tokens(text: str) -> list[str]:
    return [norm(t) for t in re.findall(r"[\w']+", text.lower()) if norm(t)]


def parse_number(toks: list[str], i: int) -> tuple[int, int] | None:
    """Número (en palabras o cifras) que empieza en toks[i]. Devuelve (valor, índice siguiente)."""
    if i >= len(toks):
        return None
    t = toks[i]
    if t.isdigit():
        return int(t), i + 1
    total, j, got = 0, i, False
    if j < len(toks) and toks[j] in _HUNDREDS:
        total, j, got = _HUNDREDS[toks[j]], j + 1, True
    if j < len(toks) and _TENS.get(toks[j], 0) >= 30:
        ten, j, got = _TENS[toks[j]], j + 1, True
        if j + 1 < len(toks) and toks[j] == "y" and toks[j + 1] in _UNITS and 0 < _UNITS[toks[j + 1]] < 10:
            ten, j = ten + _UNITS[toks[j + 1]], j + 2
        total += ten
    elif j < len(toks) and toks[j] in _UNITS and not (toks[j] == "cero" and got):
        total, j, got = total + _UNITS[toks[j]], j + 1, True
        # "diez y seis", "veinte y tres" (forma antigua)
        if total in (10, 20) and j + 1 < len(toks) and toks[j] == "y" and toks[j + 1] in _UNITS and 0 < _UNITS[toks[j + 1]] < 10:
            total, j = total + _UNITS[toks[j + 1]], j + 2
    return (total, j) if got else None


@dataclass
class Candidate:
    ref: str
    confidence: float
    heard: str
    passage: Passage

    @property
    def percent(self) -> int:
        return round(self.confidence * 100)


def _skip(toks: list[str], i: int, words: set[str]) -> tuple[int, bool]:
    seen = False
    while i < len(toks) and (toks[i] in words or (toks[i] in ("de", "el", "del", "la") and i + 1 < len(toks))):
        seen = seen or toks[i] in words
        i += 1
    if i + 1 < len(toks) and toks[i] == "dos" and toks[i + 1] == "puntos":  # "capítulo tres dos puntos dieciséis"
        i += 2
    return i, seen


def find_references(bible: dict, text: str, asr_conf: float = 1.0) -> list[Candidate]:
    """Referencias que existen en `bible` dentro de `text`. `asr_conf` (0 a 1) es la confianza del reconocedor."""
    toks = tokens(text)
    found, i = [], 0
    while i < len(toks):
        hit = next(((L, _PATS[tuple(toks[i:i + L])]) for L in range(min(_MAXLEN, len(toks) - i), 0, -1)
                    if tuple(toks[i:i + L]) in _PATS), None)
        if hit is None:
            i += 1
            continue
        L, book = hit
        j, has_cap = _skip(toks, i + L, _FILL_CH)
        ch = parse_number(toks, j)
        if ch is None:
            i += L
            continue
        k, has_vs = _skip(toks, ch[1], _FILL_VS)
        vs = parse_number(toks, k)
        implicit = False
        if vs is None and k < len(toks) and toks[k] in _RANGE:  # "Génesis uno al doce": capítulo 1, versículos 1 al 12
            k2, _ = _skip(toks, k + 1, _FILL_VS)
            last = parse_number(toks, k2)
            if last is not None and last[0] > 1:
                vs, implicit = (1, k), True
                toks_range = last
        if vs is None:
            i += L
            continue
        end, v2 = vs[1], None
        r = end
        if implicit:
            v2, end = toks_range
        elif r < len(toks) and toks[r] in _RANGE:
            r, _ = _skip(toks, r + 1, _FILL_VS)
            rng = parse_number(toks, r)
            if rng is not None and rng[0] > vs[0]:
                v2, end = rng
        name = find_book(bible, book)
        ref = f"{name} {ch[0]}:{vs[0]}" + (f"-{v2}" if v2 else "") if name else ""
        p = lookup(bible, ref) if ref else None
        if p is not None and p.chapter == ch[0] and p.v1 == vs[0]:
            score = 0.55 + 0.15 * has_cap + 0.15 * has_vs
            score += 0.1 if book[0].isdigit() else 0
            score += 0.1 if any(t in _TRIGGER for t in toks[max(0, i - 4):i]) else 0
            score += 0.05 if v2 else 0
            score -= 0.15 if implicit else 0
            conf = min(1.0, score) * (0.5 + 0.5 * max(0.0, min(1.0, asr_conf)))
            found.append(Candidate(p.title, round(conf, 2), " ".join(toks[i:end]), p))
        i = max(end, i + L)
    return found


class Suggestions:
    """Lista corta de referencias pendientes. No repite una referencia que se acaba de sugerir o descartar."""

    def __init__(self, limit: int = 6, quiet_s: float = 90.0) -> None:
        self.items: list[Candidate] = []
        self.limit, self.quiet_s = limit, quiet_s
        self._seen: dict[str, float] = {}

    def add(self, cand: Candidate, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if now - self._seen.get(cand.ref, -1e9) < self.quiet_s:
            return False
        self._seen[cand.ref] = now
        self.items.insert(0, cand)
        del self.items[self.limit:]
        return True

    def discard(self, index: int) -> None:
        if 0 <= index < len(self.items):
            del self.items[index]

    def clear(self) -> None:
        self.items.clear()
