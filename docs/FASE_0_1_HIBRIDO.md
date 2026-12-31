# Python and Rust integration baseline

This record covers phases 0 and 1 of the `hibrido/adv-studio` experiment, starting from `main` at `b83b70e`. Application behavior remained unchanged.

## Phase 0

Windows CI run `49598448930` passed 74 tests. A Linux environment with Python 3.13 and the standard library also passed 74 tests. The test suite imports desktop and media libraries inside functions where possible. Separate workflow steps checked the Qt interface, libobs and speech components.

PyInstaller produced the Windows application and uploaded `ADV-Transmiter-Studio-windows` (107.6 MB). That run verified packaging without launching the packaged executable.

The proposed baseline measured CPU and memory at idle in two alternating 40-second rounds, discarding the first 15 seconds. Process measurement tools were available on the design branch and needed to be ported to the hybrid branch. Live services were outside the measurement scope.

## Phase 1

The optional PyO3 extension implements `grid_shape` in Rust to validate interoperability. It preserves Python object comparison behavior. `core/native.py` loads the extension when available and falls back to Python on an import error. `core/multiview.py` retains the Python implementation.

Parity tests covered 53 values, including negative numbers, floats, strings, `None`, booleans, large integers and tuples. The local release build showed no differences. The recorded test run passed 77 tests with the extension and passed with two skipped without it.

Windows CI built and installed a wheel with maturin, checked that tests were not skipped, packaged the application and verified the extension was included. Other migrations and performance changes were outside this phase.
