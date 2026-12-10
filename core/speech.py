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

log = logging.getLogger("adv.speech")

MODEL_NAME = "vosk-model-small-es-0.42"  # español, unos 39 MB comprimido, ~300 MB de RAM
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
RATE = 16000
BLOCK = 4000  # 0,25 s de audio por bloque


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
    a = array.array("h")
    a.frombytes(data)
    if gain != 1.0:
        a = array.array("h", (max(-32768, min(32767, int(s * gain))) for s in a))
    return a.tobytes(), max((abs(s) for s in a), default=0)


class SpeechEngine:
    """Eventos para la interfaz (se leen con poll()):
    ("status", texto) ("level", 0..1) ("partial", texto) ("final", texto, inicio, fin, palabras, confianza) ("error", texto)
    """

    def __init__(self, model_dir: Path, device: int | None = None, sensitivity: int = 50, *,
                 recognizer_factory=None, stream_factory=None) -> None:
        self.model_dir, self.device, self.sensitivity = Path(model_dir), device, sensitivity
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
        stream = sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, device=self.device, channels=1, dtype="int16",
                                   callback=lambda data, frames, t, status: self._callback(bytes(data)))
        return rec, stream

    def _callback(self, data: bytes) -> None:
        try:
            self._audio.put_nowait(data)  # nunca bloquea el hilo de audio: si va atrasado, descarta
        except queue.Full:
            pass

    def _run(self) -> None:
        try:
            self._emit("status", "Cargando modelo de voz…")
            rec, stream = self._make()
            with stream:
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
        while not self._stop.is_set():
            try:
                raw = self._audio.get(timeout=0.2)
            except queue.Empty:
                continue
            data, peak = apply_gain(raw, gain_for(self.sensitivity))
            self._emit("level", peak / 32767)
            if rec.AcceptWaveform(data):
                r = json.loads(rec.Result())
                words = [{"word": w["word"], "start": w["start"], "end": w["end"], "conf": w.get("conf", 1.0)}
                         for w in r.get("result", [])]
                if r.get("text"):
                    conf = sum(w["conf"] for w in words) / len(words) if words else 1.0
                    self._emit("final", r["text"], words[0]["start"] if words else 0.0,
                               words[-1]["end"] if words else 0.0, words, conf)
                last_partial = ""
            else:
                p = json.loads(rec.PartialResult()).get("partial", "")
                if p != last_partial:
                    last_partial = p
                    self._emit("partial", p)
