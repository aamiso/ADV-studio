"""Pruebas de interoperabilidad Python/Rust. Son técnicas: no miden rendimiento.

Sin adv_core instalado la prueba de paridad se omite, y la versión Python sigue cubierta por test_multiview.
"""

import unittest

from core import multiview
from core.native import native_grid_shape

CASES = list(range(-5, 40)) + [4.0, 4.5, "4", None, True, 10**40, -(10**40), (4,)]


class PythonFallback(unittest.TestCase):
    def test_python_version_keeps_its_table(self):
        self.assertEqual(multiview.grid_shape_python(12), (3, 4))
        self.assertEqual(multiview.grid_shape_python(7), (2, 2))


@unittest.skipIf(native_grid_shape is None, "adv_core no está instalado")
class RustParity(unittest.TestCase):
    def test_same_answer_as_python_for_every_input(self):
        bad = []
        for n in CASES:
            try:
                expected = multiview.grid_shape_python(n)
            except TypeError:
                expected = "TypeError"
            try:
                got = native_grid_shape(n)
            except Exception as exc:  # noqa: BLE001 - cualquier error de Rust es un fallo de paridad
                got = type(exc).__name__
            if expected != got:
                bad.append((n, expected, got))
        self.assertEqual(bad, [])

    def test_grid_shape_uses_rust_when_installed(self):
        self.assertIs(multiview.native_grid_shape, native_grid_shape)
        self.assertEqual(multiview.grid_shape(12), (3, 4))


if __name__ == "__main__":
    unittest.main()
