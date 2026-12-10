"""Presets de producción: volúmenes, rutas de audio, overlays y salidas, guardados por nombre de input."""

from __future__ import annotations

import json
import re
from pathlib import Path


def safe_name(name: str) -> str:
    return re.sub(r"[^\w .-]", "", name, flags=re.UNICODE).strip()[:60]


def snapshot(e) -> dict:
    return {
        "master_volume": e.master_volume,
        "stream_bus": int(e.cfg.get("stream_bus", 0)),
        "rec_bus": int(e.cfg.get("rec_bus", 0)),
        "overlay_cfg": [dict(s) for s in e.overlay_settings],
        "overlays": [e.overlay_input(n).name if e.overlay_input(n) else None for n in range(len(e.overlays))],
        "audio": [dict(name=i.name, volume=float(i.vol), muted=bool(i.source.muted),
                       buses=i.buses if i.buses is not None else 1, mono=bool(i.mono))
                  for i in e.inputs if i.audio_enabled],
    }


def apply(e, d: dict) -> list[str]:
    """Aplica el preset a lo que existe. Devuelve avisos de lo que no encontró (nunca crea inputs)."""
    notes = []
    by_name = {i.name: i for i in e.inputs}
    if "master_volume" in d:
        e.set_master_volume(float(d["master_volume"]))
    for k in ("stream_bus", "rec_bus"):
        if d.get(k) in (0, 1, 2):
            e.cfg[k] = d[k]
    for a in d.get("audio") or []:
        inp = by_name.get(a.get("name"))
        if inp is None or not inp.audio_enabled:
            notes.append(f"No existe el canal de audio «{a.get('name')}».")
            continue
        e.set_input_volume(inp, float(a.get("volume", 1.0)))
        e.set_muted(inp, bool(a.get("muted")))
        if isinstance(a.get("buses"), int):
            e.set_buses(inp, a["buses"])
        e.set_mono(inp, bool(a.get("mono")))
    for n, s in enumerate(d.get("overlay_cfg") or []):
        if n < len(e.overlays) and isinstance(s, dict):
            e.set_overlay_options(n, **{k: s[k] for k in ("pos", "size", "key", "ms") if k in s})
    for n, name in enumerate(d.get("overlays") or []):
        if n < len(e.overlays) and name:
            inp = by_name.get(name)
            if inp is not None and inp.is_video:
                e.set_overlay(n, inp)
            else:
                notes.append(f"No existe el input «{name}» del overlay {n + 1}.")
    return notes


def save(folder: Path, name: str, data: dict) -> Path:
    name = safe_name(name)
    if not name:
        raise ValueError("Escribe un nombre para el preset.")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def names(folder: Path) -> list[str]:
    return sorted(p.stem for p in folder.glob("*.json")) if folder.is_dir() else []


def load(folder: Path, name: str) -> dict:
    return json.loads((folder / f"{safe_name(name)}.json").read_text(encoding="utf-8"))


def delete(folder: Path, name: str) -> None:
    (folder / f"{safe_name(name)}.json").unlink(missing_ok=True)
