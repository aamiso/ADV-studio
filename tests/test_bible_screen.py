import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

import bible_screen  # noqa: E402

BIBLE = {"Juan": {3: {16: "Porque de tal manera amó Dios al mundo.", 17: "No envió Dios a su Hijo para condenar."}},
         "Salmos": {23: {1: "Jehová es mi pastor."}}}


class BibleScreenTests(unittest.TestCase):
    def test_elegir_un_rango_y_mostrarlo(self):
        _app = QApplication.instance() or QApplication([])
        win = mock.MagicMock()
        win.engine.bible, win.engine.text_style = BIBLE, {}
        win.engine.verse_look.return_value = "franja"
        win.tools.passage = None
        s = bible_screen.BibleScreen(win)
        s.refresh()
        s.ref.setText("Salmos 23:1")
        s.go_to_ref()
        self.assertEqual(win.tools.passage.title, "Salmos 23:1")
        s._open("Juan 3:16")
        s.verses.item(1).setSelected(True)
        self.assertEqual((win.tools.passage.v1, win.tools.passage.v2), (16, 17))
        s.show_verse()
        win.tools.guard.assert_called_with(win.tools.bible_show)
        self.assertEqual(s.history.item(0).text(), win.tools.passage.title)
        with mock.patch.object(s.live, "create_display") as on, mock.patch.object(s.live, "release_display") as off, \
                mock.patch.dict("sys.modules", {"pylibobs": mock.MagicMock()}):
            s.set_live(True)
            s.set_live(False)
        s.show()
        s.look.showPopup()
        self.assertTrue(s.look.peek.isVisible())  # la ventanita sale al elegir diseño
        s.look.hidePopup()
        self.assertFalse(s.look.peek.isVisible())  # y se quita al salir
        on.assert_called_once()
        off.assert_called_once()


if __name__ == "__main__":
    unittest.main()
