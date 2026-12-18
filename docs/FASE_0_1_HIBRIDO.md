# Fases 0 y 1: línea base e integración PyO3 (rama `hibrido/adv-studio`)

Partimos de `main` en `b83b70e`. Ninguna función de la app cambió de comportamiento.

## Fase 0: estado de `main`

**Pruebas (74)**
- CI de Windows (corrida `49598448930`, paso "Pruebas" de "Armar programa (.exe)"): `Ran 74 tests ... OK`.
- Sandbox Linux con Python 3.13 y solo la biblioteca estándar: `Ran 74 tests ... OK`.
- Conclusión: las 74 pruebas no necesitan PySide6, pylibobs ni Vosk. Los módulos del motor importan esas librerías solo dentro de funciones.
- Los únicos pasos que sí usan esas librerías son el humo de Qt (`tests/smoke_fluent.py`) y las comprobaciones de libobs y voz del workflow, que ya pasaron en CI.

**Empaquetado de Windows**
- PyInstaller armó `ADV-Transmiter-Studio` y subió el artefacto `ADV-Transmiter-Studio-windows` (107.6 MB).
- No se ha ejecutado el `.exe` empaquetado en CI. Solo se comprueba que se arma.

**Línea base de rendimiento: método definido, sin medir todavía**
- Medir CPU y memoria del programa Python en Windows, en reposo, con 2 rondas alternadas de 40 s y descartando los primeros 15 s.
- Herramientas: `tools/medir_proceso.py` y `tools/reposo_python.py` existen solo en la rama `rediseno/adv-studio`. Hay que portarlas a `hibrido` antes de medir.
- No se incluyó la medición de un culto real, según lo acordado.

## Fase 1: `grid_shape` como prueba de interoperabilidad

No es una optimización. Es una función de búsqueda en tabla, elegida para comprobar que el puente Python/Rust funciona.

- `native/adv_core/src/lib.rs`: `grid_shape(n)` en Rust. Compara el valor como objeto de Python, igual que el diccionario original, así acepta cualquier tipo de entrada.
- `core/multiview.py`: `grid_shape_python` conserva la versión original. `grid_shape` usa Rust solo si `adv_core` está instalado.
- `core/native.py`: carga opcional de `adv_core`. Si falla con `ImportError`, se usa Python.
- `tests/test_native.py`: prueba de paridad con 53 entradas (negativos, decimales, texto, `None`, `True`, números enormes y tuplas). Sin `adv_core` se omite; el resto de las pruebas no cambia.

**Verificación**
- Sandbox: `cargo build --release` y comparación directa de las 53 entradas: 0 diferencias.
- Sandbox: 77 pruebas OK con `adv_core` cargado; 77 OK (2 omitidas) sin él.
- CI de Windows: workflow `Armar hibrido (Python + Rust)`. Compila el wheel con maturin, instala, falla si alguna prueba se omite, arma el programa y comprueba que `adv_core` quedó dentro.

**Fuera de alcance por ahora:** migrar otras funciones, medir rendimiento y cambiar la interfaz. Eso espera la revisión de resultados.
