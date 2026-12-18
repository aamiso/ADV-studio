"""Puente opcional a adv_core (Rust, PyO3). Si el módulo no está instalado, todo sigue en Python."""

from __future__ import annotations

import logging

log = logging.getLogger("adv.native")

try:
    from adv_core import grid_shape as native_grid_shape
except ImportError:  # sin Rust (por ejemplo, al correr desde el código fuente sin compilar)
    native_grid_shape = None
    log.info("adv_core no está instalado: se usan las funciones Python")
