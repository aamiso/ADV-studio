"""Diseño Liquid Glass: selector de pantallas, vidrio guardado como foto, textos con «…» y hojas de estilo."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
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
