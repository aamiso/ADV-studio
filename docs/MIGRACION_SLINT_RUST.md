# Migracion a Slint + Rust (plan y estado)

Regla: la app Python/PySide6 NO se borra ni se reemplaza hasta verificar la nueva. Todo en `rediseno/adv-studio`. Codigo nuevo en `native/adv_studio_ui`.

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
