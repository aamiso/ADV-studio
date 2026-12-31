# Slint and Rust migration study

This document records the separate `rediseno/adv-studio` experiment. The Python and PySide6 application on `main` remains the production implementation described in the main README.

## Architecture

The proposed design separates the Slint interface, an `adv-core` Rust crate for application state and rules, and an `obs-ffi` crate for libobs access. libobs continues to handle capture, composition, audio and encoding. The interface runs on the main thread and communicates with the core through messages.

The optional PyO3 extension in `native/adv_core` on `main` serves a different integration path. A standalone Rust application can call Rust directly and does not need the Python extension layer.

## Stage plan

1. Establish a static Slint window with the existing production layout.
2. Connect libobs and render native Preview and Program displays.
3. Port scenes, sources and audio mixing.
4. Add transitions, recording and streaming.
5. Port Multiview, position editing, presentation tools, shortcuts and settings.
6. Evaluate visual effects and compare performance after each stage.

## Native video experiment

The Windows CI spike loaded libobs 33.0.0 from Rust, created native child windows and rendered a generated source into two displays. The windows followed Slint geometry during resizing and the test exited cleanly. The initial experiment did not verify full engine shutdown, physical GPU performance or mixed-DPI monitors.

Native video windows affect how the interface receives pointer events and how overlays can be drawn. Later stabilization work is recorded in [Slint validation](ESTABILIZACION_SLINT.md).

## Component mapping

| Python component | Proposed Rust or Slint counterpart |
| --- | --- |
| Qt layouts, controls and styles | Slint components and styles |
| Native video views | Native child windows and libobs displays |
| Scene and mixer logic | Rust core with libobs wrappers |
| Preview position editor | Dedicated interaction layer |
| Speech and presentation tools | Rust logic or a temporary auxiliary process |
| JSON settings | Compatible JSON serialization |
| Performance monitoring | Windows process and performance counters |

The initial comparison did not establish a CPU advantage. Interface feature coverage differed, and CI used software rendering. Physical workstation measurements with equivalent workloads remain necessary.
