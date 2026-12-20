import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import launcher


class LauncherTests(unittest.TestCase):
    def test_comando_instalado(self):
        cmd = launcher.studio_cmd(Path("C:/ADV"), True)
        self.assertEqual(Path(cmd[0]).parts[-3:], ("apps", "ADV-Transmiter-Studio", "ADV-Transmiter-Studio.exe"))

    def test_comando_desarrollo(self):
        cmd = launcher.studio_cmd(Path("/x"), False)
        self.assertEqual(Path(cmd[1]).name, "main.py")

    def test_opciones_por_defecto_y_guardadas(self):
        self.assertEqual(launcher.choices({}), ("auto", "new"))
        self.assertEqual(launcher.choices({"theme": "light", "fluent_ui": False}), ("light", "old"))

    def test_cerrar_al_abrir(self):
        self.assertTrue(launcher.close_on_launch({}))
        self.assertFalse(launcher.close_on_launch({"launcher_close": False}))

    def test_version_nueva(self):
        self.assertTrue(launcher.is_newer("v1.0.1", "1.0.0"))
        self.assertTrue(launcher.is_newer("v1.10.0", "1.9.0"))  # 10 > 9, no comparación de texto
        self.assertFalse(launcher.is_newer("v1.0.0", "1.0.0"))
        self.assertFalse(launcher.is_newer("v0.9", "1.0.0"))
        self.assertFalse(launcher.is_newer("nightly", "1.0.0"))  # etiqueta rara: no avisa

    def test_ruta_del_log(self):
        self.assertEqual(launcher.log_path(Path("/x"), True), Path("/x/apps/ADV-Transmiter-Studio/log.txt"))
        self.assertEqual(launcher.log_path(Path("/x"), False), Path("/x/log.txt"))

    def test_sin_internet_no_falla(self):
        from unittest import mock
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            self.assertIsNone(launcher.latest_release())

    def test_solo_enlaces_de_github(self):
        import io
        from unittest import mock
        bad = io.BytesIO(b'{"tag_name": "v9.0.0", "html_url": "https://malo.example/x"}')
        with mock.patch("urllib.request.urlopen", return_value=mock.MagicMock(__enter__=lambda s: bad, __exit__=lambda *a: False)):
            self.assertIsNone(launcher.latest_release())


if __name__ == "__main__":
    unittest.main()
