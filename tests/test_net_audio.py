import socket
import struct
import threading
import unittest

import net_audio


def packet(frames=4, channels=2, kind=2, name=b"XR18LR", counter=7, sr=3):
    size = {1: 2, 2: 3, 3: 4, 4: 4}.get(kind, 2)
    head = b"VBAN" + bytes((sr, frames - 1, channels - 1, kind)) + name.ljust(16, b"\0") + struct.pack("<I", counter)
    return head + bytes(range(frames * channels * size))


class Protocol(unittest.TestCase):
    def test_24_bits_se_amplia_a_32(self):
        pcm, frames, ch, hz, fmt, name, counter = net_audio.decode(packet())
        self.assertEqual((frames, ch, hz, fmt, name, counter), (4, 2, 48000, 3, b"XR18LR", 7))
        self.assertEqual(len(pcm), 4 * 2 * 4)
        self.assertEqual(pcm[:8], bytes((0, 0, 1, 2, 0, 3, 4, 5)))

    def test_rechaza_lo_que_no_sirve(self):
        for bad in (b"", b"hola" * 10, packet()[:-1], packet(channels=3), packet(kind=0), packet(sr=30)):
            self.assertIsNone(net_audio.decode(bad))

    def test_acuse(self):
        a = net_audio.ack(b"XR18LR", 7)
        self.assertEqual((len(a), a[:6], a[6:12], a[22:]), (26, b"WACK\x01\x01", b"XR18LR", b"\x07\0\0\0"))


class Loopback(unittest.TestCase):
    def test_recibe_y_confirma(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        got, seen = [], threading.Event()
        r = net_audio.Receiver(lambda *a: (got.append(a), seen.set()), port)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        try:
            for _ in range(25):  # el hilo puede tardar en abrir el puerto
                s.sendto(packet(), ("127.0.0.1", port))
                try:
                    reply = s.recv(64)
                    break
                except OSError:
                    continue
            self.assertTrue(reply.startswith(b"WACK"))
            self.assertTrue(seen.wait(1))
            self.assertEqual(got[0][1:5], (4, 2, 48000, 3))
        finally:
            r.stop()
            s.close()


if __name__ == "__main__":
    unittest.main()
