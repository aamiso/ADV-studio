# ADV Studio nativo (Slint + Rust + libobs)

Migracion en curso. La app oficial sigue siendo la de Python (raiz del repo); esto no la reemplaza ni la modifica.

| Crate | Responsabilidad | NO hace |
|---|---|---|
| `obs-ffi` | Unica capa que toca `obs.dll` (carga en tiempo de ejecucion con `libloading`): iniciar libobs, video, pantallas (`Display`). | Reglas, estado de la app, UI. |
| `adv-core` | Estado y reglas de ADV Studio (hoy: ciclo de vida del motor). Habla con libobs solo por `obs-ffi`. | Dibujar, conocer Slint o ventanas. |
| `adv-studio-ui` | Ventana Slint, huecos de video y ventanas hijas nativas (Windows). Reenvia eventos al nucleo. | Logica de negocio, llamadas directas a libobs. |

libobs hace captura, composicion, audio, codificacion, RTMP/SRT y grabacion. No se reescribe.

## Estado
Hecho y verificado en CI de Windows: el workspace compila, 3 pruebas unitarias, y el ejecutable con libobs real crea las dos pantallas (Vista previa y Program), dibuja y sigue el redimensionado.
No hecho: escenas, inputs, audio, grabar, transmitir, cierre seguro de libobs (`obs_shutdown`), reenvio del raton, DPI, mediciones. Los botones de la interfaz estan apagados a proposito.

## Ejecutar (Windows)
Necesita una carpeta con `obs.dll`, `libobs-d3d11.dll` y `data/` (p. ej. la de la rueda `pylibobs` 33.0.0.2: `pylibobs/_libs/windows/x86_64`).
`adv-studio-ui.exe --obs-dir <carpeta>` (o variable `OBS_BIN`). Sin carpeta, el motor aparece como "no iniciado" y no hay video.
`--auto-exit` es solo diagnostico de CI: redimensiona la ventana, imprime `UI_REPORT` y sale.

## Compilar
`cd native && cargo test --workspace && cargo build --workspace --release`. En Linux compila y prueba, pero no hay video (solo Windows).
