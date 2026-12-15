# ADV Core

Native Rust extension for ADV Studio, exposed to Python through PyO3.

## Current status

This is the first integration milestone. It provides a version identifier and a health check so CI can verify that the Rust library compiles, installs, and imports from Python.

The existing Python application and its `core/` package remain unchanged. libobs continues to own media capture, rendering, audio, and encoding.

## Build

The GitHub Actions workflow `Build ADV Core (Rust)` builds a Windows x64 wheel for Python 3.12 and uploads it as an artifact.

Rust is installed by GitHub Actions; a local Rust installation is not required for this CI build.
