"""Une voz, transcripción, detección de referencias y subtítulos en vivo. Sin interfaz: la UI solo llama y lee."""

from __future__ import annotations

import time

from core.spoken import Candidate, Suggestions, find_references
from core.speech import SpeechEngine
from core.transcript import Transcript

LIVE_CHARS = 42      # ancho de una línea de subtítulo
LIVE_LINES = 2
HIDE_AFTER_S = 3.0   # silencio tras el que se quitan los subtítulos
AUTO_SHOW_MIN = 0.8  # confianza mínima para mostrar sin confirmar (solo si el operador desactivó la confirmación)


def tail_lines(text: str, width: int = LIVE_CHARS, lines: int = LIVE_LINES) -> str:
    """Últimas `lines` líneas de `text` ajustadas a `width` caracteres."""
    rows, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            rows.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        rows.append(cur)
    return "\n".join(rows[-lines:])


class VoiceSession:
    def __init__(self, engine, speech: SpeechEngine | None = None) -> None:
        self.engine, self.speech = engine, speech
        self.transcript, self.suggestions = Transcript(), Suggestions()
        self.status, self.error, self.level = "Detenido", "", 0.0
        self.detect = True        # buscar referencias bíblicas
        self.confirm = True       # pedir confirmación antes de mostrar en Program
        self.live_subs = False    # mandar lo que se dice al overlay de Subtítulos
        self._live_text, self._live_t, self._voice_t = "", 0.0, 0.0

    def start(self, speech: SpeechEngine) -> None:
        self.speech, self.error = speech, ""
        self.speech.start()

    def stop(self) -> None:
        if self.speech:
            self.speech.stop()
        if self._live_text:
            self._live_text = ""
            self.engine.hide_text("subs")

    @property
    def listening(self) -> bool:
        return bool(self.speech and self.speech.running)

    # -- mostrar / descartar -----------------------------------------------------
    def show(self, cand: Candidate) -> None:
        """Confirmar y mostrar: único camino por el que una referencia detectada llega a Program."""
        self.engine.show_text("bible", cand.passage.overlay_text)

    def confirm_index(self, i: int) -> bool:
        if not 0 <= i < len(self.suggestions.items):
            return False
        self.show(self.suggestions.items[i])
        self.suggestions.discard(i)
        return True

    # -- llamar cada ~100 ms desde la interfaz ---------------------------------------
    def poll(self, now: float | None = None) -> set[str]:
        now = time.monotonic() if now is None else now
        changed: set[str] = set()
        for ev in (self.speech.poll() if self.speech else []):
            kind = ev[0]
            if kind == "status":
                self.status = ev[1]
                changed.add("status")
            elif kind == "error":
                self.error = ev[1]
                changed.add("status")
            elif kind == "level":
                self.level = ev[1]
                changed.add("level")
            elif kind == "partial":
                if self.transcript.set_partial(ev[1]):
                    changed.add("transcript")
                self._voice_t = now
                self._live(ev[1], now)
            elif kind == "final":
                _, text, t0, t1, words, conf = ev
                self._voice_t = now
                if self.transcript.add_final(text, t0, t1, words):
                    changed.add("transcript")
                    self._live(text, now)
                    if self._detect(text, conf):
                        changed.add("suggestions")
        if self._live_text and now - self._voice_t > HIDE_AFTER_S:
            self._live_text = ""
            self.engine.hide_text("subs")
        return changed

    def _detect(self, text: str, conf: float) -> bool:
        if not self.detect or not getattr(self.engine, "bible", None):
            return False
        added = False
        for cand in find_references(self.engine.bible, text, conf):
            if self.suggestions.add(cand):
                added = True
                if not self.confirm and cand.confidence >= AUTO_SHOW_MIN:
                    self.show(cand)
        return added

    def _live(self, text: str, now: float) -> None:
        # No pisa a un archivo .srt que esté corriendo; y como mucho unas 6 actualizaciones por segundo.
        if not self.live_subs or self.engine.subs_running() or now - self._live_t < 0.15:
            return
        shown = tail_lines(text)
        if shown and shown != self._live_text:
            self._live_text, self._live_t = shown, now
            self.engine.show_text("subs", shown)
