"""Puente opcional a adv_core (Rust, PyO3). Si el módulo no está instalado, todo sigue en Python."""

from __future__ import annotations

import logging

log = logging.getLogger("adv.native")

try:
    import adv_core
    from adv_core import grid_shape as native_grid_shape
    log.info("adv_core %s cargado: grid_shape usa Rust", adv_core.__version__)
except ImportError:  # sin Rust (por ejemplo, al correr desde el código fuente sin compilar)
    native_grid_shape = None
    log.info("adv_core no está instalado: se usan las funciones Python")
