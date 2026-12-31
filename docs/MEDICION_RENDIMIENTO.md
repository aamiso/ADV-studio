# In-app performance measurements

Performance logging is off by default. When enabled, Studio writes measurement files for later review.

## Enable logging

Use the launcher's settings and select **Registrar rendimiento (CSV)**, or start Studio with `--bench`. The `--bench-label=name` option adds a label. The environment variable `ADV_BENCH=1` also enables logging, with an optional `ADV_BENCH_LABEL`.

## Output

The `mediciones` folder beside the application contains a `rendimiento_<date>[_label].csv` file with one row per second and a JSON file with machine information, the libobs version, registered encoders and unavailable metrics.

Summarize a CSV with

```powershell
python tools/resumen_bench.py mediciones/rendimiento_X.csv
```

## Suggested scenarios

Use equal durations, such as five minutes per scenario.

| Scenario | Workload |
| --- | --- |
| S0 | Idle, no inputs |
| S1 | One camera |
| S2 | Camera and recording |
| S3 | Camera and streaming |
| S4 | Inputs, Multiview, recording and streaming |

## Read the columns

- `cpu_app_pct` and `cpu_total_pct` report application and system CPU.
- `ram_app_ws_mb` and `ram_app_commit_mb` report application memory. `ram_total_pct` reports system memory use.
- `gpu_*` contains Windows counters when available.
- `obs_fps` and `render_ms_medio` report actual frame rate and average render time. Compare render time with 1000 divided by the configured frame rate.
- `atrasados_nuevos` and `saltados_nuevos` count newly late and skipped frames.
- `trans_cuadros_perdidos`, `trans_congestion` and `trans_reconectando` describe streaming status.
- `audio_cb_por_s` counts audio callbacks. `audio_master_db` reports the master level.
- `interfaz_tick_ms_*` measures the interface polling cycle.

Audio underruns, per-thread CPU, actual network bitrate and some GPU metrics may be unavailable. The JSON lists unavailable metrics.

## Encoders and validation

The JSON lists encoders registered on the current computer. Registration alone does not establish that a hardware encoder can start. The historical Windows CI check generated CSV and JSON files without a physical GPU. Real-device streaming and recording were outside that check.
