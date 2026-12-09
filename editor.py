"""Editor de tamaño y posición en la Vista previa: arrastrar para mover, arrastrar los puntos para cambiar el tamaño."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt

log = logging.getLogger("adv.editor")

GRAB = 9  # píxeles de pantalla para "agarrar" un borde o punto
CURSORS = {
    "move": Qt.SizeAllCursor,
    "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
    "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
    "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
    "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
}


class PreviewEditor:
    def __init__(self, engine, video) -> None:
        self.e = engine
        self.video = video
        self.drag = None  # (modo, rect_inicial, canvas_x0, canvas_y0)
        video.pressed.connect(self.on_press)
        video.moved.connect(self.on_move)
        video.released.connect(self.on_release)
        video.resized.connect(self.refresh)

    # -- conversiones ------------------------------------------------
    def _viewport(self):
        from pylibobs.display import _letterbox_viewport

        return _letterbox_viewport(self.e.W, self.e.H, max(self.video.width(), 1), max(self.video.height(), 1))

    def _to_canvas(self, px: float, py: float):
        vp = self._viewport()
        if vp is None:
            return None
        x, y, w, h = vp
        return (px - x) * self.e.W / w, (py - y) * self.e.H / h

    def _px_per_screen(self) -> float:
        vp = self._viewport()
        return (self.e.W / vp[2]) if vp else 1.0

    def _rect(self):
        t = self.e.edit_target()
        return self.e.content_rect(t) if t is not None else None

    # -- marco ---------------------------------------------------------
    def refresh(self) -> None:
        try:
            self.e.update_handles(self._rect(), self._px_per_screen() if self._viewport() else 1.0)
        except Exception:
            log.exception("Error dibujando el marco de edición")

    # -- búsqueda de qué se agarra -----------------------------------------
    def _hit(self, cx: float, cy: float, rect):
        k = self._px_per_screen() * GRAB
        mx, my, w, h = rect
        l, t, r, b = mx - w / 2, my - h / 2, mx + w / 2, my + h / 2
        near_l, near_r = abs(cx - l) <= k, abs(cx - r) <= k
        near_t, near_b = abs(cy - t) <= k, abs(cy - b) <= k
        in_x, in_y = l - k <= cx <= r + k, t - k <= cy <= b + k
        if near_t and near_l:
            return "tl"
        if near_t and near_r:
            return "tr"
        if near_b and near_l:
            return "bl"
        if near_b and near_r:
            return "br"
        if in_x and near_t:
            return "t"
        if in_x and near_b:
            return "b"
        if in_y and near_l:
            return "l"
        if in_y and near_r:
            return "r"
        if l <= cx <= r and t <= cy <= b:
            return "move"
        return None

    # -- ratón -------------------------------------------------------------
    def on_press(self, px: float, py: float) -> None:
        rect = self._rect()
        pos = self._to_canvas(px, py)
        if pos is None:
            return
        mode = self._hit(pos[0], pos[1], rect) if rect else None
        if not mode and self.e.pick_entry(*pos):  # en una escena, tocar una fuente la selecciona
            rect = self._rect()
            mode = self._hit(pos[0], pos[1], rect) if rect else None
            self.refresh()
            win = self.video.window()
            if hasattr(win, "scenes_touched"):
                win.scenes_touched(save=False)
        if mode and rect:
            self.drag = (mode, rect, pos[0], pos[1])

    def on_release(self) -> None:
        if self.drag is not None:
            self.drag = None
            win = self.video.window()
            if hasattr(win, "save"):
                win.save()

    def on_move(self, px: float, py: float, down: bool) -> None:
        pos = self._to_canvas(px, py)
        rect = self._rect()
        if pos is None or rect is None:
            self.video.unsetCursor()
            return
        if not down or self.drag is None:
            mode = self._hit(pos[0], pos[1], rect)
            if mode:
                self.video.setCursor(CURSORS[mode])
            else:
                self.video.unsetCursor()
            return
        mode, r0, x0, y0 = self.drag
        dx, dy = pos[0] - x0, pos[1] - y0
        cx, cy, w, h = r0
        l, t, r, b = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
        snap = 8 * self._px_per_screen()
        W, H = self.e.W, self.e.H

        if mode == "move":
            nl, nt = l + dx, t + dy
            for edge in (nl, nl + w / 2, nl + w):          # izquierda / centro / derecha
                for target in (0, W / 2, W):
                    if abs(edge - target) <= snap:
                        nl += target - edge
                        break
                else:
                    continue
                break
            for edge in (nt, nt + h / 2, nt + h):
                for target in (0, H / 2, H):
                    if abs(edge - target) <= snap:
                        nt += target - edge
                        break
                else:
                    continue
                break
            self._apply(nl + w / 2, nt + h / 2, w, h)
            return

        if len(mode) == 2:  # esquina: se escala sin deformar, anclado en la esquina opuesta
            ax = r if "l" in mode else l
            ay = b if "t" in mode else t
            sx = (w - dx) if "l" in mode else (w + dx)
            sy = (h - dy) if "t" in mode else (h + dy)
            f = max(sx / w, sy / h, 0.02)
            nw, nh = w * f, h * f
            nl = ax - nw if "l" in mode else ax
            nt = ay - nh if "t" in mode else ay
            self._apply(nl + nw / 2, nt + nh / 2, nw, nh)
            return

        nl, nt, nr, nb = l, t, r, b          # lado: se estira solo en esa dirección
        if mode == "l":
            nl = min(l + dx, r - 8)
        elif mode == "r":
            nr = max(r + dx, l + 8)
        elif mode == "t":
            nt = min(t + dy, b - 8)
        elif mode == "b":
            nb = max(b + dy, t + 8)
        self._apply((nl + nr) / 2, (nt + nb) / 2, nr - nl, nb - nt)

    def _apply(self, cx, cy, w, h) -> None:
        t = self.e.edit_target()
        if t is None:
            return
        self.e.set_free(t, cx, cy, w, h)
        self.refresh()
