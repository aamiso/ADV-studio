"""Guardado de la configuración y de los inputs (para que todo quede como lo dejaste)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("adv.config")

STREAM_PRESETS = {
    "YouTube": "rtmp://a.rtmp.youtube.com/live2",
    "Facebook": "rtmps://live-api-s.facebook.com:443/rtmp/",
    "SRT (dirección propia)": "srt://",
    "Otro": "",
}

DEFAULTS = {
    "resolution": "1280x720",
    "fps": 30,
    "video_bitrate": 4000,
    "video_encoder": "x264",      # "x264" (procesador) o "gpu" (tarjeta gráfica si hay; si no, x264)
    "x264_preset": "veryfast",
    "audio_bitrate": 160,
    "stream_preset": "YouTube",
    "stream_url": STREAM_PRESETS["YouTube"],
    "stream_key": "",
    "record_dir": str(Path.home() / "Videos" / "Cultos"),
    "transition": "fade",
    "transition_ms": 500,
}


def config_dir() -> Path:
    base = os.environ.get("APPDATA")
    path = Path(base) / "ADV-Transmiter-Studio" if base else Path.home() / ".adv-transmiter-studio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _file() -> Path:
    return config_dir() / "config.json"


def load() -> tuple[dict, list[dict]]:
    cfg = dict(DEFAULTS)
    inputs: list[dict] = []
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        cfg.update(data.get("config", {}))
        inputs = list(data.get("inputs", []))
    except FileNotFoundError:
        pass
    except Exception:
        log.exception("No se pudo leer la configuración, se usan los valores por defecto")
    return cfg, inputs


def save(cfg: dict, inputs: list[dict]) -> None:
    try:
        tmp = _file().with_suffix(".tmp")
        tmp.write_text(json.dumps({"config": cfg, "inputs": inputs}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(_file())
    except Exception:
        log.exception("No se pudo guardar la configuración")
