"""Vista previa, transiciones y el botón Pasar."""

from __future__ import annotations

from core.types import Input
from core.types import TRANSITIONS
from core.types import TRANSITION_BY_KEY
import logging

log = logging.getLogger("adv.engine")


class TransitionsMixin:
    def set_preview(self, inp: Input | None) -> None:
        self.preview = inp
        self.preview_ptr = inp.scene_ptr if inp is not None else None

    def _transition_ok(self, key: str) -> bool:
        return TRANSITION_BY_KEY[key][1] in self.available_transitions

    def available_transition_list(self) -> list[tuple[str, str]]:
        return [(k, n) for k, n, i in TRANSITIONS if i in self.available_transitions]

    def _use_transition(self, key: str) -> None:
        """Hace que la transición `key` sea la que alimenta la salida en vivo."""
        from pylibobs import Transition
        from pylibobs._ffi import get_lib

        t = self._transitions.get(key)
        if t is None:
            name, obs_id = TRANSITION_BY_KEY[key]
            t = Transition.create(obs_id, f"transicion {key}")
            self._transitions[key] = t
        if t is self._active_t:
            return
        if self.program is not None and self.program.scene_src is not None:
            t.set_source(self.program.scene_src)
        else:
            t.clear()
        t.set_size(self.W, self.H)
        get_lib().obs_set_output_source(0, t._ptr)
        self._active_t = t

    def _set_program_direct(self, inp: Input) -> None:
        """Pone un input en vivo sin transición (solo al agregar el primero)."""
        self.program = inp
        self._active_t.set_source(inp.scene_src)
        self.sync_monitoring()

    def take(self, key: str, duration_ms: int) -> bool:
        """Pasa lo que hay en Vista previa a En vivo con la transición elegida."""
        if self.preview is None or self.preview is self.program:
            return False
        if not self._transition_ok(key):
            key = "cut"
        self._use_transition(key)
        t = self._active_t
        t.set_size(self.W, self.H)
        dur = 0 if key == "cut" else int(duration_ms)
        if not t.start(self.preview.scene_src, dur):
            return False  # ya había una transición en curso
        self.program, self.preview = self.preview, self.program
        self.set_preview(self.preview)
        self.sync_monitoring()
        return True

    # ------------------------------------------------------------------
    # Guardar / cargar inputs
    # ------------------------------------------------------------------
