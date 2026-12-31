"""
Motor de transmisión (envuelve libobs a través de pylibobs).

Idea general, para entenderlo rápido:
  * Cada input de video (cámara, imagen, video, texto...) vive en su propia
    "escena" de una sola fuente. Así cada input se puede mandar a Vista previa
    o En vivo como un bloque.
  * El canal 0 de salida de libobs es una "transición". Lo que esa transición
    muestra es lo que está EN VIVO (y es lo que se graba y transmite).
  * Los inputs de audio se conectan a los canales 1 a 5 y se mezclan siempre.

Todo se usa desde el hilo principal de la interfaz.
"""


from __future__ import annotations

from audio import FLOOR_DB
from audio import MasterTap
from pathlib import Path
import logging

import net_audio
from core.types import INPUT_TYPES, MAX_AUDIO_INPUTS, N_OVERLAYS, OVERLAY_CHANNEL0, TRANSITIONS, TRANSITION_BY_KEY, Input, parse_resolution  # noqa: F401 (main.py y dialogs.py los importan de aqui)
from core.scenes import Composition, ScenesMixin  # noqa: F401
from core.sources import SourcesMixin
from core.transform import TransformMixin
from core.layers import LayersMixin, clean_overlay_settings
from core.mixer import MixerMixin
from core.tools import ToolsMixin
from core.transitions import TransitionsMixin
from core.outputs import OutputsMixin

log = logging.getLogger("adv.engine")


class Engine(SourcesMixin, TransformMixin, LayersMixin, MixerMixin, TransitionsMixin, OutputsMixin, ScenesMixin, ToolsMixin):
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.master_volume = float(cfg.get("master_volume", 1.0))
        self.master_listen = False
        self.master_tap = None
        self.bus_taps: dict[int, MasterTap] = {}  # medidores de las mezclas A (1) y B (2)
        self._bus_db: dict[int, float] = {}
        self._master_db = FLOOR_DB
        self.handles_ptr = None
        self._hitems = []
        self._init_tools()
        self.overlays = [None] * N_OVERLAYS  # cada uno: dict(inp, scene, scene_src, item, on, t)
        self.overlay_settings = clean_overlay_settings(cfg.get("overlay_cfg"))
        self.obs = None
        self.W, self.H = parse_resolution(cfg.get("resolution", "1280x720"))
        self.fps = int(cfg.get("fps", 30))

        self.inputs: list[Input] = []
        self.scenes: list[Composition] = []
        self.selected_entry = None  # elemento de escena que se edita en la Vista previa
        self._import_map: dict[int, Input] = {}  # posición guardada -> input recreado
        self.program: Input | None = None
        self.preview: Input | None = None
        self.preview_ptr = None  # lo lee el hilo gráfico de libobs

        self.available_inputs: set[str] = set()
        self.available_outputs: set[str] = set()
        self.available_transitions: set[str] = set()

        self._uid = 0
        self._transitions: dict[str, object] = {}
        self._active_t = None

        self._venc = None
        self._aencs: dict[int, object] = {}  # un encoder de audio por mezcla usada
        self.rec_output = None
        self.rec_path: Path | None = None
        self.rec_started = 0.0
        self.stream_output = None
        self.stream_service = None
        self.stream_started = 0.0

    # ------------------------------------------------------------------
    # Arranque y cierre
    # ------------------------------------------------------------------
    def start(self) -> None:
        from pylibobs import (OBSContext, enum_encoder_types, enum_input_types2,
                              enum_output_types, enum_transition_types)

        log.info("Iniciando libobs (%sx%s a %s fps)", self.W, self.H, self.fps)
        self.obs = OBSContext(locale="es-ES")
        self.obs.startup()
        self.obs.set_video(self.W, self.H, fps_num=self.fps)
        self.obs.set_audio()
        self.obs.load_modules()
        if self.obs.failed_modules:
            log.warning("Módulos que no cargaron: %s", self.obs.failed_modules)
        log.info("libobs versión %s", self.obs.version)

        try:
            net_audio.register()  # antes de listar los tipos de input
        except Exception:
            log.exception("No se pudo registrar el audio por WiFi")
        for t in enum_input_types2():
            self.available_inputs.add(t.id)
            self.available_inputs.add(t.unversioned_id)
        self.available_outputs = set(enum_output_types())
        self.available_transitions = set(enum_transition_types())
        try:
            from pylibobs.enumeration import set_audio_monitoring_device
            set_audio_monitoring_device("Default", "default")
        except Exception:
            log.exception("No se pudo activar el monitoreo de audio")
        log.info("Inputs disponibles: %s", sorted(self.available_inputs))
        log.info("Transiciones disponibles: %s", sorted(self.available_transitions))
        log.info("Salidas disponibles: %s", sorted(self.available_outputs))
        log.info("Encoders disponibles: %s", enum_encoder_types())

        try:
            self.master_tap = MasterTap(0)
        except Exception:
            log.exception("No se pudo medir la mezcla final")
        for b in (1, 2):
            try:
                self.bus_taps[b] = MasterTap(b)
            except Exception:
                log.exception("No se pudo medir el bus %d", b)
        self._register_extra_types()
        self._make_handles()
        self._use_transition("fade" if self._transition_ok("fade") else "cut")

    def _register_extra_types(self) -> None:
        """Agrega TODO lo que el motor ofrece: más tipos de input y más transiciones."""
        from pylibobs._ffi import get_lib
        from pylibobs.enumeration import enum_input_types2, get_source_display_name

        lib = get_lib()
        known = {k for spec in INPUT_TYPES.values() for k in spec["kinds"]}
        skip = {"scene", "group"}
        extra = []
        for it in enum_input_types2():
            if it.id in known or it.unversioned_id in known or it.unversioned_id in skip or it.id in skip:
                continue
            try:
                flags = int(lib.obs_get_source_output_flags(it.id.encode()))
            except Exception:
                continue
            if not flags & 3 or flags & (0x100 | 0x400):
                continue
            label = get_source_display_name(it.id) or it.id
            extra.append((label.lower(), f"raw:{it.id}", dict(label=label, kinds=[it.id],
                                                              video=bool(flags & 1), base=label, extra=True)))
        for _, key, spec in sorted(extra):
            INPUT_TYPES[key] = spec
        known_t = {tid for _, _, tid in TRANSITIONS}
        for tid in sorted(self.available_transitions):
            if tid in known_t or tid == "obs_stinger_transition":
                continue
            name = get_source_display_name(tid) or tid
            TRANSITIONS.append((tid, name, tid))
            TRANSITION_BY_KEY[tid] = (name, tid)
        log.info("Tipos de input extra: %d", len(extra))

    def perf_stats(self) -> tuple[float | None, float | None]:
        """(fotogramas por segundo del motor, ms que tarda en dibujar cada uno)"""
        try:
            from pylibobs._ffi import get_lib

            lib = get_lib()
            return float(lib.obs_get_active_fps()), lib.obs_get_average_frame_time_ns() / 1e6
        except Exception:
            return None, None

    def shutdown(self) -> None:
        if self.master_tap is not None:
            try:
                self.master_tap.detach()
            except Exception:
                log.exception("Error al soltar el medidor master")
            self.master_tap = None
        for tap in self.bus_taps.values():
            try:
                tap.detach()
            except Exception:
                log.exception("Error al soltar el medidor de un bus")
        self.bus_taps.clear()
        for fn in (self.stop_recording, self.stop_stream):
            try:
                fn()
            except Exception:
                log.exception("Error al detener una salida")
        try:
            from pylibobs._ffi import ffi, get_lib

            get_lib().obs_set_output_source(0, ffi.NULL)
        except Exception:
            pass
        try:
            self.handles_ptr = None
            for src, it in self._hitems:
                it.remove()
                src.release()
            self._hitems = []
            self._hscene.release()
        except Exception:
            pass
        for n in range(N_OVERLAYS):
            try:
                self.clear_overlay(n)
            except Exception:
                pass
        self.program = self.preview = None
        self.release_blank()
        for sc in list(self.scenes):
            try:
                self.remove_scene(sc)
            except Exception:
                log.exception("Error al liberar la escena %s", sc.name)
        for inp in list(self.inputs):
            try:
                self._release_input(inp)
            except Exception:
                log.exception("Error al liberar %s", inp.name)
        self.inputs.clear()
        self.program = self.preview = None
        self.preview_ptr = None
        for t in self._transitions.values():
            try:
                t.release()
            except Exception:
                pass
        self._transitions.clear()
        try:
            if self.obs is not None:
                self.obs.shutdown()
        except Exception:
            log.exception("Error en obs.shutdown")

    # ------------------------------------------------------------------
    # Inputs
    # ------------------------------------------------------------------
