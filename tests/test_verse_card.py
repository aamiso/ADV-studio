import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

import verse_card
from core.tools import ToolsMixin

app = QApplication.instance() or QApplication([])
TEXT = "Porque de tal manera amó Dios al mundo.\nJuan 3:16"


class Card(unittest.TestCase):
    def test_cada_estilo_deja_transparente_lo_demas(self):
        for look in ("franja", "tarjeta"):
            img = verse_card.render(TEXT, look, 1280, 720)
            self.assertEqual((img.width(), img.height(), img.pixelColor(5, 5).alpha()), (1280, 720, 0))
        self.assertGreater(verse_card.render(TEXT, "completa", 1280, 720).pixelColor(5, 5).alpha(), 0)

    def test_pasaje_muy_largo_se_reparte_en_paginas_que_caben(self):
        text = "palabra " * 900 + "\nSalmos 119:1-60"
        for look in verse_card.LOOKS:
            pages = verse_card.paginate(text, look)
            self.assertGreater(len(pages), 1)
            self.assertTrue(all(verse_card.render(p, look, 640, 360) is not None for p in pages))
            self.assertEqual(sum(p.rpartition("\n")[0].count("palabra") for p in pages), 900)

    def test_los_colores_guardados_se_usan(self):
        img = verse_card.render(TEXT, "completa", 640, 360, {"box": "#ff0000", "opacity": 100})
        self.assertEqual(img.pixelColor(2, 2).name(), "#ff0000")

    def test_estilo_desconocido_usa_la_franja(self):
        t = ToolsMixin()
        t._init_tools()
        self.assertEqual(t.verse_look(), "franja")
        t.text_style["bible"] = {"look": "otro"}
        self.assertEqual(t.verse_look(), "franja")


if __name__ == "__main__":
    unittest.main()
