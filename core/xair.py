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


def db_to_fader(d: float) -> float:
    """Lo inverso de fader_db: posición 0..1 del fader para unos dB (para dibujar las marcas de la escala)."""
    if d >= -10:
        return min(1.0, (d + 30) / 40)
    if d >= -30:
        return (d + 50) / 80
    if d >= -60:
        return (d + 70) / 160
    return max(0.0, (d + 90) / 480)


# direcciones
def ch(n: int, tail: str) -> str:
    return f"/ch/{n:02d}/{tail}"


def send_addr(n: int, bus: int) -> str:
    return ch(n, f"mix/{bus:02d}/level")


def bus(n: int, tail: str) -> str:
    return f"/bus/{n}/{tail}"


MAIN = "/lr/mix"

# Ecualizador de canal: 4 bandas. Tipos: 0 corte graves, 1 repisa graves, 2 paramétrico, 3 paramétrico vintage,
# 4 repisa agudos, 5 corte agudos. Los valores viajan como 0..1 y se convierten con las curvas de abajo.
EQ_BANDS = 4
EQ_TYPES = ("Corte graves", "Repisa graves", "Paramétrico", "Paramétrico", "Repisa agudos", "Corte agudos")


def eq_addr(n: int, band: int, field: str) -> str:
    return ch(n, f"eq/{band}/{field}")  # field: type, f, g, q


def eq_queries(n: int) -> list[str]:
    return [ch(n, "eq/on"), ch(n, "preamp/hpon"), ch(n, "preamp/hpf")] + [eq_addr(n, b, f) for b in range(1, EQ_BANDS + 1) for f in ("type", "f", "g", "q")]


def solo_addr(n: int) -> str:
    return f"/-stat/solosw/{n:02d}"


def x_to_lowcut(x: float) -> float:
    """Filtro de corte de graves del preamplificador: de 20 a 400 Hz."""
    return 20.0 * 20.0 ** max(0.0, min(1.0, x))


def lowcut_to_x(hz: float) -> float:
    return math.log(max(20.0, min(400.0, hz)) / 20.0) / math.log(20.0)


def x_to_hz(x: float) -> float:
    return 20.0 * 1000.0 ** max(0.0, min(1.0, x))


def hz_to_x(hz: float) -> float:
    return math.log(max(20.0, min(20000.0, hz)) / 20.0) / math.log(1000.0)


def x_to_gain(x: float) -> float:
    return -15.0 + 30.0 * max(0.0, min(1.0, x))


def gain_to_x(db: float) -> float:
    return (max(-15.0, min(15.0, db)) + 15.0) / 30.0


def x_to_q(x: float) -> float:
    return 10.0 * (0.3 / 10.0) ** max(0.0, min(1.0, x))


def q_to_x(q: float) -> float:
    return math.log(max(0.3, min(10.0, q)) / 10.0) / math.log(0.3 / 10.0)


def band_db(kind: int, hz: float, gain: float, q: float, f: float, fs: float = 48000.0) -> float:
    """Respuesta en dB de una banda de ecualizador (filtro biquad del «Audio EQ Cookbook») a la frecuencia f."""
    w0 = 2 * math.pi * min(hz, fs / 2.1) / fs
    cw, sw = math.cos(w0), math.sin(w0)
    a_lin = 10 ** (gain / 40)
    al = sw / (2 * max(q, 0.1))
    if kind == 0:  # pasa altos
        b = ((1 + cw) / 2, -(1 + cw), (1 + cw) / 2); a = (1 + al, -2 * cw, 1 - al)
    elif kind == 5:  # pasa bajos
        b = ((1 - cw) / 2, 1 - cw, (1 - cw) / 2); a = (1 + al, -2 * cw, 1 - al)
    elif kind in (1, 4):  # repisas
        sq = 2 * math.sqrt(a_lin) * al
        if kind == 1:
            b = (a_lin * ((a_lin + 1) - (a_lin - 1) * cw + sq), 2 * a_lin * ((a_lin - 1) - (a_lin + 1) * cw),
                 a_lin * ((a_lin + 1) - (a_lin - 1) * cw - sq))
            a = ((a_lin + 1) + (a_lin - 1) * cw + sq, -2 * ((a_lin - 1) + (a_lin + 1) * cw), (a_lin + 1) + (a_lin - 1) * cw - sq)
        else:
            b = (a_lin * ((a_lin + 1) + (a_lin - 1) * cw + sq), -2 * a_lin * ((a_lin - 1) + (a_lin + 1) * cw),
                 a_lin * ((a_lin + 1) + (a_lin - 1) * cw - sq))
            a = ((a_lin + 1) - (a_lin - 1) * cw + sq, 2 * ((a_lin - 1) - (a_lin + 1) * cw), (a_lin + 1) - (a_lin - 1) * cw - sq)
    else:  # campana (paramétrico)
        b = (1 + al * a_lin, -2 * cw, 1 - al * a_lin); a = (1 + al / a_lin, -2 * cw, 1 - al / a_lin)
    w = 2 * math.pi * f / fs
    z1 = complex(math.cos(w), -math.sin(w))
    z2 = z1 * z1
    num = abs(b[0] + b[1] * z1 + b[2] * z2)
    den = abs(a[0] + a[1] * z1 + a[2] * z2)
    return 20 * math.log10(max(num, 1e-9) / max(den, 1e-9))


def eq_response(bands: list[tuple[int, float, float, float]], freqs: list[float]) -> list[float]:
    """Suma en dB de las bandas (tipo, Hz, dB, Q) para cada frecuencia de `freqs`."""
    return [sum(band_db(k, hz, g, q, f) for k, hz, g, q in bands) for f in freqs]


def all_queries() -> list[str]:
    q = [MAIN + "/fader", MAIN + "/on"]
    for b in range(1, N_BUS + 1):
        q += [bus(b, "mix/fader"), bus(b, "mix/on"), bus(b, "config/name"), bus(b, "config/color")]
    for n in range(1, N_CH + 1):
        q += [ch(n, "mix/fader"), ch(n, "mix/on"), ch(n, "config/name"), ch(n, "config/color")]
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
