import unittest

from core.scenes import Composition
from engine import Engine


class FakeItem:
    def __init__(self, order, src):
        self.visible, self.locked, self.src, self.order_position, self.removed = True, False, src, order, False

    def remove(self):
        self.removed = True


class FakeScene:
    def __init__(self):
        self.items, self.released = [], False

    def add(self, src):
        it = FakeItem(len(self.items), src)
        self.items.append(it)
        return it

    def as_source(self):
        return self

    _ptr = 1

    def release(self):
        self.released = True


class FakeInput:
    is_video = True

    def __init__(self, name):
        self.name, self.source = name, object()
        self.tool = name.endswith("(texto)")


class TestEngine(Engine):
    def _make_scene(self, uid):
        return FakeScene()

    def _showing(self, sc, on):
        pass

    def _place(self, item, tr):
        item.placed = dict(tr)

    def _src_size(self, inp):
        return 1920, 1080

    def _set_program_direct(self, inp):
        self.program = inp

    def sync_monitoring(self):
        self.synced = True


def make():
    e = TestEngine({})
    e.W, e.H = 1280, 720
    e.inputs = [FakeInput("A"), FakeInput("B"), FakeInput("C")]
    return e


class Scenes(unittest.TestCase):
    def test_same_source_in_two_scenes_is_two_items(self):
        e = make()
        s1, s2 = e.new_scene(), e.new_scene()
        a = e.inputs[0]
        e1, e2 = e.scene_add(s1, a), e.scene_add(s2, a)
        self.assertIsNot(e1.item, e2.item)
        self.assertIs(e1.source, e2.source)
        e.set_free(e1, 100, 100, 200, 100)
        self.assertNotEqual(e1.transform, e2.transform)  # cada escena tiene su propia posición

    def test_order_visible_locked(self):
        e = make()
        sc = e.new_scene()
        ents = [e.scene_add(sc, i) for i in e.inputs]
        e.scene_move(sc, ents[0], +1)
        self.assertEqual([x.name for x in sc.entries], ["B", "A", "C"])
        self.assertEqual([x.item.order_position for x in sc.entries], [0, 1, 2])
        e.scene_move(sc, ents[2], +1)  # ya está arriba
        self.assertEqual(sc.entries[-1].name, "C")
        e.scene_set_visible(sc, ents[1], False)
        e.scene_set_locked(sc, ents[1], True)
        self.assertFalse(ents[1].visible)
        self.assertTrue(ents[1].locked)

    def test_edit_target_and_pick(self):
        e = make()
        sc = e.new_scene()
        a, b = (e.scene_add(sc, i) for i in e.inputs[:2])
        e.preview = sc
        self.assertIs(e.edit_target(), b)  # el último agregado queda seleccionado
        e.set_free(a, 640, 360, 400, 400)
        e.set_free(b, 640, 360, 200, 200)
        self.assertIs(e.pick_entry(640, 360), b)  # el de arriba gana
        self.assertIs(e.pick_entry(640, 200), a)
        e.scene_set_locked(sc, a, True)
        self.assertIsNone(e.pick_entry(640, 200))
        e.selected_entry = a
        self.assertIsNone(e.edit_target())

    def test_remove_input_drops_it_from_scenes_and_live_inputs(self):
        e = make()
        sc = e.new_scene()
        e.scene_add(sc, e.inputs[0])
        e.scene_add(sc, e.inputs[1])
        e.program = sc
        self.assertTrue(e.input_is_live(e.inputs[0]))
        e.scene_set_visible(sc, sc.entries[0], False)
        self.assertEqual([i.name for i in e.live_inputs()], ["B"])
        e._drop_from_scenes(e.inputs[1])
        self.assertEqual([x.name for x in sc.entries], ["A"])

    def test_scene_lifecycle(self):
        e = make()
        sc = e.new_scene()
        e.scene_add(sc, e.inputs[0])
        cp = e.duplicate_scene(sc)
        self.assertEqual(len(cp.entries), 1)
        self.assertNotEqual(cp.name, sc.name)
        e.program = sc
        with self.assertRaises(RuntimeError):
            e.remove_scene(sc)
        e.remove_scene(cp)
        self.assertTrue(cp.scene.released)
        self.assertEqual(e.scenes, [sc])
        with self.assertRaises(RuntimeError):
            e.scene_add(sc, type("Aud", (), {"is_video": False})())

    def test_export_import_with_failed_input(self):
        e = make()
        sc = e.new_scene("Culto")
        e.scene_add(sc, e.inputs[0])
        e.scene_add(sc, e.inputs[2])
        e.scene_move(sc, sc.entries[1], -1)
        e.scene_set_locked(sc, sc.entries[0], True)
        data = e.export_scenes()
        e2 = make()
        e2.inputs = [e.inputs[2], e.inputs[0]]          # el input B no se pudo restaurar
        e2._import_map = {0: e.inputs[0], 2: e.inputs[2]}  # posiciones guardadas
        e2.import_scenes(data)
        s = e2.scenes[0]
        self.assertEqual(s.name, "Culto")
        self.assertEqual([x.name for x in s.entries], ["C", "A"])
        self.assertTrue(s.entries[0].locked)


class Default(unittest.TestCase):
    def test_each_video_input_becomes_a_scene(self):
        e = make()
        e.ensure_default_scene()
        self.assertEqual([s.name for s in e.scenes], ["A", "B", "C"])
        self.assertIs(e.program, e.scenes[0])
        self.assertIs(e.preview, e.scenes[1])
        self.assertIs(e.entry_for(e.scenes[2], e.inputs[2]).inp, e.inputs[2])
        self.assertIsNone(e.entry_for(e.scenes[2], e.inputs[0]))

    def test_tool_texts_do_not_become_scenes(self):
        e = make()
        e.inputs.append(FakeInput("Biblia (texto)"))
        e.ensure_default_scene()
        self.assertEqual([s.name for s in e.scenes], ["A", "B", "C"])

    def test_empty_project_gets_one_scene_and_delete_keeps_preview_valid(self):
        e = TestEngine({})
        e.inputs = []
        e.ensure_default_scene()
        self.assertEqual(len(e.scenes), 1)
        s2 = e.new_scene()
        e.preview = s2
        e.remove_scene(s2)
        self.assertIs(e.preview, e.program)


if __name__ == "__main__":
    unittest.main()
