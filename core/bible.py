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
    def overlay_text(self) -> str:
        return f"{self.text}\n{self.title}"

    @property
    def title(self) -> str:
        return f"{self.book} {self.chapter}:{self.v1}" + (f"-{self.v2}" if self.v2 != self.v1 else "")


_LINE = re.compile(r"^\s*(.+?)\s+(\d+):(\d+)[\s|\t]+(.+?)\s*$")
_REF = re.compile(r"^\s*(.+?)\s+(\d+)\s*[:.,]\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*$")


# Los 66 libros en orden canónico. Sirven para ponerle nombre a un archivo que solo trae números o siglas.
BOOKS = ["Génesis", "Éxodo", "Levítico", "Números", "Deuteronomio", "Josué", "Jueces", "Rut", "1 Samuel", "2 Samuel",
         "1 Reyes", "2 Reyes", "1 Crónicas", "2 Crónicas", "Esdras", "Nehemías", "Ester", "Job", "Salmos", "Proverbios",
         "Eclesiastés", "Cantares", "Isaías", "Jeremías", "Lamentaciones", "Ezequiel", "Daniel", "Oseas", "Joel", "Amós",
         "Abdías", "Jonás", "Miqueas", "Nahúm", "Habacuc", "Sofonías", "Hageo", "Zacarías", "Malaquías", "Mateo", "Marcos",
         "Lucas", "Juan", "Hechos", "Romanos", "1 Corintios", "2 Corintios", "Gálatas", "Efesios", "Filipenses", "Colosenses",
         "1 Tesalonicenses", "2 Tesalonicenses", "1 Timoteo", "2 Timoteo", "Tito", "Filemón", "Hebreos", "Santiago",
         "1 Pedro", "2 Pedro", "1 Juan", "2 Juan", "3 Juan", "Judas", "Apocalipsis"]
# Otras formas de escribir un libro (ya sin acentos ni espacios, como las deja norm)
ALIASES = {"salmo": "Salmos", "cantaresdesalomon": "Cantares", "cantardeloscantares": "Cantares", "cantares": "Cantares",
           "revelacion": "Apocalipsis", "hechosdelosapostoles": "Hechos", "eclesiastes": "Eclesiastés",
           "isaias": "Isaías"}


def _chapters(x) -> dict:
    """Capítulos como lista de listas, lista de textos o dict. Devuelve {cap: {vers: texto}}."""
    items = x.items() if isinstance(x, dict) else enumerate(x, 1)
    out = {}
    for c, vs in items:
        vitems = vs.items() if isinstance(vs, dict) else enumerate(vs, 1)
        out[int(c)] = {int(v): str(t).strip() for v, t in vitems}
    return out


def _book_name(b: dict, pos: int, total: int) -> str | None:
    for k in ("name", "book", "nombre", "libro", "title"):
        if isinstance(b.get(k), str) and b[k].strip():
            n = b[k].strip()
            if find_book({x: 0 for x in BOOKS}, n):  # nombre en español conocido: se respeta tal cual
                return n
            break
    return BOOKS[pos] if total == 66 else (b.get("name") or b.get("book") or b.get("abbrev"))


def _from_json(data) -> dict:
    out: dict = {}
    if isinstance(data, dict) and isinstance(data.get("resultset"), dict):  # scrollmapper: filas [id, libro, cap, vers, texto]
        data = [{"book": r["field"][1], "chapter": r["field"][2], "verse": r["field"][3], "text": r["field"][4]}
                for r in data["resultset"].get("row", [])]
    if isinstance(data, dict) and isinstance(data.get("books"), (list, dict)):
        data = data["books"]
    if isinstance(data, dict):
        for pos, (book, chs) in enumerate(data.items()):
            if isinstance(chs, (dict, list)):
                name = BOOKS[pos] if book.isdigit() and len(data) == 66 else book
                out[name] = _chapters(chs)
    elif isinstance(data, list) and data and "verse" in data[0] and "text" in data[0]:  # un renglón por versículo
        for r in data:
            b = r.get("book") or r.get("book_name") or r.get("name")
            if isinstance(b, int) or str(b).isdigit():
                b = BOOKS[int(b) - 1]
            out.setdefault(str(b), {}).setdefault(int(r["chapter"]), {})[int(r["verse"])] = str(r["text"]).strip()
    elif isinstance(data, list):
        for pos, b in enumerate(data):
            chs = b.get("chapters") if isinstance(b, dict) else None
            name = _book_name(b, pos, len(data)) if isinstance(b, dict) else None
            if name and isinstance(chs, (list, dict)):
                out[str(name)] = _chapters(chs)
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
            if re.search(r"(?:^|/)\d{2}\.content\.json$", name.replace("\\", "/"))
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
                verse_text = re.sub(r"\s+", " ", verse_text).strip()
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
    m = re.match(r"^\s*(i{1,3})\.?\s+(\S.*)$", token, re.I)  # "II Reyes" = "2 Reyes"
    if m:
        n = str(len(m[1])) + norm(m[2])
    if ALIASES.get(n) in bible:
        n = norm(ALIASES[n])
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


def chapter_jump(bible: dict, p: Passage, step: int) -> Passage | None:
    """Versículo 1 del capítulo siguiente (+1) o anterior (-1), pasando al otro libro si hace falta."""
    names = list(bible)
    book, c = p.book, p.chapter + step
    if c not in bible[book]:
        i = names.index(book) + step
        if not 0 <= i < len(names):
            return None
        book = names[i]
        c = min(bible[book]) if step > 0 else max(bible[book])
    return lookup(bible, f"{book} {c}:{min(bible[book][c])}")
