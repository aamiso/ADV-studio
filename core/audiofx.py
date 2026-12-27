"""Efectos de audio por canal, con los filtros que trae libobs (los mismos que usa OBS).

Cada efecto es un filtro del input llamado «adv:<clave>». Así se encuentra siempre por su nombre, se puede apagar sin
perder sus ajustes, y el guardado de filtros que ya tiene la app lo conserva sin código extra. Los ajustes finos se
cambian en la ventana de filtros que ya existe. Los identificadores y las claves de ajustes son los de OBS 30;
si tu libobs no trae un filtro, ese efecto aparece desactivado."""

from __future__ import annotations

import json
import logging

log = logging.getLogger("adv.audiofx")

PREFIX = "adv:"
# clave -> (etiqueta, ids de libobs en orden de preferencia, ajustes al crearlo)
FX: dict[str, tuple[str, tuple[str, ...], dict]] = {
    "denoise": ("Reducir ruido", ("noise_suppress_filter_v2", "noise_suppress_filter"), {}),
    "gate": ("Puerta de ruido", ("noise_gate_filter",), {}),
    "compressor": ("Compresor", ("compressor_filter",), {}),
    "limiter": ("Limitador", ("limiter_filter",), {}),
    "gain": ("Ganancia", ("gain_filter",), {"db": 6.0}),
    "delay": ("Retraso", ("async_delay_filter",), {"delay_ms": 0}),
    "eq": ("Ecualizador", ("basic_eq_filter",), {"low": 0.0, "mid": 0.0, "high": 0.0}),
}
EQ_BANDS = ("low", "mid", "high")  # graves, medios, agudos en dB
DUCK = "duck"  # compresor con cadena lateral: baja este canal cuando suena otro (la música bajo la voz)
DUCK_SETTINGS = {"ratio": 8.0, "threshold": -28.0, "attack_time": 10, "release_time": 800, "output_gain": 0.0}
COMPRESSOR_IDS = FX["compressor"][1]


def _filter_cls():
    from pylibobs import Filter

    return Filter


def _enum() -> list[str]:
    from pylibobs import enum_filter_types

    return enum_filter_types()


def available() -> set[str]:
    """Claves de los efectos que esta instalación de libobs sí trae."""
    try:
        ids = set(_enum())
    except Exception:  # noqa: BLE001
        log.exception("No se pudo leer la lista de filtros de libobs")
        return set()
    return {k for k, (_, kinds, _d) in FX.items() if any(i in ids for i in kinds)}


def _kind(kinds: tuple[str, ...]) -> str | None:
    try:
        ids = set(_enum())
    except Exception:  # noqa: BLE001
        return None
    return next((k for k in kinds if k in ids), None)


def _get(source, name: str):
    return source.get_filter_by_name(PREFIX + name)  # trae una referencia: quien lo pide la suelta


def _create(source, name: str, kinds: tuple[str, ...], settings: dict):
    kind = _kind(kinds)
    if kind is None:
        raise RuntimeError("Tu libobs no trae este filtro")
    flt = _filter_cls().create(kind, PREFIX + name, dict(settings))
    source.add_filter(flt)
    return flt


def is_on(source, name: str) -> bool:
    f = _get(source, name)
    if f is None:
        return False
    try:
        return bool(f.enabled)
    finally:
        f.release()


def set_on(source, name: str, on: bool, kinds: tuple[str, ...] | None = None, settings: dict | None = None) -> None:
    """Enciende o apaga un efecto. La primera vez lo crea; después solo lo activa o desactiva y no pierde sus ajustes."""
    f = _get(source, name)
    try:
        if f is None:
            if not on:
                return
            kinds = kinds or FX[name][1]
            f = _create(source, name, kinds, FX[name][2] if settings is None and name in FX else (settings or {}))
        f.enabled = bool(on)
    finally:
        if f is not None:
            f.release()


def get_delay(source) -> int:
    f = _get(source, "delay")
    if f is None:
        return 0
    try:
        return int(json.loads(f.get_settings().to_json()).get("delay_ms", 0)) if f.enabled else 0
    except (ValueError, TypeError):
        return 0
    finally:
        f.release()


def set_delay(source, ms: int) -> None:
    """Retrasa el audio de este canal (para alinearlo con el video). 0 lo apaga."""
    ms = max(0, min(int(ms), 5000))
    f = _get(source, "delay")
    try:
        if f is None:
            if ms == 0:
                return
            f = _create(source, "delay", FX["delay"][1], {"delay_ms": ms})
        else:
            f.update({"delay_ms": ms})
        f.enabled = ms > 0
    finally:
        if f is not None:
            f.release()


def get_eq(source) -> dict[str, float]:
    """Graves, medios y agudos en dB (0 si no hay ecualizador activo)."""
    f = _get(source, "eq")
    flat = dict.fromkeys(EQ_BANDS, 0.0)
    if f is None:
        return flat
    try:
        if not f.enabled:
            return flat
        d = json.loads(f.get_settings().to_json())
        return {b: float(d.get(b, 0.0)) for b in EQ_BANDS}
    except (ValueError, TypeError):
        return flat
    finally:
        f.release()


def set_eq(source, low: float, mid: float, high: float) -> None:
    """Ecualiza este canal en tres bandas (-20 a +20 dB). Todo en 0 lo apaga."""
    vals = {b: max(-20.0, min(20.0, float(v))) for b, v in zip(EQ_BANDS, (low, mid, high))}
    f = _get(source, "eq")
    try:
        if f is None:
            if not any(vals.values()):
                return
            f = _create(source, "eq", FX["eq"][1], vals)
        else:
            f.update(vals)
        f.enabled = any(vals.values())
    finally:
        if f is not None:
            f.release()


def get_duck(source) -> str | None:
    """Nombre del canal que hace bajar a este, o None si no hay ducking."""
    f = _get(source, DUCK)
    if f is None:
        return None
    try:
        if not f.enabled:
            return None
        return json.loads(f.get_settings().to_json()).get("sidechain_source") or None
    except (ValueError, TypeError):
        return None
    finally:
        f.release()


def set_duck(source, trigger_name: str | None) -> None:
    """Este canal baja cuando suena `trigger_name` (por ejemplo la música cuando habla el micrófono). None lo quita."""
    f = _get(source, DUCK)
    try:
        if trigger_name is None:
            if f is not None:
                f.enabled = False
            return
        settings = dict(DUCK_SETTINGS, sidechain_source=trigger_name)
        if f is None:
            f = _create(source, DUCK, COMPRESSOR_IDS, settings)
        else:
            f.update(settings)
        f.enabled = True
    finally:
        if f is not None:
            f.release()
