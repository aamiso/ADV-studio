"""Grabación y transmisión."""

from __future__ import annotations

from pathlib import Path
import logging
import time

log = logging.getLogger("adv.engine")


X264_PRESETS = ("veryfast", "superfast", "ultrafast")  # de menos a más rápido (más rápido = menos CPU y algo menos de calidad)


def video_encoder_plan(cfg: dict, available) -> list[tuple[str, dict]]:
    """Codificadores a intentar, en orden: con "gpu" primero los de la tarjeta gráfica que existan (NVIDIA,
    Intel, AMD) y siempre x264 al final como respaldo. Los nombres y ajustes de GPU siguen a OBS; no se
    probaron en una tarjeta real desde aquí."""
    kbps = int(cfg.get("video_bitrate", 4000))
    base = {"rate_control": "CBR", "bitrate": kbps, "keyint_sec": 2, "profile": "high"}
    preset = cfg.get("x264_preset", "veryfast")
    plan = []
    if cfg.get("video_encoder", "x264") == "gpu":
        for enc, extra in (("obs_nvenc_h264_tex", {"preset2": "p5"}),
                           ("obs_qsv11_v2", {"target_usage": "balanced"}),
                           ("h264_texture_amf", {"preset": "balanced"})):
            if enc in available:
                plan.append((enc, {**base, **extra}))
    plan.append(("obs_x264", {**base, "preset": preset if preset in X264_PRESETS else "veryfast"}))
    return plan


class OutputsMixin:
    def _ensure_encoders(self) -> None:
        """Un solo encoder compartido por grabación y transmisión (menos CPU)."""
        from pylibobs import VideoEncoder, enum_encoder_types

        if self._venc is not None:
            return
        available = set(enum_encoder_types())
        if "obs_x264" not in available:
            raise RuntimeError("No se encontró el encoder de video (x264) en el motor.")
        for enc, settings in video_encoder_plan(self.cfg, available):
            try:
                self._venc = VideoEncoder.create(enc, "adv_video", settings)
                log.info("Encoder de video: %s", enc)
                return
            except Exception:  # noqa: BLE001  si el de la tarjeta falla, se sigue con x264
                log.exception("No se pudo crear el encoder %s", enc)
        raise RuntimeError("No se pudo crear ningún encoder de video. Revisa log.txt.")

    def _audio_encoder(self, bus: int):
        """Encoder de audio de una mezcla (0 = Master, 1 = A, 2 = B). Si grabación y transmisión usan la
        misma mezcla comparten encoder; si usan distinta, cada una lleva la suya."""
        from pylibobs import AudioEncoder

        bus = bus if bus in (0, 1, 2) else 0
        if bus not in self._aencs:
            self._aencs[bus] = AudioEncoder.create("ffmpeg_aac", f"adv_audio_{bus}",
                                                   {"bitrate": int(self.cfg.get("audio_bitrate", 160))}, mixer_idx=bus)
        return self._aencs[bus]

    def _release_encoders_if_idle(self) -> None:
        if self.rec_output is None and self.stream_output is None:
            for enc in (self._venc, *self._aencs.values()):
                try:
                    if enc is not None:
                        enc.release()
                except Exception:
                    pass
            self._venc = None
            self._aencs = {}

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
            out.set_audio_encoder(self._audio_encoder(int(self.cfg.get("rec_bus", 0))))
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
            out.set_audio_encoder(self._audio_encoder(int(self.cfg.get("stream_bus", 0))))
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
