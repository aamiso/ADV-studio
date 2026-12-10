"""Biblia desde un archivo que pone el usuario (la app no trae ningún texto). Formatos: JSON o texto."""

from __future__ import annotations

import html
import json
import re
import zipfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)).lower())


@dataclass
class Passage:
    book: str
    chapter: int
    v1: int
    v2: int
    text: str

    @property
    def title(self) -> str:
        return f"{self.book} {self.chapter}:{self.v1}" + (f"-{self.v2}" if self.v2 != self.v1 else "")


_LINE = re.compile(r"^\s*(.+?)\s+(\d+):(\d+)[\s|\t]+(.+?)\s*$")
_REF = re.compile(r"^\s*(.+?)\s+(\d+)\s*[:.,]\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*$")


def _from_json(data) -> dict:
    out: dict = {}
    if isinstance(data, dict):
        for book, chs in data.items():
            if isinstance(chs, dict):
                out[book] = {int(c): {int(v): str(t) for v, t in vs.items()} for c, vs in chs.items()}
            elif isinstance(chs, list):
                out[book] = {c: {v: str(t) for v, t in enumerate(vs, 1)} for c, vs in enumerate(chs, 1)}
    elif isinstance(data, list):
        for b in data:
            name = b.get("name") or b.get("book") or b.get("abbrev")
            if name and isinstance(b.get("chapters"), list):
                out[str(name)] = {c: {v: str(t) for v, t in enumerate(vs, 1)} for c, vs in enumerate(b["chapters"], 1)}
    return out


def _from_aquifer_zip(path: str) -> dict:
    """Carga los 66 archivos JSON por libro del paquete BibleAquifer (Reina-Valera 1909)."""
    out: dict = {}
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ValueError("El archivo ZIP de la Biblia está dañado o no es válido.") from exc

    with archive:
        files = sorted(
            name for name in archive.namelist()
            if re.search(r"(?:^|/)\\d{2}\\.content\\.json$", name.replace("\\\\", "/"))
        )
        if len(files) != 66:
            raise ValueError(
                f"No parece ser el paquete completo de BibleAquifer: se encontraron "
                f"{len(files)} archivos de libros y se necesitan 66. Descarga Spanish-json.zip."
            )

        for filename in files:
            try:
                records = json.loads(archive.read(filename).decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"No se pudo leer el archivo bíblico {Path(filename).name}.") from exc
            if not isinstance(records, list):
                continue
            for item in records:
                if not isinstance(item, dict):
                    continue
                match = _REF.match(str(item.get("title", "")))
                raw_text = item.get("content")
                if match is None or not isinstance(raw_text, str):
                    continue
                book, chapter, verse = match[1].strip(), int(match[2]), int(match[3])
                # BibleAquifer entrega HTML sencillo; se elimina el número superíndice
                # porque la referencia ya se muestra por separado en ADV-studio.
                raw_text = re.sub(r"<sup[^>]*>.*?</sup>", " ", raw_text, flags=re.IGNORECASE | re.DOTALL)
                verse_text = html.unescape(re.sub(r"<[^>]+>", " ", raw_text))
                verse_text = re.sub(r"\\s+", " ", verse_text).strip()
                if verse_text:
                    out.setdefault(book, {}).setdefault(chapter, {})[verse] = verse_text

    if len(out) != 66:
        raise ValueError(
            f"El paquete se abrió, pero solo se reconocieron {len(out)} libros de 66. "
            "El contenido puede estar incompleto o tener un formato distinto."
        )
    return out


def load_bible(path: str) -> dict:
    """Carga JSON/TXT existente o el ZIP completo Spanish-json.zip de BibleAquifer."""
    if Path(path).suffix.lower() == ".zip":
        bible = _from_aquifer_zip(path)
        if bible:
            return bible
        raise ValueError("El ZIP no contiene versículos bíblicos reconocibles.")

    raw = Path(path).read_text(encoding="utf-8-sig")
    bible: dict = {}
    try:
        bible = _from_json(json.loads(raw))
    except ValueError:
        for line in raw.splitlines():
            m = _LINE.match(line)
            if m:
                bible.setdefault(m[1], {}).setdefault(int(m[2]), {})[int(m[3])] = m[4]
    if not bible:
        raise ValueError("No se reconoció el formato. Usa un JSON, TXT o el ZIP completo Spanish-json.zip de BibleAquifer.")
    return bible


def find_book(bible: dict, token: str) -> str | None:
    n = norm(token)
    if not n:
        return None
    for name in bible:
        if norm(name) == n:
            return name
    hits = [name for name in bible if norm(name).startswith(n)]
    return hits[0] if len(hits) == 1 else None


def lookup(bible: dict, ref: str) -> Passage | None:
    m = _REF.match(ref or "")
    if not m:
        return None
    book = find_book(bible, m[1])
    if book is None:
        return None
    c, v1 = int(m[2]), int(m[3])
    v2 = max(int(m[4]) if m[4] else v1, v1)
    verses = bible[book].get(c, {})
    got = [(v, verses[v]) for v in range(v1, v2 + 1) if v in verses]
    if not got:
        return None
    text = got[0][1] if len(got) == 1 else " ".join(f"{v} {t}" for v, t in got)
    return Passage(book, c, got[0][0], got[-1][0], text)


def neighbor(bible: dict, p: Passage, step: int) -> Passage | None:
    """Versículo siguiente (+1) o anterior (-1), pasando al otro capítulo si hace falta."""
    c, v = p.chapter, (p.v2 + 1 if step > 0 else p.v1 - 1)
    chs = bible[p.book]
    if v not in chs.get(c, {}):
        c += step
        if c not in chs:
            return None
        v = 1 if step > 0 else max(chs[c])
    return lookup(bible, f"{p.book} {c}:{v}")
