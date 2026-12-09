"""Capas 1 a 4 encima del en vivo."""

from __future__ import annotations

from core.types import OVERLAY_CHANNEL0
import logging

log = logging.getLogger("adv.engine")


class LayersMixin:
    def _channel(self, n: int) -> int:
        return OVERLAY_CHANNEL0 + n

    def overlay_input(self, n: int):
        ov = self.overlays[n]
        return ov["inp"] if ov else None

    def overlay_on(self, n: int) -> bool:
        ov = self.overlays[n]
        return bool(ov and ov["on"])

    def clear_overlay(self, n: int) -> None:
        from pylibobs._ffi import ffi, get_lib

        ov = self.overlays[n]
        if not ov:
            return
        get_lib().obs_set_output_source(self._channel(n), ffi.NULL)
        try:
            ov["item"].remove()
            ov["scene"].release()
        except Exception:
            log.exception("Error liberando la capa %d", n + 1)
        self.overlays[n] = None

    def set_overlay(self, n: int, inp) -> None:
        """Asigna un input (imagen, video o texto) a la capa n (0..3). Queda apagada."""
        from pylibobs import Scene

        self.clear_overlay(n)
        if inp is None or not inp.is_video:
            return
        scene = Scene.create_private(f"capa {n + 1}")
        item = scene.add(inp.source)
        self._place(item, inp.transform)
        self.overlays[n] = dict(inp=inp, scene=scene, scene_src=scene.as_source(), item=item, on=False)

    def toggle_overlay(self, n: int) -> bool:
        from pylibobs._ffi import ffi, get_lib

        ov = self.overlays[n]
        if not ov:
            return False
        ov["on"] = not ov["on"]
        get_lib().obs_set_output_source(self._channel(n),
                                        ov["scene_src"]._ptr if ov["on"] else ffi.NULL)
        return ov["on"]
