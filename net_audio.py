"""Audio por la red (VBAN) desde WiFi Audio Sender, sin plugins: recibe los paquetes y los entrega a una fuente libobs.

Protocolo VBAN (PCM) y la confirmación "WACK" que enciende la luz verde en el Sender: github.com/lawrencito7-bot/Wifiaudio.
"""

from __future__ import annotations

import logging
import socket
import struct
import threading
import time

log = logging.getLogger("adv.engine")

SOURCE_ID = "adv_vban_input"
PORT = 6980
RATES = (6000, 12000, 24000, 48000, 96000, 192000, 384000, 8000, 16000, 32000, 64000, 128000, 256000, 512000,
         11025, 22050, 44100, 88200, 176400, 352800, 705600)
# tipo VBAN -> (bytes por muestra, formato de libobs). 24 bits se entrega ampliado a 32.
_TYPES = {1: (2, 2), 2: (3, 3), 3: (4, 3), 4: (4, 4)}


def decode(data: bytes):
    """(pcm, frames, canales, hz, formato libobs, nombre, contador) o None si no es audio VBAN mono o estéreo."""
    if len(data) < 28 or data[:4] != b"VBAN" or data[4] & 0xE0 or (data[4] & 0x1F) >= len(RATES) or data[7] & 0xF0:
        return None
    frames, channels, kind = data[5] + 1, data[6] + 1, data[7] & 0x07
    if channels > 2 or kind not in _TYPES:
        return None
    size, fmt = _TYPES[kind]
    end = 28 + frames * channels * size
    if len(data) < end:
        return None
    pcm = data[28:end]
    if size == 3:  # 24 -> 32 bits copiando por columnas: en Python puro, muestra por muestra, sería muy lento
        wide = bytearray(frames * channels * 4)
        wide[1::4], wide[2::4], wide[3::4] = pcm[0::3], pcm[1::3], pcm[2::3]
        pcm = bytes(wide)
    return (pcm, frames, channels, RATES[data[4] & 0x1F], fmt, data[8:24].split(b"\0")[0],
            struct.unpack_from("<I", data, 24)[0])


def ack(name: bytes, counter: int) -> bytes:
    return b"WACK" + bytes((1, 1)) + name[:16].ljust(16, b"\0") + struct.pack("<I", counter)


class Receiver:
    """Un hilo por input. `push(pcm, frames, canales, hz, formato, marca_ns)` entrega el audio."""

    def __init__(self, push, port: int = PORT) -> None:
        self.push, self.port = push, port
        self.peer = ""
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="vban")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(2.0)

    def _open(self) -> socket.socket | None:
        """Si el puerto está ocupado reintenta, sin quitar el input (así no se pierde de la configuración)."""
        warned = False
        while not self._stop.is_set():
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
                s.bind(("0.0.0.0", self.port))
                s.settimeout(0.2)
                return s
            except OSError as ex:
                s.close()
                if not warned:
                    log.warning("Audio por WiFi: no se pudo abrir el puerto UDP %d (%s)", self.port, ex)
                    warned = True
                self._stop.wait(2.0)
        return None

    def _run(self) -> None:
        sock = self._open()
        if sock is None:
            return
        # shortcut: sin búfer propio; libobs amortigua solo. Si en la prueba real hay cortes, agregar ~40 ms aquí.
        next_ts = last_rx = last_ack = 0
        owner = None
        with sock:
            while not self._stop.is_set():
                try:
                    data, addr = sock.recvfrom(4096)
                except (socket.timeout, ConnectionResetError):
                    continue
                except OSError:
                    log.exception("Audio por WiFi: error de red")
                    break
                p = decode(data)
                if p is None:
                    continue
                pcm, frames, channels, hz, fmt, name, counter = p
                now = time.perf_counter_ns()
                if now - last_rx > 500_000_000:  # hubo silencio: se puede cambiar de emisor y se reinicia el reloj
                    owner, next_ts = None, now
                if owner not in (None, (addr, name)):
                    continue  # dos emisores a la vez se mezclarían a saltos: manda el primero
                if owner is None:
                    owner = (addr, name)
                    if self.peer != addr[0]:
                        self.peer = addr[0]
                        log.info("Audio por WiFi: recibiendo de %s", addr[0])
                last_rx = now
                if abs(next_ts - now) > 200_000_000:  # los relojes de las dos PC se separan poco a poco
                    next_ts = now
                try:
                    self.push(pcm, frames, channels, hz, fmt, next_ts)
                except Exception:
                    log.exception("Audio por WiFi: no se pudo entregar el audio")
                    break
                next_ts += frames * 1_000_000_000 // hz
                if now - last_ack >= 500_000_000:
                    last_ack = now
                    try:
                        sock.sendto(ack(name, counter), addr)
                    except OSError:
                        pass


# -- libobs ---------------------------------------------------------------------
_keep: list = []   # libobs guarda los punteros del registro: tienen que vivir todo el programa
_cdef = None


def _ffi():
    global _cdef
    if _cdef is None:
        import cffi

        _cdef = cffi.FFI()
        _cdef.cdef("""
            struct info_head { const char *id; int type; uint32_t output_flags;
                const char *(*get_name)(void *); void *(*create)(void *, void *); void (*destroy)(void *); };
            struct audio { const uint8_t *data[8]; uint32_t frames; int speakers; int format;
                uint32_t samples_per_sec; uint64_t timestamp; };
        """)
    return _cdef


def register() -> None:
    """Registra la fuente de audio. Llamar con libobs ya iniciado y una sola vez."""
    if _keep:
        return
    from pylibobs._ffi import ffi, get_lib

    f = _ffi()
    sid = f.new("char[]", SOURCE_ID.encode())
    label = f.new("char[]", "Audio por WiFi".encode())
    token = f.new("char[]", 1)
    get_name = f.callback("const char *(void *)", lambda _t: label)
    create = f.callback("void *(void *, void *)", lambda _s, _src: token)
    destroy = f.callback("void(void *)", lambda _d: None)
    info = f.new("struct info_head *", dict(id=sid, type=0, output_flags=2 | 1 << 7,  # audio, sin duplicar
                                            get_name=get_name, create=create, destroy=destroy))
    get_lib().obs_register_source_s(ffi.cast("struct obs_source_info *", int(f.cast("uintptr_t", info))),
                                    f.sizeof("struct info_head"))
    _keep.extend((sid, label, token, get_name, create, destroy, info))


def pusher(source):
    """Función `push` que entrega el audio a la fuente libobs `source`."""
    from pylibobs._ffi import ffi, get_lib

    f, lib = _ffi(), get_lib()
    a = f.new("struct audio *")
    ptr = ffi.cast("struct obs_source_audio *", int(f.cast("uintptr_t", a)))

    def push(pcm, frames, channels, hz, fmt, ts) -> None:
        buf = f.from_buffer(pcm)  # libobs copia el audio antes de volver
        a.data[0] = f.cast("uint8_t *", buf)
        a.frames, a.speakers, a.format, a.samples_per_sec, a.timestamp = frames, channels, fmt, hz, ts
        lib.obs_source_output_audio(source._ptr, ptr)

    return push
