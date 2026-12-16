# Estabilizacion Slint + Rust + libobs (etapa 2)

Todo se verifico en GitHub Actions (windows-latest: 4 nucleos, sin GPU, libobs con "Microsoft Basic Render Driver", un solo monitor). Lo que ese equipo no puede probar esta en "No verificado".

## 1. Cierre seguro de libobs: verificado
- `Obs` (obs-ffi) llama `obs_shutdown` al soltarse la ultima copia, y despues descarga la libreria. Cada `Display` guarda una copia de `Obs`, asi que siempre se destruye antes.
- Prueba `obs-ffi/tests/cierre.rs`: iniciar -> dejar correr video -> cerrar, 3 veces seguidas en el mismo proceso. Resultado CI: 3/3 correctas (libobs se puede reiniciar sin cerrar el programa).
- La app completa (`--auto-exit`) cierra en orden pantallas -> ventanas -> interfaz -> motor, con codigo de salida 0 y `engine_refs=1` justo antes de soltar el motor (nadie mas lo retiene). Se repitio a 3 escalas: sin caidas.
- No verificado: el acceso invalido (0xC0000005) de la primera prueba de la etapa 1 no volvio a aparecer, pero su causa exacta nunca se aislo. Fugas de memoria: libobs no mostro su linea de "memory leaks" en la salida capturada; no se puede afirmar "0 fugas".

## 2. Raton sobre Vista previa y Program: verificado con clics reales
- La ventana hija de video responde `HTTRANSPARENT` a `WM_NCHITTEST`: el raton la atraviesa y llega a Slint. Un `TouchArea` de Slint sobre cada hueco recibe los clics (izquierdo, derecho). Asi el menu contextual, la seleccion y el arrastre (PosCanvas) se pueden construir en Slint sin reenviar mensajes de Windows a mano.
- Prueba en CI con el cursor y clics reales (`SendInput`): izquierdo y derecho en Vista previa, izquierdo en Program -> `["preview:1","preview:2","program:1"]` a 100, 125 y 150 %.
- Un primer intento conto el tercer clic en el panel equivocado. Era la prueba: pulsaba en el mismo instante en que movia el cursor. Un raton real mueve antes de pulsar; con una espera de 150 ms la prueba pasa. No se confirmo si pasaria sin esa espera en un clic "teletransportado", pero no es un caso de uso real.
- No verificado: arrastres largos, rueda del raton, tactil, cursor cambiando de forma sobre el video.

## 3. Redimensionamiento: verificado en geometria, no en suavidad
- Se quito el sondeo de 40 ms: ahora cada cambio de posicion o tamano de un hueco (`changed` de Slint) mueve la ventana hija y avisa a libobs (`obs_display_resize`) al instante.
- Verificacion automatica tras cambiar la ventana de 1280x720 a 1400x760: la posicion/tamano que Windows reporta de cada ventana hija (`GetWindowRect`) y el tamano que libobs reporta (`obs_display_size`) coinciden exactamente con lo que pide Slint (`geometry_ok=true`).
- No verificado: que se vea fluido al arrastrar el borde con el raton (el bucle modal de Windows). Hay que mirarlo en un equipo real; capturas en CI solo muestran estados finales.

## 4. DPI: parcialmente verificado
- Se corrio a escala 1,0, 1,25 y 1,5 (variable `SLINT_SCALE_FACTOR`): geometria correcta, libobs dibujando, clics correctos. Esto prueba que la conversion logico -> pixel fisico es consistente.
- **Limite importante:** el CI no puede cambiar la escala real de Windows (requiere cerrar sesion), asi que `GetDpiForWindow` reporto 96 siempre. Lo probado es nuestra matematica con la escala que Slint usa, no el comportamiento de Windows con la pantalla al 125 o 150 %.
- No verificado: cambiar la escala con la app abierta; arrastrar la ventana entre monitores de distinta escala. La app depende de que winit/Slint la declare consciente de DPI (lo hace por defecto, no comprobado aqui).

## 5. Varios monitores: no verificable en CI
El runner tiene un monitor. Que se espera (sin verificar): las ventanas hijas se mueven con la ventana principal; al cruzar monitores con otra escala Slint cambia su escala, los huecos cambian y `changed` reajusta ventana y libobs. Riesgo conocido: un solo adaptador grafico de libobs (adapter 0) para todos los monitores; si la ventana pasa a otra GPU el rendimiento puede bajar.
**Prueba manual para ti:** abre `adv-studio-ui.exe --obs-dir <carpeta>`, arrastra la ventana a otro monitor y cambia su tamano; el video debe seguir cubriendo exactamente los dos cuadros.

## 6 y 7. Mediciones y comparacion con la version Python
Metodo (`tools/medir_proceso.py`, igual para ambas): CPU del proceso (todos los hilos, incluido libobs) / tiempo real, en % de UN nucleo; memoria de trabajo y privada. 40 s, se descartan los primeros 15 s. Rondas alternadas Slint/Python. FPS y tiempo de render de libobs: contadores de libobs (`obs_get_active_fps`, `obs_get_average_frame_time_ns`, cuadros atrasados).
Condiciones equivalentes: mismo libobs (pylibobs 33.0.0.2), video 1280x720 a 30 fps, escena vacia, dos pantallas (Vista previa y Program), ventana 1280x660, sin ningun input.
Diferencias que NO son equivalentes: la interfaz Python tiene muchos mas widgets y temporizadores que la Slint actual, que es un esqueleto sin funciones; los tamanos de las pantallas de video no son identicos.

### Resultados (CI, 2 rondas por version, mediana entre rondas)
| Version | CPU mediana (% de un nucleo) | CPU p95 | RAM de trabajo | Privada max |
|---|---|---|---|---|
| Python + PySide6 | 9,8 | 13,3 | 187 MB | 233 MB |
| Slint + Rust (render por defecto) | 11,7 | 14,8 | 50 MB | 47 MB |
| Slint + Rust (render por software) | 14,4 | 18,0 | 47 MB | 46 MB |
| Slint + Rust sin motor (solo interfaz) | 0,0 | 0,0 | 27 MB | 7 MB |

- **FPS y render de libobs (Slint):** 30,00 fps constantes, 0 cuadros atrasados en 1200 cuadros, tiempo de render medio 0,37 a 0,47 ms. En Python (bench.py): 30,00 fps, 0 atrasados, 0 saltados, 0,46 ms.
- **RAM:** Slint usa unas 4 veces menos (50 frente a 187 MB). Esta diferencia es grande y consistente entre rondas.
- **CPU:** no hay diferencia demostrable. Python salio entre 7,8 y 11,7 % segun la ronda; Slint entre 10,9 y 12,5 %. El ruido del CI (maquina virtual compartida, libobs dibujando por software) es del mismo tamano que la diferencia. Una primera medicion dio Slint 14,8 frente a 9,4, y otra 21,1 frente a 12,5 en otra corrida: por eso no se puede concluir que uno gaste menos CPU.
- **Interfaz sola:** la ventana Slint en reposo, sin motor, gasta 0,0 % de CPU: no redibuja si nada cambia. El CPU que se ve con motor es casi todo libobs (mismo motor en ambas versiones).
- Cambio hecho por la comparacion: las pantallas de libobs ahora usan 1 backbuffer, igual que la version Python. No se demostro que eso mejore el CPU.
- Render de Slint por software (`SLINT_BACKEND=winit-software`) fue peor que el predeterminado en el CI; no se usa.

### Lo que estas mediciones NO dicen
- No hay GPU en el CI: libobs dibuja por software, algo que en tu T490s (Intel UHD 620) no pasa. El CPU real sera distinto.
- La interfaz Slint es un esqueleto. Cuando tenga mezclador con medidores, miniaturas y Multiview, su CPU subira; la comparacion justa se repite en cada etapa.
- La RAM de Python incluye PySide6, vosk y numpy cargados; parte de esa diferencia desaparece en Slint solo por no tener esas funciones todavia (voz, por ejemplo).
- Para decidir algo sobre CPU hay que correr el mismo script en tu equipo: `tools/medir_proceso.py` y `docs/MEDICION_RENDIMIENTO.md`.

## Pendiente para la siguiente etapa
Probar a mano en Windows real (escala 125/150 %, dos monitores, arrastrar el borde), medir en tu equipo, y decidir cuanto de la logica de `core/*.py` se porta primero.
