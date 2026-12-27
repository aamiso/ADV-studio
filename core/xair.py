"""Conexión con una consola Behringer X Air (XR12, XR16, XR18) por la red, con el protocolo OSC sobre UDP.

La consola atiende en el puerto 10024 y contesta a quien le escribe. Para que avise de los cambios hechos desde otro
lado (la consola, la app de Behringer) hay que mandarle «/xremote» antes de que pasen 10 s.
Las direcciones OSC están escritas de la documentación que recuerdo del XR18; no se probaron con una consola real."""

from __future__ import annotations

import logging
import math
import socket
import struct
import threading
import time
from typing import Callable

log = logging.getLogger("adv.xair")

PORT = 10024
N_CH, N_BUS = 16, 6  # XR18: 16 canales y 6 buses


def _pad(b: bytes) -> bytes:
    return b + b"\0" * (4 - len(b) % 4)


def encode(addr: str, *args) -> bytes:
    tags, data = ",", b""
    for a in args:
        if isinstance(a, bool):
            a = int(a)
        if isinstance(a, int):
            tags, data = tags + "i", data + struct.pack(">i", a)
        elif isinstance(a, float):
            tags, data = tags + "f", data + struct.pack(">f", a)
        else:
            tags, data = tags + "s", data + _pad(str(a).encode())
    return _pad(addr.encode()) + _pad(tags.encode()) + data


def decode(pkt: bytes):
    """(dirección, [valores]) o None si el paquete no es un mensaje OSC que entendamos."""
    try:
        end = pkt.index(b"\0")
        addr = pkt[:end].decode()
        i = (end + 4) & ~3
        if i >= len(pkt):
            return addr, []
        tend = pkt.index(b"\0", i)
        tags, i = pkt[i + 1:tend].decode(), (tend + 4) & ~3
        out = []
        for t in tags:
            if t == "i":
                out.append(struct.unpack(">i", pkt[i:i + 4])[0])
                i += 4
            elif t == "f":
                out.append(struct.unpack(">f", pkt[i:i + 4])[0])
                i += 4
            elif t == "s":
                e = pkt.index(b"\0", i)
                out.append(pkt[i:e].decode(errors="replace"))
                i = (e + 4) & ~3
            elif t == "b":
                n = struct.unpack(">i", pkt[i:i + 4])[0]
                out.append(pkt[i + 4:i + 4 + n])
                i = (i + 4 + n + 3) & ~3
            else:
                break
        return addr, out
    except (ValueError, struct.error, UnicodeDecodeError):
        return None


def fader_db(f: float) -> float:
    """Posición del fader (0 a 1) en dB, con la curva de la consola (0.75 = 0 dB). -100 es «-inf»."""
    if f <= 0.0:
        return -100.0
    if f < 0.0625:
        return f * 480 - 90
    if f < 0.25:
        return f * 160 - 70
    if f < 0.5:
        return f * 80 - 50
    return f * 40 - 30


def db_text(f: float) -> str:
    d = fader_db(f)
    return "-inf" if d <= -90 else f"{d:+.1f} dB"


# direcciones
def ch(n: int, tail: str) -> str:
    return f"/ch/{n:02d}/{tail}"


def send_addr(n: int, bus: int) -> str:
    return ch(n, f"mix/{bus:02d}/level")


def bus(n: int, tail: str) -> str:
    return f"/bus/{n}/{tail}"


MAIN = "/lr/mix"


def all_queries() -> list[str]:
    q = [MAIN + "/fader", MAIN + "/on"]
    for b in range(1, N_BUS + 1):
        q += [bus(b, "mix/fader"), bus(b, "mix/on"), bus(b, "config/name")]
    for n in range(1, N_CH + 1):
        q += [ch(n, "mix/fader"), ch(n, "mix/on"), ch(n, "config/name")]
        q += [send_addr(n, b) for b in range(1, N_BUS + 1)]
    return q


class XAir:
    """Cliente: `state` guarda el último valor de cada dirección; `on_change(addr, valor)` avisa (desde otro hilo)."""

    def __init__(self, on_change: Callable[[str, object], None] | None = None) -> None:
        self.on_change = on_change
        self.state: dict[str, object] = {}
        self.sock: socket.socket | None = None
        self.addr: tuple[str, int] | None = None
        self._stop = threading.Event()
        self.last_rx = 0.0

    @property
    def connected(self) -> bool:
        return self.sock is not None

    def connect(self, ip: str, port: int = PORT, timeout: float = 2.0) -> str:
        """Abre la conexión y espera a que la consola conteste. Devuelve su modelo; si no contesta, lanza TimeoutError."""
        self.close()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.3)
        self.sock, self.addr = s, (ip, port)
        self._stop.clear()
        self.state.clear()
        threading.Thread(target=self._rx, daemon=True, name="xair-rx").start()
        threading.Thread(target=self._keep, daemon=True, name="xair-keep").start()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.send("/info")
            time.sleep(0.2)
            if "/info" in self.state:
                info = self.state["/info"]
                for q in all_queries():
                    self.send(q)
                return str(info)
        self.close()
        raise TimeoutError("La consola no contesta. Revisa la IP y que estés en su misma red.")

    def send(self, addr: str, *args) -> None:
        s = self.sock
        if s is not None:
            try:
                s.sendto(encode(addr, *args), self.addr)
            except OSError:
                log.warning("No se pudo enviar a la consola")

    def set(self, addr: str, value) -> None:
        self.state[addr] = value
        self.send(addr, value)

    def close(self) -> None:
        self._stop.set()
        s, self.sock = self.sock, None
        if s is not None:
            s.close()

    def _keep(self) -> None:
        while not self._stop.wait(8.0):  # la consola deja de avisar a los 10 s sin /xremote
            self.send("/xremote")

    def _rx(self) -> None:
        self.send("/xremote")
        while not self._stop.is_set():
            s = self.sock
            if s is None:
                return
            try:
                pkt, _ = s.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            m = decode(pkt)
            if m is None:
                continue
            addr, vals = m
            v = (vals[1] if len(vals) > 1 else vals[0]) if addr == "/info" and vals else (vals[0] if vals else None)
            self.last_rx = time.monotonic()
            self.state[addr] = v
            if self.on_change and addr != "/info":
                try:
                    self.on_change(addr, v)
                except Exception:  # noqa: BLE001
                    log.exception("Error al procesar un cambio de la consola")
