# ADV Studio Performance Engineering: auditoría técnica (solo diagnóstico)

Rama: `rediseno/adv-studio`. Esta auditoría no cambia código de la aplicación.
Cada dato dice de dónde sale. Lo que no pude verificar está marcado como **NO VERIFICADO**.

## 0. Hallazgo previo: el launcher en Rust no existe en este repositorio

Busqué archivos `.rs`, `Cargo.toml`, `Cargo.lock`, menciones a `cargo`, `rustc` o `tauri` en el código, los workflows y el historial, en las 15 ramas del repositorio `aamiso/ADV-studio`. No hay nada de Rust.

El único launcher que hay es `launcher.py` (commit `2bb4dc5`), que escribí hoy en esta misma sesión, en Python/PySide6. Hace tres cosas: lee y escribe `config.json` (`theme`, `fluent_ui`), lanza `ADV-Transmiter-Studio.exe` con `subprocess` y muestra la ventana con OPEN y engranaje. No detecta hardware ni tiene ningún canal de comunicación con la app.

Por eso no puedo auditar qué hardware obtiene el launcher Rust, qué funciones se pueden reutilizar ni cómo se comunica con la app. Si existe, está en otro repositorio o carpeta que no veo. Hasta que me digas dónde está, la arquitectura (sección 5) lo trata como proveedor opcional de datos del equipo, sin suponer qué sabe hacer.

## 1. Cómo funciona hoy la aplicación (hechos del código)

- libobs corre dentro del mismo proceso de Python (`engine.py: Engine.start`). Video base: `set_video(W, H, fps)`, por defecto 1280x720 a 30 fps, la resolución de salida es la base (no hay escalado aparte).
- La interfaz (hilo de Qt) consulta a libobs con un temporizador de 100 ms (`main.py: _tick`).
- El video se dibuja en ventanas nativas de libobs (`widgets.py: NativeVideo` crea un `Display` de libobs). Qt no copia imágenes de video.
- Un solo encoder de video compartido por grabación y transmisión (`core/outputs.py: _ensure_encoders`).

## 2. Hallazgos por área

### CPU
| Qué | Dónde | Frecuencia | Comentario |
|---|---|---|---|
| Ciclo principal `_tick`: `poll_levels`, `poll_overlays`, `poll_subs`, niveles de cada mosaico y canal, reproductores | `main.py:1389` | 10 por segundo | Corre aunque la ventana esté minimizada o tapada. NO VERIFICADO el costo exacto |
| Muestreo de CPU/RAM con `ctypes` | `main.py` (cada 10 ticks), `sysmon.py` | 1 por segundo | Barato |
| `audio_report`: lee propiedades de cada fuente y escribe al log | `main.py:1394` | cada 5 s | Es diagnóstico, corre siempre |
| Temporizador del vidrio | `glass.py:62` | 25 por segundo | Sale temprano si el cursor no está encima, pero despierta siempre y llama a `QCursor.pos()` |
| Voz | `voice_panel.py` | cada 120 ms | Solo actualiza interfaz |
| Créditos, multiview, estilo de texto | `tools_panel.py` 40 ms, `multiview.py` 500 ms, `text_style_page.py` 200 ms | solo cuando están activos | Aceptables |
| Hilos | voz (`core/speech.py`) y descarga del modelo | solo con voz activa | Con compuerta de silencio: Vosk solo recibe audio con sonido |

Medición en el servidor de GitHub (no es tu hardware, es muy irregular): reposo 9,4 % y 8,8 % antes; 15,4 % y 7,2 % después de la iteración 3. No se puede concluir nada fino con eso.
En tu propia captura real: "CPU app 10 %, total 41 %, RAM 74 %, Render 10 ms" a 1920x1080 a 30 fps. La app usa 10 %, pero el equipo está al 41 % en total y 74 % de RAM: hay otros procesos grandes compitiendo.

### GPU
- Hay un `Display` de libobs por cada ventana de video: Vista previa, En vivo, cada mosaico de input con video, cada celda de Multiview y la salida limpia (`create_display` en `main.py`, `multiview.py`).
- libobs dibuja todas esas pantallas en su hilo gráfico. El costo crece con el número y tamaño de pantallas. **NO VERIFICADO** que el `Display` de pylibobs permita limitar sus fotogramas por segundo o pausarlo; hay que revisar la API de pylibobs.
- El indicador "Render N ms" viene de `obs_get_average_frame_time_ns` (`engine.py: perf_stats`). Es el mejor indicador de carga de GPU/composición que ya existe. A 30 fps el presupuesto es 33 ms por cuadro.
- No hay medición real de uso de GPU (porcentaje, memoria de video).

### Codificación
- El encoder está fijo en `obs_x264` (CPU), `veryfast`, CBR, `keyint_sec 2` (`core/outputs.py:21`). El código solo comprueba que x264 exista.
- Al iniciar se escribe en el log la lista `Encoders disponibles` (`engine.py:109`). **No he visto esa línea de tu log.** No sé si el motor empaquetado (pylibobs 33.0.0.2) trae NVENC, QSV o AMF. Es el primer dato que hay que conseguir.
- Hay un solo encoder de video compartido para grabar y transmitir (bien: no se codifica dos veces). El audio comparte encoder por mezcla.
- Es previsible que x264 sea el mayor consumidor de CPU mientras se transmite. **NO VERIFICADO**: no hay medición con transmisión activa.

### RAM
- Cada input de video crea una escena privada y fuentes de libobs (`core/sources.py: add_input`).
- No encontré instrumentación de memoria en el tiempo: `sysmon` calcula la RAM de la app (`ws`) pero solo se muestra el porcentaje total del equipo. Sin esa serie no se puede detectar una fuga.
- Los callbacks de audio guardan referencias de `cffi` (`audio.py`, `core/speech.py`); se liberan con `detach` al quitar un input. **NO VERIFICADO** que todos los caminos de borrado lo hagan.

### Audio
- Cada input de audio tiene **dos mediciones en paralelo**: `LevelTap` (propia, la que se muestra) y `VolumeMeter` de libobs, que `core/mixer.py` crea "solo para comparar en el log". Es duplicación.
- Además hay 3 `MasterTap` siempre activos (master y buses A y B, `engine.py:111-116`).
- Cada tap es una función de Python que libobs llama desde su hilo de audio, y calcula el pico en Python (`audio.py: peak_of`). Cada llamada necesita el GIL. Con N inputs hay unas `2N + 3` funciones de Python en el hilo de audio, por cada bloque de audio (cada pocas decenas de milisegundos; la cifra exacta de bloques por segundo **NO VERIFICADA**).
- Riesgo teórico, **no medido**: si el hilo de la interfaz tiene el GIL ocupado, el hilo de audio de libobs espera, y eso podría causar cortes de audio bajo carga.
- Ojo: `audio.py` dice que el medidor propio existe porque no se pudo depender de `obs_volmeter`. Quitar el `VolumeMeter` es seguro; reemplazar el tap propio no lo es sin pruebas.

### Red
- Configurable: bitrate de video (por defecto 4000), audio (160), CBR, URL y clave. Reconexión: 20 intentos cada 10 s (`core/outputs.py:112`).
- La interfaz muestra cuadros perdidos y "reconectando" (`stream_stats`).
- No hay: prueba de conexión antes de transmitir, medida de congestión, historial de estabilidad ni sugerencias. **NO VERIFICADO** si pylibobs expone el indicador de congestión de la salida.
- La clave de transmisión está en texto plano en `config.json` (ya conocido).

### Arquitectura PySide6 y libobs
- Un solo proceso. El hilo de Qt hace polling a libobs por `cffi`; libobs llama a Python desde su hilo de audio. No hay señales de libobs hacia Qt para el video.
- `Engine.start` corre en el hilo de la interfaz (la ventana espera al iniciar).
- Todas las pantallas nativas son ventanas hijas: Qt no puede desenfocarlas ni superponerles efectos.

## 3. Principales cuellos de botella (por orden de sospecha, a confirmar midiendo)
1. Codificación x264 en CPU durante la transmisión.
2. Número de pantallas de libobs (mosaicos + Preview + Program + Multiview) dibujadas en cada cuadro.
3. Funciones de Python en el hilo de audio (duplicadas por el `VolumeMeter`).
4. Trabajo de la interfaz que no se detiene al minimizar u ocultar la ventana.

## 4. Optimizaciones posibles
| # | Cambio | Impacto esperado | Riesgo |
|---|---|---|---|
| 1 | Quitar el `VolumeMeter` duplicado (solo era para el log) | medio | bajo |
| 2 | `audio_report` solo en modo diagnóstico | bajo | muy bajo |
| 3 | `_tick` más lento o en pausa con ventana minimizada, y el temporizador del vidrio por eventos de entrar/salir en vez de sondeo | bajo a medio | bajo |
| 4 | Pausar o reducir la frecuencia de pantallas secundarias (mosaicos, Multiview) cuando no se ven | medio a alto | medio: depende de lo que permita pylibobs |
| 5 | Encoder por hardware cuando exista (NVENC, QSV, AMF), con prueba y vuelta a x264 si falla | alto en CPU | medio: calidad y compatibilidad distintas. Requiere tu autorización |
| 6 | Taps de buses A y B solo si algún canal los usa | bajo | bajo |
| 7 | Sugerencias de bitrate y preset según medición real (sin aplicarlas solas) | variable | bajo si solo sugiere |

## 5. Arquitectura propuesta: Adaptive Performance Engine

Principio: no cambia ni la distribución ni el diseño, no baja la calidad de transmisión sin tu autorización y se puede apagar.

**Capa 1: perfil del equipo (Probe).** Una interfaz con una función "dame el perfil" y un resultado fijo (CPU, núcleos, RAM, GPU, encoders disponibles). Dos proveedores posibles:
- El launcher Rust, solo si lo encuentro y si ya detecta hardware. No lo duplico.
- Un proveedor en Python dentro de la app: `sysmon.py` ya usa Windows para CPU y RAM; los encoders solo se pueden saber con libobs (`enum_encoder_types`), así que esa parte es de la app en cualquier caso.

**Capa 2: clasificación.** Una función pura (fácil de probar) que pone el equipo en Básico, Medio o Alto según núcleos, RAM, GPU y si hay encoder por hardware. Se guarda en `config.json` y se muestra al usuario.

**Capa 3: supervisor en vivo (Governor).** Lee lo que ya existe (FPS, Render ms, cuadros perdidos, CPU de la app) más lo que se agregue (cuadros atrasados de libobs, latencia del GIL). Dos clases de acciones:
- *Automáticas, solo de interfaz secundaria:* frecuencia de mosaicos y Multiview, medidores, vidrio. Siempre se pueden revertir y no quitan funciones.
- *Con autorización, siempre preguntando:* encoder, preset, bitrate, resolución, fps. Nunca se aplican solas.

**Comunicación launcher a app (si el launcher existe):** un archivo `hardware.json` en la carpeta de configuración que la app lee al arrancar. Sin canal en vivo al principio. Del app al launcher no hace falta nada por ahora.

**Configuración:** `perf_mode` con `auto`, `manual` o `off`. En `off` no se mide ni se adapta nada.

## 6. Cómo medir antes y después
Escenarios fijos, en tu T490s (los números del servidor de GitHub no sirven para decidir):
- S0 app abierta en reposo; S1 una cámara y transmisión a 720p; S2 tres inputs, overlays y Multiview; S3 grabar y transmitir a la vez; S4 voz activa.
- 5 minutos por escenario, 3 repeticiones, se compara la mediana.
- Métricas: CPU de la app y total, Render ms, FPS, cuadros atrasados y perdidos, RAM de la app cada 5 s (para fugas), uso de GPU con el Administrador de tareas o PresentMon, y tiempo de las funciones de audio.
- Herramienta: ampliar `tools/medir_cpu.py` para escribir un CSV. Hoy solo imprime CPU.

## 7. Plan por etapas (cada una con su medición y forma de volver atrás)
0. Ubicar el launcher Rust y confirmar qué hace. Conseguir la línea `Encoders disponibles` de tu `log.txt`.
1. Solo medir: registro CSV de métricas. No cambia el comportamiento.
2. Ahorros de bajo riesgo (optimizaciones 1, 2, 3 y 6), midiendo cada una.
3. Perfil del equipo y clasificación, solo informativos.
4. Supervisor de interfaz secundaria (optimización 4), con interruptor para apagarlo.
5. Selección de encoder con prueba y autorización (optimización 5).
6. Salud de la red y sugerencias (optimización 7).
7. Pantalla de configuración manual (modo auto, manual, apagado).

## 8. Lo que falta para seguir
- Dónde está el launcher Rust.
- Tu `log.txt` de una sesión real (para ver los encoders y los avisos del audio).
- Qué equipos quieres cubrir además del T490s.
