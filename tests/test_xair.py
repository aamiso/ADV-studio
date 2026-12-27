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
