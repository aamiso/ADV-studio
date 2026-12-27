"""Pantallas con pestañas: cambio con animación, pestañas según el vecino y canales de audio enlazados."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import screens  # noqa: E402

app = QApplication.instance() or QApplication([])


def wait(stack):
    t0 = time.time()
    while stack.sliding and time.time() - t0 < 3:
        app.processEvents()
        time.sleep(0.005)


class SlideTest(unittest.TestCase):
    def setUp(self):
        self.st = screens.SlideStack()
        self.pages = [QWidget(), QWidget(), QWidget()]
        for n, p in zip(("Principal", "Audio", "Biblia"), self.pages):
            self.st.add_page(n, p)
        self.st.resize(800, 500)
        self.st.show()
        app.processEvents()

    def test_pestanas_segun_el_vecino(self):
        self.assertFalse(self.st.left.isVisible())
        self.assertEqual(self.st.right.name, "Audio")
        self.st.go(1, animate=False)
        self.assertEqual((self.st.left.name, self.st.right.name), ("Principal", "Biblia"))
        self.st.go(2, animate=False)
        self.assertFalse(self.st.right.isVisible())

    def test_deslizar_termina_bien(self):
        seen = []
        self.st.changed.connect(seen.append)
        self.st.go(1)
        self.assertTrue(self.st.sliding)
        self.st.go(2)  # mientras desliza se ignora
        wait(self.st)
        self.assertEqual((self.st.cur, seen), (1, [1]))
        self.assertTrue(self.pages[1].isVisible() and not self.pages[0].isVisible())
        self.assertEqual((self.pages[1].x(), self.pages[1].width()), (0, 800))
        self.st.go(0)
        wait(self.st)
        self.assertEqual(self.st.cur, 0)

    def test_limites(self):
        self.st.go(-1)
        self.st.go(9)
        self.assertEqual(self.st.cur, 0)


class MeterTest(unittest.TestCase):
    def test_pico_se_queda_y_luego_baja(self):
        m = screens.ScaleMeter()
        m.set_db(-10.0, now=100.0)
        m.set_db(-40.0, now=100.5)          # la señal bajó, el pico se mantiene
        self.assertEqual(m.peak, -10.0)
        m.set_db(-40.0, now=102.0)          # pasó el tiempo de retención: empieza a bajar
        self.assertLess(m.peak, -10.0)
        for i in range(20):
            m.set_db(-40.0, now=103.0 + i)
        self.assertEqual(m.peak, -40.0)

    def test_luz_de_saturacion(self):
        m = screens.ScaleMeter()
        m.set_db(-3.0, now=10.0)
        self.assertFalse(m.clipping(10.1))
        m.set_db(0.0, now=11.0)
        self.assertTrue(m.clipping(12.0))
        self.assertFalse(m.clipping(14.5))  # se apaga sola a los 3 s

    def test_dibuja(self):
        m = screens.ScaleMeter()
        m.resize(46, 260)
        m.set_db(-6.0)
        self.assertFalse(m.grab().isNull())


class LinkTest(unittest.TestCase):
    def test_enlace_de_volumen_y_silencio(self):
        import types
        from widgets import AudioStrip

        calls = []
        eng = types.SimpleNamespace(set_input_volume=lambda i, v: calls.append(v), set_muted=lambda i, on: None,
                                    set_solo=lambda i, on: None)
        inp = types.SimpleNamespace(name="Mic", vol=0.5, source=types.SimpleNamespace(muted=False), level_db=-60.0)
        colors = {"meter_bg": "#222222"}
        a, b = AudioStrip(inp, eng, colors), AudioStrip(inp, eng, colors)
        screens._link(a, b)
        a.slider.setValue(80)
        self.assertEqual(b.slider.value(), 80)
        b.slider.setValue(20)
        self.assertEqual(a.slider.value(), 20)
        b.mute.setChecked(True)
        self.assertTrue(a.mute.isChecked())


if __name__ == "__main__":
    unittest.main()
