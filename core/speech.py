"""Reconocimiento de voz local con Vosk. Todo corre en hilos propios: la interfaz solo lee eventos.

Vosk y sounddevice se importan al iniciar la escucha, así que la app abre igual aunque no estén instalados.
El modelo no viene incluido: se guarda en una carpeta de datos y se descarga solo si el usuario lo pide.
"""

from __future__ import annotations

import array
import json
import logging
import queue
import threading
import urllib.request
import zipfile
from pathlib import Path

try:  # con numpy la conversión de audio cuesta casi nada; sin él se usa el código lento de siempre
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

log = logging.getLogger("adv.speech")

MODEL_NAME = "vosk-model-small-es-0.42"  # español, unos 39 MB comprimido, ~300 MB de RAM
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
RATE = 16000
BLOCK = 4000  # 0,25 s de audio por bloque
MIN_FEED = 1920  # bytes (60 ms): se junta el audio en bloques así para no llamar a Vosk cien veces por segundo
QUIET = 0.012  # pico (0..1) por debajo del cual se considera silencio
HANG = 0.8  # segundos de silencio antes de dejar de alimentar a Vosk
PREROLL = 6  # bloques que se guardan en silencio para no cortar la primera sílaba


def model_ready(path: Path) -> bool:
    return (Path(path) / "am" / "final.mdl").is_file()


def download_model(dest: Path, progress=None, url: str = MODEL_URL, cancel: threading.Event | None = None) -> Path:
    """Descarga y descomprime el modelo en `dest`. Pensada para correr en un hilo. Lanza OSError si falla."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / (MODEL_NAME + ".zip.part")
    with urllib.request.urlopen(url, timeout=30) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 16):
            if cancel is not None and cancel.is_set():
                tmp.unlink(missing_ok=True)
                raise OSError("Descarga cancelada")
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    try:
        with zipfile.ZipFile(tmp) as z:
            for name in z.namelist():  # sin salir de la carpeta destino
                if not (dest / name).resolve().is_relative_to(dest.resolve()):
                    raise OSError("El archivo del modelo no es seguro.")
            z.extractall(dest)
    except zipfile.BadZipFile as exc:
        raise OSError("El archivo descargado está dañado.") from exc
    finally:
        tmp.unlink(missing_ok=True)
    if not model_ready(dest / MODEL_NAME):
        raise OSError("El modelo descargado no tiene el contenido esperado.")
    return dest / MODEL_NAME


def input_devices() -> list[tuple[int, str]]:
    """Micrófonos (índice, nombre) del sistema de audio por defecto. Lista vacía si no hay sounddevice."""
    try:
        import sounddevice as sd
        host = sd.default.hostapi
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                if d["max_input_channels"] > 0 and d["hostapi"] == host]
    except Exception:  # noqa: BLE001
        return []


def gain_for(sensitivity: int) -> float:
    """Sensibilidad 0 a 100 -> ganancia: 50 = sin cambio, 100 = x4, 0 = x0,25."""
    return 2 ** ((max(0, min(100, sensitivity)) - 50) / 25)


def apply_gain(data: bytes, gain: float) -> tuple[bytes, int]:
    """Aplica ganancia a audio int16 y devuelve (audio, pico 0..32767)."""
    if np is not None:
        a = np.frombuffer(data, dtype="<i2")
        if gain != 1.0:
            a = np.clip(a * gain, -32768, 32767).astype("<i2")
        return a.tobytes(), int(np.abs(a.astype(np.int32)).max()) if a.size else 0
    a = array.array("h")
    a.frombytes(data)
    if gain != 1.0:
        a = array.array("h", (max(-32768, min(32767, int(s * gain))) for s in a))
    return a.tobytes(), max((abs(s) for s in a), default=0)


class Resampler:
    """Convierte audio flotante mono de `rate_in` Hz a enteros de 16 bits a 16 kHz (interpolación lineal, con estado)."""

    def __init__(self, rate_in: int, rate_out: int = RATE) -> None:
        self.step = rate_in / rate_out
        self._pos, self._prev = 0.0, 0.0

    def process(self, x) -> bytes:
        if np is not None:
            buf = np.concatenate((np.array([self._prev], dtype=np.float32), np.asarray(x, dtype=np.float32)))
            n = len(buf)
            k = max(0, int(np.ceil((n - 1 - self._pos) / self.step)))
            pos = self._pos + self.step * np.arange(k)
            out = np.interp(pos, np.arange(n), buf)
            self._pos, self._prev = self._pos + self.step * k - (n - 1), float(buf[-1])
            return np.clip(out * 32767.0, -32768, 32767).astype("<i2").tobytes()
        buf = [self._prev, *x]
        n, pos, step, out = len(buf), self._pos, self.step, array.array("h")
        while pos < n - 1:
            i = int(pos)
            f = pos - i
            v = (buf[i] * (1.0 - f) + buf[i + 1] * f) * 32767.0
            out.append(max(-32768, min(32767, int(v))))
            pos += step
        self._pos, self._prev = pos - (n - 1), buf[-1]
        return out.tobytes()


def mix_to_mono(planes: list[bytes]):
    """Promedia los canales (listas de bytes float32) en uno solo."""
    if np is not None:
        chans = [np.frombuffer(p[: len(p) // 4 * 4], dtype=np.float32) for p in planes]
        if len(chans) == 1:
            return chans[0]
        n = min(len(c) for c in chans)
        return np.mean([c[:n] for c in chans], axis=0, dtype=np.float32)
    chans = []
    for p in planes:
        a = array.array("f")
        a.frombytes(p[: len(p) // 4 * 4])
        chans.append(a)
    if len(chans) == 1:
        return chans[0]
    n = min(len(c) for c in chans)
    return [sum(vals) / len(chans) for vals in zip(*(c[:n] for c in chans))]


class SourceFeed:
    """Escucha un input de audio del mezclador con la misma toma de audio de libobs que usan los medidores.
    No abre el micrófono otra vez. El hilo de audio solo copia bytes: la conversión se hace en el hilo de voz."""

    def __init__(self, source, push) -> None:
        self.source, self.push, self.rate, self._cb = source, push, 44100, None

    def __enter__(self):
        from pylibobs._ffi import ffi, get_lib

        lib = get_lib()
        try:
            oai = ffi.new("struct obs_audio_info *")
            if lib.obs_get_audio_info(oai):
                self.rate = int(oai.samples_per_sec) or 44100
        except Exception:  # noqa: BLE001
            pass

        @ffi.callback("void(void *, obs_source_t *, const struct audio_data *, bool)")
        def cb(_param, src, audio, _muted):
            try:
                frames = int(audio.frames)
                if frames <= 0:
                    return
                n = 2 if int(lib.obs_source_get_speaker_layout(src)) >= 2 else 1
                self.push([bytes(ffi.buffer(audio.data[i], frames * 4)) for i in range(n) if audio.data[i] != ffi.NULL])
            except Exception:  # noqa: BLE001  (hilo de audio de libobs)
                pass

        self._cb = cb
        lib.obs_source_add_audio_capture_callback(self.source._ptr, cb, ffi.NULL)
        return self

    def __exit__(self, *exc):
        if self._cb is not None:
            from pylibobs._ffi import ffi, get_lib

            try:
                get_lib().obs_source_remove_audio_capture_callback(self.source._ptr, self._cb, ffi.NULL)
            finally:
                self._cb = None
        return False


class SpeechEngine:
    """Eventos para la interfaz (se leen con poll()):
    ("status", texto) ("level", 0..1) ("partial", texto) ("final", texto, inicio, fin, palabras, confianza) ("error", texto)
    """

    def __init__(self, model_dir: Path, device: int | None = None, sensitivity: int = 50, *,
                 source=None, recognizer_factory=None, stream_factory=None, gate: bool = False) -> None:
        """`source`: input de audio de libobs a escuchar (recomendado, no duplica el micrófono).
        Sin `source` se abre `device` directamente con sounddevice."""
        self.model_dir, self.device, self.sensitivity, self.source = Path(model_dir), device, sensitivity, source
        self.gate = gate  # en silencio no se le pasa audio a Vosk (ahorra mucho CPU)
        self._resampler: Resampler | None = None
        self._rec_factory, self._stream_factory = recognizer_factory, stream_factory
        self._events: queue.Queue = queue.Queue()
        self._audio: queue.Queue = queue.Queue(maxsize=40)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="voz", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def poll(self, limit: int = 50) -> list[tuple]:
        out = []
        while len(out) < limit:
            try:
                out.append(self._events.get_nowait())
            except queue.Empty:
                break
        return out

    def _emit(self, *ev) -> None:
        self._events.put(ev)

    # -- hilo de trabajo ---------------------------------------------------------
    def _make(self):
        if self._rec_factory:
            return self._rec_factory(), self._stream_factory(self._callback)
        if not model_ready(self.model_dir):
            raise RuntimeError("Falta el modelo de voz. Descárgalo o elige su carpeta en la pestaña Voz.")
        try:
            import vosk
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(f"Falta un componente de voz: {exc.name}. Instala vosk y sounddevice.") from exc
        vosk.SetLogLevel(-1)
        rec = vosk.KaldiRecognizer(vosk.Model(str(self.model_dir)), RATE)
        rec.SetWords(True)
        if self.source is not None:
            feed = SourceFeed(self.source, self._callback)
            self._resampler = Resampler(44100)  # se corrige con la frecuencia real al conectar
            return rec, feed
        stream = sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, device=self.device, channels=1, dtype="int16",
                                   callback=lambda data, frames, t, status: self._callback(bytes(data)))
        return rec, stream

    def _callback(self, data) -> None:
        try:
            self._audio.put_nowait(data)  # nunca bloquea el hilo de audio: si va atrasado, descarta
        except queue.Full:
            pass

    def _run(self) -> None:
        try:
            self._emit("status", "Cargando modelo de voz…")
            rec, stream = self._make()
            with stream:
                if isinstance(stream, SourceFeed):
                    self._resampler = Resampler(stream.rate)
                self._emit("status", "Escuchando")
                self._loop(rec)
        except RuntimeError as exc:  # falta modelo o componente: es un aviso, no un fallo
            log.warning("Voz no disponible: %s", exc)
            self._emit("error", str(exc))
        except Exception as exc:  # noqa: BLE001
            log.exception("Fallo el reconocimiento de voz")
            self._emit("error", str(exc))
        self._emit("status", "Detenido")

    def _loop(self, rec) -> None:
        last_partial = ""
        pending = bytearray()
        preroll: list[bytes] = []
        active, quiet = not self.gate, 0.0
        while not self._stop.is_set():
            try:
                raw = self._audio.get(timeout=0.2)
            except queue.Empty:
                raw = None
            if raw is not None:
                if isinstance(raw, list):  # planos float32 de libobs -> 16 kHz, 16 bits, mono
                    raw = self._resampler.process(mix_to_mono(raw))
                pending += raw
                if len(pending) < MIN_FEED:
                    continue
            elif not pending:
                continue
            data, peak = apply_gain(bytes(pending), gain_for(self.sensitivity))
            pending.clear()
            self._emit("level", peak / 32767)
            if self.gate:
                secs = len(data) / 2 / RATE
                if peak / 32767 >= QUIET:
                    quiet = 0.0
                    if not active:  # vuelve el sonido: se le da primero lo último que se guardó
                        active = True
                        for old in preroll:
                            rec.AcceptWaveform(old)
                        preroll.clear()
                elif active:
                    quiet += secs
                    if quiet >= HANG:  # silencio largo: se cierra la frase y se deja descansar a Vosk
                        active = False
                        self._final(rec, json.loads(rec.FinalResult()))
                        if last_partial:
                            last_partial = ""
                            self._emit("partial", "")
                if not active:
                    preroll.append(data)
                    del preroll[:-PREROLL]
                    continue
            if rec.AcceptWaveform(data):
                self._final(rec, json.loads(rec.Result()))
                last_partial = ""
            else:
                p = json.loads(rec.PartialResult()).get("partial", "")
                if p != last_partial:
                    last_partial = p
                    self._emit("partial", p)

    def _final(self, rec, r: dict) -> None:
        words = [{"word": w["word"], "start": w["start"], "end": w["end"], "conf": w.get("conf", 1.0)}
                 for w in r.get("result", [])]
        if r.get("text"):
            conf = sum(w["conf"] for w in words) / len(words) if words else 1.0
            self._emit("final", r["text"], words[0]["start"] if words else 0.0,
                       words[-1]["end"] if words else 0.0, words, conf)
