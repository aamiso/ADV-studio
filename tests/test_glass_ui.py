"""Diseño Liquid Glass: selector de pantallas, vidrio guardado como foto, textos con «…» y hojas de estilo."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import fluent_ui  # noqa: E402
import glass  # noqa: E402
import screens  # noqa: E402
import theme  # noqa: E402
import widgets  # noqa: E402

app = QApplication.instance() or QApplication([])


class SegmentedTest(unittest.TestCase):
    def test_clic_avisa_y_setcurrent_marca_sin_avisar(self):
        seg, seen = glass.Segmented(("Biblia", "Producción", "Audio")), []
        seg.chosen.connect(seen.append)
        seg.buttons[2].click()
        self.assertEqual(seen, [2])
        seg.setCurrent(1)
        self.assertEqual((seen, seg.cur), ([2], 1))
        self.assertEqual([b.isChecked() for b in seg.buttons], [False, True, False])


class GlassFrameTest(unittest.TestCase):
    def test_el_vidrio_en_reposo_se_pinta_una_vez_por_tamano(self):
        g = glass.GlassFrame(light=False)
        g.resize(200, 100)
        with mock.patch.object(g, "_paint_rest", wraps=g._paint_rest) as paint:
            for _ in range(5):
                g.grab()
            self.assertEqual(paint.call_count, 1)
            g.resize(240, 100)
            g.grab()
            g.setKind("onair")  # otro color de borde: foto nueva
            g.grab()
            self.assertEqual(paint.call_count, 3)


class LightTest(unittest.TestCase):
    """La luz se mueve cuadro a cuadro con step(); aquí se llama a mano, sin temporizador ni mouse."""

    def setUp(self):
        self.g = glass.GlassFrame(light=False)
        self.g.resize(400, 300)

    def run_to(self, x, y, frames=60, active=True):
        pos = self.g.mapToGlobal(QPoint(x, y))
        return [self.g.step(pos, True, active) for _ in range(frames)]

    def test_sigue_al_cursor_y_se_detiene_al_llegar(self):
        self.run_to(100, 100, 1)
        self.run_to(300, 200, 1)
        self.assertTrue(100 < self.g.pos_.x() < 300)  # con inercia: no salta
        moving = self.run_to(300, 200)
        self.assertAlmostEqual(self.g.pos_.x(), 300, delta=1)
        self.assertEqual(self.g.hover, 1.0)
        self.assertFalse(moving[-1])  # quieta: no repinta más

    def test_brilla_al_acercarse_y_se_apaga_lejos(self):
        self.run_to(-40, 150)
        self.assertTrue(0.0 < self.g.hover < 1.0)
        self.run_to(-900, 150)
        self.assertEqual(self.g.hover, 0.0)

    def test_sin_ventana_activa_se_apaga(self):
        self.run_to(100, 100)
        self.run_to(100, 100, active=False)
        self.assertEqual(self.g.hover, 0.0)

    def test_la_gota_del_selector_se_estira_y_termina_en_su_sitio(self):
        seg = glass.Segmented(("Biblia", "Producción", "Audio"))
        seg.show()
        app.processEvents()
        seg.setCurrent(2)
        seg._anim.stop()
        rest = seg.buttons[2].width()
        seg._flow(0.4)
        self.assertGreater(seg._w, rest)
        seg._flow(1.0)
        self.assertEqual((seg._x, seg._w), (seg.buttons[2].x(), rest))


@unittest.skipIf(glass.np is None, "sin numpy no hay refracción")
class RefractionTest(unittest.TestCase):
    def test_el_canto_dobla_el_fondo_y_el_centro_no(self):
        a = glass._refract(400, 300, 100, 100, 1200, 700, 20.0)
        self.assertEqual((a.width(), a.height()), (200, 150))
        with mock.patch.object(glass, "BEND", 0.0):
            b = glass._refract(400, 300, 100, 100, 1200, 700, 20.0)
        self.assertEqual(a.pixel(100, 75), b.pixel(100, 75))
        self.assertTrue(any(a.pixel(1, y) != b.pixel(1, y) for y in range(20, 130)))

    def test_todo_es_gris(self):
        img = glass._refract(200, 120, 0, 0, 800, 500, 20.0)
        for x in range(0, 100, 9):
            c = img.pixelColor(x, 30)
            self.assertLessEqual(max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue()), 9)

    def test_tamanos_extremos(self):
        for w, h in ((1, 1), (3, 200), (900, 2)):
            self.assertFalse(glass._refract(w, h, 5000, -40, 10, 10, 20.0).isNull())

    def test_al_moverse_el_panel_cambia_lo_que_deja_ver(self):
        host = glass.Backdrop()
        host.resize(800, 500)
        g = glass.GlassFrame(host, light=False)
        g.setGeometry(20, 20, 150, 90)
        g.grab()
        before = g._rest[0]
        g.move(400, 200)
        g.grab()
        self.assertNotEqual(before, g._rest[0])


class StackTest(unittest.TestCase):
    def test_sin_pestanas_en_los_bordes(self):
        st = screens.SlideStack(tabs=False)
        for n in ("Biblia", "Producción", "Audio"):
            st.add_page(n, widgets.QWidget())
        st.show()
        st.go(1, animate=False)
        self.assertEqual(st.cur, 1)
        self.assertFalse(st.left.isVisible() or st.right.isVisible())


class TileTest(unittest.TestCase):
    def test_el_mosaico_llena_el_ancho_y_conserva_16_9(self):
        t = SimpleNamespace(w=0, size=None)
        fake = SimpleNamespace(width=lambda: t.w, setFixedWidth=lambda w: setattr(t, "w", w),
                               video=SimpleNamespace(setFixedSize=lambda *s: setattr(t, "size", s)))
        widgets.InputTile.fit(fake, 194)
        self.assertEqual((t.w, t.size), (194, (160, 90)))


class StyleTest(unittest.TestCase):
    def test_las_hojas_de_estilo_se_arman_en_los_tres_modos(self):
        for dark, fluent in ((False, False), (True, False), (True, True)):
            qss = theme.build_qss(dark, fluent)
            self.assertNotIn("{{", qss)
            self.assertEqual(qss.count("{"), qss.count("}"))
        self.assertIn("#segmented", theme.build_qss(True, True))
        self.assertNotIn("#mute", theme.build_qss(False, False))  # las reglas nuevas no tocan el clásico

    def test_texto_largo_no_ensancha(self):
        lab = widgets.ElidedLabel("Un nombre de cámara larguísimo")
        self.assertEqual(lab.minimumWidth(), 10)
        self.assertEqual(lab.text(), "Un nombre de cámara larguísimo")

    def test_clasico_conserva_el_tamano_de_los_mosaicos(self):
        if not fluent_ui.on():
            self.assertEqual(widgets.InputTile.video_size(), (112, 63))


if __name__ == "__main__":
    unittest.main()
