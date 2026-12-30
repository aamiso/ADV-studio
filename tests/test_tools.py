import json
import tempfile
import zipfile
import unittest
from pathlib import Path

import shortcuts
from core import presets
from core import tools as tools_mod
from core.bible import find_book, load_bible, lookup, neighbor
from core.playlist import Playlist
from core.subtitles import cue_at, parse_srt
from engine import Engine

BIBLE = {"Juan": {3: {15: "para que todo aquel", 16: "Porque de tal manera amó Dios al mundo", 17: "Porque no envió Dios"}},
         "1 Juan": {1: {1: "Lo que era desde el principio"}}, "Génesis": {1: {1: "En el principio"}}}


class Bible(unittest.TestCase):
    def test_lookup_forms(self):
        p = lookup(BIBLE, "juan 3:16")
        self.assertEqual((p.title, p.text), ("Juan 3:16", "Porque de tal manera amó Dios al mundo"))
        self.assertEqual(lookup(BIBLE, "Genesis 1:1").book, "Génesis")        # sin tilde
        self.assertEqual(lookup(BIBLE, "1 jn 1:1"), None)                      # abreviatura desconocida
        self.assertEqual(lookup(BIBLE, "1 Juan 1:1").book, "1 Juan")
        r = lookup(BIBLE, "Juan 3:16-17")
        self.assertEqual(r.title, "Juan 3:16-17")
        self.assertTrue(r.text.startswith("16 Porque") and "17 Porque no" in r.text)
        self.assertIsNone(lookup(BIBLE, "Juan 9:99"))
        self.assertIsNone(lookup(BIBLE, "basura"))

    def test_unique_prefix_and_neighbor(self):
        self.assertEqual(find_book(BIBLE, "gen"), "Génesis")
        self.assertEqual(find_book(BIBLE, "ju"), "Juan")  # "1 Juan" empieza con 1, no es ambiguo
        p = lookup(BIBLE, "Juan 3:16")
        self.assertEqual(neighbor(BIBLE, p, 1).v1, 17)
        self.assertEqual(neighbor(BIBLE, p, -1).v1, 15)
        self.assertIsNone(neighbor(BIBLE, lookup(BIBLE, "Juan 3:17"), 1))

    def test_load_formats(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d, "a.json")
            a.write_text(json.dumps({"Juan": {"3": {"16": "x"}}}), encoding="utf-8")
            self.assertEqual(load_bible(str(a))["Juan"][3][16], "x")
            b = Path(d, "b.json")
            b.write_text(json.dumps([{"name": "Juan", "chapters": [["a"], ["b", "c"]]}]), encoding="utf-8")
            self.assertEqual(load_bible(str(b))["Juan"][2][2], "c")
            c = Path(d, "c.txt")
            c.write_text("Juan 3:16 Porque de tal manera\nJuan 3:17\tPorque no envió\n", encoding="utf-8")
            self.assertEqual(load_bible(str(c))["Juan"][3][17], "Porque no envió")
            bad = Path(d, "d.txt")
            bad.write_text("nada util", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_bible(str(bad))


    def test_load_bibleaquifer_complete_zip(self):
        with tempfile.TemporaryDirectory() as d:
            archive_path = Path(d, "Spanish-json.zip")
            special = {
                1: [{"title": "Génesis 1:1", "content": "<p><sup>1</sup>&nbsp;EN el principio crió Dios los cielos y la tierra.</p>"}],
                19: [{"title": "Salmos 1:1", "content": "<p><sup>1</sup>&nbsp;BIENAVENTURADO el varón.</p>"}],
                43: [{"title": "Juan 3:16", "content": "<p><sup>16</sup>&nbsp;Porque de tal manera amó Dios al mundo.</p>"}],
            }
            with zipfile.ZipFile(archive_path, "w") as z:
                for number in range(1, 67):
                    records = special.get(number, [{
                        "title": f"Libro {number} 1:1",
                        "content": "<p><sup>1</sup>&nbsp;Texto de prueba.</p>",
                    }])
                    z.writestr(
                        f"spa/json/{number:02d}.content.json",
                        json.dumps(records, ensure_ascii=False),
                    )
            bible = load_bible(str(archive_path))
            self.assertEqual(len(bible), 66)
            self.assertEqual(lookup(bible, "Génesis 1:1").text, "EN el principio crió Dios los cielos y la tierra.")
            self.assertEqual(lookup(bible, "Salmos 1:1").text, "BIENAVENTURADO el varón.")
            self.assertEqual(lookup(bible, "Juan 3:16").text, "Porque de tal manera amó Dios al mundo.")


class Subs(unittest.TestCase):
    SRT = "1\n00:00:01,000 --> 00:00:03,500\nHola\n\n2\n00:00:05,000 --> 00:00:06,000\n<i>Dos</i>\nlíneas\n"

    def test_parse_and_lookup(self):
        cues = parse_srt(self.SRT)
        starts = [c[0] for c in cues]
        self.assertEqual(len(cues), 2)
        self.assertEqual(cue_at(cues, starts, 0.5), "")
        self.assertEqual(cue_at(cues, starts, 1.0), "Hola")
        self.assertEqual(cue_at(cues, starts, 3.5), "")
        self.assertEqual(cue_at(cues, starts, 5.5), "Dos\nlíneas")


class PlaylistTests(unittest.TestCase):
    def test_flow(self):
        p = Playlist()
        p.items = ["a", "b"]
        self.assertEqual(p.play(0), "a")
        self.assertEqual(p.advance(), "b")
        self.assertIsNone(p.advance())
        self.assertFalse(p.active)
        p.loop = True
        p.play(1)
        self.assertEqual(p.advance(), "a")
        self.assertEqual(p.previous(), "a")
        p.remove(0)
        self.assertFalse(p.active)


class Shortcuts(unittest.TestCase):
    def test_merge_and_conflicts(self):
        m = shortcuts.merged({"cut": "F5", "nada": "X", "effect": 5})
        self.assertEqual((m["cut"], m["effect"]), ("F5", "Space"))
        self.assertNotIn("nada", m)
        self.assertEqual(shortcuts.conflicts({"a": "F1", "b": "F1", "c": ""}), [("a", "b")])
        self.assertEqual(shortcuts.conflicts(shortcuts.DEFAULTS), [])


class FakeSrc:
    def __init__(self):
        self.muted, self.calls = False, []

    def update(self, d):
        self.calls.append(d)


class FakeInp:
    def __init__(self, name, audio=True):
        self.name, self.has_audio, self.audio_enabled, self.is_video, self.type_key = name, audio, audio, not audio, "mic" if audio else "text"
        self.vol, self.buses, self.mono, self.source = 1.0, 1, False, FakeSrc()


class FakeEngine(Engine):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.ov_on = {}
        self.log = []

    def add_input(self, type_key, name=None, settings=None):
        i = FakeInp(name, audio=False)
        i.source.calls.append(settings)
        self.inputs.append(i)
        return i

    def overlay_input(self, n):
        return self.overlays[n]

    def overlay_on(self, n):
        return self.ov_on.get(n, False)

    def set_overlay(self, n, inp):
        self.overlays[n] = inp

    def toggle_overlay(self, n):
        self.ov_on[n] = not self.ov_on.get(n, False)
        return self.ov_on[n]

    def set_overlay_options(self, n, **o):
        self.overlay_settings[n].update(o)

    def set_input_volume(self, i, v):
        i.vol = v

    def set_muted(self, i, m):
        i.source.muted = m

    def set_buses(self, i, m):
        i.buses = m

    def set_mono(self, i, m):
        i.mono = m

    def set_master_volume(self, v):
        self.master_volume = v


class EngineTools(unittest.TestCase):
    def test_long_passage_uses_credits_and_short_one_resets(self):
        e = FakeEngine({})
        e.text_style = {"bible": {"look": "clasico"}}
        placed = []
        e._credits_place = lambda ch, off: placed.append((ch, off))
        e._credits_reset = lambda ch: placed.append(("reset", ch))
        long = " ".join(f"palabra{i}" for i in range(150)) + "\nGénesis 1:1-31"
        e.show_text("bible", long)
        self.assertIn(5, e._credits)
        self.assertTrue(e.overlay_on(5))
        self.assertEqual(placed[0], (5, 0.0))
        import time
        e._credits[5]["t0"] -= 60                      # pasó un minuto: ya bajó
        e.poll_credits()
        self.assertGreater(placed[-1][1], 0)
        e.show_text("bible", "Jehová es mi pastor\nSalmos 23:1")  # uno corto: vuelve al cuadro normal
        self.assertNotIn(5, e._credits)
        self.assertEqual(placed[-1], ("reset", 5))
        self.assertEqual(e.inputs[0].source.calls[-1]["extents_cy"], 260)


    def test_text_overlay_lifecycle(self):
        e = FakeEngine({})
        e.text_style = {"bible": {"look": "clasico"}}
        e.show_text("bible", "Juan 3:16")
        name, ch, *_ = tools_mod.TEXT_TOOLS["bible"]
        self.assertTrue(e.overlay_on(ch))
        self.assertEqual(e.overlays[ch].name, name)
        self.assertEqual(e.overlays[ch].source.calls[-1], {"text": "Juan 3:16"})
        self.assertEqual(e.overlay_settings[ch]["pos"], "b")
        e.show_text("bible", "Juan 3:17")                      # cambiar el texto no apaga ni duplica
        self.assertTrue(e.overlay_on(ch))
        self.assertEqual(len([i for i in e.inputs if i.name == name]), 1)
        e.show_text("bible", "   ")                            # texto vacío = ocultar
        self.assertFalse(e.overlay_on(ch))

    def test_versiculo_como_imagen_y_cambio_de_estilo_en_vivo(self):
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        e = FakeEngine({})
        e.W, e.H = 1280, 720
        ch = tools_mod.TEXT_TOOLS["bible"][1]
        e.show_text("bible", "Jehová es mi pastor\nSalmos 23:1")
        self.assertEqual(e.overlays[ch].name, "Biblia (imagen)")
        self.assertEqual(e.overlay_settings[ch]["pos"], "full")
        e.set_verse_look("completa")                           # al aire: cambia sin apagarse
        self.assertTrue(e.overlay_on(ch))
        e.set_verse_look("clasico")
        self.assertEqual(e.overlays[ch].name, "Biblia (texto)")
        self.assertEqual(e.overlay_settings[ch]["pos"], "b")   # recupera la posición del texto
        self.assertTrue(e.overlay_on(ch))

    def test_subtitles_follow_the_clock(self):
        e = FakeEngine({})
        clock = [100.0]
        tools_mod.time = type("T", (), {"monotonic": staticmethod(lambda: clock[0])})
        try:
            with tempfile.TemporaryDirectory() as d:
                f = Path(d, "s.srt")
                f.write_text(Subs.SRT, encoding="utf-8")
                self.assertEqual(e.subs_load(str(f)), 2)
            e.subs_start()
            ch = tools_mod.TEXT_TOOLS["subs"][1]
            e.poll_subs()
            self.assertFalse(e.overlay_on(ch))                 # t=0: todavía no hay texto
            clock[0] = 101.5
            e.poll_subs()
            self.assertTrue(e.overlay_on(ch))
            clock[0] = 104.0
            e.poll_subs()
            self.assertFalse(e.overlay_on(ch))                 # entre dos subtítulos
            e.subs_pause()
            clock[0] = 200.0
            self.assertAlmostEqual(e.subs_clock(), 4.0)        # en pausa el reloj no avanza
        finally:
            import time
            tools_mod.time = time

    def test_preset_roundtrip(self):
        e = FakeEngine({"stream_bus": 1})
        mic = FakeInp("Micrófono")
        mic.vol, mic.buses = 0.4, 0b011
        e.inputs.append(mic)
        e.master_volume = 0.8
        e.overlays[0] = FakeInp("Logo", audio=False)
        snap = presets.snapshot(e)
        mic.vol, mic.buses, e.master_volume = 1.0, 1, 1.0
        e.overlays[0] = None
        e.inputs.append(FakeInp("Logo", audio=False))
        notes = presets.apply(e, dict(snap, audio=snap["audio"] + [{"name": "Fantasma"}]))
        self.assertEqual((mic.vol, mic.buses, e.master_volume), (0.4, 0b011, 0.8))
        self.assertEqual(e.overlays[0].name, "Logo")
        self.assertTrue(any("Fantasma" in n for n in notes))
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            presets.save(folder, "Culto: domingo/1", snap)
            self.assertEqual(presets.names(folder), ["Culto domingo1"])
            self.assertEqual(presets.load(folder, "Culto domingo1")["master_volume"], 0.8)
            presets.delete(folder, "Culto domingo1")
            self.assertEqual(presets.names(folder), [])
            with self.assertRaises(ValueError):
                presets.save(folder, "///", snap)


if __name__ == "__main__":
    unittest.main()


class PollPlaylistTests(unittest.TestCase):
    def test_old_ended_state_does_not_skip_next_file(self):
        class Src:
            media_state = 6
            def update(self, d): pass
            def media_restart(self): pass
        class Inp:
            name = tools_mod.PLAYLIST_NAME
            type_key = "video"
            source = Src()
        class E(tools_mod.ToolsMixin):
            inputs = [Inp()]
        e = E()
        e._init_tools()
        e.playlist.items = ["a.mp4", "b.mp4", "c.mp4"]
        e.playlist_play(0)
        e.poll_playlist()                      # sigue en 6 del archivo anterior: no avanza
        self.assertEqual(e.playlist.index, 0)
        Inp.source.media_state = 1
        e.poll_playlist()
        Inp.source.media_state = 6             # terminó de verdad
        e.poll_playlist()
        self.assertEqual(e.playlist.index, 1)
        e.poll_playlist()                      # sigue en 6 justo tras abrir: no salta otra vez
        self.assertEqual(e.playlist.index, 1)


class ToolInputTests(unittest.TestCase):
    def test_tool_flag_only_for_reserved_text_inputs(self):
        from core.types import Input
        self.assertTrue(Input(1, "text", "Biblia (texto)", None).tool)
        self.assertFalse(Input(2, "text", "Mi texto", None).tool)
        self.assertFalse(Input(3, "video", "Biblia (texto)", None).tool)


class BibleFormatsTests(unittest.TestCase):
    def _load(self, data):
        import json, tempfile
        from core.bible import load_bible
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "b.json"
            f.write_text(json.dumps(data), encoding="utf-8")
            return load_bible(str(f))

    def test_66_books_with_sigla_only_get_spanish_names(self):
        from core.bible import BOOKS, lookup, chapter_jump
        data = [{"abbrev": f"x{i}", "chapters": [["a", "b"], ["c"]]} for i in range(66)]
        data[42]["chapters"] = [["x"] * 15 + ["Porque de tal manera amó Dios al mundo"]]
        b = self._load(data)
        self.assertEqual(list(b), BOOKS)
        self.assertEqual(lookup(b, "juan 1:16").text, "Porque de tal manera amó Dios al mundo")
        self.assertEqual(lookup(b, "II Reyes 1:2").book, "2 Reyes")
        self.assertEqual(lookup(b, "Isaías 1:1").book, "Isaías")
        self.assertEqual(lookup(b, "Salmo 1:1").book, "Salmos")
        p = chapter_jump(b, lookup(b, "Génesis 2:1"), 1)  # fin del libro: pasa a Éxodo 1:1
        self.assertEqual((p.book, p.chapter, p.v1), ("Éxodo", 1, 1))
        self.assertIsNone(chapter_jump(b, lookup(b, "Génesis 1:1"), -1))

    def test_flat_verse_rows_and_scrollmapper(self):
        rows = [{"book": "Juan", "chapter": 3, "verse": 16, "text": "hola"}]
        self.assertEqual(self._load(rows)["Juan"][3][16], "hola")
        sm = {"resultset": {"row": [{"field": [1, "Génesis", 1, 1, "En el principio"]}]}}
        self.assertEqual(self._load(sm)["Génesis"][1][1], "En el principio")

    def test_named_dict_format_still_works(self):
        b = self._load({"Salmos": {"23": {"1": "Jehová es mi pastor"}}})
        from core.bible import lookup
        self.assertEqual(lookup(b, "Salmos 23:1").text, "Jehová es mi pastor")
