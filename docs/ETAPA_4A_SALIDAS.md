# Etapa 4A: grabar, transmitir, configuracion y guardado (Slint + Rust + libobs)

## Auditoria del original (core/outputs.py, config.py)
Un solo encoder de video x264 (CBR, keyint 2 s, veryfast, high) compartido; un encoder AAC por mezcla (Master, A o B; grabacion y transmision comparten si usan la misma). Grabacion a `culto-AAAA-MM-DD_HH-MM-SS.mp4` (mp4_output, si no ffmpeg_muxer). Transmision RTMP (pide servidor y clave) o SRT/RIST (ffmpeg_mpegts_muxer, sin clave), 20 reintentos cada 10 s. Los encoders se sueltan al quedar sin salidas. Configuracion en config.json (`{"config":..., "inputs":...}`).

## Migrado
- `obs-ffi/outputs.rs`: encoders, servicio y salidas de libobs. `adv-core/outputs.rs`: reglas y mensajes de error iguales a Python. `adv-core/config.rs`: Config con valores por defecto de Python, lectura/escritura del mismo formato conservando campos desconocidos, guardado atomico, resolucion y fps al iniciar.
- Motor: start/stop de grabacion y transmision, estadisticas (cuadros perdidos, congestion, reconectando), cierre ordenado (salidas, encoders, escenas, libobs).
- La app guarda en `%APPDATA%\ADV-Studio-Slint\config.json` (otra carpeta que la de Python); si no existe, importa la de Python en solo lectura. Guarda al cerrar y cada 15 s. En `--auto-exit` (CI) no lee ni guarda.
- Interfaz: Grabar/Transmitir con cronometro, panel de Configuracion (carpeta, servidor, clave, bitrates, resolucion, mezcla de grabacion y de transmision).
- Hallazgo: libobs busca `obs-ffmpeg-mux.exe` junto al programa que la usa, no junto a obs.dll. El motor lo copia al iniciar; si se empaqueta la app, ese archivo debe ir junto al .exe.

## Pruebas en Windows (GitHub Actions)
- 36 pruebas de reglas/configuracion; `outputs_obs.rs` con libobs real: graba 5 s de video de color + tono; el MP4 resultante (927 834 bytes) tiene `moov`, `avc1` (H.264) y `mp4a` (AAC), y los bytes crecen mientras graba. Doble grabacion, segunda grabacion tras una transmision, errores de transmision con los textos de Python, transmision a un puerto cerrado sin colgarse y cierre limpio.
- Autoprueba de la interfaz: los botones Grabar/Transmitir llaman al motor (grabar crea un archivo de mas de 1 KB; transmitir sin clave muestra el mensaje).
- Rendimiento (2 rondas, 4 nucleos, sin GPU, sin grabar): RAM Slint 61 MB contra 148-189 MB de Python. CPU: Slint 7,4 a 14,1 % y Python 8,2 a 11,7 % segun la corrida; el ruido entre corridas es mayor que la diferencia, asi que no hay conclusion de CPU.

## Pendiente / no verificado
- Transmitir a un servidor real (YouTube, Facebook, SRT): no hay servidor en CI. Solo se probo que falla y se detiene bien contra un puerto cerrado.
- Grabar con camara real, CPU mientras codifica y estabilidad en servicios largos.
- Guardado y carga de la configuracion con la interfaz real (la autoprueba de CI no guarda). La logica esta probada con pruebas unitarias de archivos temporales.
- Detener una grabacion bloquea la ventana hasta que libobs cierre el archivo (normalmente menos de un segundo, maximo 10 s).
- Cambiar la resolucion o los fps se aplica al reiniciar; el cambio en caliente no esta migrado.

## Atajos de teclado (agregado)
Mismas acciones y teclas por defecto que shortcuts.py (Enter = Corte, Espacio = Transicion, Ctrl+R = Grabar, 1 a 9 eligen la capa n de la escena en Vista previa) y las que el usuario cambio en `config["shortcuts"]` (se leen de la configuracion importada). Un cuadro de texto con foco se queda con sus teclas (no corta al escribir). Overlays, Multiview, Titulo, Biblia, Subtitulos y Lista avisan "aun no esta migrada". No esta migrada la ventana para cambiar las teclas ni el aviso de teclas repetidas en la interfaz (la regla `conflicts` ya existe y esta probada). Verificado: pruebas unitarias de teclas y la autoprueba de CI (Enter corta, Ctrl+1 avisa). No verificado: teclado fisico real (Ctrl+letra llega como caracter de control en Windows; se normalizo pero solo se probo con la funcion, no con pulsaciones).
