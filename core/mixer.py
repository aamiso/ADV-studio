"""Audio: volumen, silencio, escuchar, medidores y buses."""

from __future__ import annotations

from audio import AUDIO_BUSES, ROUTE_DEFAULT, monitor_wants, set_route
from audio import FLOOR_DB, LevelTap
from audio import post_fader
from core.types import Input
import logging

log = logging.getLogger("adv.engine")


class MixerMixin:
    def _attach_meter(self, inp: Input) -> None:
        """Medidor propio (el que se muestra) y VolumeMeter de libobs (solo para comparar en el log)."""
        from pylibobs import VolumeMeter

        try:
            self.set_buses(inp, ROUTE_DEFAULT)
        except Exception:
            log.exception("No se pudo asignar la mezcla de %s", inp.name)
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
    def set_input_audio_enabled(self, inp: Input, enabled: bool) -> None:
        """Activa o quita el canal de audio de un input de video sin eliminar su video."""
        if not inp.is_video or not inp.has_audio:
            raise RuntimeError("Solo se puede cambiar el audio de un input de video que tenga audio.")

        enabled = bool(enabled)
        if inp.audio_enabled == enabled:
            return

        if not enabled:
            inp.audio_buses_saved = inp.buses if inp.buses is not None else self.get_buses(inp)
            self.set_buses(inp, 0)
            inp.audio_enabled = False
            inp.solo = False
            inp.gain = 0.0
            inp.source.volume = 0.0
            try:
                inp.source.monitoring_enabled = False
            except Exception:
                log.exception("No se pudo desactivar el monitoreo de %s", inp.name)
            if inp.tap is not None:
                try:
                    inp.tap.detach()
                except Exception:
                    log.exception("No se pudo liberar el medidor de %s", inp.name)
                inp.tap = None
            if inp.meter is not None:
                try:
                    inp.meter.release()
                except Exception:
                    log.exception("No se pudo liberar VolumeMeter de %s", inp.name)
                inp.meter = None
        else:
            inp.audio_enabled = True
            self._attach_meter(inp)
            buses = inp.audio_buses_saved
            self.set_buses(inp, buses if buses is not None else ROUTE_DEFAULT)
            inp.audio_buses_saved = None
            self._apply_volume(inp)

        self.sync_monitoring()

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
            if inp.audio_enabled:
                self._apply_volume(inp)

    def set_muted(self, inp: Input, on: bool) -> None:
        inp.source.muted = bool(on)
        self._apply_volume(inp)  # silenciar también baja el volumen a 0, así no se cuela por la transición
        self.sync_monitoring()

    def set_mono(self, inp: Input, on: bool) -> None:
        """Mezcla izquierdo y derecho en uno solo: suena igual en los dos oídos."""
        from pylibobs._ffi import get_lib

        lib, p = get_lib(), inp.source._ptr
        flags = int(lib.obs_source_get_flags(p))
        lib.obs_source_set_flags(p, (flags | 2) if on else (flags & ~2))  # 2 = OBS_SOURCE_FLAG_FORCE_MONO
        inp.mono = bool(on)

    def set_solo(self, inp: Input, on: bool) -> None:
        """Solo: oír solo este canal por los audífonos. No cambia lo que se graba ni se transmite."""
        inp.solo = bool(on)
        self.sync_monitoring()

    def set_route(self, inp: Input, bus: int, on: bool) -> None:
        """Manda (o quita) este canal a un bus: 0 = Master, 1 = A, 2 = B."""
        cur = inp.buses if inp.buses is not None else self.get_buses(inp)
        self.set_buses(inp, set_route(cur, bus, on))

    def bus_level_db(self, bus: int) -> float:
        return self._master_db if bus == 0 else self._bus_db.get(bus, FLOOR_DB)

    def set_listen(self, on: bool) -> None:
        self.master_listen = bool(on)
        self.sync_monitoring()

    def sync_monitoring(self) -> None:
        """Lo que escuchas es lo que sale: solo canales con sonido que van en la mezcla y no están silenciados."""
        live = self.live_inputs()
        any_solo = any(i.solo for i in self.inputs if i.audio_enabled)
        for inp in self.inputs:
            if not inp.audio_enabled:
                continue
            goes_out = (not inp.is_video) or any(inp is i for i in live)
            want = monitor_wants(any_solo, inp.solo, self.master_listen, goes_out, bool(inp.source.muted))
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
        for b, tap in self.bus_taps.items():
            self._bus_db[b] = tap.tap.read()

    def master_level_db(self) -> float:
        """Nivel real de la mezcla que sale (lo que se graba y transmite)."""
        return self._master_db

    def audio_report(self) -> list[str]:
        """Líneas de diagnóstico: qué entrega cada fuente y qué ve cada medidor."""
        lines = []
        for inp in self.inputs:
            if not inp.audio_enabled:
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
