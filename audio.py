"""Medición de audio propia, para saber con certeza qué entrega cada fuente.

El medidor usa el callback de audio de cada fuente (lo que libobs le entrega, antes del volumen)
y aplica el volumen del canal por nuestra cuenta. No depende de obs_volmeter. El VolumeMeter
se conserva solo como segunda medición para comparar en el log.
"""

from __future__ import annotations

import logging
import math

import numpy as np

log = logging.getLogger("adv.audio")

FLOOR_DB = -100.0
AUDIO_BUSES = 6  # libobs tiene 6 mezclas (pistas) de audio
BUS_NAMES = ("M", "A", "B")  # las tres que usa la app: mezcla 1 (Master), 2 (A) y 3 (B)
ROUTE_DEFAULT = 0b001        # cada fuente nueva va solo al Master


def set_route(mask: int, bus: int, on: bool) -> int:
    """Enciende o apaga un bus en la máscara de mezclas de una fuente."""
    return (mask | (1 << bus)) if on else (mask & ~(1 << bus))


def monitor_wants(any_solo: bool, solo: bool, listen: bool, goes_out: bool, muted: bool) -> bool:
    """¿Se oye este canal por los audífonos? Con algún Solo activo suena solo lo que tiene Solo."""
    return solo if any_solo else (listen and goes_out and not muted)


def peak_of(samples) -> float:
    """Pico absoluto de una secuencia de floats (memoryview, array o lista)."""
    if not len(samples):
        return 0.0
    if getattr(samples, "itemsize", 0) == 4:  # float32 en memoria (lo que entrega libobs): numpy no copia ni recorre en Python
        a = np.frombuffer(samples, dtype=np.float32)
        return float(max(a.max(), -a.min()))
    return max(abs(max(samples)), abs(min(samples)))  # lista u otro tipo


def db_of(peak: float) -> float:
    return 20.0 * math.log10(peak) if peak > 1e-5 else FLOOR_DB


def post_fader(db: float, gain: float) -> float:
    """Nivel después del volumen (gain lineal). Con gain 0 (silenciado) no hay nivel."""
    if gain <= 0 or db <= FLOOR_DB:
        return FLOOR_DB
    return max(db + 20.0 * math.log10(gain), FLOOR_DB)


class LevelTap:
    """Pico de lo que entrega una fuente de audio. read() devuelve el pico desde la última lectura."""

    def __init__(self, source=None) -> None:
        self.calls = 0
        self.layout = -1
        self._pk = 0.0
        self._source, self._cb = source, None
        if source is not None:
            self._attach()

    def push(self, peak: float) -> None:
        self.calls += 1
        if peak > self._pk:
            self._pk = peak

    def read(self) -> float:
        pk, self._pk = self._pk, 0.0
        return db_of(pk)

    def _attach(self) -> None:
        from pylibobs._ffi import ffi, get_lib

        lib = get_lib()

        @ffi.callback("void(void *, obs_source_t *, const struct audio_data *, bool)")
        def cb(_param, src, audio, _muted):
            try:
                frames = int(audio.frames)
                if frames <= 0:
                    return
                # Solo los primeros `canales` punteros son válidos; con el diseño sin resolver, solo el 0.
                self.layout = int(lib.obs_source_get_speaker_layout(src))
                peak = 0.0
                for i in range(2 if self.layout >= 2 else 1):
                    ptr = audio.data[i]
                    if ptr != ffi.NULL:
                        peak = max(peak, peak_of(memoryview(ffi.buffer(ptr, frames * 4)).cast("f")))
                self.push(peak)
            except Exception:  # estamos en el hilo de audio de libobs
                pass

        self._cb = cb
        lib.obs_source_add_audio_capture_callback(self._source._ptr, cb, ffi.NULL)

    def detach(self) -> None:
        if self._cb is None:
            return
        from pylibobs._ffi import ffi, get_lib

        try:
            get_lib().obs_source_remove_audio_capture_callback(self._source._ptr, self._cb, ffi.NULL)
        finally:
            self._cb = None


class MasterTap:
    """Nivel real de la mezcla que sale (la que se graba y se transmite), pista 1 de libobs."""

    def __init__(self, mix_idx: int = 0) -> None:
        from pylibobs import add_raw_audio_callback

        self.tap = LevelTap()
        self.mix_idx = mix_idx

        def fn(_mix, planes, _frames, _ts):
            peak = 0.0
            for plane in planes:
                if plane:
                    peak = max(peak, peak_of(memoryview(plane).cast("f")))
            self.tap.push(peak)

        self._handle = add_raw_audio_callback(fn, mix_idx)

    def detach(self) -> None:
        from pylibobs import remove_raw_audio_callback

        if self._handle is not None:
            remove_raw_audio_callback(self._handle, self.mix_idx)
            self._handle = None
