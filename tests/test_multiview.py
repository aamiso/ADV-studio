import unittest

from core.multiview import COUNTS, grid_shape, plan_cells, signature


class Obj:
    def __init__(self, video=True):
        self.is_video = video


class Multiview(unittest.TestCase):
    def test_shapes_hold_every_count(self):
        for n in COUNTS:
            r, c = grid_shape(n)
            self.assertGreaterEqual(r * c, n)

    def test_program_and_preview_first_then_scenes_then_inputs(self):
        scenes, inputs = [Obj(), Obj()], [Obj(), Obj(False), Obj()]
        cells = plan_cells(12, scenes, inputs)
        self.assertEqual([k for k, _ in cells], ["program", "preview", "scene", "scene", "input", "input"])
        self.assertEqual(len(plan_cells(4, scenes, inputs)), 4)
        self.assertEqual(plan_cells(2, scenes, inputs)[1][0], "preview")

    def test_signature_changes_with_content(self):
        a, b = Obj(), Obj()
        self.assertEqual(signature(plan_cells(4, [a], [])), signature(plan_cells(4, [a], [])))
        self.assertNotEqual(signature(plan_cells(4, [a], [])), signature(plan_cells(4, [b], [])))


if __name__ == "__main__":
    unittest.main()
