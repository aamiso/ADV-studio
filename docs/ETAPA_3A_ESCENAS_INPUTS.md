# Etapa 3A: escenas e inputs (Slint + Rust + libobs)

## Que se migro (auditado contra engine.py, core/scenes.py, core/sources.py, core/transitions.py)
- `adv-core/model.rs`: reglas de escenas e inputs (solo video en escenas, la primera fuente llena el lienzo y las siguientes entran a medio tamano, no se quita lo que esta en vivo, la previa se reasigna, limite de 32 de audio, escena por defecto).
- `adv-core/engine.rs`: une el modelo con libobs. Inputs (imagen, video, stream, texto, captura de pantalla y tipos `raw:<id>` de libobs), escenas, capas (orden, ver/ocultar, bloquear, transformacion), Vista previa y En vivo con Corte y Fundido (500 ms como en Python), duplicar escena, guardar y abrir el formato de config.json de Python.
- `obs-ffi/objects.rs`: escenas, items, fuentes, ajustes y transiciones de libobs. Toda llamada a libobs pasa por esta capa.
- Interfaz: lista de escenas (Nueva, Copiar, Quitar, clic = Vista previa), lista de inputs (Agregar, A la escena, Quitar), capas de la escena (Arriba, Abajo, Ver/Ocultar, Bloq., Sacar), botones Corte y Fundido.

## Verificado en Windows (GitHub Actions)
- 23 pruebas puras + prueba con libobs real (`adv-core/tests/engine_obs.rs`): imagen BMP generada (64x32 cargada por libobs), texto, color, escenas, orden, visibilidad, bloqueo, corte y fundido, duplicar, guardar/abrir, cierre.
- App completa a escala 1, 1.25 y 1.5: video dibujando, geometria correcta, clics, cierre con codigo 0.
- Medicion (4 nucleos, sin GPU, 2 rondas): Slint 3.1 % CPU / 61 MB; Python 12.5 % / 192 MB. Ojo: Slint tiene hoy menos funciones activas que Python (sin audio, filtros ni salidas) y escenas casi vacias, asi que no es una comparacion equivalente.

## Pendiente / no verificado
- Camara: falta elegir el dispositivo (propiedades de libobs). Se muestra como no disponible, no se finge.
- Los botones nuevos de la interfaz no se probaron con clics reales (solo el motor que llaman). No hay selector de archivos: la ruta se escribe.
- Arrastrar y editar en la Vista previa (PosCanvas), filtros, capas/overlays, herramientas, salidas, Multiview.
- Importar un config.json con camara: esa entrada se informa como no restaurada y sus campos extra se perderian al guardar.
- Mezclador de audio: siguiente subetapa (3C).
