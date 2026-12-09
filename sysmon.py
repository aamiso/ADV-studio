"""Uso de CPU y RAM (sin dependencias extra). En Windows usa la API del sistema; en otros sistemas, solo la app."""

from __future__ import annotations

import os
import sys
import time


def pct(busy: float, total: float) -> float:
    return max(0.0, min(100.0, 100.0 * busy / total)) if total > 0 else 0.0


class Sampler:
    def __init__(self) -> None:
        self._t = time.monotonic()
        self._p = sum(os.times()[:2])
        self._sys = self._read_sys()

    @staticmethod
    def _read_sys():
        if sys.platform != "win32":
            return None
        import ctypes
        from ctypes import wintypes

        idle, kern, user = (wintypes.FILETIME() for _ in range(3))
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            return None
        q = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime  # noqa: E731
        return q(idle), q(kern) + q(user)  # kernel ya incluye el tiempo en reposo

    @staticmethod
    def _ram() -> tuple[float | None, float | None]:
        """(% de RAM usada en el equipo, MB que usa la app)"""
        if sys.platform != "win32":
            return None, None
        import ctypes
        from ctypes import wintypes

        class MEM(ctypes.Structure):
            _fields_ = [("l", wintypes.DWORD), ("load", wintypes.DWORD)] + [(f"x{i}", ctypes.c_ulonglong) for i in range(7)]

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("pf", wintypes.DWORD), ("peak", ctypes.c_size_t),
                        ("ws", ctypes.c_size_t)] + [(f"y{i}", ctypes.c_size_t) for i in range(5)]

        m = MEM()
        m.l = ctypes.sizeof(MEM)
        load = float(m.load) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
        p = PMC()
        p.cb = ctypes.sizeof(PMC)
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = wintypes.HANDLE
        f = ctypes.windll.psapi.GetProcessMemoryInfo
        f.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]  # sin esto el HANDLE de 64 bits se corta
        ok = f(k.GetCurrentProcess(), ctypes.byref(p), p.cb)
        return load, (p.ws / 1048576.0 if ok else None)

    def sample(self) -> dict:
        now, proc = time.monotonic(), sum(os.times()[:2])
        dt, dp = now - self._t, proc - self._p
        out = {"cpu_app": pct(dp, dt * (os.cpu_count() or 1))}
        cur = self._read_sys()
        if cur and self._sys:
            out["cpu_total"] = pct((cur[1] - self._sys[1]) - (cur[0] - self._sys[0]), cur[1] - self._sys[1])
        try:
            out["ram_pct"], out["ram_app_mb"] = self._ram()
        except Exception:  # el medidor nunca debe tumbar la interfaz
            out["ram_pct"] = out["ram_app_mb"] = None
        self._t, self._p, self._sys = now, proc, cur
        return out


def label(s: dict, fps: float | None, render_ms: float | None) -> str:
    parts = []
    if fps is not None:
        parts.append(f"FPS {fps:.0f}")
    if render_ms is not None:
        parts.append(f"Render {render_ms:.0f} ms")
    cpu = f"CPU app {s['cpu_app']:.0f} %"
    if "cpu_total" in s:
        cpu += f" · total {s['cpu_total']:.0f} %"
    parts.append(cpu)
    if s.get("ram_pct") is not None:
        ram = f"RAM {s['ram_pct']:.0f} %"
        if s.get("ram_app_mb") is not None:
            ram += f" (app {s['ram_app_mb']:.0f} MB)"
        parts.append(ram)
    return "   ".join(parts)
