"""Junta los json de medir_proceso.py: mediana entre repeticiones por etiqueta. Uso: python tools/comparar_rendimiento.py out/*.json"""
import json
import statistics as st
import sys

por = {}
for f in sys.argv[1:]:
    r = json.load(open(f))["resumen"]
    por.setdefault(r["etiqueta"], []).append(r)
print("%-10s %4s %14s %14s %14s %14s" % ("version", "n", "CPU mediana %", "CPU p95 %", "RSS med MB", "privada max MB"))
for et, rs in sorted(por.items()):
    g = lambda k: st.median(r[k] for r in rs)
    print("%-10s %4d %14.1f %14.1f %14.0f %14.0f" % (et, len(rs), g("cpu_mediana"), g("cpu_p95"), g("rss_mb_mediana"), g("privada_mb_max")))
print("(CPU en % de un nucleo; la PC tiene", rs[0]["ncpu"], "nucleos logicos)")
