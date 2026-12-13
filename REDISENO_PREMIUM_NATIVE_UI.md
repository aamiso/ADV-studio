# ADV Studio — Premium Native UI

## Objetivo

Elevar la interfaz de ADV Studio a una aplicación de producción audiovisual de escritorio, sobria y coherente, inspirada en la claridad de las aplicaciones profesionales de Apple (Final Cut Pro y Logic Pro) sin copiar su interfaz.

La prioridad es conservar la identidad y el flujo de trabajo de ADV Studio. Este documento define la dirección visual y la distribución objetivo antes de tocar el código de producción.

## Restricciones no negociables

- Mantener Python, PySide6, libobs y la arquitectura actual.
- No modificar el motor de OBS, composición, escenas, audio, overlays, transmisión ni grabación como parte del rediseño visual.
- No eliminar funciones existentes ni cambiar sus comportamientos.
- No separar Escenas e Inputs en zonas independientes: deben pertenecer a un único panel de producción.
- Preview y Program siguen siendo las dos superficies centrales y más importantes.
- Transiciones y Overlays permanecen juntos.
- El mezclador conserva sus canales, medidores, mute y controles.
- Trabajar exclusivamente en `rediseno/adv-studio`; no alterar `main`.

## Diagnóstico de la rama actual

La rama ya contiene una ruta de interfaz nueva (`_build_ui_new`) y una hoja de estilos Fluent (`theme.FLUENT` / `adv_qss`). Sin embargo, su estructura actual coloca Escenas en una barra lateral izquierda y los Inputs en un panel inferior independiente. Esa separación contradice el flujo solicitado.

La implementación actual también usa contornos de 2 px, radios amplios y superficies tipo tarjeta en muchos elementos. El resultado se siente más como un dashboard de componentes que como una estación de producción integrada.

La fuente configurada es Segoe UI Variable/Segoe UI, lo cual es más fiable en Windows que depender de SF Pro, que puede no estar instalada.

## Distribución objetivo

### 1. Barra de menús

Usar el menú nativo de Qt (`QMainWindow.menuBar()`) con:

- **ADV Studio**: Acerca de, Preferencias y Salir.
- **File**: Nuevo proyecto/colección si existe esa operación; guardar configuración y salir. No inventar operaciones de proyecto que el motor no soporte.
- **Edit**: deshacer/rehacer solo si existe historial real; de lo contrario, dejar únicamente acciones existentes como Preferencias y atajos.
- **View**: mostrar/ocultar paneles, restablecer distribución, Multiview y salida limpia.
- **Scene**: nueva, duplicar, renombrar, eliminar, administrar capas y cambiar escena de Preview.
- **Tools**: herramientas de producción, buses de audio, overlays, ajustes y utilidades existentes.
- **Window**: ventana principal, Multiview, salida limpia y ventanas auxiliares abiertas.
- **Help**: guía de atajos, información de la aplicación y enlaces de ayuda existentes.

Los menús deben ser funcionales. No agregar comandos decorativos o vacíos.

### 2. Barra superior de transporte

Debajo del menú, una barra compacta con:

- Marca y nombre ADV Studio.
- Nombre de la escena seleccionada o estado de contexto.
- Estado del motor / conexión.
- Indicador de grabación y botón de grabar.
- Indicador de transmisión y botón de transmitir.

La transmisión debe ser la acción más visible, pero sin convertir toda la barra en una fila de botones grandes.

### 3. Área central: Preview y Program

- Dos monitores lado a lado, del mismo tamaño y con el máximo espacio útil posible.
- Preview marcado con un acento frío discreto.
- Program marcado con rojo solo cuando esté al aire; evitar bordes rojos permanentes y pesados.
- Mantener controles de reproducción de medios dentro de cada monitor cuando correspondan.
- Evitar tarjetas gruesas alrededor del video: el monitor debe sentirse como una superficie de trabajo.

### 4. Panel unificado Escenas + Inputs

Este es el cambio estructural más importante.

Crear un solo panel inferior de producción, con dos zonas internas:

- **Escenas**, una lista vertical compacta a la izquierda.
- **Inputs**, a la derecha, ocupando el resto del ancho y mostrando los elementos de la escena seleccionada.

Ambas zonas deben compartir el mismo contenedor, encabezado y contexto visual. La selección de una escena actualiza los Inputs dentro de ese mismo panel. No crear una barra lateral de escenas separada del panel de Inputs.

Mantener las acciones de crear/gestionar escenas y agregar/configurar inputs. Los mosaicos de inputs deben ser compactos, legibles y consistentes; el scroll debe funcionar sin forzar una altura rígida que desperdicie espacio.

### 5. Transiciones + Overlays

Mantenerlos relacionados en una sola franja de control, cerca de Preview/Program:

- Corte y transición seleccionada.
- Duración.
- Ocho controles de Overlay y su estado.
- Acceso contextual a configuración de overlays.

La franja debe tener jerarquía clara sin parecer una tarjeta independiente sobredimensionada.

### 6. Mezclador

- Mantenerlo como panel lateral derecho, separado sutilmente del área central.
- Canales alineados, nombres legibles, faders y medidores con buena visibilidad.
- El medidor usa verde/amarillo/rojo por nivel, sin decoración adicional.
- El panel no debe invadir el espacio de Preview/Program.
- Conservar el master y el comportamiento de los canales existentes.

## Lenguaje visual

- Tema oscuro de grafito: base aproximada `#17181B`, superficies `#202226`, superficies elevadas `#282B30`.
- Texto principal claro, texto secundario gris neutro.
- Líneas divisorias de 1 px y bajo contraste; evitar bordes de 2 px en todos los controles.
- Radios moderados de 5–7 px, no cápsulas en cada componente.
- Acento azul frío para Preview/selección; rojo únicamente para Program al aire, grabación/transmisión activa o alertas; verde para señal/estado correcto.
- Tipografía del sistema disponible en Windows (Segoe UI Variable o Segoe UI); no asumir que SF Pro está instalada.
- Iconos lineales consistentes, sin mezclar estilos.
- Espaciado deliberado y alineación precisa. Menos cajas, más superficies compartidas.
- Animaciones discretas y solo donde aporten respuesta funcional.

## Comportamiento y adaptación

- La distribución debe aprovechar ventanas de escritorio de tamaño normal y maximizado.
- No imponer un ancho mínimo excesivo sin comprobar el flujo real.
- Los paneles deben poder redimensionarse cuando sea razonable; priorizar un splitter de Qt frente a tamaños fijos.
- No ocultar controles esenciales detrás de menús si son acciones frecuentes.
- Conservar atajos actuales y documentarlos en Help.
- El menú y la barra superior deben usar acciones compartidas para que los atajos y botones no diverjan.

## Orden de implementación recomendado

1. Reestructurar únicamente el layout para unir Escenas e Inputs en un panel de producción.
2. Añadir la barra de menús y conectar solo acciones que ya existen.
3. Ajustar proporciones y redimensionamiento de paneles.
4. Sustituir el estilo Fluent actual por un tema propio y coherente de ADV Studio, sin dependencia visual obligatoria de Fluent Blue.
5. Revisar estados: normal, escena seleccionada, Preview, Program al aire, grabando, transmitiendo, input silenciado y medidores activos.
6. Ejecutar la aplicación y validar en Windows. Revisar logs y pruebas existentes antes de integrar.

## Criterio de aceptación

El rediseño está listo cuando la ventana se perciba como una estación de producción profesional, Escenas e Inputs estén claramente unidos en un mismo panel, Preview y Program sigan dominando el espacio central, Transiciones y Overlays permanezcan juntos, y todas las funciones existentes sigan comportándose igual.
