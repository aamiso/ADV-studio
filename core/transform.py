"""Posición y tamaño de cada input en pantalla y sus manijas."""

from __future__ import annotations

from core.types import Input
import logging

log = logging.getLogger("adv.engine")


class TransformMixin:
    def _src_size(self, inp) -> tuple[int, int]:
        try:
            return int(inp.source.width), int(inp.source.height)
        except Exception:
            return 0, 0

    def _place(self, item, tr: dict) -> None:
        """Pone el input en la escena.
        modo "fit": 100 % llena la pantalla sin deformarse (x, y = desplazamiento).
        modo "free": tamaño y posición libres (x, y = centro; sx, sy = escala)."""
        from pylibobs import BoundsType

        item.alignment = 0
        item.bounds_alignment = 0
        if tr.get("mode") == "free":
            item.bounds_type = int(BoundsType.NONE)
            item.scale = (float(tr["sx"]), float(tr["sy"]))
            item.pos = (float(tr["x"]), float(tr["y"]))
            return
        pct = max(1.0, float(tr.get("pct", 100)))
        item.bounds_type = int(BoundsType.SCALE_INNER)
        item.bounds = (self.W * pct / 100.0, self.H * pct / 100.0)
        item.pos = (self.W / 2.0 + float(tr.get("x", 0)), self.H / 2.0 + float(tr.get("y", 0)))

    def content_rect(self, inp):
        """(cx, cy, w, h) de lo que se ve del input, en píxeles del lienzo. None si aún no tiene tamaño."""
        sw, sh = self._src_size(inp)
        if sw <= 0 or sh <= 0:
            return None
        tr = inp.transform
        if tr.get("mode") == "free":
            return float(tr["x"]), float(tr["y"]), sw * float(tr["sx"]), sh * float(tr["sy"])
        pct = max(1.0, float(tr.get("pct", 100)))
        k = min(self.W * pct / 100.0 / sw, self.H * pct / 100.0 / sh)
        return (self.W / 2.0 + float(tr.get("x", 0)), self.H / 2.0 + float(tr.get("y", 0)), sw * k, sh * k)

    def _apply_transform(self, inp) -> None:
        if inp.item is not None:
            self._place(inp.item, inp.transform)
        for ov in self.overlays:
            if ov and ov["inp"] is inp:
                self._place(ov["item"], inp.transform)

    def set_free(self, inp, cx: float, cy: float, w: float, h: float) -> None:
        sw, sh = self._src_size(inp)
        if sw <= 0 or sh <= 0:
            return
        inp.transform = {"mode": "free", "x": cx, "y": cy, "sx": max(w, 4.0) / sw, "sy": max(h, 4.0) / sh}
        self._apply_transform(inp)

    def reset_transform(self, inp, original_size: bool = False) -> None:
        if original_size:
            sw, sh = self._src_size(inp)
            if sw > 0 and sh > 0:
                self.set_free(inp, self.W / 2.0, self.H / 2.0, sw, sh)
                return
        inp.transform = {"pct": 100, "x": 0, "y": 0}
        self._apply_transform(inp)

    def set_transform(self, inp: Input, pct: float, x: float, y: float) -> None:
        inp.transform = {"pct": pct, "x": x, "y": y}
        self._apply_transform(inp)

    # ---- marco de edición (bordes y puntos para arrastrar en la Vista previa)
    def _make_handles(self) -> None:
        from pylibobs import Scene, Source

        kind = next((k for k in ("color_source_v3", "color_source_v2", "color_source")
                     if k in self.available_inputs), None)
        self.handles_ptr = None
        if kind is None:
            return
        self._hscene = Scene.create_private("marco de edicion")
        self._hitems = []
        # 4 líneas + 8 puntos con borde (2 cuadros cada uno)
        for i in range(4 + 16):
            rim = i >= 4 and (i - 4) % 2 == 0
            color = 0xFFFF840A if (i < 4 or rim) else 0xFFFFFFFF   # azul (ABGR) / blanco
            src = Source.create(kind, f"marco {i}", {"color": color, "width": 1, "height": 1})
            item = self._hscene.add(src)
            item.visible = False
            self._hitems.append((src, item))
        self._hsrc = self._hscene.as_source()
        self.handles_ptr = self._hsrc._ptr

    def update_handles(self, rect, px: float) -> None:
        """rect = (cx, cy, w, h) en píxeles del lienzo (o None para ocultar). px = píxeles del lienzo por píxel de pantalla."""
        if not getattr(self, "_hitems", None):
            return
        if rect is None:
            for _, it in self._hitems:
                it.visible = False
            return
        cx, cy, w, h = rect
        l, t_, r, b = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
        th = 2.0 * px
        lines = [(l, t_, w, th), (l, b - th, w, th), (l, t_, th, h), (r - th, t_, th, h)]
        for (src, it), (x, y, ww, hh) in zip(self._hitems[:4], lines):
            it.pos, it.scale, it.visible = (x, y), (ww, hh), True
        pts = [(l, t_), (cx, t_), (r, t_), (r, cy), (r, b), (cx, b), (l, b), (l, cy)]
        big, small = 13.0 * px, 9.0 * px
        for k, (x, y) in enumerate(pts):
            rim = self._hitems[4 + 2 * k][1]
            fill = self._hitems[5 + 2 * k][1]
            rim.pos, rim.scale, rim.visible = (x - big / 2, y - big / 2), (big, big), True
            fill.pos, fill.scale, fill.visible = (x - small / 2, y - small / 2), (small, small), True
