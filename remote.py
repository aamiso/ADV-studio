"""Control remoto desde el celular: una página web mínima que sirve la propia app (misma red, con PIN).

El servidor corre en otro hilo, pero todo lo que toca la app se ejecuta en el hilo de Qt: las órdenes entran
en una cola y un temporizador de la ventana las ejecuta (el motor de video no admite llamadas desde otro hilo).
El PIN viaja sin cifrar por la red local: sirve para que nadie conectado por casualidad controle la transmisión,
no para exponerlo a internet."""

from __future__ import annotations

import hmac
import json
import logging
import queue
import secrets
import socket
import threading
import time

import volume
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PySide6.QtCore import QObject, Qt, QTimer

log = logging.getLogger("adv.remote")

DEFAULT_PORT = 8765
MAX_BODY = 4096
FAILS_MAX, FAILS_WINDOW = 8, 60.0  # intentos de PIN fallidos por dirección y por minuto


def new_pin() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def local_ips() -> list[str]:
    """Direcciones de esta PC en la red, para escribirlas en el celular."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no envía nada: solo averigua qué tarjeta usaría
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips


class ProgramFeed:
    """Imagen de lo que sale en la transmisión, para la pantallita del celular.

    Solo pide cuadros a libobs mientras el celular los esté pidiendo: a los IDLE_S segundos sin pedidos se apaga, así no
    gasta nada de la PC cuando nadie mira. Los cuadros salen ya reducidos (WIDTH de ancho) y se guardan solo el último."""

    WIDTH, IDLE_S, QUALITY = 480, 8.0, 55

    def __init__(self, size_fn, add=None, remove=None) -> None:
        self.size_fn, self._add, self._remove = size_fn, add, remove
        self._h = None
        self._lock = threading.Lock()
        self._frame = None  # (bytes BGRA, ancho, alto, bytes por fila)
        self._jpeg: bytes | None = None
        self._asked = 0.0

    @property
    def active(self) -> bool:
        return self._h is not None

    def _size(self) -> tuple[int, int]:
        w, h = self.size_fn()
        return self.WIDTH, max(2, round(self.WIDTH * h / w / 2) * 2)

    def touch(self) -> None:
        """Se llama en el hilo de Qt cada vez que el celular pide una imagen."""
        self._asked = time.monotonic()
        if self._h is None:
            if self._add is None:
                from pylibobs import VideoFormat, add_raw_video_callback
                add = lambda fn, w, h: add_raw_video_callback(fn, VideoFormat.BGRA, w, h)  # noqa: E731
            else:
                add = self._add
            self._h = add(self._on_frame, *self._size())
            log.info("Pantallita del celular: encendida")

    def check(self) -> None:
        if self._h is not None and time.monotonic() - self._asked > self.IDLE_S:
            self.stop()

    def stop(self) -> None:
        h, self._h = self._h, None
        if h is not None:
            if self._remove is None:
                from pylibobs import remove_raw_video_callback
                remove_raw_video_callback(h)
            else:
                self._remove(h)
            with self._lock:
                self._frame = self._jpeg = None
            log.info("Pantallita del celular: apagada")

    def _on_frame(self, planes, linesizes, w, h, _fmt, _ts) -> None:  # hilo de libobs
        if planes and planes[0]:
            with self._lock:
                self._frame, self._jpeg = (planes[0], w, h, linesizes[0]), None

    def jpeg(self) -> bytes | None:
        """El último cuadro como JPEG (None si todavía no llegó ninguno). Se puede llamar desde otro hilo."""
        with self._lock:
            if self._jpeg is not None or self._frame is None:
                return self._jpeg
            data, w, h, stride = self._frame
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QImage

        img = QImage(data, w, h, stride, QImage.Format_ARGB32)  # BGRA en memoria = ARGB32 en este equipo
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "JPEG", self.QUALITY)
        out = bytes(ba)
        with self._lock:
            self._jpeg = out
        return out


class RemoteControl(QObject):
    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self._server: ThreadingHTTPServer | None = None
        self._q: queue.Queue = queue.Queue()
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._drain)
        self.pin = ""
        self._fails: dict[str, list[float]] = {}
        self.feed = ProgramFeed(lambda: (win.engine.W, win.engine.H))
        self._idle = QTimer(self)
        self._idle.setInterval(2000)
        self._idle.timeout.connect(self.feed.check)

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self, port: int, pin: str) -> None:
        self.stop()
        if len(pin) < 4:
            raise ValueError("El PIN debe tener al menos 4 caracteres.")
        self.pin = pin
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a) -> None:  # sin registro: la cabecera lleva el PIN
                pass

            def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype if ctype.startswith("image/") else ctype + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code: int, obj) -> None:
                self._send(code, json.dumps(obj).encode())

            def _auth(self) -> bool:
                ip = self.client_address[0]
                now = time.monotonic()
                recent = [t for t in outer._fails.get(ip, []) if now - t < FAILS_WINDOW]
                outer._fails[ip] = recent
                if len(recent) >= FAILS_MAX:
                    self._json(429, {"error": "Demasiados intentos. Espera un minuto."})
                    return False
                if hmac.compare_digest(self.headers.get("X-Pin", "").encode(), outer.pin.encode()):
                    return True
                recent.append(now)
                self._json(401, {"error": "PIN incorrecto"})
                return False

            def do_GET(self) -> None:
                if self.path in ("/", "/index.html"):
                    self._send(200, PAGE.encode(), "text/html")
                elif self.path == "/api/state":
                    if self._auth():
                        outer._reply(self, outer.state)
                elif self.path == "/api/frame":
                    if self._auth():
                        box = outer._run(outer.feed.touch)  # encender los cuadros en el hilo de Qt
                        if "error" in box:
                            return self._json(400, {"error": box["error"]})
                        jpg = outer.feed.jpeg()
                        if jpg is None:
                            self.send_response(204)  # todavía no llegó el primer cuadro
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                        else:
                            self._send(200, jpg, "image/jpeg")
                else:
                    self._json(404, {"error": "No existe"})

            def do_POST(self) -> None:
                if not self._auth():
                    return
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    if n > MAX_BODY:
                        return self._json(413, {"error": "Pedido muy grande"})
                    data = json.loads(self.rfile.read(n) or b"{}")
                except (ValueError, OSError):
                    return self._json(400, {"error": "Pedido inválido"})
                fn = outer.ACTIONS.get(self.path)
                if fn is None:
                    return self._json(404, {"error": "No existe"})
                outer._reply(self, lambda: fn(outer, data))

        self._server = ThreadingHTTPServer(("0.0.0.0", int(port)), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True, name="adv-remote").start()
        self._timer.start()
        self._idle.start()
        log.info("Control remoto activo en el puerto %s", port)

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
            log.info("Control remoto apagado")
        self._timer.stop()
        self._idle.stop()
        self.feed.stop()

    # ------------------------------------------------------------ paso al hilo de Qt
    def _drain(self) -> None:
        while True:
            try:
                fn, box = self._q.get_nowait()
            except queue.Empty:
                return
            try:
                box["result"] = fn()
            except Exception as ex:  # noqa: BLE001
                log.exception("Orden remota fallida")
                box["error"] = str(ex) or ex.__class__.__name__
            box["done"].set()

    def _run(self, fn) -> dict:
        """Ejecuta `fn` en el hilo de Qt y espera. Devuelve la caja con «result» o «error»."""
        box = {"done": threading.Event()}
        self._q.put((fn, box))
        if not box["done"].wait(4):
            box["error"] = "La app no respondió"
        return box

    def _reply(self, handler, fn) -> None:
        box = self._run(fn)
        if "error" in box and box["error"] == "La app no respondió":
            return handler._json(504, {"error": box["error"]})
        if "error" in box:
            return handler._json(400, {"error": box["error"]})
        handler._json(200, box["result"])

    # ------------------------------------------------------------ lo que se ve y se hace (hilo de Qt)
    def state(self) -> dict:
        w, e = self.win, self.win.engine
        if not w._engine_ok:
            return {"ready": False}
        tp = w.tools
        p = tp.passage
        return {
            "ready": True,
            "scenes": [{"i": i, "name": sc.name, "live": sc is e.program, "preview": sc is e.preview}
                       for i, sc in enumerate(e.scenes)],
            "audio": [{"id": inp.uid, "name": inp.name, "vol": volume.vol_to_slider(inp.vol), "muted": bool(inp.source.muted)}
                      for inp in e.inputs if inp.audio_enabled and not inp.tool],
            "bible": {"loaded": bool(e.bible), "live": e.text_visible("bible"),
                      "title": p.title if p else "", "text": p.text if p else ""},
            "suggest": [{"i": i, "ref": c.ref, "pct": c.percent,
                         "text": c.passage.text if len(c.passage.text) < 160 else c.passage.text[:157] + "…"}
                        for i, c in enumerate(self._suggestions())],
            "streaming": e.streaming, "recording": e.recording,
        }

    def _suggestions(self) -> list:
        """Referencias que la detección de voz sugiere en la PC (vacío si la voz no está disponible)."""
        vt = getattr(self.win.tools, "voice_tab", None)
        s = getattr(getattr(vt, "c", None), "session", None)
        return list(s.suggestions.items) if s is not None else []

    def a_suggest(self, d: dict) -> dict:
        vt, items = self.win.tools.voice_tab, self._suggestions()
        i = int(d.get("i", -1))
        act = d.get("act")
        if act == "hide":
            vt._do(vt.c.session.hide_ref)
            return self.state()
        if not 0 <= i < len(items):
            raise ValueError("Esa sugerencia ya no está")
        c = items[i]
        if act == "show":
            vt._do(lambda: vt.c.session.show(c))
        elif act == "discard":
            vt.discard(c)
        else:
            raise ValueError("Orden desconocida")
        return self.state()

    def a_scene(self, d: dict) -> dict:
        w, e = self.win, self.win.engine
        mode = d.get("mode", "preview")
        if "i" in d:  # sin «i» se usa lo que ya está en vista previa
            w.on_select_input(e.scenes[int(d["i"])])
        if mode == "cut":
            w._take("cut")
        elif mode == "go":
            w._take(w.effect_key)
        return self.state()

    def a_volume(self, d: dict) -> dict:
        v = max(0, min(100, int(d["value"])))
        inp = next((i for i in self.win.engine.inputs if i.uid == int(d["id"]) and i.audio_enabled), None)
        if inp is None:
            raise ValueError("Ese audio ya no existe")
        strip = self.win.strips.get(inp.uid)
        if strip is not None:
            strip.slider.setValue(v)  # así el control de la app se mueve igual
        else:
            self.win.engine.set_input_volume(inp, volume.slider_to_vol(v))
        return {"ok": True}

    def a_mute(self, d: dict) -> dict:
        inp = next((i for i in self.win.engine.inputs if i.uid == int(d["id"]) and i.audio_enabled), None)
        if inp is None:
            raise ValueError("Ese audio ya no existe")
        on = bool(d["on"])
        strip = self.win.strips.get(inp.uid)
        if strip is not None:
            strip.mute.setChecked(on)
        else:
            self.win.engine.set_muted(inp, on)
        return {"ok": True}

    def a_verse(self, d: dict) -> dict:
        tp, e = self.win.tools, self.win.engine
        act = d.get("act")
        if act == "search":
            tp.ref.setText(str(d.get("ref", ""))[:80])
            tp.bible_search()
            if tp.passage is None:
                raise ValueError("No se encontró ese pasaje. Prueba: Juan 3:16")
        elif act == "show":
            tp.bible_show()
        elif act == "hide":
            e.hide_text("bible")
        elif act in ("next", "prev"):
            tp.bible_step(1 if act == "next" else -1, bool(d.get("chapter")))
        else:
            raise ValueError("Orden desconocida")
        return self.state()

    ACTIONS = {"/api/scene": a_scene, "/api/volume": a_volume, "/api/mute": a_mute, "/api/verse": a_verse,
               "/api/suggest": a_suggest}


def qr_image(text: str, scale: int = 6):
    """Código QR como QImage (blanco y negro, con borde claro). Usa segno, que no necesita otras librerías."""
    import segno
    from PySide6.QtGui import QColor, QImage, QPainter

    m = [[bool(c) for c in row] for row in segno.make(text, error="m").matrix_iter(scale=1, border=4)]  # borde claro de 4 módulos: sin él la cámara no lo lee
    n = len(m)
    img = QImage(n * scale, n * scale, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    for y, row in enumerate(m):
        for x, dark in enumerate(row):
            if dark:
                p.fillRect(x * scale, y * scale, scale, scale, QColor("black"))
    p.end()
    return img


def open_dialog(win) -> None:
    """Ventana para activar el control remoto y ver la dirección y el PIN."""
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                                   QVBoxLayout)

    cfg, rc = win.cfg, win.remote
    d = QDialog(win)
    d.setWindowTitle("Control remoto desde el celular")
    lay = QVBoxLayout(d)
    on = QCheckBox("Activar el control remoto")
    on.setChecked(rc.running)
    pin = QLineEdit(cfg.get("remote_pin") or new_pin())
    pin.setMaxLength(12)
    port = QSpinBox()
    port.setRange(1024, 65535)
    port.setValue(int(cfg.get("remote_port", DEFAULT_PORT)))
    info = QLabel()
    info.setWordWrap(True)
    qr = QLabel()
    qr.setAlignment(Qt.AlignCenter)
    info.setTextInteractionFlags(Qt.TextSelectableByMouse)  # se puede copiar la dirección
    lay.addWidget(on)
    for text, w in (("PIN (lo pide el celular al entrar)", pin), ("Puerto", port)):
        lay.addWidget(QLabel(text))
        lay.addWidget(w)
    lay.addWidget(qr)
    lay.addWidget(info)
    note = QLabel("El celular y esta PC deben estar en la misma red Wi-Fi. El PIN viaja sin cifrar por esa red: "
                  "no abras este puerto a internet.")
    note.setWordWrap(True)
    note.setObjectName("sub")
    lay.addWidget(note)
    row = QHBoxLayout()
    ok = QPushButton("Aplicar")
    close = QPushButton("Cerrar")
    row.addStretch(1)
    row.addWidget(ok)
    row.addWidget(close)
    lay.addLayout(row)

    def show_info() -> None:
        qr.clear()
        if rc.running:
            ips = local_ips()
            urls = "\n".join(f"http://{ip}:{port.value()}" for ip in ips) or "No encontré la dirección de la red."
            if ips:  # el PIN va después del # : el navegador no lo manda por la red, y la página entra sola
                pm = QPixmap.fromImage(qr_image(f"http://{ips[0]}:{port.value()}/#{pin.text().strip()}"))
                qr.setPixmap(pm)
                qr.setMinimumSize(pm.size())  # sin esto la ventana no crece y el código sale cortado
            info.setText("Escanea el código con la cámara del celular. Si no abre, escribe esto en el navegador:\n" + urls)
        else:
            info.setText("Apagado.")
        d.adjustSize()

    def apply() -> None:
        try:
            cfg["remote_pin"], cfg["remote_port"], cfg["remote_enabled"] = pin.text().strip(), port.value(), on.isChecked()
            if on.isChecked():
                rc.start(port.value(), pin.text().strip())
            else:
                rc.stop()
            win.save()
        except (OSError, ValueError) as ex:
            cfg["remote_enabled"] = False
            rc.stop()
            info.setText(f"No se pudo activar: {ex}")
            return
        show_info()

    ok.clicked.connect(apply)
    close.clicked.connect(d.accept)
    show_info()
    d.exec()


PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>ADV Studio remoto</title>
<style>
:root{--bg:#0f1115;--card:#1a1d24;--line:#2a2e38;--tx:#eef0f4;--sub:#9aa1af;--ac:#1f6fe0;--live:#ff4d5a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:16px system-ui,sans-serif;
padding-bottom:calc(150px + env(safe-area-inset-bottom))}
header{position:sticky;top:0;background:var(--bg);padding:12px 16px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;z-index:2}
h1{font-size:17px;margin:0}.st{font-size:13px;color:var(--sub)}
main{padding:16px}.tabs{display:flex;gap:8px;margin-bottom:16px}
.tabs button{flex:1;padding:12px;border:1px solid var(--line);background:var(--card);color:var(--tx);border-radius:12px;font-size:15px}
.tabs button.on{background:var(--ac);border-color:var(--ac)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.sc{padding:18px 10px;min-height:76px;border-radius:14px;border:2px solid var(--line);background:var(--card);color:var(--tx);font-size:16px;font-weight:600}
.sc.pv{border-color:var(--ac)}.sc.live{border-color:var(--live);background:#3a1a1e}
.sc small{display:block;font-weight:400;color:var(--sub);margin-top:4px}
.bar{position:fixed;left:0;right:0;bottom:0;padding:12px 16px calc(12px + env(safe-area-inset-bottom));background:var(--bg);border-top:1px solid var(--line);display:flex;gap:10px}
.bar button{flex:1;padding:18px;border-radius:14px;border:0;font-size:18px;font-weight:700;color:#fff;background:var(--ac)}
.bar button.cut{background:#3b4252}
.row{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px;margin-bottom:10px}
.row .top{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
.row input[type=range]{width:100%;height:36px}
.mute{padding:8px 14px;border-radius:10px;border:1px solid var(--line);background:#252932;color:var(--tx)}
.mute.on{background:var(--live);border-color:var(--live)}
input[type=text],input[type=password]{width:100%;padding:14px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--tx);font-size:17px}
.btn{padding:14px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--tx);font-size:15px;font-weight:600}
.btn.p{background:var(--ac);border-color:var(--ac)}.btn.l{background:var(--live);border-color:var(--live)}
.verse{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin:12px 0;line-height:1.5}
.verse b{display:block;margin-bottom:8px}.err{color:#ff9aa2;margin:8px 0;min-height:20px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}
#login{padding:32px 16px;max-width:420px;margin:0 auto}#login p{color:var(--sub)}
.sug{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:10px}
.sug b{font-size:17px}.sug small{color:var(--sub);margin-left:8px}.sug p{margin:8px 0;line-height:1.4;color:#d5d9e2}
.sug .cols{margin-top:6px}h2{font-size:14px;color:var(--sub);margin:4px 0 10px;font-weight:600}
.hide{display:none!important}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--live);margin-right:6px}
</style></head><body>
<div id="login" class="hide"><h1>ADV Studio</h1><p>Escribe el PIN, o escanea el código QR que aparece en la app, en Herramientas, Control remoto.</p>
<input id="pin" type="password" inputmode="numeric" placeholder="PIN" autocomplete="off">
<div class="err" id="lerr"></div><button class="btn p" style="width:100%" onclick="doLogin()">Entrar</button></div>
<div id="app" class="hide">
<header><h1>ADV Studio</h1><span class="st" id="st">Conectando</span></header>
<main>
<button class="btn" id="lvb" style="width:100%;margin-bottom:12px" onclick="liveToggle()">Ver transmisión</button>
<div id="lv" class="hide" style="margin-bottom:12px"><img id="lvimg" alt="" style="width:100%;display:block;border-radius:12px;background:#000;aspect-ratio:16/9;object-fit:contain"></div>
<div class="tabs"><button id="t0" onclick="tab(0)">Escenas</button><button id="t1" onclick="tab(1)">Audio</button><button id="t2" onclick="tab(2)">Versículos</button></div>
<section id="p0"><div class="grid" id="scenes"></div></section>
<section id="p1" class="hide"><div id="audio"></div></section>
<section id="p2" class="hide">
<h2 id="sugh" class="hide">Sugeridos por la detección de voz</h2><div id="sug"></div>
<input id="ref" type="text" placeholder="Juan 3:16" autocapitalize="off" autocomplete="off">
<div class="cols"><button class="btn p" onclick="verse('search')">Buscar</button><button class="btn" onclick="verse('hide')">Ocultar</button></div>
<div class="err" id="verr"></div>
<div class="verse hide" id="vbox"><b id="vtitle"></b><span id="vtext"></span></div>
<div class="cols"><button class="btn" onclick="verse('prev')">Versículo anterior</button><button class="btn" onclick="verse('next')">Versículo siguiente</button>
<button class="btn" onclick="verse('prev',1)">Capítulo anterior</button><button class="btn" onclick="verse('next',1)">Capítulo siguiente</button></div>
<button class="btn l" style="width:100%;margin-top:12px;padding:18px" onclick="verse('show')">Mostrar en pantalla</button>
</section></main>
<div class="bar" id="bar"><button class="cut" onclick="go('cut')">Corte</button><button onclick="go('go')">Pasar al aire</button></div>
</div>
<script>
var pin="",drag=0,cur=0;try{pin=localStorage.getItem("advpin")||""}catch(e){}
if(location.hash.length>1){pin=decodeURIComponent(location.hash.slice(1));try{localStorage.setItem("advpin",pin)}catch(e){}history.replaceState(null,"",location.pathname)}
function $(i){return document.getElementById(i)}
function api(path,body){return fetch(path,{method:body?"POST":"GET",headers:{"X-Pin":pin,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined}).then(function(r){return r.json().then(function(j){if(r.status==401){showLogin("PIN incorrecto");throw 0}if(!r.ok)throw new Error(j.error||"Error");return j})})}
function showLogin(m){$("login").classList.remove("hide");$("app").classList.add("hide");$("lerr").textContent=m||""}
function doLogin(){var v=$("pin").value.trim();if(v)pin=v;try{localStorage.setItem("advpin",pin)}catch(e){}api("/api/state").then(function(s){$("login").classList.add("hide");$("app").classList.remove("hide");draw(s)}).catch(function(){})}
function tab(n){cur=n;for(var i=0;i<3;i++){$("p"+i).classList.toggle("hide",i!=n);$("t"+i).classList.toggle("on",i==n)}$("bar").classList.toggle("hide",n!=0)}
function esc(t){var d=document.createElement("div");d.textContent=t;return d.innerHTML}
function draw(s){
 if(!s.ready){$("st").textContent="La app está iniciando";return}
 $("st").innerHTML=(s.streaming?'<span class="dot"></span>En vivo ':"")+(s.recording?"Grabando":"")||"Listo";
 var h="";s.scenes.forEach(function(c){h+='<button class="sc'+(c.live?" live":c.preview?" pv":"")+'" onclick="pick('+c.i+')">'+esc(c.name)+'<small>'+(c.live?"Al aire":c.preview?"Vista previa":"")+'</small></button>'});
 $("scenes").innerHTML=h;
 if(!drag){var a="";s.audio.forEach(function(x){a+='<div class="row"><div class="top"><b>'+esc(x.name)+'</b><button class="mute'+(x.muted?" on":"")+'" onclick="mute('+x.id+','+(!x.muted)+')">'+(x.muted?"Silenciado":"Silenciar")+'</button></div><input type="range" min="0" max="100" value="'+x.vol+'" oninput="drag=1" onchange="vol('+x.id+',this.value)"></div>'});$("audio").innerHTML=a||'<p class="st">No hay entradas de audio.</p>'}
 var g="";s.suggest.forEach(function(x){g+='<div class="sug"><b>'+esc(x.ref)+'</b><small>'+x.pct+'%</small><p>'+esc(x.text)+'</p><div class="cols"><button class="btn l" onclick="sug('+x.i+',\\'show\\')">Mostrar en pantalla</button><button class="btn" onclick="sug('+x.i+',\\'discard\\')">Descartar</button></div></div>'});
 $("sug").innerHTML=g;$("sugh").classList.toggle("hide",!s.suggest.length);$("t2").textContent="Versículos"+(s.suggest.length?" ("+s.suggest.length+")":"");
 var b=s.bible;$("vbox").classList.toggle("hide",!b.title);$("vtitle").textContent=b.title+(b.live?"  (en pantalla)":"");$("vtext").textContent=b.text;
}
function pick(i){api("/api/scene",{i:i,mode:"preview"}).then(draw).catch(err)}
function go(m){api("/api/scene",{mode:m}).then(draw).catch(err)}
function vol(id,v){drag=0;api("/api/volume",{id:id,value:+v}).catch(err)}
function mute(id,on){api("/api/mute",{id:id,on:on}).then(poll).catch(err)}
function verse(act,ch){$("verr").textContent="";api("/api/verse",{act:act,ref:$("ref").value,chapter:ch||0}).then(draw).catch(function(e){$("verr").textContent=e.message})}
function sug(i,act){api("/api/suggest",{i:i,act:act}).then(draw).catch(err)}
var live=0,furl="";
function liveToggle(){live=!live;$("lv").classList.toggle("hide",!live);$("lvb").textContent=live?"Ocultar transmisión":"Ver transmisión";if(live)frame()}
function frame(){if(!live||!pin)return;fetch("/api/frame",{headers:{"X-Pin":pin}}).then(function(r){return r.status==200?r.blob():null}).then(function(b){if(b){var u=URL.createObjectURL(b),o=furl;$("lvimg").src=furl=u;if(o)URL.revokeObjectURL(o)}}).catch(function(){}).then(function(){if(live)setTimeout(frame,700)})}
function err(e){if(e)$("st").textContent=e.message}
function poll(){if(!pin||$("app").classList.contains("hide"))return;api("/api/state").then(draw).catch(function(e){if(e)$("st").textContent="Sin conexión"})}
setInterval(poll,1000);tab(0);
if(pin){doLogin()}else{showLogin("")}
</script></body></html>
"""
