# Migracion a Slint + Rust (plan y estado)

Regla: la app Python/PySide6 NO se borra ni se reemplaza hasta verificar la nueva. Todo en `rediseno/adv-studio`. Codigo nuevo en `native/adv_studio_ui`.

> Actualizacion etapa 1: el codigo ahora vive en el workspace `native/` (`obs-ffi`, `adv-core`, `adv-studio-ui`; ver `native/README.md`). La prueba `spike_obs_slint` se retiro: lo util paso a `obs-ffi` (carga de libobs, `Display`) y `adv-studio-ui` (ventanas hijas); sus resultados siguen documentados abajo. `native/adv_core` (PyO3) de `main` se descarto, no esta en esta rama.

## Estado real (etapa 0)
- Hecho: ventana Slint con la distribucion actual (barra superior, Vista previa | Transicion | En vivo, Inputs con Escenas dentro, Mezclador). Compila y pasa 1 prueba en Linux; CI de Windows en `.github/workflows/build-slint-ui.yml`.
- NO hecho: no hay libobs, ni escenas, ni inputs, ni audio, ni grabar/transmitir. Los botones estan apagados (no hacen nada) y los paneles dicen "motor no integrado". Nada esta simulado.
- No probado: la ventana nunca se vio en pantalla (ni aqui ni en Windows).

## Dependencias de PySide6 (auditoria, lineas por archivo)
Interfaz principal: main.py 1509, widgets.py 430, dialogs.py 839, voice_panel.py 519, tools_panel.py 282, text_style_page.py 242, theme.py 247, multiview.py 238, scenes_dialog.py 207, editor.py 180 (PosCanvas/PreviewEditor), glass.py 170, fluent_ui.py 76, icons.py 58, overlay_dialog.py 69, shortcuts_dialog.py 60, buses_dialog.py 59, bench.py 496 (solo el temporizador), launcher.py 144.
Logica sin PySide6 (se reutiliza como especificacion para Rust): core/*, audio.py, config.py, sysmon.py, shortcuts.py, engine.py.
Dependencia dura: `NativeVideo` (ventana hija nativa con Display de libobs). Hay que recrearla con el handle de ventana de Slint (winit) + HWND hijo; el "efecto cristal" no puede desenfocar encima del video, igual que en Qt.

## Etapas
1. (ahora) Estructura + ventana principal estatica.
2. Puente a libobs desde Rust (FFI propia; hoy se usa pylibobs/cffi). Primera prueba: Display de Preview con una fuente de color. Es el mayor riesgo: no verificado que se pueda en Slint.
3. Escenas e inputs (core/scenes, core/sources) y mezclador de audio.
4. Programa/transiciones, grabar y transmitir (x264 igual que hoy).
5. Multiview, PosCanvas, voz/biblia/titulos, atajos y configuracion.
6. Vidrio liquido progresivo (Slint no trae blur de fondo: se hace con capas pre-desenfocadas).
Cada etapa: pruebas + medicion con bench (docs/MEDICION_RENDIMIENTO.md) comparada con la version Python.

## Nota
En `main` hay un crate `native/adv_core` (PyO3, puente Python<->Rust) subido por separado. Es otra via (Rust dentro de Python). No esta en esta rama; hay que decidir si se usa o se descarta.

---
# Etapa 1: resultado de la prueba libobs + Slint (verificado en CI de Windows)

Prueba desechable en `native/spike_obs_slint` (workflow `spike-obs-slint.yml`, capturas en la rama `capturas-spike`).

**Demostrado (corrida real en windows-latest, sin GPU, render por software "Basic Render Driver"):**
- Un binario Rust con ventana Slint obtiene su HWND (`raw-window-handle-06`), crea dos ventanas hijas nativas y llama a `obs_display_create` de libobs sobre cada una.
- libobs 33.0.0 (obs.dll de la rueda pylibobs, cargada con `libloading`, sin PyO3 ni Python) inicia, resetea video (d3d11), carga el plugin `image-source`, crea escena + fuente de color real y la muestra en las dos pantallas (Vista previa y Program): ~97 dibujos por pantalla en ~3 s, la captura muestra el color de la fuente.
- Las ventanas hijas siguen los huecos de Slint (posicion y tamano leidos de `absolute-position` x factor de escala) y `obs_display_resize` se aplica al cambiar el tamano de la ventana: confirmado en la captura despues del cambio de tamano.
- Cierre limpio (codigo 0) destruyendo los displays.

**No demostrado / riesgos abiertos:**
- Nunca visto en un monitor real ni con GPU; DPI 125/150 % y varios monitores sin probar.
- `obs_shutdown` completo no se probo (la prueba termina el proceso); hay que probarlo en la etapa real.
- Una primera corrida (sin el plugin) termino con acceso invalido (0xC0000005); con el plugin cargado y sin `obs_shutdown` no se repitio. Causa no aislada: queda como riesgo.
- Las ventanas nativas tapan lo de Slint que haya encima (igual que Qt): sin desenfoque de vidrio sobre el video. El raton sobre los videos lo recibe la ventana hija, no Slint (clic derecho en tiles, PosCanvas y arrastres necesitan reenvio de eventos o una capa propia).
- Sincronizar posicion con un temporizador de 40 ms deja un retraso visible al redimensionar; mejor engancharlo al evento de cambio de geometria.
- Rendimiento (CPU/RAM) no medido todavia contra la version Python.

## Que reemplaza a que (PySide6 -> Slint/Rust)
| Pieza actual | Destino |
|---|---|
| Layouts, botones, listas, paneles, mezclador, barra superior, estilos (theme.py/QSS) | Slint (componentes propios) |
| Animaciones de hover/luz (glass.py) | Slint (animate), sin temporizador compartido |
| Iconos SVG (icons.py) | Slint `@image-url` svg |
| NativeVideo | Ventana hija HWND + Display (probado arriba) |
| Multiview (una Display por celda) | Igual que arriba, N ventanas hijas |
| PosCanvas / PreviewEditor (arrastrar y escalar capas sobre el video) | Solucion propia: capa transparente superior (ventana "layered" con hit-test) o editor en ventana aparte. Requiere prueba especifica |
| Menus contextuales, dialogos (Configuracion, overlays, atajos, buses, escenas) | Slint (PopupWindow / ventanas secundarias) |
| Atajos de teclado (shortcuts.py) | Slint FocusScope para la ventana + RegisterHotKey si deben ser globales (por decidir) |
| Timers de la GUI (100 ms de _tick) | `slint::Timer` o hilo del nucleo con canal |
| Voz (vosk, sounddevice, numpy) | Nucleo Rust: crates `vosk` + `cpal`, o proceso Python auxiliar mientras tanto. Necesita decision |
| Biblia / titulos / creditos / subtitulos (core/*.py sin Qt) | Portar a Rust como logica pura, con las mismas pruebas |
| Configuracion (config.py, JSON) | `serde_json` con el mismo formato |
| bench.py / sysmon.py | Portar (PDH y GetSystemTimes via `windows-sys`) |
| Launcher | Se mantiene el de Python hasta cerrar la migracion |

## Decision sobre `native/adv_core` (la de `main`)
Se descarta para esta arquitectura. Es un modulo PyO3 (Rust como extension de Python): sirve si Python sigue siendo el proceso principal, pero aqui el proceso principal es Rust y Python desaparece, asi que seria una capa que solo mete dependencia de Python y de abi3. No tiene logica que aprovechar (dos funciones de prueba). No se toca `main`: simplemente esta rama no lo usa.

## Arquitectura propuesta (una responsabilidad por capa)
- **Slint**: solo dibuja y emite eventos. Sin logica de negocio.
- **`adv-core` (crate Rust, sin Slint ni UI)**: estado (escenas, inputs, mezclador, config), reglas y comandos. Habla con libobs solo a traves de `obs-ffi`.
- **`obs-ffi` (crate Rust)**: la unica capa que toca obs.dll (`libloading`), con wrappers seguros: Engine, Scene, Source, Display, Output. Hoy esta en `native/spike_obs_slint/src/obs.rs` en version minima.
- **libobs**: captura, composicion, audio, codificacion, RTMP/SRT, grabacion. No se reescribe.
- Hilos: la UI en el hilo principal; libobs con sus hilos; un canal de mensajes entre nucleo y UI (nada de bloqueos en el hilo de la UI).

## Plan siguiente (esperando tu aprobacion antes de cambios grandes)
1. Convertir `native/` en un workspace Cargo: `obs-ffi`, `adv-core`, `adv-studio-ui`; mover lo util de la prueba a `obs-ffi`; borrar la prueba.
2. Probar `obs_shutdown` completo, reenvio de raton sobre los videos y DPI; medir CPU/RAM contra la version Python con el mismo escenario.
3. Escenas, inputs (color, imagen, camara, ventana, pantalla) y mezclador con medidores reales.
4. Grabar y transmitir (x264 igual que hoy), luego transiciones y Program.
5. Multiview, PosCanvas, voz/biblia, atajos, configuracion; vidrio progresivo.
