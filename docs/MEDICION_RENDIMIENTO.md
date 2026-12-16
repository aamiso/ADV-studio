# Como medir el rendimiento (etapa 1)

La medicion esta apagada por defecto. No cambia nada del programa: solo escribe archivos.

## Encenderla (elige una)
- ADV Launcher: engranaje de ADV Studio, marcar "Registrar rendimiento (CSV)".
- Ejecutar con `--bench` (o `--bench-label=nombre` para ponerle etiqueta).
- Variable de entorno `ADV_BENCH=1` (etiqueta: `ADV_BENCH_LABEL`).

## Donde quedan los datos
Carpeta `mediciones` junto al programa: un `rendimiento_<fecha>[_etiqueta].csv` (una fila por segundo) y un `.json` con el equipo, la version de libobs, los encoders registrados y las metricas no disponibles.

## Escenarios sugeridos (misma duracion, ej. 5 min, uno por archivo)
S0 reposo sin inputs. S1 una camara. S2 camara + grabando. S3 camara + transmitiendo. S4 todo (inputs, multiview, grabar y transmitir).
Resumen: `python tools/resumen_bench.py mediciones/rendimiento_X.csv` (mediana, p95 y maximo).

## Como leer las columnas
- `cpu_app_pct` / `cpu_total_pct`: CPU del programa (incluye hilos de libobs) y de toda la PC.
- `ram_app_ws_mb` / `ram_app_commit_mb`: memoria en uso / comprometida por el programa. `ram_total_pct`: toda la PC.
- `gpu_*`: contadores de Windows (los mismos del Administrador de tareas). Vacios si el equipo no los ofrece.
- `obs_fps`: fps reales del motor (debe ser el configurado). `render_ms_medio`: tiempo medio por cuadro; si se acerca a 1000/fps hay problemas.
- `atrasados_nuevos`: cuadros que el motor no logro renderizar a tiempo en ese segundo. `saltados_nuevos`: cuadros que la salida de video salto. Lo sano es 0.
- `trans_cuadros_perdidos`, `trans_congestion`, `trans_reconectando`: estado de la transmision (red/encoder). Congestion alta = la red no sube lo que se envia.
- `audio_cb_por_s`: llamadas de audio por segundo (referencia). `audio_master_db`: nivel master (-100 = silencio).
- `interfaz_tick_ms_*`: cuanto tarda el ciclo de la interfaz (100 ms). Si el maximo pasa de ~50 ms, la interfaz se siente lenta.

## No disponible (no se inventa)
Xruns/latencia de audio, espera del GIL, CPU por hilo, otros motores de GPU, bitrate real de red. Estan listados en el JSON (`metricas_no_disponibles`).

## Encoders (QSV, NVENC, AMF)
El paquete de libobs incluye los modulos de NVENC, QSV y AMF. El JSON lista lo que libobs registro **en ese equipo** (`encoders`). Un id presente no prueba que funcione: eso solo se sabe creando el encoder (etapa futura). En el CI (sin GPU) solo aparecio `obs_x264` y AV1 por software, y `obs-nvenc` no cargo, como se espera sin tarjeta NVIDIA. Para tu T490s (Intel UHD 620) revisa tu propio JSON: busca `obs_qsv11` en `por_familia`.

## Verificado
Corrio en el CI de Windows (sin GPU): el CSV y el JSON se generan con todas las columnas, los contadores de GPU de Windows respondieron. **No** esta probado en un equipo con GPU real, ni transmitiendo/grabando.
