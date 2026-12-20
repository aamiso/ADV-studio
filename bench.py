"""Medición interna de rendimiento (etapa 1 de Performance Engineering).

Apagada por defecto: no hace nada si no se activa con --bench, la variable ADV_BENCH=1 o la opción
"Registrar rendimiento" del launcher. Solo lee; no cambia ningún ajuste de la aplicación.

- Un archivo CSV por sesión, una fila por segundo (carpeta "mediciones" junto al programa).
- Un archivo .json con los datos fijos de la sesión: equipo, libobs, encoders y lo que no se pudo medir.
- Los valores de libobs se leen en el hilo de la interfaz (un lector por segundo). El contador de GPU de Windows
  corre en su propio hilo, porque consultar todos los procesos puede tardar unos milisegundos.
- Nada se ejecuta en los hilos de audio ni de video de libobs: solo se leen contadores que ya existían.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("adv.bench")

COLUMNS = [
    "t_s", "hora", "etiqueta",
    "cpu_app_pct", "cpu_total_pct", "ram_app_ws_mb", "ram_app_commit_mb", "ram_total_pct", "ram_total_usada_mb",
    "gpu_app_3d_pct", "gpu_app_enc_pct", "gpu_total_3d_pct", "gpu_total_enc_pct",
    "gpu_app_mem_ded_mb", "gpu_app_mem_comp_mb",
    "obs_fps", "render_ms_medio", "cuadros_total", "cuadros_atrasados", "atrasados_nuevos",
    "salida_cuadros_total", "salida_cuadros_saltados", "saltados_nuevos",
    "transmitiendo", "grabando", "trans_cuadros_total", "trans_cuadros_perdidos", "trans_congestion",
    "trans_reconectando", "grab_cuadros_total",
    "audio_inputs", "audio_cb_por_s", "audio_vm_cb_por_s", "audio_master_db",
    "pantallas_video", "interfaz_tick_ms_medio", "interfaz_tick_ms_max", "interfaz_ticks", "medicion_ms",
]


def enabled(cfg: dict) -> bool:
    return "--bench" in sys.argv or os.environ.get("ADV_BENCH") == "1" or bool(cfg.get("bench"))


# --- funciones puras (con prueba) ------------------------------------------------------------------------------
def family(encoder_id: str) -> str:
    """Familia del encoder deducida del NOMBRE del id (no es una propiedad que libobs entregue)."""
    low = encoder_id.lower()
    for key, fam in (("nvenc", "nvenc"), ("qsv", "qsv"), ("amf", "amf"), ("x264", "x264")):
        if key in low:
            return fam
    return "otro"


def _num(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text)
    return m.group(1) if m else None


def gpu_aggregate(items: list[tuple[str, float]], pid: int) -> dict:
    """Suma por motor de GPU (3D, VideoEncode...) los contadores de Windows. Para el equipo toma todos los procesos."""
    app: dict[str, float] = {}
    tot: dict[str, float] = {}
    for name, value in items:
        eng = _num(r"engtype_([A-Za-z0-9]+)", name)
        if eng is None:
            continue
        tot[eng] = tot.get(eng, 0.0) + value
        if _num(r"pid_(\d+)_", name) == str(pid):
            app[eng] = app.get(eng, 0.0) + value
    return {"gpu_app_3d_pct": app.get("3D", 0.0), "gpu_app_enc_pct": app.get("VideoEncode", 0.0),
            "gpu_total_3d_pct": tot.get("3D", 0.0), "gpu_total_enc_pct": tot.get("VideoEncode", 0.0)}


def sum_for_pid(items: list[tuple[str, float]], pid: int) -> float:
    return sum(v for n, v in items if _num(r"pid_(\d+)_", n) == str(pid))


def delta(cur: int, prev: int | None) -> int:
    """Aumento de un contador; si bajó (se quitó un input, se reinició un contador) cuenta como 0."""
    return 0 if prev is None else max(0, cur - prev)


# --- Windows (ctypes). Todo devuelve None si no se puede ------------------------------------------------------
def _mem_system() -> tuple[float, float] | None:
    """(% de RAM usada, MB usados) del equipo."""
    if sys.platform != "win32":
        return None
    import ctypes

    class MEMSTATUS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32), ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64), ("ullTotalPageFile", ctypes.c_uint64),
                    ("ullAvailPageFile", ctypes.c_uint64), ("ullTotalVirtual", ctypes.c_uint64),
                    ("ullAvailVirtual", ctypes.c_uint64), ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    m = MEMSTATUS()
    m.dwLength = ctypes.sizeof(MEMSTATUS)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return float(m.dwMemoryLoad), (m.ullTotalPhys - m.ullAvailPhys) / 1048576.0


def _mem_process() -> tuple[float, float] | None:
    """(memoria física en uso, memoria comprometida) de este proceso en MB. La comprometida sube si hay una fuga."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]

    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = wintypes.HANDLE
    f = ctypes.windll.psapi.GetProcessMemoryInfo
    f.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    p = PMC()
    p.cb = ctypes.sizeof(PMC)
    if not f(k.GetCurrentProcess(), ctypes.byref(p), p.cb):
        return None
    return p.WorkingSetSize / 1048576.0, p.PagefileUsage / 1048576.0


class GpuProbe:
    """Contadores de rendimiento de Windows ('GPU Engine' y 'GPU Process Memory'), los mismos del Administrador de tareas.
    Existen desde Windows 10 1709 con controlador WDDM 2.x. Si no están, queda `reason` y las columnas van vacías."""

    PATHS = {"engine": r"\GPU Engine(*)\Utilization Percentage",
             "ded": r"\GPU Process Memory(*)\Dedicated Usage",
             "shared": r"\GPU Process Memory(*)\Shared Usage"}

    def __init__(self) -> None:
        self.reason = ""
        self.values: dict = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._counters: dict = {}
        self._pdh = None
        try:
            self._open()
        except Exception as exc:  # noqa: BLE001
            self.reason = f"no se pudo abrir PDH: {exc}"
        if not self._counters and not self.reason:
            self.reason = "Windows no ofrece los contadores de GPU en este equipo"

    def _open(self) -> None:
        if sys.platform != "win32":
            self.reason = "solo en Windows"
            return
        import ctypes
        from ctypes import wintypes

        class VAL(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

        class ITEM(ctypes.Structure):
            _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", VAL)]

        self._ITEM = ITEM
        pdh = self._pdh = ctypes.WinDLL("pdh")
        for fn in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData", "PdhGetFormattedCounterArrayW"):
            getattr(pdh, fn).restype = ctypes.c_uint32
        pdh.PdhOpenQueryW.argtypes = [ctypes.c_wchar_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
        pdh.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_size_t,
                                              ctypes.POINTER(ctypes.c_void_p)]
        pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
        pdh.PdhGetFormattedCounterArrayW.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                                     ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self._q = ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._q)) != 0:
            self.reason = "PdhOpenQuery falló"
            return
        for key, path in self.PATHS.items():
            h = ctypes.c_void_p()
            if pdh.PdhAddEnglishCounterW(self._q, path, 0, ctypes.byref(h)) == 0:
                self._counters[key] = h
            else:
                log.info("Contador no disponible: %s", path)
        pdh.PdhCollectQueryData(self._q)

    def _read(self, key: str) -> list[tuple[str, float]]:
        import ctypes
        from ctypes import wintypes

        pdh, h = self._pdh, self._counters[key]
        size, n = wintypes.DWORD(0), wintypes.DWORD(0)
        if pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(n), None) != 0x800007D2:
            return []
        buf = (ctypes.c_char * size.value)()
        if pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(n), buf) != 0:
            return []
        items = ctypes.cast(buf, ctypes.POINTER(self._ITEM))
        return [(items[i].szName, items[i].FmtValue.doubleValue) for i in range(n.value)
                if items[i].FmtValue.CStatus in (0, 1) and items[i].szName]

    def sample(self) -> None:
        if not self._counters:
            return
        pid = os.getpid()
        self._pdh.PdhCollectQueryData(self._q)
        out: dict = {}
        if "engine" in self._counters:
            out.update(gpu_aggregate(self._read("engine"), pid))
        if "ded" in self._counters:
            out["gpu_app_mem_ded_mb"] = sum_for_pid(self._read("ded"), pid) / 1048576.0
        if "shared" in self._counters:
            out["gpu_app_mem_comp_mb"] = sum_for_pid(self._read("shared"), pid) / 1048576.0
        with self._lock:
            self.values = out

    def latest(self) -> dict:
        with self._lock:
            return dict(self.values)

    def run(self) -> None:
        while not self._stop.wait(1.0):
            try:
                self.sample()
            except Exception as exc:  # noqa: BLE001
                self.reason = f"error leyendo GPU: {exc}"
                return

    def start(self) -> None:
        if self._counters:
            threading.Thread(target=self.run, name="bench-gpu", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()


def machine_info() -> dict:
    """Datos fijos del equipo (Windows). Lo que no se pueda leer queda como null."""
    import platform

    info: dict = {"sistema": platform.platform(), "python": sys.version.split()[0], "nucleos_logicos": os.cpu_count(),
                  "cpu": None, "ram_total_mb": None, "adaptadores_video": []}
    if sys.platform != "win32":
        return info
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            info["cpu"] = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes

        class MEMSTATUS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32), ("ullTotalPhys", ctypes.c_uint64)] + [
                (f"x{i}", ctypes.c_uint64) for i in range(5)]

        m = MEMSTATUS()
        m.dwLength = ctypes.sizeof(MEMSTATUS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            info["ram_total_mb"] = round(m.ullTotalPhys / 1048576.0)
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class DD(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("DeviceName", ctypes.c_wchar * 32), ("DeviceString", ctypes.c_wchar * 128),
                        ("StateFlags", wintypes.DWORD), ("DeviceID", ctypes.c_wchar * 128), ("DeviceKey", ctypes.c_wchar * 128)]

        names, i = [], 0
        while i < 16:
            d = DD()
            d.cb = ctypes.sizeof(DD)
            if not ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
                break
            if not d.StateFlags & 0x8 and d.DeviceString not in names:  # 0x8 = controlador espejo
                names.append(d.DeviceString)
            i += 1
        info["adaptadores_video"] = names
    except Exception:  # noqa: BLE001
        pass
    return info


# --- libobs ---------------------------------------------------------------------------------------------------
def encoder_report() -> dict:
    """Lista completa de encoders registrados en libobs, con lo que libobs informa de cada uno."""
    from pylibobs import enum_encoder_types
    from pylibobs._ffi import ffi, get_lib
    from pylibobs.enumeration import get_encoder_caps, get_encoder_display_name

    lib = get_lib()
    codec_fn = None
    try:  # pylibobs declara mal este prototipo (void); se convierte al real: const char *obs_get_encoder_codec(const char *id)
        codec_fn = ffi.cast("const char *(*)(const char *)", lib.obs_get_encoder_codec)
    except Exception:  # noqa: BLE001
        pass
    encoders = []
    for eid in enum_encoder_types():
        row: dict = {"id": eid, "familia": family(eid), "nombre": None, "tipo": None, "codec": None, "capacidades": None}
        for key, fn in (("nombre", lambda: get_encoder_display_name(eid)),
                        ("tipo", lambda: {0: "audio", 1: "video"}.get(int(lib.obs_get_encoder_type(eid.encode())), "?")),
                        ("capacidades", lambda: str(get_encoder_caps(eid)).replace("EncoderCaps.", "")),
                        ("codec", lambda: (lambda p: ffi.string(p).decode() if p != ffi.NULL else None)(codec_fn(eid.encode())))):
            try:
                row[key] = fn()
            except Exception:  # noqa: BLE001
                pass
        encoders.append(row)
    by_family: dict[str, list[str]] = {}
    for e in encoders:
        by_family.setdefault(e["familia"], []).append(e["id"])
    return {"lista": encoders, "por_familia": by_family,
            "nota": "Que un id aparezca significa que libobs lo registró. No prueba que funcione en este equipo: "
                    "eso solo se sabe creando el encoder (etapa futura)."}


def bundled_modules() -> list[str]:
    """Módulos de libobs que trae el paquete pylibobs instalado (carpetas dentro de _libs)."""
    try:
        import pylibobs

        for p in Path(pylibobs.__file__).parent.glob("_libs/*/*/core/*"):
            if p.is_dir():
                yield p.name
    except Exception:  # noqa: BLE001
        return


NO_DISPONIBLE = {
    "audio_xruns": "libobs no expone cortes ni desbordes del hilo de audio",
    "audio_latencia": "libobs no expone la latencia real de audio",
    "espera_gil": "Python no mide cuánto espera cada llamada de audio por el GIL; solo se cuentan las llamadas",
    "cpu_por_hilo": "no se mide el CPU por hilo (sería trabajo extra); solo proceso y equipo",
    "gpu_otros_motores": "solo se registran los motores 3D y VideoEncode",
    "red_bitrate_real": "pylibobs no declara el bitrate real enviado; hay cuadros perdidos y congestión",
}


class Bench:
    def __init__(self, win, out_dir: Path) -> None:
        import sysmon

        self.win, self.e = win, win.engine
        self.label = os.environ.get("ADV_BENCH_LABEL", "") or next(
            (a.split("=", 1)[1] for a in sys.argv if a.startswith("--bench-label=")), "")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"rendimiento_{stamp}" + (f"_{re.sub(r'[^A-Za-z0-9_-]', '', self.label)}" if self.label else "")
        out_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path, self.json_path = out_dir / f"{base}.csv", out_dir / f"{base}.json"
        self._f = open(self.csv_path, "w", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._f, fieldnames=COLUMNS)
        self._w.writeheader()
        self._sampler = sysmon.Sampler()
        self._gpu = GpuProbe()
        self._t0 = time.monotonic()
        self._prev: dict = {}
        self._tick_sum = self._tick_max = 0.0
        self._ticks = 0
        self._timer = None

    # el ciclo de la interfaz avisa cuánto tardó (main.py: _tick)
    def note_tick(self, seconds: float) -> None:
        self._tick_sum += seconds
        self._tick_max = max(self._tick_max, seconds)
        self._ticks += 1

    def start(self) -> None:
        from PySide6.QtCore import QTimer

        self._write_session()
        self._gpu.start()
        self._timer = QTimer(self.win)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.sample)
        self._timer.start()
        log.info("Medición de rendimiento activa: %s", self.csv_path)

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        self._gpu.stop()
        try:
            self._f.close()
        except Exception:  # noqa: BLE001
            pass

    def _write_session(self) -> None:
        e = self.e
        data: dict = {"inicio": datetime.now().isoformat(timespec="seconds"), "etiqueta": self.label,
                      "equipo": machine_info(), "libobs": None, "video": f"{e.W}x{e.H} a {e.fps} fps",
                      "bitrate_video_kbps": self.win.cfg.get("video_bitrate"), "bitrate_audio_kbps": self.win.cfg.get("audio_bitrate"),
                      "modulos_en_el_paquete": sorted(set(bundled_modules() or [])),
                      "modulos_que_no_cargaron": None, "encoders": None, "audio": None,
                      "gpu_contadores_windows": "disponibles" if self._gpu._counters else f"NO disponibles: {self._gpu.reason}",
                      "metricas_no_disponibles": NO_DISPONIBLE, "columnas": COLUMNS}
        try:
            data["libobs"] = str(e.obs.version)
            data["modulos_que_no_cargaron"] = list(e.obs.failed_modules or [])
        except Exception as exc:  # noqa: BLE001
            data["libobs"] = f"no se pudo leer: {exc}"
        try:
            data["encoders"] = encoder_report()
        except Exception as exc:  # noqa: BLE001
            data["encoders"] = f"no se pudo listar: {exc}"
        try:
            from pylibobs._ffi import ffi, get_lib

            oai = ffi.new("struct obs_audio_info *")
            if get_lib().obs_get_audio_info(oai):
                data["audio"] = {"muestras_por_segundo": int(oai.samples_per_sec), "layout_parlantes": int(oai.speakers)}
        except Exception as exc:  # noqa: BLE001
            data["audio"] = f"no se pudo leer: {exc}"
        self.json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _audio_counters(self) -> tuple[int, int, int]:
        e = self.e
        taps = [i.tap for i in list(e.inputs) if i.tap is not None]
        if e.master_tap is not None:
            taps.append(e.master_tap.tap)
        taps += [t.tap for t in list(e.bus_taps.values())]
        return (sum(t.calls for t in taps), sum(getattr(i, "vm_calls", 0) for i in list(e.inputs)),
                sum(1 for i in list(e.inputs) if i.audio_enabled and i.tap is not None))

    def _displays(self) -> int:
        n = 2 + sum(1 for t in self.win.tiles.values() if getattr(t.video, "display", None) is not None)
        mv = getattr(self.win, "mv", None)
        return n + (len(mv.cells) if mv is not None and mv.isVisible() else 0)

    def sample(self) -> None:
        t0 = time.perf_counter()
        row = {c: "" for c in COLUMNS}
        row.update(t_s=round(time.monotonic() - self._t0, 1), hora=datetime.now().strftime("%H:%M:%S"), etiqueta=self.label)
        try:
            s = self._sampler.sample()
            row["cpu_app_pct"], row["cpu_total_pct"] = s.get("cpu_app"), s.get("cpu_total")
            ms, mp = _mem_system(), _mem_process()
            if ms:
                row["ram_total_pct"], row["ram_total_usada_mb"] = ms
            if mp:
                row["ram_app_ws_mb"], row["ram_app_commit_mb"] = mp
            row.update(self._gpu.latest())
        except Exception:  # noqa: BLE001
            log.exception("Medición: CPU/RAM/GPU")
        try:
            from pylibobs._ffi import get_lib

            lib = get_lib()
            row["obs_fps"] = float(lib.obs_get_active_fps())
            row["render_ms_medio"] = lib.obs_get_average_frame_time_ns() / 1e6
            total, lag = int(lib.obs_get_total_frames()), int(lib.obs_get_lagged_frames())
            row["cuadros_total"], row["cuadros_atrasados"] = total, lag
            row["atrasados_nuevos"] = delta(lag, self._prev.get("lag"))
            video = lib.obs_get_video()
            skipped, vtotal = int(lib.video_output_get_skipped_frames(video)), int(lib.video_output_get_total_frames(video))
            row["salida_cuadros_total"], row["salida_cuadros_saltados"] = vtotal, skipped
            row["saltados_nuevos"] = delta(skipped, self._prev.get("skip"))
            self._prev.update(lag=lag, skip=skipped)
        except Exception:  # noqa: BLE001
            log.exception("Medición: libobs")
        try:
            e = self.e
            st, rec = e.stream_output, e.rec_output
            row["transmitiendo"], row["grabando"] = int(st is not None), int(rec is not None)
            if st is not None:
                row["trans_cuadros_total"], row["trans_cuadros_perdidos"] = int(st.total_frames), int(st.frames_dropped)
                row["trans_congestion"], row["trans_reconectando"] = float(st.congestion), int(bool(st.reconnecting))
            if rec is not None:
                row["grab_cuadros_total"] = int(rec.total_frames)
        except Exception:  # noqa: BLE001
            log.exception("Medición: salidas")
        try:
            calls, vm, n = self._audio_counters()
            row["audio_inputs"] = n
            row["audio_cb_por_s"] = delta(calls, self._prev.get("calls"))
            row["audio_vm_cb_por_s"] = delta(vm, self._prev.get("vm"))
            self._prev.update(calls=calls, vm=vm)
            row["audio_master_db"] = round(self.e.master_level_db(), 1)
            row["pantallas_video"] = self._displays()
        except Exception:  # noqa: BLE001
            log.exception("Medición: audio e interfaz")
        if self._ticks:
            row["interfaz_tick_ms_medio"] = round(self._tick_sum / self._ticks * 1000, 2)
            row["interfaz_tick_ms_max"] = round(self._tick_max * 1000, 2)
        row["interfaz_ticks"] = self._ticks
        self._tick_sum = self._tick_max = 0.0
        self._ticks = 0
        for k, v in row.items():
            if isinstance(v, float):
                row[k] = round(v, 2)
        row["medicion_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        self._w.writerow(row)
        self._f.flush()
