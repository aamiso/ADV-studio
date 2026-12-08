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

import json
import logging
import time
from pathlib import Path

from audio import AUDIO_BUSES, FLOOR_DB, LevelTap, MasterTap, post_fader

log = logging.getLogger("adv.engine")

# --------------------------------------------------------------------------
# Tipos de input que se pueden agregar
#   kinds: nombres internos de libobs, en orden de preferencia
# --------------------------------------------------------------------------
INPUT_TYPES: dict[str, dict] = {
    "camera": dict(label="Cámara o capturadora de video", kinds=["dshow_input"],
                   video=True, base="Cámara"),
    "screen": dict(label="Captura de pantalla", kinds=["monitor_capture", "display_capture"],
                   video=True, base="Pantalla"),
    "image": dict(label="Imagen", kinds=["image_source"], video=True, base="Imagen"),
    "video": dict(label="Video", kinds=["ffmpeg_source"], video=True, base="Video"),
    "text": dict(label="Título o texto",
                 kinds=["text_gdiplus_v3", "text_gdiplus_v2", "text_gdiplus"],
                 video=True, base="Título"),
    "mic": dict(label="Entrada de audio (micrófono)", kinds=["wasapi_input_capture"],
                video=False, base="Micrófono"),
    "desktop_audio": dict(label="Audio de la computadora", kinds=["wasapi_output_capture"],
                          video=False, base="Audio PC"),
}

# clave, nombre en pantalla, id interno de libobs
TRANSITIONS = [
    ("cut", "Corte", "cut_transition"),
    ("fade", "Fundido", "fade_transition"),
    ("swipe", "Barrido", "swipe_transition"),
    ("slide", "Deslizar", "slide_transition"),
    ("fade_black", "Fundido a negro", "fade_to_color_transition"),
]
TRANSITION_BY_KEY = {k: (n, i) for k, n, i in TRANSITIONS}

MAX_AUDIO_INPUTS = 32  # canales de salida 1..32 (libobs tiene 64)
N_OVERLAYS = 4
OVERLAY_CHANNEL0 = 40  # canales de video 40..43 (encima del en vivo), lejos de los de audio


def parse_resolution(text: str) -> tuple[int, int]:
    try:
        w, h = text.lower().split("x")
        return int(w), int(h)
    except Exception:
        return 1280, 720


class Input:
    """Un input de la lista (cámara, imagen, micrófono...)."""

    def __init__(self, uid: int, type_key: str, name: str, source) -> None:
        self.uid = uid
        self.type_key = type_key
        self.name = name
        self.source = source
        self.scene = None
        self.scene_src = None
        self.item = None
        self.transform = {"pct": 100, "x": 0, "y": 0}
        self.filter_items = []
        self.has_audio = False
        self.vol = 1.0   # volumen del canal (antes del master)
        self.meter = None          # VolumeMeter de libobs, solo para comparar en el log
        self.tap = None            # medidor propio (audio.LevelTap)
        self.vm_calls = 0
        self.vm_db = FLOOR_DB
        self.gain = 1.0            # volumen efectivo (canal x master, 0 si está silenciado)
        self.buses = None          # máscara de mezclas de audio; None = lo que trae libobs por defecto
        self.channel: int | None = None
        self.level_db = FLOOR_DB   # nivel después del volumen, lo actualiza poll_levels()

    @property
    def is_video(self) -> bool:
        return bool(INPUT_TYPES[self.type_key]["video"])

    @property
    def is_audio(self) -> bool:
        return not self.is_video

    @property
    def scene_ptr(self):
        return self.scene_src._ptr if self.scene_src is not None else None


class Engine:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.master_volume = float(cfg.get("master_volume", 1.0))
        self.master_listen = False
        self.master_tap = None
        self._master_db = FLOOR_DB
        self.handles_ptr = None
        self._hitems = []
        self.overlays = [None] * N_OVERLAYS  # cada una: dict(inp, scene, scene_src, item, on)
        self.obs = None
        self.W, self.H = parse_resolution(cfg.get("resolution", "1280x720"))
        self.fps = int(cfg.get("fps", 30))

        self.inputs: list[Input] = []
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
        self._aenc = None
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

    def shutdown(self) -> None:
        if self.master_tap is not None:
            try:
                self.master_tap.detach()
            except Exception:
                log.exception("Error al soltar el medidor master")
            self.master_tap = None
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
    def resolve_kind(self, type_key: str) -> str | None:
        for kind in INPUT_TYPES[type_key]["kinds"]:
            if kind in self.available_inputs:
                return kind
        return None

    def is_type_available(self, type_key: str) -> bool:
        return self.resolve_kind(type_key) is not None

    def unique_name(self, base: str) -> str:
        names = {i.name for i in self.inputs}
        n = 1
        while f"{base} {n}" in names:
            n += 1
        return f"{base} {n}"

    def add_input(self, type_key: str, name: str | None = None,
                  settings: dict | None = None) -> Input:
        from pylibobs import BoundsType, Scene, Source, VolumeMeter
        from pylibobs._ffi import get_lib

        spec = INPUT_TYPES[type_key]
        kind = self.resolve_kind(type_key)
        if kind is None:
            raise RuntimeError(
                f"Este tipo de input no está disponible en este equipo ({spec['label']})."
            )
        if not spec["video"] and sum(1 for i in self.inputs if i.is_audio) >= MAX_AUDIO_INPUTS:
            raise RuntimeError(f"Por ahora se permiten hasta {MAX_AUDIO_INPUTS} inputs de audio.")

        name = (name or "").strip() or self.unique_name(spec["base"])
        self._uid += 1
        source = Source.create(kind, f"{name} [{self._uid}]", settings or {})
        inp = Input(self._uid, type_key, name, source)
        try:
            from pylibobs._ffi import get_lib as _gl
            inp.has_audio = kind == "dshow_input" or bool(int(_gl().obs_get_source_output_flags(kind.encode())) & 2)
        except Exception:
            inp.has_audio = not spec["video"]
        if type_key == "camera" and not settings:
            self._autoselect_device(source, "video_device_id")

        try:
            if spec["video"]:
                inp.scene = Scene.create_private(f"escena {self._uid}")
                inp.scene_src = inp.scene.as_source()
                inp.item = inp.scene.add(source)
                self._place(inp.item, inp.transform)
                # Mantiene la fuente "activa" para que las miniaturas se muevan
                get_lib().obs_source_inc_showing(inp.scene_src._ptr)
                if inp.has_audio:
                    self._attach_meter(inp)
            else:
                used = {i.channel for i in self.inputs if i.channel}
                inp.channel = next(c for c in range(1, MAX_AUDIO_INPUTS + 1) if c not in used)
                get_lib().obs_set_output_source(inp.channel, source._ptr)
                self._attach_meter(inp)
        except Exception:
            try:
                source.release()
            except Exception:
                pass
            raise

        self.inputs.append(inp)
        if inp.has_audio:
            self._apply_volume(inp)
        log.info("Input agregado: %s (%s)", name, kind)

        if inp.is_video:
            if self.program is None:
                self._set_program_direct(inp)
            elif self.preview is None:
                self.set_preview(inp)
        return inp

    # ------------------------------------------------------------------
    # Tamaño y posición, y capas (overlays)
    # ------------------------------------------------------------------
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

    def _attach_meter(self, inp: Input) -> None:
        """Medidor propio (el que se muestra) y VolumeMeter de libobs (solo para comparar en el log)."""
        from pylibobs import VolumeMeter

        try:
            inp.tap = LevelTap(inp.source)
        except Exception:
            log.exception("No se pudo medir el audio de %s", inp.name)
        try:
            inp.meter = VolumeMeter.create()
            inp.meter.attach(inp.source)

            def on_levels(mag, pk, ip, _i=inp):
                _i.vm_calls += 1
                _i.vm_db = max(pk[0], pk[1])

            inp.meter.add_callback(on_levels)
        except Exception:
            log.exception("VolumeMeter de libobs no disponible para %s", inp.name)

    # ------------------------------------------------------------------
    # Audio: volumen de cada canal, master y lo que se escucha
    # ------------------------------------------------------------------
    def _apply_volume(self, inp: Input) -> None:
        inp.gain = 0.0 if inp.source.muted else inp.vol * self.master_volume
        inp.source.volume = inp.gain

    def set_input_volume(self, inp: Input, v: float) -> None:
        inp.vol = float(v)
        self._apply_volume(inp)

    def set_master_volume(self, v: float) -> None:
        self.master_volume = float(v)
        self.cfg["master_volume"] = self.master_volume
        for inp in self.inputs:
            if inp.has_audio:
                self._apply_volume(inp)

    def set_muted(self, inp: Input, on: bool) -> None:
        inp.source.muted = bool(on)
        self._apply_volume(inp)  # silenciar también baja el volumen a 0, así no se cuela por la transición
        self.sync_monitoring()

    def set_listen(self, on: bool) -> None:
        self.master_listen = bool(on)
        self.sync_monitoring()

    def sync_monitoring(self) -> None:
        """Lo que escuchas es lo que sale: solo canales con sonido que van en la mezcla y no están silenciados."""
        for inp in self.inputs:
            if not inp.has_audio:
                continue
            goes_out = (not inp.is_video) or inp is self.program
            want = self.master_listen and goes_out and not inp.source.muted
            try:
                if bool(inp.source.monitoring_enabled) != want:
                    inp.source.monitoring_enabled = want
            except Exception:
                log.exception("Monitoreo de %s", inp.name)

    def poll_levels(self) -> None:
        """Se llama una vez por ciclo de la interfaz: lee los medidores y calcula el nivel de cada canal."""
        for inp in self.inputs:
            if inp.tap is not None:
                inp.level_db = post_fader(inp.tap.read(), inp.gain)
        if self.master_tap is not None:
            self._master_db = self.master_tap.tap.read()

    def master_level_db(self) -> float:
        """Nivel real de la mezcla que sale (lo que se graba y transmite)."""
        return self._master_db

    def audio_report(self) -> list[str]:
        """Líneas de diagnóstico: qué entrega cada fuente y qué ve cada medidor."""
        lines = []
        for inp in self.inputs:
            if not inp.has_audio:
                continue
            s = inp.source
            try:
                lines.append(
                    f"AUDIO {inp.name}: tap={inp.tap.calls if inp.tap else '-'} llamadas, "
                    f"layout={inp.tap.layout if inp.tap else '-'}, nivel={inp.level_db:.1f} dB | "
                    f"libobs VolumeMeter={inp.vm_calls} llamadas, {inp.vm_db:.1f} dB, "
                    f"canales={inp.meter.channel_count if inp.meter else '-'} | "
                    f"volumen={s.volume:.2f} silenciado={s.muted} activa={s.active} "
                    f"audio_activo={s.audio_active} mezclas={self.get_buses(inp):#x}")
            except Exception as exc:  # noqa: BLE001
                lines.append(f"AUDIO {inp.name}: no se pudo leer ({exc})")
        if self.master_tap is not None:
            lines.append(f"AUDIO master: {self.master_tap.tap.calls} llamadas, {self._master_db:.1f} dB")
        return lines

    # ---- buses (mezclas) de audio: base para el enrutado futuro
    def get_buses(self, inp: Input) -> int:
        from pylibobs._ffi import get_lib

        return int(get_lib().obs_source_get_audio_mixers(inp.source._ptr))

    def set_buses(self, inp: Input, mask: int) -> None:
        """mask: bit 0 = pista 1 ... bit 5 = pista 6. La grabación y la transmisión usan la pista 1."""
        from pylibobs._ffi import get_lib

        mask &= (1 << AUDIO_BUSES) - 1
        get_lib().obs_source_set_audio_mixers(inp.source._ptr, mask)
        inp.buses = mask

    def _autoselect_device(self, source, prop_name: str) -> None:
        """Elige el primer dispositivo de la lista (si no, la cámara sale negra)."""
        from pylibobs import Properties

        try:
            props = Properties.from_source(source)
        except Exception:
            log.exception("No se pudo leer la lista de dispositivos")
            return
        try:
            for p in props:
                if p.name != prop_name:
                    continue
                for it in p.items:
                    if it.value and not it.disabled:
                        source.update({prop_name: it.value})
                        log.info("Dispositivo elegido: %s", it.name)
                        return
        except Exception:
            log.exception("Error eligiendo dispositivo")
        finally:
            props.release()

    def remove_input(self, inp: Input) -> None:
        for n, ov in enumerate(self.overlays):
            if ov and ov["inp"] is inp:
                self.clear_overlay(n)
        if inp is self.program:
            raise RuntimeError("Ese input está en vivo. Cambia a otro antes de quitarlo.")
        if inp is self.preview:
            self.set_preview(None)
        self._release_input(inp)
        self.inputs.remove(inp)
        log.info("Input quitado: %s", inp.name)

    def _release_input(self, inp: Input) -> None:
        from pylibobs._ffi import ffi, get_lib

        lib = get_lib()
        if inp.tap is not None:
            try:
                inp.tap.detach()
            except Exception:
                pass
            inp.tap = None
        if inp.meter is not None:
            try:
                inp.meter.release()
            except Exception:
                pass
            inp.meter = None
        if inp.channel:
            lib.obs_set_output_source(inp.channel, ffi.NULL)
        if inp.scene is not None:
            try:
                lib.obs_source_dec_showing(inp.scene_src._ptr)
                inp.item.remove()
                inp.scene.release()
            except Exception:
                log.exception("Error liberando escena de %s", inp.name)
        try:
            inp.source.release()
        except Exception:
            pass

    def rename_input(self, inp: Input, name: str) -> None:
        inp.name = name.strip() or inp.name

    # ------------------------------------------------------------------
    # Vista previa y en vivo
    # ------------------------------------------------------------------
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
    def export_inputs(self) -> list[dict]:
        out = []
        for inp in self.inputs:
            try:
                settings = json.loads(inp.source.get_settings().to_json())
            except Exception:
                settings = {}
            filters = []
            try:
                for f in inp.source.filters():
                    try:
                        filters.append(dict(kind=f.id, name=f.name, enabled=bool(f.enabled),
                                            settings=json.loads(f.get_settings().to_json())))
                    finally:
                        f.release()
            except Exception:
                log.exception("No se pudieron guardar los filtros de %s", inp.name)
            out.append(dict(type=inp.type_key, name=inp.name, settings=settings, filters=filters,
                            volume=float(inp.vol), muted=bool(inp.source.muted),
                            transform=dict(inp.transform)))
        return out

    def import_inputs(self, items: list[dict]) -> list[str]:
        """Recrea los inputs guardados. Devuelve los avisos de los que fallaron."""
        problems = []
        for it in items:
            try:
                inp = self.add_input(it["type"], it.get("name"), it.get("settings") or {})
                if "volume" in it and self.cfg.get("schema", 1) >= 2:  # versiones viejas guardaron 0 por error
                    self.set_input_volume(inp, float(it["volume"]))
                if it.get("muted"):
                    self.set_muted(inp, True)
                for fd in it.get("filters") or []:
                    try:
                        from pylibobs import Filter

                        flt = Filter.create(fd["kind"], fd.get("name") or fd["kind"], fd.get("settings") or {})
                        inp.source.add_filter(flt)
                        flt.enabled = bool(fd.get("enabled", True))
                        flt.release()
                    except Exception:
                        log.exception("No se pudo restaurar un filtro de %s", inp.name)
                if it.get("transform"):
                    inp.transform = dict(it["transform"])
                    self._apply_transform(inp)
            except Exception as exc:
                log.exception("No se pudo restaurar %s", it.get("name"))
                problems.append(f"{it.get('name', '?')}: {exc}")
        return problems

    # ------------------------------------------------------------------
    # Grabación y transmisión
    # ------------------------------------------------------------------
    def _ensure_encoders(self) -> None:
        """Un solo encoder compartido por grabación y transmisión (menos CPU)."""
        from pylibobs import AudioEncoder, VideoEncoder, enum_encoder_types

        if self._venc is not None:
            return
        if "obs_x264" not in set(enum_encoder_types()):
            raise RuntimeError("No se encontró el encoder de video (x264) en el motor.")
        self._venc = VideoEncoder.create("obs_x264", "adv_video", {
            "rate_control": "CBR",
            "bitrate": int(self.cfg.get("video_bitrate", 4000)),
            "keyint_sec": 2,
            "preset": "veryfast",
            "profile": "high",
        })
        self._aenc = AudioEncoder.create("ffmpeg_aac", "adv_audio",
                                         {"bitrate": int(self.cfg.get("audio_bitrate", 160))})

    def _release_encoders_if_idle(self) -> None:
        if self.rec_output is None and self.stream_output is None:
            for enc in (self._venc, self._aenc):
                try:
                    if enc is not None:
                        enc.release()
                except Exception:
                    pass
            self._venc = self._aenc = None

    def start_recording(self) -> Path:
        from pylibobs import Output

        if self.rec_output is not None:
            raise RuntimeError("Ya se está grabando.")
        folder = Path(self.cfg.get("record_dir") or Path.home() / "Videos")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"culto-{time.strftime('%Y-%m-%d_%H-%M-%S')}.mp4"
        out_id = "mp4_output" if "mp4_output" in self.available_outputs else "ffmpeg_muxer"
        self._ensure_encoders()
        out = Output.create(out_id, "adv_rec", {"path": str(path)})
        try:
            out.set_video_encoder(self._venc)
            out.set_audio_encoder(self._aenc)
            if not out.start():
                raise RuntimeError(out.last_error or "No se pudo iniciar la grabación.")
        except Exception:
            out.release()
            self._release_encoders_if_idle()
            raise
        self.rec_output, self.rec_path, self.rec_started = out, path, time.time()
        log.info("Grabando en %s (%s)", path, out_id)
        return path

    def stop_recording(self) -> None:
        out, self.rec_output = self.rec_output, None
        if out is None:
            return
        try:
            out.stop(wait=True)
        finally:
            out.release()
            self._release_encoders_if_idle()
        log.info("Grabación detenida")

    def start_stream(self) -> None:
        from pylibobs import Output, Service

        if self.stream_output is not None:
            raise RuntimeError("Ya se está transmitiendo.")
        url = (self.cfg.get("stream_url") or "").strip()
        key = (self.cfg.get("stream_key") or "").strip()
        if not url:
            raise RuntimeError("Falta la dirección del servidor. Se pone en Configuración > Transmisión.")
        scheme = url.split("://", 1)[0].lower() if "://" in url else ""
        if scheme in ("srt", "rist"):
            out_id = "ffmpeg_mpegts_muxer"
            if out_id not in self.available_outputs:
                raise RuntimeError("Este motor no trae la salida SRT.")
        else:
            out_id = "rtmp_output"
            if not key:
                raise RuntimeError("Falta la clave de transmisión. Se pone en Configuración > Transmisión.")

        self._ensure_encoders()
        service = Service.create("rtmp_custom", "adv_service", {"server": url, "key": key})
        out = Output.create(out_id, "adv_stream", {})
        try:
            out.set_video_encoder(self._venc)
            out.set_audio_encoder(self._aenc)
            out.set_service(service)
            out.set_reconnect_settings(retry_count=20, retry_sec=10)
            if not out.start():
                raise RuntimeError(out.last_error or "No se pudo iniciar la transmisión.")
        except Exception:
            out.release()
            service.release()
            self._release_encoders_if_idle()
            raise
        self.stream_output, self.stream_service, self.stream_started = out, service, time.time()
        log.info("Transmitiendo con %s", out_id)

    def stop_stream(self) -> None:
        out, self.stream_output = self.stream_output, None
        service, self.stream_service = self.stream_service, None
        if out is None:
            return
        try:
            out.stop(wait=True)
        finally:
            out.release()
            if service is not None:
                service.release()
            self._release_encoders_if_idle()
        log.info("Transmisión detenida")

    @property
    def recording(self) -> bool:
        return self.rec_output is not None

    @property
    def streaming(self) -> bool:
        return self.stream_output is not None

    def stream_stats(self) -> dict:
        out = self.stream_output
        if out is None:
            return {}
        try:
            return dict(dropped=int(out.frames_dropped), congestion=float(out.congestion),
                        reconnecting=bool(out.reconnecting))
        except Exception:
            return {}
