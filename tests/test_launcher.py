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


if __name__ == "__main__":
    unittest.main()
