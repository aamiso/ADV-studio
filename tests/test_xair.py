"""Cliente X Air contra una consola de mentira (un servidor UDP local que guarda valores y responde)."""
import socket
import threading
import unittest

from core import xair


class FakeConsole:
    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 0))
        self.s.settimeout(0.2)
        self.port = self.s.getsockname()[1]
        self.vals = {xair.ch(1, "mix/fader"): 0.75, xair.ch(1, "config/name"): "Pastor", xair.bus(1, "mix/on"): 1}
        self.stop = False
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        while not self.stop:
            try:
                pkt, who = self.s.recvfrom(4096)
            except socket.timeout:
                continue
            a, v = xair.decode(pkt)
            if a == "/info":
                self.s.sendto(xair.encode("/info", "V1", "XR18", "X18", "1.17"), who)
            elif v:
                self.vals[a] = v[0]
            elif a in self.vals:
                self.s.sendto(xair.encode(a, self.vals[a]), who)


class XAirTest(unittest.TestCase):
    def test_osc_roundtrip(self):
        self.assertEqual(xair.decode(xair.encode("/ch/01/mix/fader", 0.5)), ("/ch/01/mix/fader", [0.5]))
        self.assertEqual(xair.decode(xair.encode("/x", 3, "hola", 1.0)), ("/x", [3, "hola", 1.0]))
        self.assertIsNone(xair.decode(b"basura"))

    def test_fader_curve(self):
        self.assertAlmostEqual(xair.fader_db(0.75), 0.0)
        self.assertEqual(xair.fader_db(0), -100.0)
        self.assertEqual(xair.db_text(0.75), "+0.0 dB")

    def test_connect_read_write(self):
        fc, got = FakeConsole(), []
        c = xair.XAir(lambda a, v: got.append((a, v)))
        try:
            self.assertEqual(c.connect("127.0.0.1", fc.port), "XR18")
            for _ in range(30):
                if xair.ch(1, "config/name") in c.state:
                    break
                threading.Event().wait(0.1)
            self.assertEqual(c.state[xair.ch(1, "config/name")], "Pastor")
            self.assertAlmostEqual(c.state[xair.ch(1, "mix/fader")], 0.75)
            c.set(xair.ch(1, "mix/fader"), 0.5)
            threading.Event().wait(0.3)
            self.assertAlmostEqual(fc.vals[xair.ch(1, "mix/fader")], 0.5, places=3)
        finally:
            c.close()
            fc.stop = True

    def test_no_answer(self):
        c = xair.XAir()
        with self.assertRaises(TimeoutError):
            c.connect("127.0.0.1", 9, timeout=0.6)  # puerto sin nadie
        self.assertFalse(c.connected)


class EqMathTest(unittest.TestCase):
    def test_conversions(self):
        for fn, inv, v in ((xair.x_to_hz, xair.hz_to_x, 1000.0), (xair.x_to_gain, xair.gain_to_x, 6.0),
                           (xair.x_to_q, xair.q_to_x, 2.0)):
            self.assertAlmostEqual(fn(inv(v)), v, places=6)
        self.assertAlmostEqual(xair.x_to_hz(0), 20.0)
        self.assertAlmostEqual(xair.x_to_hz(1), 20000.0, places=3)

    def test_response(self):
        peak = (2, 1000.0, 6.0, 1.0)
        self.assertAlmostEqual(xair.band_db(*peak, 1000.0), 6.0, places=1)  # en su frecuencia da la ganancia pedida
        self.assertAlmostEqual(xair.band_db(*peak, 20.0), 0.0, delta=0.2)  # lejos no toca nada
        self.assertLess(xair.band_db(0, 200.0, 0.0, 0.7, 30.0), -10)  # corte de graves baja los graves
        self.assertAlmostEqual(xair.band_db(0, 200.0, 0.0, 0.7, 10000.0), 0.0, delta=0.2)
        self.assertGreater(xair.band_db(4, 8000.0, 6.0, 0.7, 20000.0), 4.0)  # repisa de agudos sube los agudos
        self.assertGreater(xair.band_db(1, 200.0, 6.0, 0.7, 30.0), 4.0)  # repisa de graves
        self.assertEqual(len(xair.eq_response([peak], [100.0, 1000.0])), 2)


class LowcutTest(unittest.TestCase):
    def test_lowcut(self):
        self.assertAlmostEqual(xair.x_to_lowcut(0), 20.0)
        self.assertAlmostEqual(xair.x_to_lowcut(1), 400.0)
        self.assertAlmostEqual(xair.x_to_lowcut(xair.lowcut_to_x(100.0)), 100.0)
        self.assertEqual(xair.solo_addr(3), "/-stat/solosw/03")
