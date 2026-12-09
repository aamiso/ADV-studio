"""Inputs de red (SRT, RTSP, RTMP, HLS...) con el origen de medios de libobs (ffmpeg_source)."""

from __future__ import annotations

STREAM_KINDS = [
    ("srt", "SRT (conectar a un servidor)"),
    ("srt_listen", "SRT (esperar la conexión)"),
    ("rtsp_tcp", "RTSP sobre TCP"),
    ("rtsp_udp", "RTSP sobre UDP"),
    ("rtmp", "RTMP"),
    ("http", "HLS / HTTP"),
    ("other", "UDP u otro"),
]
_PREFIX = {"srt": "srt://", "srt_listen": "srt://", "rtsp_tcp": "rtsp://", "rtsp_udp": "rtsp://",
           "rtmp": "rtmp://", "http": "http://"}
PLACEHOLDER = {"srt": "srt://servidor:9000", "srt_listen": "srt://0.0.0.0:9000", "rtsp_tcp": "rtsp://usuario:clave@192.168.1.20/stream",
               "rtsp_udp": "rtsp://192.168.1.20/stream", "rtmp": "rtmp://servidor/app/clave",
               "http": "https://servidor/lista.m3u8", "other": "udp://@:1234"}


def normalize_url(kind: str, url: str) -> str:
    url = url.strip()
    if url and "://" not in url and kind in _PREFIX:
        url = _PREFIX[kind] + url
    if kind == "srt_listen" and url and "mode=" not in url:
        url += ("&" if "?" in url else "?") + "mode=listener"
    return url


def stream_settings(kind: str, url: str, buffer_mb: int = 2, low_latency: bool = False) -> dict:
    opts = []
    if kind == "rtsp_tcp":
        opts.append("rtsp_transport=tcp")
    elif kind == "rtsp_udp":
        opts.append("rtsp_transport=udp")
    if low_latency:
        opts.append("fflags=nobuffer")
    return {
        "is_local_file": False,
        "input": normalize_url(kind, url),
        "buffering_mb": 1 if low_latency else int(buffer_mb),
        "ffmpeg_options": " ".join(opts),
        "hw_decode": True,
        "restart_on_activate": False,
        "close_when_inactive": False,
    }
