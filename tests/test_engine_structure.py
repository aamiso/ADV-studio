import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Structure(unittest.TestCase):
    def test_engine_has_every_method_main_calls(self):
        from engine import Engine
        src = (ROOT / "main.py").read_text() + (ROOT / "dialogs.py").read_text() + (ROOT / "widgets.py").read_text()
        used = set(re.findall(r"\b(?:engine|self\.engine|e)\.([a-z_]+)\(", src))
        missing = [m for m in used if not hasattr(Engine, m)]
        self.assertEqual(missing, [])

    def test_reexports(self):
        from engine import Engine, INPUT_TYPES, N_OVERLAYS, TRANSITIONS, Input, parse_resolution
        self.assertEqual(parse_resolution("1280x720"), (1280, 720))
        self.assertTrue(INPUT_TYPES and TRANSITIONS and N_OVERLAYS == 8 and Input)
        self.assertTrue(hasattr(Engine, "set_input_audio_enabled"))
        inp = Input(1, "camera", "Cámara", object())
        self.assertFalse(inp.audio_enabled)


if __name__ == "__main__":
    unittest.main()
