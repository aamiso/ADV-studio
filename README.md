# ADV Transmiter Studio

Programa sencillo para transmitir en vivo los cultos de la iglesia, hecho a la medida
(cámaras, audio, textos, subtítulos automáticos y versículos).

Usa el motor de OBS (libobs) por dentro, a través de [pylibobs](https://github.com/jonata/pylibobs).
No necesita tener OBS instalado.

## Estado

**Prueba 1:** ventana con la vista previa de una cámara en vivo.

## Cómo probarlo (sin instalar nada)

1. Entra a la pestaña **Actions** de este repositorio.
2. Abre la última ejecución de **Armar programa (.exe)** (debe tener una palomita verde).
3. Baja hasta **Artifacts** y descarga **ADV-Transmiter-Studio-windows**.
4. Descomprime el `.zip` en una carpeta.
5. Abre **ADV-Transmiter-Studio.exe**.
6. Elige tu cámara en la lista de abajo.

Si algo falla, el programa crea un archivo **log.txt** junto al `.exe`. Pega su contenido
cuando pidas ayuda.

## Instalar y actualizar

Cada versión publicada en **Releases** trae dos archivos:

- **ADV-Studio-Setup.exe**: el instalador. Se instala solo para tu usuario (no pide administrador) y crea los accesos
  directos. Abre siempre **ADV Studio** desde el acceso directo (es el launcher).
- **ADV-Launcher-windows.zip**: el programa sin instalar. La actualización del launcher usa `ADV-Studio-Setup.exe`.

Cuando hay una versión nueva, el launcher avisa y muestra **Actualizar ahora**: descarga el archivo, comprueba que es el
correcto y se reinicia solo. Cierra ADV Studio antes de actualizar.

### Cómo publicar una versión nueva

1. En GitHub: **Releases > Draft a new release**.
2. En **Choose a tag** escribe la versión, por ejemplo `v1.1.0`, y elige **Create new tag**.
3. Pulsa **Publish release**.
4. En la pestaña **Actions** se ejecuta **Publicar release**. A los 10 a 20 minutos el release trae los dos archivos y el
   launcher de todos empezará a avisar.

## Licencia

GNU GPL v3 (ver `LICENSE`). El motor de OBS usa GPL, por eso este programa también es de código abierto.
