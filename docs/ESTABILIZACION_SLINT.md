# Slint stabilization and validation

This historical stage ran on Windows CI with four cores, no physical GPU, software rendering and one monitor.

## Shutdown

The Rust `Obs` wrapper called `obs_shutdown` when its last reference was released. Displays held references to the engine and were destroyed first. A test started and stopped libobs three times in one process. The application also exited cleanly at three scale factors, with one engine reference remaining before shutdown.

An earlier access violation did not recur, but its cause was not isolated. The captured output did not establish that there were zero memory leaks.

## Input and geometry

Native video windows returned `HTTRANSPARENT` for hit testing so Slint could receive clicks. CI tested left and right clicks in Preview and a left click in Program at 100%, 125% and 150% scale. A 150 ms delay between moving and clicking made the test representative of normal pointer movement.

Geometry changes triggered native window movement and `obs_display_resize`. After resizing from 1280×720 to 1400×760, reported window and display sizes matched the Slint geometry. Smoothness during interactive border dragging was not tested.

## Display scaling

Tests used `SLINT_SCALE_FACTOR` at 1.0, 1.25 and 1.5. Geometry, video and clicks passed. Windows itself continued to report 96 DPI, so physical mixed-DPI monitors and changing system scale remained unverified.

## Performance comparison

The historical comparison used libobs 33.0.0, an empty 1280×720 scene at 30 fps, two video displays and a 1280×660 window. Runs lasted 40 seconds with the first 15 seconds discarded.

| Version | CPU median (% of one core) | CPU p95 | Working set | Peak private memory |
| --- | ---: | ---: | ---: | ---: |
| Python and PySide6 | 9.8 | 13.3 | 187 MB | 233 MB |
| Slint and Rust, default renderer | 11.7 | 14.8 | 50 MB | 47 MB |
| Slint and Rust, software renderer | 14.4 | 18.0 | 47 MB | 46 MB |
| Slint interface without engine | 0.0 | 0.0 | 27 MB | 7 MB |

Both engine-backed versions reached 30 fps in the recorded test. The Slint interface had fewer features and the CI environment was noisy. The results do not establish a CPU advantage on physical hardware. Manual multi-monitor, touch, drag and real-DPI testing remained open.
