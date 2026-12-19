"""Pruebas de config.py: guardar, leer y comportamiento ante archivos dañados.

Usan una carpeta temporal (APPDATA), no la del usuario.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path

import config


class ConfigFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("APPDATA")
        os.environ["APPDATA"] = self._tmp.name
        self.file = Path(self._tmp.name) / "ADV-Transmiter-Studio" / "config.json"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self._old
        self._tmp.cleanup()

    def test_sin_archivo_usa_valores_por_defecto(self):
        cfg, inputs = config.load()
        self.assertEqual(cfg, config.DEFAULTS)
        self.assertEqual(inputs, [])

    def test_guardar_y_leer_conserva_todo(self):
        cfg = dict(config.DEFAULTS, resolution="1920x1080", stream_key="clave-prueba", extra_futuro=7)
        inputs = [{"name": "Imagen 1", "type": "image", "uid": 3}]
        config.save(cfg, inputs)
        leido_cfg, leido_inputs = config.load()
        self.assertEqual(leido_cfg["resolution"], "1920x1080")
        self.assertEqual(leido_cfg["stream_key"], "clave-prueba")
        self.assertEqual(leido_cfg["extra_futuro"], 7)  # campos desconocidos no se pierden
        self.assertEqual(leido_inputs, inputs)

    def test_archivo_guardado_tiene_formato_compatible_con_python(self):
        config.save(dict(config.DEFAULTS), [])
        data = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"config", "inputs"})

    def test_no_deja_archivo_temporal(self):
        config.save(dict(config.DEFAULTS), [])
        self.assertFalse(self.file.with_suffix(".tmp").exists())

    def test_valores_que_faltan_se_completan_con_el_defecto(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps({"config": {"resolution": "800x600"}}), encoding="utf-8")
        cfg, inputs = config.load()
        self.assertEqual(cfg["resolution"], "800x600")
        self.assertEqual(cfg["fps"], config.DEFAULTS["fps"])
        self.assertEqual(inputs, [])

    def test_archivo_danado_no_rompe_la_lectura(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text("{esto no es json", encoding="utf-8")
        cfg, inputs = config.load()
        self.assertEqual(cfg, config.DEFAULTS)
        self.assertEqual(inputs, [])

    def test_guardar_sin_poder_escribir_no_lanza_error(self):
        # Si la carpeta de configuración es un archivo, guardar debe registrar el error, no caerse.
        blocker = Path(self._tmp.name) / "ADV-Transmiter-Studio"
        blocker.write_text("soy un archivo, no una carpeta", encoding="utf-8")
        config.save(dict(config.DEFAULTS), [])  # no debe lanzar

    def test_riesgo_documentado_guardar_sobrescribe_archivo_danado(self):
        # Comportamiento actual: un archivo dañado se pierde en el siguiente guardado, sin respaldo.
        # Si se decide hacer respaldo (config.json.bak), esta prueba debe cambiar.
        self.file.parent.mkdir(parents=True)
        self.file.write_text("{dañado", encoding="utf-8")
        config.load()
        config.save(dict(config.DEFAULTS, resolution="1280x720"), [])
        self.assertNotIn("dañado", self.file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
