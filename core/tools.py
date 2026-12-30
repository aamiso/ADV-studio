"""Herramientas de producción: textos en overlay (Biblia, títulos, subtítulos) y lista de reproducción.

Cada texto es un input de texto de libobs asignado a un canal de overlay, así que usa las mismas
transiciones y se dibuja encima de Program, sin tocar las escenas.
"""

from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path

from core import credits
from core.playlist import Playlist
from core.subtitles import cue_at, parse_srt
from core.types import TOOL_INPUT_NAMES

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


_STYLE_BOX = {"extents_cx": 1600, "extents_cy": 260, "valign": "center"}  # cuadro normal, tras unos créditos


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
        self._verse_card = False               # el canal de la Biblia quedó a pantalla completa (imagen)
        self.text_style: dict = {}            # {"subs": {"size":..,"face":..,"bk_opacity":..}} lo llena main desde la config
        self._style_sent: dict = {}
        self._credits_used: set[int] = set()  # canales cuya fuente de texto quedó con el cuadro grande
        self._credits: dict[int, dict] = {}   # canal -> {"plan", "t0", "off"}: pasajes largos que bajan solos
        self.credits_speed = 0.7              # líneas por segundo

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
            if self._show_card(ch, text):
                return
        inp = self._text_input(tool)
        if tool == "bible" and self._verse_card:  # volver de la imagen: recuperar posición y tamaño del texto
            self._verse_card = False
            self.apply_text_style(tool)
        if tool == "bible" and credits.wants_credits(text):
            self._show_credits(ch, inp, text)
            return
        self._end_credits(ch)
        inp.source.update({"text": text, **self._style_settings(tool), **(_STYLE_BOX if ch in self._credits_used else {})})
        self._credits_used.discard(ch)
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

    def _show_card(self, ch: int, text: str) -> bool:
        """False = usar la caja de texto: estilo clásico o pasaje tan largo que necesita desplazarse."""
        look = self.verse_look()
        if look == "clasico":
            return False
        import verse_card

        img = verse_card.render(text, look, self.W, self.H)
        if img is None:
            return False
        self._verse_n ^= 1  # dos archivos alternos: con la misma ruta libobs no vuelve a leer la imagen
        path = Path(tempfile.gettempdir()) / f"adv-versiculo-{self._verse_n}.png"
        if not img.save(str(path)):
            log.error("No se pudo guardar la imagen del versículo en %s", path)
            return False
        self._end_credits(ch)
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
        self._verse_card = True
        if not self.overlay_on(ch):
            self.toggle_overlay(ch)
        return True

    # -- pasajes largos: bajan solos como créditos ----------------------------------------
    def _show_credits(self, ch: int, inp, text: str) -> None:
        win_h = int(self.H * 0.42 / (self.W * 0.9 / 1600.0))  # la ventana ocupa ~42 % de la pantalla
        plan = credits.make_plan(text, win_h=win_h, lines_per_s=self.credits_speed)
        self._credits[ch] = {"plan": plan, "t0": time.monotonic(), "off": -1.0}
        self._credits_used.add(ch)
        inp.source.update({"text": "\n".join(plan.lines), "extents_cx": 1600, "extents_cy": plan.text_h,
                           "valign": "top", "align": "center", **self._style_settings("bible")})
        self._credits_place(ch, 0.0)
        if not self.overlay_on(ch):
            self.toggle_overlay(ch)

    def _end_credits(self, ch: int) -> None:
        if self._credits.pop(ch, None) is not None:
            self._credits_reset(ch)

    def poll_credits(self) -> None:
        """Mover el texto un poco: llamar unas 25 veces por segundo (sale casi gratis si no hay nada)."""
        for ch, st in self._credits.items():
            if not self.overlay_on(ch):
                continue
            off = round(credits.offset(st["plan"], time.monotonic() - st["t0"]))
            if off != st["off"]:
                st["off"] = off
                self._credits_place(ch, off)

    def _credits_geometry(self, plan) -> tuple[float, float, float, float]:
        """(escala, centro x, centro y, alto visible en px de pantalla) de la ventana de créditos."""
        s = self.W * 0.9 / 1600.0
        win = plan.win_h * s
        return s, self.W / 2.0, self.H - self.W * 0.03 - win / 2.0, win

    def _credits_place(self, ch: int, off: float) -> None:
        st = self._credits[ch]
        plan, item = st["plan"], self.overlays[ch]["item"]
        s, cx, cy, _ = self._credits_geometry(plan)
        self._place(item, {"mode": "free", "x": cx, "y": cy, "sx": s, "sy": s})
        item.crop = (0, int(off), 0, int(max(0, plan.text_h - off - plan.win_h)))

    def _credits_reset(self, ch: int) -> None:
        ov = self.overlays[ch]
        if ov:
            ov["item"].crop = (0, 0, 0, 0)
            ov["placed"] = None  # poll_overlays lo vuelve a acomodar con el tamaño normal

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
        name, ch, pos, size, key, ms = TEXT_TOOLS[tool]
        st = self.text_style.get(tool) or {}
        if tool == "bible" and self._verse_card:
            return  # hay una imagen al aire: estos ajustes son del estilo Clásico y no deben taparla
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
