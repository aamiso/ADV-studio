# ADV Studio — Ajuste visual mínimo

## Objetivo

Conservar exactamente la distribución actual de ADV Studio. El rediseño no debe reorganizar paneles ni cambiar el flujo de trabajo. Solo se añadirán una barra de menús y una barra de producción superior, con un acabado visual premium y nativo.

## Alcance permitido

1. **Barra de menús nativa de escritorio**, usando `QMainWindow.menuBar()`, con únicamente:
   - **File**
   - **Edit**
   - **View**

   Los menús deben contener acciones reales ya soportadas por la aplicación. No crear acciones ficticias ni añadir menús Scene, Tools, Window o Help.

2. **Barra de producción superior**, colocada debajo de los menús y encima de la interfaz actual. Debe reunir los controles de producción que ya existen, como grabar, transmitir, estado del motor, rendimiento e información. Si se trasladan controles que hoy están abajo, conservar sus mismos widgets, señales y comportamiento.

## Lo que NO se debe cambiar

- Mantener la distribución actual de Preview, transición, Program, Escenas, Inputs y Mixer.
- No mover Escenas ni Inputs, ni unirlos, separarlos o convertirlos en una barra lateral nueva.
- No cambiar tamaños, proporciones, orden ni ubicación de los paneles actuales como parte de esta tarea.
- No rediseñar el mezclador, los monitores, los mosaicos de inputs ni los controles de transición.
- No modificar el motor libobs, escenas, audio, overlays, transmisión, grabación ni su lógica.
- No migrar tecnologías ni reestructurar la arquitectura.

## Dirección visual

- Acabado sobrio, premium y nativo, inspirado en aplicaciones profesionales de escritorio.
- Barra de menús discreta y barra de producción compacta, alineadas con el tema actual.
- Grafito oscuro, superficies integradas, separadores sutiles, tipografía del sistema y controles consistentes.
- Evitar tarjetas nuevas, bordes gruesos, botones sobredimensionados o una estética de dashboard.

## Implementación y validación

- Trabajar exclusivamente en `rediseno/adv-studio`; no modificar `main`.
- Reutilizar acciones, widgets y callbacks existentes siempre que sea posible.
- Mantener los atajos actuales y evitar conexiones duplicadas.
- Comprobar que la barra superior no reduzca de forma importante el espacio de trabajo ni cambie el comportamiento de la distribución actual.
- No afirmar que se probó en Windows si no se ejecutó allí.
