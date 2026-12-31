# Stage 3A — Scenes and inputs

This historical Slint, Rust and libobs experiment compared behavior with the Python implementation in `engine.py` and `core/`.

## Implementation

- `adv-core/model.rs` models video-only scenes and inputs. The first source fills the canvas, later sources start at half size, and the live scene cannot be removed. The model includes a default scene and a limit of 32 audio inputs.
- `adv-core/engine.rs` connects the model to libobs. It supports image, video, stream, text and screen sources, raw libobs source types, layer ordering, visibility, locking, transforms, scene duplication and Python-compatible configuration.
- `obs-ffi/objects.rs` wraps libobs scenes, items, sources, settings and transitions.
- The interface provides scene and input lists, layer controls, Preview and Program, Cut and a 500 ms Fade.

## Recorded validation

Windows CI ran 23 pure tests and a libobs integration test covering generated images, text, color, scenes, ordering, visibility, locking, transitions, duplication, configuration and shutdown. The application rendered video and handled clicks at scale factors 1, 1.25 and 1.5.

Two runs on a four-core machine without a GPU recorded 3.1% CPU and 61 MB for Slint versus 12.5% and 192 MB for Python. The workloads differed substantially, so these figures cannot establish a performance advantage.

## Open items at this stage

Camera device selection, direct file selection, preview manipulation, filters, overlays, outputs and Multiview remained incomplete. Camera entries in imported configuration could not be restored fully. Audio mixing was planned for the next stage.
