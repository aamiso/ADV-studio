"""Altas, bajas, nombres y guardado de inputs."""

from __future__ import annotations

import net_audio
from core.types import INPUT_TYPES
from core.types import Input
from core.types import MAX_AUDIO_INPUTS
import json
import logging

log = logging.getLogger("adv.engine")


class SourcesMixin:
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
        settings = dict(settings or {})
        if type_key == "video":
            settings.setdefault("clear_on_media_end", False)  # al terminar el video se queda el último cuadro, no negro
        source = Source.create(kind, f"{name} [{self._uid}]", settings)
        inp = Input(self._uid, type_key, name, source)
        try:
            from pylibobs._ffi import get_lib as _gl
            inp.has_audio = kind == "dshow_input" or bool(int(_gl().obs_get_source_output_flags(kind.encode())) & 2)
        except Exception:
            inp.has_audio = not spec["video"]
        inp.audio_enabled = inp.has_audio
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
                if inp.audio_enabled:
                    self._attach_meter(inp)
            else:
                used = {i.channel for i in self.inputs if i.channel}
                inp.channel = next(c for c in range(1, MAX_AUDIO_INPUTS + 1) if c not in used)
                get_lib().obs_set_output_source(inp.channel, source._ptr)
                self._attach_meter(inp)
                if type_key == "wifi":
                    inp.net = net_audio.Receiver(net_audio.pusher(source), int(settings.get("port") or net_audio.PORT))
        except Exception:
            try:
                source.release()
            except Exception:
                pass
            raise

        self.inputs.append(inp)
        if inp.audio_enabled:
            self._apply_volume(inp)
        log.info("Input agregado: %s (%s)", name, kind)

        if inp.is_video and not self.scenes:  # con escenas, el input se agrega a la escena elegida
            if self.program is None:
                self._set_program_direct(inp)
            elif self.preview is None:
                self.set_preview(inp)
        return inp

    def set_camera_active(self, inp: Input, on: bool) -> None:
        """Apaga o enciende el dispositivo de una cámara (la clave "active" de dshow_input).
        Apagar y encender reabre el dispositivo, que es lo que devuelve la señal congelada o negra."""
        inp.source.update({"active": bool(on)})

    # ------------------------------------------------------------------
    # Tamaño y posición, y capas (overlays)
    # ------------------------------------------------------------------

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
        if self.input_is_live(inp):
            raise RuntimeError("Ese input está en vivo. Cambia a otro antes de quitarlo.")
        self._drop_from_scenes(inp)
        for n, ov in enumerate(self.overlays):
            if ov and ov["inp"] is inp:
                self.clear_overlay(n)
        if inp is self.preview:
            self.set_preview(None)
        self._release_input(inp)
        self.inputs.remove(inp)
        log.info("Input quitado: %s", inp.name)

    def _release_input(self, inp: Input) -> None:
        from pylibobs._ffi import ffi, get_lib

        lib = get_lib()
        if inp.net is not None:  # antes de soltar la fuente: el hilo le está escribiendo
            inp.net.stop()
            inp.net = None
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
                            buses=((inp.audio_buses_saved if not inp.audio_enabled else inp.buses)
                                   if inp.has_audio else None), mono=inp.mono,
                            audio_enabled=bool(inp.audio_enabled), transform=dict(inp.transform)))
        return out

    def import_inputs(self, items: list[dict]) -> list[str]:
        """Recrea los inputs guardados. Devuelve los avisos de los que fallaron."""
        problems = []
        self._import_map = {}
        for n, it in enumerate(items):
            try:
                inp = self.add_input(it["type"], it.get("name"), it.get("settings") or {})
                self._import_map[n] = inp
                if "volume" in it and self.cfg.get("schema", 1) >= 2:  # versiones viejas guardaron 0 por error
                    self.set_input_volume(inp, float(it["volume"]))
                if it.get("muted"):
                    self.set_muted(inp, True)
                if inp.has_audio and it.get("mono"):
                    self.set_mono(inp, True)
                if inp.has_audio and isinstance(it.get("buses"), int):
                    self.set_buses(inp, it["buses"])
                if inp.has_audio and it.get("audio_enabled", True) is False:
                    self.set_input_audio_enabled(inp, False)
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
