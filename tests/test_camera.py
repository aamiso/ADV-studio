import unittest

from core.sources import SourcesMixin


class FakeSource:
    def __init__(self):
        self.updates = []

    def update(self, settings):
        self.updates.append(settings)


class FakeInput:
    def __init__(self):
        self.source = FakeSource()


class RestoreCameraTest(unittest.TestCase):
    def test_apagar_y_encender_reabre_el_dispositivo(self):
        inp = FakeInput()
        SourcesMixin.set_camera_active(None, inp, False)
        SourcesMixin.set_camera_active(None, inp, True)
        self.assertEqual(inp.source.updates, [{"active": False}, {"active": True}])


if __name__ == "__main__":
    unittest.main()
