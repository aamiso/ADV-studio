"""Herramientas de producción: textos en overlay (Biblia, títulos, subtítulos) y lista de reproducción.

Cada texto es un input de texto de libobs asignado a un canal de overlay, así que usa las mismas
transiciones y se dibuja encima de Program, sin tocar las escenas.
"""

from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path

from core.playlist import Playlist
from core.subtitles import cue_at, parse_srt
from core.types import TOOL_INPUT_NAMES
from core.voice import wrap_lines

log = logging.getLogger("adv.engine")

PLAYLIST_NAME = "Lista de reproducción"
# nombre, canal de overlay (0 a 7), posición, tamaño %, transición, ms
TEXT_TOOLS = {
    "bible": (TOOL_INPUT_NAMES[0], 5, "b", 90, "fade", 300),
    "subs": (TOOL_INPUT_NAMES[1], 6, "b", 80, "cut", 0),
    "title": (TOOL_INPUT_NAMES[2], 7, "bl", 55, "fade", 400),
}
_STYLE = {
    "font": {"face": "Segoe UI", "size": 56, "style": "Bold", "flags": 1},
    "color": 0xFFFFFFFF, "bk_color": 0x000000, "bk_opacity": 65, "opacity": 100,
    "align": "center", "valign": "center",
    "extents": True, "extents_cx": 1600, "extents_cy": 260, "extents_wrap": True,
}


def abgr(hexcolor: str, default: int) -> int:
    """'#rrggbb' -> entero ABGR opaco que usa text_gdiplus. Si no se entiende, el valor por defecto."""
    try:
        h = hexcolor.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return 0xFF000000 | b << 16 | g << 8 | r
    except (ValueError, AttributeError, IndexError):
        return default


class ToolsMixin:
    def _init_tools(self) -> None:
        self.playlist = Playlist()
        self.bible: dict | None = None
        self.subs: list = []
        self._sub_starts: list = []
        self._sub_t0: float | None = None     # momento en que arrancó (None = detenido)
        self._sub_off = 0.0                   # segundos ya reproducidos antes de pausar
        self._sub_last: str | None = None
        self._verse = ""                      # último versículo mostrado, para cambiar de estilo en vivo
        self._verse_n = 0
        self.text_style: dict = {}            # {"subs": {"size":..,"face":..,"bk_opacity":..}} lo llena main desde la config
        self._style_sent: dict = {}
        self._pages: dict | None = None       # pasaje largo en pantalla: {"pages", "i", "next"}
        self.credits_speed = 0.7              # líneas por segundo que se leen en un pasaje largo

    # -- textos en overlay ------------------------------------------------------
    def _text_input(self, tool: str):
        name, ch, pos, size, key, ms = TEXT_TOOLS[tool]
        inp = next((i for i in self.inputs if i.name == name and i.type_key == "text"), None)
        if inp is None:
            inp = self.add_input("text", name, dict(_STYLE, text=""))
            st = self.text_style.get(tool) or {}
            self.set_overlay_options(ch, pos=st.get("pos", pos), size=st.get("size_pct", size), key=key, ms=ms,
                                     **({"x": st["x"], "y": st["y"]} if "x" in st and "y" in st else {}))
        if self.overlay_input(ch) is not inp:
            self.set_overlay(ch, inp)
            if tool == "title":
                self.sync_plate()
        return inp

    def show_text(self, tool: str, text: str) -> None:
        """Pone el texto y lo muestra. Texto vacío = lo oculta."""
        ch = TEXT_TOOLS[tool][1]
        if not text.strip():
            self.hide_text(tool)
            return
        if tool == "bible":
            self._verse = text
            self._show_card(ch, text)
            return
        inp = self._text_input(tool)
        inp.source.update({"text": text, **self._style_settings(tool)})
        if not self.overlay_on(ch):
            self.toggle_overlay(ch)

    # -- versículo como imagen (verse_card) --------------------------------------
    def verse_look(self) -> str:
        import verse_card

        look = (self.text_style.get("bible") or {}).get("look")
        return look if look in verse_card.LOOKS else verse_card.DEFAULT

    def set_verse_look(self, look: str) -> None:
        self.text_style.setdefault("bible", {})["look"] = look
        if self._verse and self.text_visible("bible"):
            self.show_text("bible", self._verse)

    def _verse_style(self, look: str) -> dict | None:
        return ((self.text_style.get("bible") or {}).get("looks") or {}).get(look)

    def _show_card(self, ch: int, text: str) -> None:
        import verse_card

        look = self.verse_look()
        pages = verse_card.paginate(text, look, self._verse_style(look))
        self._pages = {"pages": pages, "i": 0, "next": time.monotonic() + self._page_time(pages[0])} \
            if len(pages) > 1 else None
        self._put_card(ch, pages[0])
        if not self.overlay_on(ch):
            self.toggle_overlay(ch)

    def _page_time(self, page: str) -> float:
        return 2.5 + len(wrap_lines(page.rpartition("\n")[0], 44)) / max(0.1, self.credits_speed)

    def _put_card(self, ch: int, text: str) -> None:
        import verse_card

        look = self.verse_look()
        img = verse_card.render(text, look, self.W, self.H, self._verse_style(look))
        self._verse_n ^= 1  # dos archivos alternos: con la misma ruta libobs no vuelve a leer la imagen
        path = Path(tempfile.gettempdir()) / f"adv-versiculo-{self._verse_n}.png"
        if img is None or not img.save(str(path)):
            raise RuntimeError(f"No se pudo crear la imagen del versículo en {path}")
        name = TOOL_INPUT_NAMES[5]
        inp = next((i for i in self.inputs if i.name == name and i.type_key == "image"), None)
        if inp is None:
            inp = self.add_input("image", name, {"file": str(path)})
        else:
            inp.source.update({"file": str(path)})
        _n, _c, _pos, _size, key, ms = TEXT_TOOLS["bible"]
        self.set_overlay_options(ch, pos="full", key=key, ms=ms)
        if self.overlay_input(ch) is not inp:
            self.set_overlay(ch, inp)

    def poll_credits(self) -> None:
        """Pasar de página un pasaje largo (se queda en la última). Llamar varias veces por segundo."""
        st, ch = self._pages, TEXT_TOOLS["bible"][1]
        if not st or not self.overlay_on(ch) or st["i"] + 1 >= len(st["pages"]) or time.monotonic() < st["next"]:
            return
        st["i"] += 1
        st["next"] = time.monotonic() + self._page_time(st["pages"][st["i"]])
        self._put_card(ch, st["pages"][st["i"]])

    def _style_settings(self, tool: str) -> dict:
        """Ajustes de tipografía y fondo, solo cuando cambiaron desde la última vez."""
        st = self.text_style.get(tool) or {}
        if not st or self._style_sent.get(tool) == st:
            return {}
        self._style_sent[tool] = dict(st)
        out = {}
        if "size" in st or "face" in st:
            out["font"] = dict(_STYLE["font"], **({"size": int(st["size"])} if "size" in st else {}),
                               **({"face": st["face"]} if st.get("face") else {}))
        if "bk_opacity" in st:
            out["bk_opacity"] = int(st["bk_opacity"])
        if st.get("color"):
            out["color"] = abgr(st["color"], _STYLE["color"])
        if st.get("bk_color"):
            out["bk_color"] = abgr(st["bk_color"], _STYLE["bk_color"]) & 0xFFFFFF
        return out

    def apply_text_style(self, tool: str) -> None:
        """Aplica ya la tipografía, la posición y el fondo guardados en text_style (para que se vea al cambiar)."""
        if tool == "bible":  # es una imagen: se vuelve a dibujar solo si está al aire
            if self._verse and self.text_visible(tool):
                self.show_text(tool, self._verse)
            return
        name, ch, pos, size, key, ms = TEXT_TOOLS[tool]
        st = self.text_style.get(tool) or {}
        inp = self._text_input(tool)
        self.set_overlay_options(ch, pos=st.get("pos", pos), size=st.get("size_pct", size),
                                 **({"x": st["x"], "y": st["y"]} if "x" in st and "y" in st else {}))
        self._style_sent.pop(tool, None)
        up = self._style_settings(tool)
        if up:
            inp.source.update(up)
        if tool == "title":
            self.sync_plate()

    def sync_plate(self) -> None:
        """Fondo del título (PNG, GIF o video): un item debajo del texto dentro del overlay del título."""
        ch = TEXT_TOOLS["title"][1]
        ov = self.overlays[ch]
        if not ov:
            return
        path = (self.text_style.get("title") or {}).get("plate", "")
        if not path:
            if ov.get("plate"):
                self._drop_plate(ov)
            return
        if ov.get("plate") and ov.get("plate_path") == path:
            return
        if ov.get("plate"):
            self._drop_plate(ov)
        name = TOOL_INPUT_NAMES[4]
        vid = path.lower().endswith((".mp4", ".mov", ".webm", ".mkv", ".avi", ".gif", ".m4v"))
        want = "video" if vid else "image"
        inp = next((i for i in self.inputs if i.name == name), None)
        if inp is not None and inp.type_key != want:
            self.remove_input(inp)
            inp = None
        settings = ({"local_file": path, "is_local_file": True, "looping": True} if vid else {"file": path})
        if inp is None:
            inp = self.add_input(want, name, settings)
        else:
            inp.source.update(settings)
        item = ov["scene"].add(inp.source)
        item.order_position = 0
        ov.update(plate=item, plate_inp=inp, plate_path=path, placed=None)
        self._overlay_place(ch, ov)

    def _drop_plate(self, ov: dict) -> None:
        try:
            ov["plate"].remove()
        except Exception:
            log.exception("Error quitando el fondo del título")
        inp = ov.get("plate_inp")
        ov.update(plate=None, plate_inp=None, plate_path=None, placed=None)
        if inp is not None and inp in self.inputs:
            try:
                self.remove_input(inp)
            except Exception:
                log.exception("Error liberando el fondo del título")

    def preview_text(self, text: str) -> None:
        """Pone un texto como pantalla completa en Preview (no toca Program). Para pasarlo a Program: Corte o Efecto."""
        name = TOOL_INPUT_NAMES[3]
        inp = next((i for i in self.inputs if i.name == name and i.type_key == "text"), None)
        if inp is not None and inp is self.program:
            raise RuntimeError("El texto de voz ya está en vivo. Cambia Program antes de enviar otro a Preview.")
        if inp is None:
            inp = self.add_input("text", name, dict(_STYLE, text=text, extents_cx=1600, extents_cy=700))
        else:
            inp.source.update({"text": text})
        self.set_preview(inp)

    def hide_text(self, tool: str) -> None:
        ch = TEXT_TOOLS[tool][1]
        if self.overlay_on(ch):
            self.toggle_overlay(ch)

    def text_visible(self, tool: str) -> bool:
        return self.overlay_on(TEXT_TOOLS[tool][1])

    # -- subtítulos sincronizados ----------------------------------------------
    def subs_load(self, path: str) -> int:
        raw = Path(path).read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        self.subs = parse_srt(text)
        if not self.subs:
            raise ValueError("El archivo no tiene subtítulos en formato .srt.")
        self._sub_starts = [c[0] for c in self.subs]
        self.subs_stop()
        return len(self.subs)

    def subs_running(self) -> bool:
        return self._sub_t0 is not None

    def subs_clock(self) -> float:
        return self._sub_off + (time.monotonic() - self._sub_t0 if self._sub_t0 is not None else 0.0)

    def subs_start(self) -> None:
        if self.subs and self._sub_t0 is None:
            self._sub_t0 = time.monotonic()

    def subs_pause(self) -> None:
        if self._sub_t0 is not None:
            self._sub_off = self.subs_clock()
            self._sub_t0 = None

    def subs_stop(self) -> None:
        self._sub_t0, self._sub_off, self._sub_last = None, 0.0, None
        self.hide_text("subs")

    def poll_subs(self) -> None:
        if self._sub_t0 is None:
            return
        line = cue_at(self.subs, self._sub_starts, self.subs_clock())
        if line != self._sub_last:
            self._sub_last = line
            self.show_text("subs", line)

    # -- lista de reproducción ---------------------------------------------------
    def playlist_input(self):
        """El input de video que reproduce la lista (se crea la primera vez). Devuelve (input, recién_creado)."""
        inp = next((i for i in self.inputs if i.name == PLAYLIST_NAME and i.type_key == "video"), None)
        if inp is not None:
            return inp, False
        return self.add_input("video", PLAYLIST_NAME, {"is_local_file": True, "looping": False,
                                                          "restart_on_activate": False, "close_when_inactive": False}), True

    def playlist_play(self, index: int) -> bool:
        path = self.playlist.play(index)
        return self._playlist_open(path)

    def playlist_next(self) -> bool:
        return self._playlist_open(self.playlist.advance())

    def playlist_prev(self) -> bool:
        return self._playlist_open(self.playlist.previous())

    def _playlist_open(self, path: str | None) -> bool:
        if path is None:
            return False
        inp, _ = self.playlist_input()
        inp.source.update({"is_local_file": True, "local_file": path, "looping": False})
        inp.source.media_restart()
        self._pl_armed = False  # el estado "terminado" del archivo anterior no cuenta
        return True

    def poll_playlist(self) -> None:
        """Cuando termina un archivo (estado 6) pasa al siguiente."""
        if not self.playlist.active:
            return
        inp = next((i for i in self.inputs if i.name == PLAYLIST_NAME), None)
        if inp is None:
            return
        state = inp.source.media_state
        if state != 6:
            self._pl_armed = True
        elif getattr(self, "_pl_armed", False):
            self.playlist_next()
