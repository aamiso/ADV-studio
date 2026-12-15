"""Resume una o varias mediciones (CSV de la carpeta "mediciones"): mediana, percentil 95 y máximo de las columnas clave.
Uso: python tools/resumen_bench.py sesion1.csv [sesion2.csv ...]"""
import csv
import statistics
import sys

CLAVE = ["cpu_app_pct", "cpu_total_pct", "ram_app_ws_mb", "ram_app_commit_mb", "gpu_app_3d_pct", "gpu_app_enc_pct",
         "render_ms_medio", "obs_fps", "audio_cb_por_s", "interfaz_tick_ms_medio", "medicion_ms"]
SUMA = ["atrasados_nuevos", "saltados_nuevos"]


def valores(rows, col):
    out = []
    for r in rows:
        try:
            out.append(float(r[col]))
        except (KeyError, ValueError):
            pass
    return out


def resumen(rows) -> dict:
    res = {}
    for c in CLAVE:
        v = sorted(valores(rows, c))
        if v:
            res[c] = (statistics.median(v), v[min(len(v) - 1, int(len(v) * 0.95))], v[-1])
    for c in SUMA:
        v = valores(rows, c)
        if v:
            res[c] = (sum(v), None, None)
    return res


def main(paths) -> None:
    for p in paths:
        with open(p, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        print(f"\n== {p}  ({len(rows)} filas)")
        for c, (med, p95, mx) in resumen(rows).items():
            print(f"  {c:26s} mediana {med:9.2f}" + (f"   p95 {p95:9.2f}   max {mx:9.2f}" if p95 is not None else "   (suma de la sesión)"))


if __name__ == "__main__":
    main(sys.argv[1:] or [])
