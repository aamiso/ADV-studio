# Fase 1.5: validar el ejecutable híbrido en Windows

Objetivo: comprobar que el `.exe` abre, que se ve y funciona como la versión Python, que `adv_core` carga dentro del programa y que sin `adv_core` el programa sigue funcionando.

## 1. Descargar el artefacto

1. En GitHub, entra al repositorio `aamiso/ADV-studio` y abre la pestaña **Actions**.
2. En la columna izquierda elige **Armar hibrido (Python + Rust)**.
3. Abre la corrida más reciente (debe mostrar la rama `hibrido/adv-studio` y un check verde).
4. Baja hasta **Artifacts** y descarga **ADV-Transmiter-Studio-hibrido-windows**.

## 2. Preparar la carpeta de prueba

1. Crea en el Escritorio una carpeta llamada `ADV-hibrido-prueba`.
2. Descomprime el zip dentro de esa carpeta. Debe quedar `ADV-hibrido-prueba\ADV-Transmiter-Studio\`.
3. No muevas el `.exe` de su carpeta.

## 3. Comprobar que `adv_core` va dentro

1. Abre la carpeta `ADV-Transmiter-Studio`.
2. Con el buscador de Windows (o Ctrl+F dentro de la carpeta) busca `adv_core`.
3. Debe aparecer un archivo `adv_core...pyd`. Anota su ruta completa.

## 4. Abrir el programa

1. Doble clic en `ADV-Transmiter-Studio.exe`.
2. Debe abrir sin mensajes de error.
3. Compara con la versión Python de tu primo: la barra superior, la vista previa y en vivo, escenas, inputs y mezclador deben verse igual.
4. Cierra el programa.

## 5. Ver si `adv_core` cargó

1. Abre `log.txt`, que está junto al `.exe`.
2. Busca la palabra `adv_core`.
3. Resultado esperado: `adv_core 0.1.0 cargado: grid_shape usa Rust`.
4. Si dice `adv_core no está instalado`, `adv_core` no cargó: anótalo y mándanos el `log.txt`.

## 6. Probar sin `adv_core` (respaldo Python)

1. Cierra el programa.
2. Mueve el archivo `adv_core...pyd` a otra carpeta (no lo borres).
3. Abre `ADV-Transmiter-Studio.exe` otra vez.
4. Debe abrir igual. En `log.txt` debe aparecer `adv_core no está instalado: se usan las funciones Python`.
5. Cierra el programa y regresa el archivo `.pyd` a su carpeta.

## 7. Funciones principales (con `adv_core` cargado)

Marca cada punto como OK o FALLA:

- [ ] Crear o cambiar de escena.
- [ ] Agregar un input de imagen y ver que aparece en la vista previa.
- [ ] Cortar a la escena en vivo y usar Fundido.
- [ ] Mover un volumen en el mezclador y silenciar un canal.
- [ ] Abrir el Multiview: se deben ver las celdas en la cuadrícula correcta (2, 4, 6 u 8 cuadros).
- [ ] Grabar unos 10 segundos y detener. Debe aparecer un archivo `culto-...mp4` en la carpeta de grabaciones.
- [ ] Abrir Configuración y Atajos sin error.

## 8. Dependencias del `.pyd` (opcional)

Solo si quieres revisar qué DLL necesita. Lo esperado es `vcruntime140.dll` y las `api-ms-win-crt-*.dll` del sistema. Si el `.pyd` no carga por falta de DLL, Windows mostrará un error al importarlo y el `log.txt` lo registrará como `adv_core no está instalado`.

## Qué mandar si algo falla

- El `log.txt` completo.
- Una captura de la pantalla con el error.
- Qué punto de la lista falló y qué hiciste antes.
