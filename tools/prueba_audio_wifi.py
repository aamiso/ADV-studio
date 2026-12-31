"""Prueba en Windows con libobs de verdad: manda paquetes VBAN por la red local y comprueba que el audio llega a la fuente."""

import math
import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pylibobs import OBSContext, Source

import net_audio
from audio import LevelTap

obs = OBSContext(locale="es-ES")
obs.startup()
obs.set_audio()
net_audio.register()
source = Source.create(net_audio.SOURCE_ID, "prueba", {})
tap = LevelTap(source)
rx = net_audio.Receiver(net_audio.pusher(source))
tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
tx.settimeout(0.001)
frames, ack, peak = 256, b"", -999.0
for n in range(400):  # unos 2 segundos de un tono a -6 dB, 48 kHz estéreo de 24 bits, como el Sender
    pcm = b"".join(int(4194304 * math.sin(2 * math.pi * 440 * (n * frames + i) / 48000)).to_bytes(3, "little", signed=True) * 2
                   for i in range(frames))
    head = b"VBAN" + bytes((3, frames - 1, 1, 2)) + b"XR18LR".ljust(16, b"\0") + struct.pack("<I", n)
    tx.sendto(head + pcm, ("127.0.0.1", net_audio.PORT))
    try:
        ack = tx.recv(64)
    except OSError:
        pass
    time.sleep(frames / 48000)
    peak = max(peak, tap.read())
rx.stop()
tap.detach()
source.release()
print(f"bloques de audio: {tap.calls}, pico: {peak:.1f} dB, acuse: {ack[:4]!r}", flush=True)
ok = tap.calls > 0 and -8 < peak < -4 and ack[:4] == b"WACK"
os._exit(0 if ok else 1)  # sin obs_shutdown: no hace falta para esta prueba
