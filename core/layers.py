"""Overlays: 8 canales globales que se dibujan encima de lo que está en Program.

No son las capas internas de una escena. Cada canal es una escena privada de libobs con una sola fuente,
conectada a un canal de salida (40 a 47) a través de su propia transición (fundido, corte...).
La posición y la transición de cada canal se guardan aparte de las escenas.
"""

from __future__ import annotations

import logging

from core.types import N_OVERLAYS, OVERLAY_CHANNEL0, TRANSITION_BY_KEY

log = logging.getLogger("adv.engine")

OVERLAY_POSITIONS = [
    ("full", "Pantalla completa"), ("center", "Centro"),
    ("tl", "Arriba izquierda"), ("t", "Arriba centro"), ("tr", "Arriba derecha"),
    ("l", "Izquierda"), ("r", "Derecha"),
    ("bl", "Abajo izquierda"), ("b", "Abajo centro"), ("br", "Abajo derecha"),
    ("custom", "Personalizada"),  # x, y = centro como fracción de la pantalla (0 a 1)
]
DEFAULT_OVERLAY = {"pos": "full", "size": 40, "key": "fade", "ms": 500}


def clean_overlay_settings(data) -> list[dict]:
    """Ajustes guardados -> lista de N_OVERLAYS diccionarios válidos."""
    keys = {k for k, _ in OVERLAY_POSITIONS}
    out = []
    for n in range(N_OVERLAYS):
        d = data[n] if isinstance(data, list) and n < len(data) and isinstance(data[n], dict) else {}
        s = dict(DEFAULT_OVERLAY)
        if d.get("pos") in keys:
            s["pos"] = d["pos"]
        if s["pos"] == "custom" or "x" in d:
            try:
                s["x"] = max(0.0, min(1.0, float(d.get("x", 0.5))))
                s["y"] = max(0.0, min(1.0, float(d.get("y", 0.85))))
            except (TypeError, ValueError):
                s["x"], s["y"] = 0.5, 0.85
        if d.get("key") in TRANSITION_BY_KEY:
            s["key"] = d["key"]
        try:
            s["size"] = max(5, min(100, int(d.get("size", s["size"]))))
            s["ms"] = max(0, min(5000, int(d.get("ms", s["ms"]))))
        except (TypeError, ValueError):
            pass
        out.append(s)
    return out


def overlay_rect(pos: str, size_pct: float, W: int, H: int, sw: int, sh: int, x: float = 0.5, y: float = 0.85):
    """(cx, cy, w, h) en píxeles del lienzo. None = pantalla completa (o fuente sin tamaño todavía)."""
    if pos == "full" or sw <= 0 or sh <= 0:
        return None
    w = W * size_pct / 100.0
    h = w * sh / sw
    if h > H:
        h, w = float(H), H * sw / sh
    if pos == "custom":
        return x * W, y * H, w, h
    m = W * 0.03
    cx = W / 2.0 if pos in ("center", "t", "b") else (m + w / 2 if pos in ("l", "tl", "bl") else W - m - w / 2)
    cy = H / 2.0 if pos in ("center", "l", "r") else (m + h / 2 if pos in ("t", "tl", "tr") else H - m - h / 2)
    return cx, cy, w, h


class LayersMixin:
    def _channel(self, n: int) -> int:
        return OVERLAY_CHANNEL0 + n

    def overlay_input(self, n: int):
        ov = self.overlays[n]
        return ov["inp"] if ov else None

    def overlay_on(self, n: int) -> bool:
        ov = self.overlays[n]
        return bool(ov and ov["on"])

    # -- piezas de libobs ------------------------------------------------------
    def _blank_src(self):
        """Escena vacía: es el 'destino' de un overlay que se oculta con fundido."""
        from pylibobs import Scene

        if getattr(self, "_blank", None) is None:
            self._blank = Scene.create_private("overlay vacio")
            self._blank_source = self._blank.as_source()
        return self._blank_source

    def release_blank(self) -> None:
        if getattr(self, "_blank", None) is not None:
            try:
                self._blank.release()
            except Exception:
                pass
            self._blank = None

    def _new_transition(self, ov: dict, n: int) -> None:
        """Crea (o cambia) la transición del canal y la deja mostrando lo que toca."""
        from pylibobs import Transition
        from pylibobs._ffi import get_lib

        key = self.overlay_settings[n]["key"]
        if key not in TRANSITION_BY_KEY or not self._transition_ok(key):
            key = "cut"
        if ov.get("t") is not None and ov.get("tkey") == key:
            return
        t = Transition.create(TRANSITION_BY_KEY[key][1], f"overlay {n + 1} {key}")
        t.set_size(self.W, self.H)
        t.set_source(ov["scene_src"] if ov["on"] else self._blank_src())
        get_lib().obs_set_output_source(self._channel(n), t._ptr)
        old, ov["t"], ov["tkey"] = ov.get("t"), t, key
        if old is not None:
            try:
                old.release()
            except Exception:
                pass

    def _go(self, n: int, ov: dict, show: bool) -> None:
        t = ov["t"]
        dst = ov["scene_src"] if show else self._blank_src()
        ms = 0 if ov["tkey"] == "cut" else self.overlay_settings[n]["ms"]
        if not t.start(dst, ms):  # ya había una transición en curso: se cambia sin efecto
            t.set_source(dst)

    def _overlay_place(self, n: int, ov: dict) -> None:
        if n in self._credits:  # pasaje largo con desplazamiento: su posición la lleva poll_credits
            self._credits_place(n, max(0.0, self._credits[n]["off"]))
            return
        s = self.overlay_settings[n]
        size = self._src_size(ov["inp"])
        ov["placed"] = self._pkey(n, ov)
        psz = self._plate_size(ov)
        xy = (s.get("x", 0.5), s.get("y", 0.85))
        if psz and size[0] > 0:  # título con fondo: el fondo manda en posición y ancho, el texto va centrado encima
            r = overlay_rect(s["pos"], s["size"], self.W, self.H, *psz, *xy)
            if r is None:
                self._place(ov["plate"], {"pct": 100, "x": 0, "y": 0})
                self._place(ov["item"], {"pct": 100, "x": 0, "y": 0})
            else:
                cx, cy, w, h = r
                self._place(ov["plate"], {"mode": "free", "x": cx, "y": cy, "sx": w / psz[0], "sy": h / psz[1]})
                k = w / size[0]
                self._place(ov["item"], {"mode": "free", "x": cx, "y": cy, "sx": k, "sy": k})
            return
        r = overlay_rect(s["pos"], s["size"], self.W, self.H, *size, *xy)
        if r is None:
            self._place(ov["item"], {"pct": 100, "x": 0, "y": 0})
        else:
            cx, cy, w, h = r
            self._place(ov["item"], {"mode": "free", "x": cx, "y": cy, "sx": w / size[0], "sy": h / size[1]})

    def _plate_size(self, ov: dict):
        """Tamaño del fondo del título si lo hay y ya lo conoce libobs; si no, None."""
        if not ov.get("plate"):
            return None
        sz = self._src_size(ov["plate_inp"])
        return sz if sz[0] > 0 and sz[1] > 0 else None

    def _pkey(self, n: int, ov: dict) -> tuple:
        s = self.overlay_settings[n]
        return (s["pos"], s["size"], s.get("x"), s.get("y"), self._src_size(ov["inp"]), self._plate_size(ov))

    # -- uso ---------------------------------------------------------------------
    def clear_overlay(self, n: int) -> None:
        from pylibobs._ffi import ffi, get_lib

        ov = self.overlays[n]
        if not ov:
            return
        get_lib().obs_set_output_source(self._channel(n), ffi.NULL)
        try:
            if ov.get("plate"):
                ov["plate"].remove()
            ov["item"].remove()
            ov["scene"].release()
            if ov.get("t") is not None:
                ov["t"].release()
        except Exception:
            log.exception("Error liberando el overlay %d", n + 1)
        self.overlays[n] = None
        self.sync_monitoring()

    def set_overlay(self, n: int, inp) -> None:
        """Pone otra fuente (imagen, video, cámara o texto) en el canal n. Los demás canales no se tocan.
        Si el canal estaba activo, la fuente nueva entra con la transición del canal."""
        from pylibobs import Scene

        if inp is None or not inp.is_video:
            self.clear_overlay(n)
            return
        old = self.overlays[n]
        if old and old["inp"] is inp:
            return
        scene = Scene.create_private(f"overlay {n + 1}")
        item = scene.add(inp.source)
        ov = dict(inp=inp, scene=scene, scene_src=scene.as_source(), item=item,
                  on=bool(old and old["on"]), t=old.get("t") if old else None,
                  tkey=old.get("tkey") if old else None)
        self.overlays[n] = ov
        self._overlay_place(n, ov)
        if old:
            try:
                old["item"].remove()
                old["scene"].release()
            except Exception:
                log.exception("Error cambiando la fuente del overlay %d", n + 1)
        if ov["t"] is None:
            self._new_transition(ov, n)
        elif ov["on"]:
            self._go(n, ov, True)  # fundido de la fuente vieja a la nueva
        self.sync_monitoring()

    def toggle_overlay(self, n: int) -> bool:
        ov = self.overlays[n]
        if not ov:
            return False
        ov["on"] = not ov["on"]
        if ov["on"]:
            self._overlay_place(n, ov)
        self._go(n, ov, ov["on"])
        self.sync_monitoring()
        return ov["on"]

    def set_overlay_options(self, n: int, **opts) -> None:
        """pos, size (% del ancho), key (transición), ms (duración)."""
        merged = list(self.overlay_settings)
        merged[n] = {**merged[n], **opts}
        self.overlay_settings[n] = clean_overlay_settings(merged)[n]
        ov = self.overlays[n]
        if ov:
            self._overlay_place(n, ov)
            self._new_transition(ov, n)

    def poll_overlays(self) -> None:
        """Las cámaras y videos conocen su tamaño tarde: se vuelve a acomodar el overlay cuando cambia."""
        for n, ov in enumerate(self.overlays):
            if ov and ov["on"] and n not in self._credits:
                s = self.overlay_settings[n]
                if ov.get("placed") != self._pkey(n, ov):
                    self._overlay_place(n, ov)
