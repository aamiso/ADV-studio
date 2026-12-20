"""Mide un proceso desde fuera (igual para la app Python y la Slint).
Uso: python tools/medir_proceso.py <pid> <segundos> <descarte_inicial_s> <etiqueta> <salida.json>
CPU = tiempo de CPU del proceso (todos sus hilos, incluido libobs) / tiempo real * 100, en % de UN nucleo (igual que tools/medir_cpu.py).
Memoria: working set (rss) y privada, en MB."""
import json
import statistics as st
import sys
import time

import psutil

pid, total, skip, label, out = int(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), sys.argv[4], sys.argv[5]
p = psutil.Process(pid)
rows, t0 = [], time.time()
last_cpu, last_t = sum(p.cpu_times()[:2]), t0
while time.time() - t0 < total:
    time.sleep(1.0)
    try:
        c, now, m = sum(p.cpu_times()[:2]), time.time(), p.memory_info()
    except psutil.Error:
        break
    rows.append({"t": now - t0, "cpu_pct_nucleo": (c - last_cpu) / (now - last_t) * 100, "rss_mb": m.rss / 2**20, "privada_mb": getattr(m, "private", m.vms) / 2**20})
    last_cpu, last_t = c, now
use = [r for r in rows if r["t"] >= skip]
col = lambda k: sorted(r[k] for r in use)
res = {"etiqueta": label, "muestras": len(use), "ncpu": psutil.cpu_count(),
       "cpu_mediana": st.median(col("cpu_pct_nucleo")) if use else None, "cpu_p95": col("cpu_pct_nucleo")[int(len(use) * .95) - 1] if use else None,
       "rss_mb_mediana": st.median(col("rss_mb")) if use else None, "rss_mb_max": max(col("rss_mb")) if use else None,
       "privada_mb_max": max(col("privada_mb")) if use else None}
json.dump({"resumen": res, "filas": rows}, open(out, "w"))
print(json.dumps(res))
