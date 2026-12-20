# Etapa 3C: mezclador de audio (Slint + Rust + libobs)

## Auditoria del original (audio.py, core/mixer.py, core/sources.py, buses_dialog.py, dialogs.py::FiltersDialog)
- Volumen por entrada (0..1) y volumen general (Master). Ganancia real = 0 si esta silenciada, si no volumen x master (asi lo silenciado no se cuela por la transicion).
- Silenciar, Mono (OBS_SOURCE_FLAG_FORCE_MONO = 2), Solo y Escuchar (monitoreo; con algun Solo suena solo lo que tiene Solo; Escuchar solo oye lo que esta en vivo y no esta silenciado).
- Buses: mascara de 6 pistas de libobs; la app usa M (pista 1), A (2) y B (3). Fuente nueva = solo M.
- Medidores propios: callback de audio de cada fuente (pico antes del volumen, el volumen se aplica por calculo) y pico de las mezclas finales 0, 1 y 2 (`obs_add_raw_audio_callback`). Nivel = dB, piso -100.
- Quitar/restaurar el audio de un input de video sin quitar su video (guarda y devuelve sus buses).
- Filtros: por input; un input de video ofrece filtros de video y uno de solo audio, filtros de audio (se ocultan los obsoletos, mismo nombre = gana la version mas nueva). Se guardan con tipo, nombre, estado y ajustes.
- Se guarda por input: volume, muted, buses, mono, audio_enabled, filters (config.json). El volumen de versiones viejas (schema < 2) se ignora.

## Migrado
- `obs-ffi` (unica capa que toca libobs): volumen, silencio, mono, buses, monitoreo, filtros (crear, agregar, quitar, ordenar, activar, actualizar ajustes, leer el orden real), `LevelTap` y `MixTap`. Los medidores guardan el pico en un atomico: la interfaz lo lee sin bloquear el hilo de audio ni la ventana (se lee cada 40 ms).
- `adv-core/mixer.rs`: reglas puras con pruebas (rutas, monitoreo, dB, ganancia, caida del medidor). `engine.rs`: estado de audio por input, master, solo/escuchar, buses, filtros, guardar y abrir con todo lo anterior.
- Interfaz: mezclador con Master, medidores M/A/B, un canal por entrada (volumen, Mute, Solo, Mono, M/A/B, Filtros), quitar/restaurar audio de inputs de video, panel de filtros (subir, bajar, activar, quitar, agregar, ajustes).

## Pruebas en Windows (GitHub Actions)
- `mixer_obs.rs`, con audio real (WAV de 440 Hz generado, sin tarjeta de sonido): el medidor marca -6,0 dB en la entrada y en la mezcla Master (amplitud 0,5); volumen 0,5 baja a cerca de -12 dB; volumen general; silenciar deja el volumen en 0 y el medidor en el piso; mono; enviar a la mezcla A hace que A reciba audio; Solo y Escuchar llegan a libobs; filtros (ganancia y limitador: agregar, ajustes, orden leido de libobs, apagar); quitar y restaurar audio; guardar y abrir; cierre con todo vivo.
- Autoprueba de la interfaz (`UI_SELFTEST`): llama a los mismos callbacks que los botones (escena nueva/copia, agregar entrada de audio, Mute, volumen, bus A, mono, filtros, quitar) y comprueba el estado real del motor. Escalas 1, 1.25 y 1.5. El motor se cierra solo (sin referencias colgando).
- Rendimiento (2 rondas, sin tarjeta de video, sin audio sonando): Slint 10,2 % de CPU / 61 MB, Python 11,7 % / 187 MB. En la etapa anterior la misma prueba dio 3,1 % para Slint: la variacion entre corridas (3 a 12 %) es mayor que cualquier efecto del mezclador, asi que no se puede atribuir ni descartar costo de los medidores con estos datos.

## Pendiente / no verificado
- Escuchar por los audifonos: en CI no hay dispositivo de audio (libobs avisa "Failed to get device"). Se verifico que el pedido llega a libobs, no que se oiga.
- Entradas de micrófono y audio de la PC: se crean y funcionan en CI, pero sin dispositivo real no hay senal; no se probaron con sonido real.
- Los filtros se editan con un cuadro de JSON (solo las claves a cambiar). El formulario por propiedades del original (obs_properties) no esta migrado.
- Los botones del mezclador se probaron llamando a los callbacks, no con clics reales del raton.
- Elegir que mezcla va a grabacion y transmision (stream_bus / rec_bus): pertenece a las salidas, aun no migradas.
- Medicion con audio fluyendo y varios canales (mezclador cargado): falta.
