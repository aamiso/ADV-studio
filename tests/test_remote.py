"""El control remoto con una ventana y un motor de mentira: PIN, estado, escenas, volumen, silencio y versículos."""
import json
import os
import socket
import threading
import unittest
import urllib.error
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import remote  # noqa: E402

app = QApplication.instance() or QApplication([])


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeWin(QWidget):
    def __init__(self):
        super().__init__()
        self.taken, self.selected = [], []
        self.src = Obj(muted=False)
        self.mic = Obj(uid=7, name="Micro", vol=0.5, audio_enabled=True, tool=False, source=self.src)
        self.sc = [Obj(name="Inicio"), Obj(name="Alabanza")]
        self.vols, self.mutes, self.texts = [], [], []
        eng = Obj(scenes=self.sc, program=self.sc[0], preview=self.sc[1], inputs=[self.mic], bible={"x": 1},
                  streaming=False, recording=False, effect=None,
                  text_visible=lambda t: False, hide_text=lambda t: self.texts.append(("hide", t)),
                  set_input_volume=lambda i, v: self.vols.append(v), set_muted=lambda i, on: self.mutes.append(on))
        self.engine, self._engine_ok, self.effect_key, self.strips = eng, True, "fade", {}
        self.passage = None
        win = self

        class Tools:
            passage = None
            ref = Obj(setText=lambda s, t=None: None)

            def bible_search(s):
                s.passage = Obj(title="Juan 3:16", text="Porque de tal manera amó Dios") if "Juan" in s.last else None

            def bible_show(s):
                win.texts.append(("show", s.passage.title))

            def bible_step(s, n, chapter=False):
                win.texts.append(("step", n, chapter))

        self.tools = Tools()
        self.tools.ref = Obj(setText=lambda t: setattr(self.tools, "last", t))

    def on_select_input(self, sc):
        self.selected.append(sc.name)

    def _take(self, key):
        self.taken.append(key)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def req(port, path, body=None, pin="1234"):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None,
                               headers={"X-Pin": pin, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=6) as f:
            return f.status, json.loads(f.read())
    except urllib.error.HTTPError as ex:
        return ex.code, json.loads(ex.read())


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.win = FakeWin()
        self.rc = remote.RemoteControl(self.win)
        self.port = free_port()
        self.rc.start(self.port, "1234")
        self.out = []

    def tearDown(self):
        self.rc.stop()

    def call(self, *a, **k):
        """Hace el pedido desde otro hilo mientras el hilo de Qt atiende la cola, como en la app."""
        t = threading.Thread(target=lambda: self.out.append(req(self.port, *a, **k)))
        t.start()
        while t.is_alive():
            app.processEvents()
            t.join(0.01)
        return self.out[-1]

    def test_pin_y_estado(self):
        self.assertEqual(self.call("/api/state", pin="0000")[0], 401)
        code, st = self.call("/api/state")
        self.assertEqual(code, 200)
        self.assertEqual([s["name"] for s in st["scenes"]], ["Inicio", "Alabanza"])
        self.assertTrue(st["scenes"][0]["live"] and st["scenes"][1]["preview"])
        self.assertEqual(st["audio"], [{"id": 7, "name": "Micro", "vol": 50, "muted": False}])

    def test_bloqueo_por_intentos(self):
        codes = [self.call("/api/state", pin="x")[0] for _ in range(remote.FAILS_MAX + 1)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(self.call("/api/state")[0], 429)  # con el PIN bueno también, hasta que pase el minuto

    def test_escenas_audio_versiculos(self):
        self.call("/api/scene", {"i": 1, "mode": "preview"})
        self.call("/api/scene", {"mode": "go"})
        self.call("/api/scene", {"mode": "cut"})
        self.assertEqual(self.win.selected, ["Alabanza"])
        self.assertEqual(self.win.taken, ["fade", "cut"])
        self.call("/api/volume", {"id": 7, "value": 150})
        self.assertEqual(self.win.vols, [1.0])  # se limita a 100
        self.assertEqual(self.call("/api/volume", {"id": 99, "value": 10})[0], 400)
        self.call("/api/mute", {"id": 7, "on": True})
        self.assertEqual(self.win.mutes, [True])
        code, st = self.call("/api/verse", {"act": "search", "ref": "Juan 3:16"})
        self.assertEqual(st["bible"]["title"], "Juan 3:16")
        self.call("/api/verse", {"act": "show"})
        self.call("/api/verse", {"act": "next", "chapter": 1})
        self.assertEqual(self.win.texts, [("show", "Juan 3:16"), ("step", 1, True)])
        self.assertEqual(self.call("/api/verse", {"act": "search", "ref": "Nada"})[0], 400)

    def test_qr(self):
        img = remote.qr_image("http://192.168.1.5:8765/#123456")
        self.assertGreater(img.width(), 100)
        self.assertEqual(img.width(), img.height())

    def test_pagina_sin_pin(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as f:
            self.assertIn(b"ADV Studio", f.read())


if __name__ == "__main__":
    unittest.main()
