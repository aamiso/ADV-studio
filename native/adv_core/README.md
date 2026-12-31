# ADV Core

ADV Core is an optional Rust extension for the Python application, exposed through PyO3.

## API

- `engine_version()` returns the extension version.
- `health_check()` returns a successful health-check result.
- `grid_shape(n)` returns the Multiview grid dimensions for supported cell counts and preserves Python comparison behavior.

The application retains its Python fallback when the extension is unavailable. Media capture, rendering, audio and encoding remain in libobs.

## Build

The [Build ADV Core (Rust) workflow](../../.github/workflows/build-rust-core.yml) builds a Windows x64 wheel for Python 3.12. The workflow can build the extension without a local Rust installation.
