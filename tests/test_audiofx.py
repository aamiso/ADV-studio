"""Efectos de audio por canal, con un libobs de mentira: crean el filtro una vez y luego solo lo activan o desactivan."""
import json
import unittest

from core import audiofx


class FFilter:
    def __init__(self, kind, name, settings):
        self.kind, self.name, self.settings, self.enabled, self.released = kind, name, dict(settings), True, 0

    def update(self, s):
        self.settings.update(s)

    def get_settings(self):
        return type("D", (), {"to_json": lambda _s, f=self: json.dumps(f.settings)})()

    def release(self):
        self.released += 1


class FSource:
    def __init__(self):
        self.f = {}

    def get_filter_by_name(self, n):
        return self.f.get(n)

    def add_filter(self, flt):
        self.f[flt.name] = flt


class AudioFxTest(unittest.TestCase):
    def setUp(self):
        self._old = audiofx._filter_cls, audiofx._enum
        audiofx._filter_cls = lambda: type("F", (), {"create": staticmethod(FFilter)})
        self.ids = ["noise_suppress_filter_v2", "compressor_filter", "gain_filter", "async_delay_filter", "limiter_filter"]
        audiofx._enum = lambda: self.ids
        self.s = FSource()

    def tearDown(self):
        audiofx._filter_cls, audiofx._enum = self._old

    def test_disponibles_segun_libobs(self):
        self.assertEqual(audiofx.available(), {"denoise", "compressor", "gain", "delay", "limiter"})  # sin puerta de ruido

    def test_encender_apagar_no_pierde_ajustes(self):
        audiofx.set_on(self.s, "gain", True)
        f = self.s.f["adv:gain"]
        self.assertEqual((f.kind, f.settings, f.enabled), ("gain_filter", {"db": 6.0}, True))
        f.settings["db"] = 3.0  # el usuario lo ajusta
        audiofx.set_on(self.s, "gain", False)
        self.assertFalse(audiofx.is_on(self.s, "gain"))
        audiofx.set_on(self.s, "gain", True)
        self.assertEqual((len(self.s.f), self.s.f["adv:gain"].settings["db"]), (1, 3.0))

    def test_apagar_lo_que_no_existe_no_crea_nada(self):
        audiofx.set_on(self.s, "denoise", False)
        self.assertEqual(self.s.f, {})

    def test_filtro_que_libobs_no_trae(self):
        with self.assertRaises(RuntimeError):
            audiofx.set_on(self.s, "gate", True)

    def test_retraso(self):
        self.assertEqual(audiofx.get_delay(self.s), 0)
        audiofx.set_delay(self.s, 250)
        self.assertEqual(audiofx.get_delay(self.s), 250)
        audiofx.set_delay(self.s, 99999)
        self.assertEqual(audiofx.get_delay(self.s), 5000)  # tope
        audiofx.set_delay(self.s, 0)
        self.assertEqual(audiofx.get_delay(self.s), 0)
        self.assertFalse(self.s.f["adv:delay"].enabled)

    def test_ducking(self):
        self.assertIsNone(audiofx.get_duck(self.s))
        audiofx.set_duck(self.s, "Micrófono")
        self.assertEqual(audiofx.get_duck(self.s), "Micrófono")
        self.assertEqual(self.s.f["adv:duck"].kind, "compressor_filter")
        audiofx.set_duck(self.s, "Otro")
        self.assertEqual(audiofx.get_duck(self.s), "Otro")
        audiofx.set_duck(self.s, None)
        self.assertIsNone(audiofx.get_duck(self.s))

    def test_referencias_se_sueltan(self):
        audiofx.set_on(self.s, "gain", True)
        audiofx.is_on(self.s, "gain")
        self.assertGreaterEqual(self.s.f["adv:gain"].released, 2)


if __name__ == "__main__":
    unittest.main()


class EqTest(AudioFxTest):
    def test_eq(self):
        self.ids.append("basic_eq_filter")
        self.assertIn("eq", audiofx.available())
        audiofx.set_eq(self.s, 0, 0, 0)
        self.assertEqual(self.s.f, {})  # todo en 0: no crea nada
        audiofx.set_eq(self.s, 3, -50, 5)
        self.assertEqual(audiofx.get_eq(self.s), {"low": 3.0, "mid": -20.0, "high": 5.0})
        audiofx.set_eq(self.s, 0, 0, 0)
        self.assertEqual(audiofx.get_eq(self.s), {"low": 0.0, "mid": 0.0, "high": 0.0})
