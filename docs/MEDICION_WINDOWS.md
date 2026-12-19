# Medición de rendimiento en Windows

Mide CPU y memoria de ADV Studio cada segundo, incluidos sus procesos hijos. Solo mide: no cambia nada del programa.

**Estado:** el script todavía no se ha ejecutado en Windows. Antes de usar sus números, corre la prueba de §5.

## 1. Qué se necesita

- Windows 10 u 11. No hace falta instalar nada: funciona con Windows PowerShell 5.1 (el que trae Windows).
- Los dos programas a comparar, cada uno en su carpeta:
  - la versión Python de tu primo (release o "Armar programa");
  - la versión híbrida: artefacto `ADV-Transmiter-Studio-hibrido-windows`.
- Carga el cargador, cierra navegador, juegos y programas que consuman CPU, y no uses la computadora durante la medición.

## 2. Preparar los archivos

1. Crea la carpeta `Escritorio\mediciones`.
2. Copia `medir_adv.ps1` y `prueba_medidor.ps1` dentro.
3. Si Windows bloquea los archivos descargados, haz clic derecho en cada uno, Propiedades, marca **Desbloquear** y acepta.

## 3. Abrir PowerShell en la carpeta

En el Explorador, entra a `Escritorio\mediciones`, escribe `powershell` en la barra de direcciones y presiona Enter.

Todos los comandos usan `-ExecutionPolicy Bypass`. Así no cambias la configuración de Windows.

## 4. Escenarios

Antes de medir, abre ADV Studio y prepara el escenario a mano. El script solo mide.

| Código | Qué preparar | Duración |
|---|---|---|
| `E0_reposo` | Programa abierto, sin escena en vivo, sin grabar | 60 s |
| `E1_previsualizacion` | Escena con 3 inputs (imagen, color y cámara o video) visible en la vista previa | 60 s |
| `E2_audio` | Un micrófono encendido con sonido constante; mezclador visible | 60 s |
| `E3_multiview` | Multiview abierto con 4 celdas | 60 s |
| `E4_grabacion` | Grabar a una carpeta de prueba | 60 s |

Comando (cambia el escenario, la versión y la ronda):

```
powershell -ExecutionPolicy Bypass -File .\medir_adv.ps1 -Escenario E0_reposo -Version "python-1.0.0" -Ronda 1
```

- `-Version` es una etiqueta libre. Usa algo que identifique la versión, por ejemplo `python-1.0.0` o `hibrido-e1dbacf`.
- `-Segundos` es 60 por defecto. Los primeros 2 segundos se descartan (`-Descartar 2`).

**Orden recomendado:**
- Ronda 1: versión Python en E0 a E4, luego la versión híbrida en E0 a E4.
- Ronda 2: la versión híbrida primero, luego la Python.
- Cierra el programa entre versiones. Nunca dejes dos copias abiertas: el script lo rechaza.

## 5. Prueba del sistema de medición (hazla primero)

```
powershell -ExecutionPolicy Bypass -File .\prueba_medidor.ps1
```

Tarda cerca de 45 segundos y crea un programa temporal de prueba (una copia de PowerShell con otro nombre). Debe mostrar cuatro líneas `PASA`:

- CPU del programa con dos hilos ocupados, cerca de 200 (100 = un núcleo).
- CPU del equipo, cerca de `200 / núcleos` por ciento.
- RAM privada que incluye los 300 MB reservados.
- Cuenta el proceso hijo (2 procesos).

Si alguna dice `FALLA`, no uses las mediciones de ADV Studio: mándanos el texto completo.

## 6. Dónde quedan los resultados

En la carpeta `mediciones\resultados`:

- `medicion_<escenario>_<version>_ronda<n>.csv`: una fila por segundo.
- `resultados_medicion.csv`: una fila por corrida, para comparar versiones y escenarios. Se va agregando; no lo borres entre rondas.

**Columnas del detalle** (`;` separa, el decimal es punto):

```
segundo;cpu_sistema_pct;cpu_app_nucleos_pct;cpu_app_equipo_pct;ram_ws_mb;ram_privada_mb;procesos;usada
```

Ejemplo de formato (los valores son marcadores, no mediciones):

```
1;x.x;x.x;x.x;xxx.x;xxx.x;2;0
2;x.x;x.x;x.x;xxx.x;xxx.x;2;0
3;x.x;x.x;x.x;xxx.x;xxx.x;2;1
```

**Columnas del resumen acumulado:**

```
fecha;version;escenario;ronda;muestras_usadas;nucleos;cpu_sistema_media;cpu_app_nucleos_media;cpu_app_nucleos_max;ram_ws_media_mb;ram_ws_max_mb;ram_privada_media_mb;ram_privada_max_mb;procesos_max
```

Para abrir el CSV en Excel con coma decimal (configuración en español), usa **Datos → Desde texto/CSV** y elige `;` como separador y `.` como separador decimal.

## 7. Cómo leer los resultados

- **`cpu_sistema_media`:** CPU de todo el equipo, en %. Incluye lo que hace Windows y el propio script (muy poco). Sirve para ver si la máquina está saturada.
- **`cpu_app_nucleos_media`:** CPU de ADV Studio y sus hijos. 100 = un núcleo completo; con varios hilos puede pasar de 100. Es la cifra para comparar versiones.
- **`cpu_app_equipo_media`** (solo en el detalle): lo mismo dividido entre el número de núcleos. Útil para comparar con `cpu_sistema`.
- **`ram_ws_*`:** memoria física en uso (working set). Cambia mucho con lo que se ve en pantalla.
- **`ram_privada_*`:** memoria reservada por el programa. Es la cifra más estable para comparar memoria.
- **`procesos`:** cuántos procesos contó (programa más hijos). En grabación o transmisión debe pasar de 1 a 2 por `obs-ffmpeg-mux.exe`.

**Reglas para comparar:**
- Compara solo escenarios iguales, con el mismo equipo y con cargador conectado.
- Compara la **media** y el **máximo** de las dos rondas. Si la diferencia de CPU media entre rondas de la misma versión es mayor a 15 %, la medición está ruidosa: repítela antes de sacar conclusiones.
- Una diferencia menor a esa variación no es una mejora ni un empeoramiento.

## 8. Problemas del script anterior y cómo se corrigieron

| Problema | Consecuencia | Corrección |
|---|---|---|
| No contaba procesos hijos | En grabación y transmisión faltaba `obs-ffmpeg-mux.exe` | Cuenta el programa y todos sus hijos, y registra cuántos son |
| El "CPU del equipo" era el del programa dividido entre núcleos | No se medía el sistema | Lee los tiempos del sistema con `GetSystemTimes` |
| Elegía el proceso con más memoria | Podía medir otro programa | Exige una sola copia y muestra la ruta |
| Formatos con `N1` | Con configuración en español el CSV podía romperse | Números siempre con punto decimal, sin depender de la configuración |
| `Start-Sleep 1` | El error se acumulaba segundo a segundo | Espera hasta el segundo exacto |
| Sin descarte del arranque | Las primeras muestras distorsionaban la media | Descarta 2 segundos (configurable) |
| El árbol de procesos se consultaba cada segundo | El propio script gastaba CPU | Se consulta cada 5 segundos |
| Un hijo nuevo sumaba todo su CPU de golpe | Subía el promedio de forma falsa | Cada proceso cuenta solo desde que se ve |
| Sin aviso con batería | Resultados no comparables | Avisa si la computadora está con batería |
| Sin resumen comparable | Había que armar la tabla a mano | `resultados_medicion.csv` acumulado, una fila por corrida |

## 9. Qué mandar de vuelta

- Los CSV de detalle y `resultados_medicion.csv`.
- El texto que mostró `prueba_medidor.ps1` (§5).
- La versión exacta de cada programa (número de corrida de CI).
- Si pasó algo raro (cierres, avisos de batería, mensajes en rojo), escríbelo tal cual.
