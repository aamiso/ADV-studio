import json
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from core import speech
from core.bible import BOOKS, lookup
from core.spoken import Suggestions, find_references, parse_number, tokens
from core.transcript import Transcript, format_srt, split_words
from core.voice import VoiceSession, tail_lines


def mini_bible() -> dict:
    b = {name: {1: {1: "x"}} for name in BOOKS}
    b["Juan"] = {3: {16: "Porque de tal manera amó Dios", 17: "Porque no envió", 18: "El que en él cree"}, 1: {1: "En el principio era el Verbo"}}
    b["Génesis"] = {1: {1: "En el principio crió Dios"}}
    b["Salmos"] = {23: {1: "Jehová es mi pastor"}, 119: {105: "Lámpara es a mis pies tu palabra"}}
    b["1 Corintios"] = {13: {n: f"v{n}" for n in range(1, 14)}}
    b["Romanos"] = {8: {28: "Y sabemos"}}
    return b


class NumberTests(unittest.TestCase):
    def num(self, s):
        r = parse_number(tokens(s), 0)
        return r and r[0]

    def test_words(self):
        for s, n in [("tres", 3), ("dieciséis", 16), ("veintitrés", 23), ("treinta y uno", 31), ("ciento diecinueve", 119),
                     ("ciento cinco", 105), ("cien", 100), ("diez y seis", 16), ("23", 23), ("cincuenta", 50)]:
            self.assertEqual(self.num(s), n, s)
        self.assertIsNone(self.num("hijos"))


class DetectTests(unittest.TestCase):
    def refs(self, text, conf=1.0):
        return [c.ref for c in find_references(mini_bible(), text, conf)]

    def test_user_examples(self):
        self.assertEqual(self.refs("Busquemos Juan tres dieciséis."), ["Juan 3:16"])
        self.assertEqual(self.refs("Vamos al libro de Génesis, capítulo uno, versículo uno."), ["Génesis 1:1"])
        self.assertEqual(self.refs("Primera de Corintios trece cuatro"), ["1 Corintios 13:4"])
        self.assertEqual(self.refs("Salmos veintitrés, versículo uno."), ["Salmos 23:1"])

    def test_ranges_and_alternative_names(self):
        self.assertEqual(self.refs("Juan tres dieciséis al dieciocho"), ["Juan 3:16-18"])
        self.assertEqual(self.refs("primera carta a los corintios capítulo trece versículos cuatro al siete"), ["1 Corintios 13:4-7"])
        self.assertEqual(self.refs("el salmo ciento diecinueve ciento cinco"), ["Salmos 119:105"])
        self.assertEqual(self.refs("juan tres dieciséis y en romanos ocho veintiocho"), ["Juan 3:16", "Romanos 8:28"])

    def test_chapter_verse_words_and_whole_ranges(self):
        b = mini_bible()
        b["Génesis"] = {1: {n: f"v{n}" for n in range(1, 32)}, 4: {n: f"w{n}" for n in range(1, 27)}}
        f = lambda t: [c.ref for c in find_references(b, t)]
        self.assertEqual(f("Génesis capítulo cuatro versículo doce"), ["Génesis 4:12"])
        self.assertEqual(f("génesis cuatro doce"), ["Génesis 4:12"])
        self.assertEqual(f("génesis uno del uno al doce"), ["Génesis 1:1-12"])
        self.assertEqual(f("Génesis capítulo uno del versículo uno al versículo doce"), ["Génesis 1:1-12"])
        self.assertEqual(f("Génesis del uno al doce"), ["Génesis 1:1-12"])
        weak = find_references(b, "Génesis del uno al doce")[0].confidence
        self.assertLess(weak, find_references(b, "génesis uno del uno al doce")[0].confidence)
        self.assertEqual(f("génesis capítulo uno"), [])
        self.assertEqual(find_references(b, "génesis uno del uno al doce")[0].passage.v2, 12)

    def test_does_not_confuse_plain_numbers(self):
        for t in ["tengo tres hijos y veinte años", "juan dijo tres veces", "somos veintitrés personas", "Salmos", "capítulo tres versículo dieciséis"]:
            self.assertEqual(self.refs(t), [], t)

    def test_nonexistent_verse_is_dropped(self):
        self.assertEqual(self.refs("juan tres noventa"), [])

    def test_confidence_scales_with_asr_and_keywords(self):
        hi = find_references(mini_bible(), "vamos al libro de génesis capítulo uno versículo uno", 1.0)[0].confidence
        lo = find_references(mini_bible(), "vamos al libro de génesis capítulo uno versículo uno", 0.3)[0].confidence
        bare = find_references(mini_bible(), "juan tres dieciséis", 1.0)[0].confidence
        self.assertGreater(hi, bare)
        self.assertGreater(hi, lo)

    def test_suggestions_dedup_and_discard(self):
        s, c = Suggestions(), find_references(mini_bible(), "juan tres dieciséis")[0]
        self.assertTrue(s.add(c, now=0))
        self.assertFalse(s.add(c, now=10))          # misma referencia dicha otra vez
        s.discard(0)
        self.assertFalse(s.add(c, now=20))          # descartada: no vuelve enseguida
        self.assertTrue(s.add(c, now=200))


class TranscriptTests(unittest.TestCase):
    def test_dedup_clear_and_srt(self):
        t = Transcript()
        self.assertTrue(t.add_final("hola a todos", 0.0, 1.5))
        self.assertFalse(t.add_final("Hola a todos", 2.0, 3.0))
        self.assertTrue(t.add_final("bienvenidos a la iglesia", 3.0, 5.25))
        t.set_partial("hoy vamos")
        self.assertTrue(t.text().endswith("hoy vamos"))
        self.assertEqual(t.srt().splitlines()[:3], ["1", "00:00:00,000 --> 00:00:01,500", "hola a todos"])
        self.assertIn("00:00:03,000 --> 00:00:05,250", t.srt())
        t.clear()
        self.assertEqual(t.text(), "")

    def test_split_long_phrase_by_word_times(self):
        words = [{"word": f"p{i}", "start": i * 1.0, "end": i * 1.0 + 0.9} for i in range(14)]
        segs = split_words(words, max_s=6.0)
        self.assertGreater(len(segs), 1)
        self.assertEqual(segs[0].start, 0.0)
        self.assertTrue(format_srt(segs).startswith("1\n00:00:00,000"))


class FakeRec:
    def __init__(self):
        self.n = 0

    def SetWords(self, v): pass

    def AcceptWaveform(self, data):
        self.n += 1
        return self.n % 3 == 0

    def PartialResult(self):
        return json.dumps({"partial": "juan tres" if self.n == 1 else "juan tres dieciséis"})

    def Result(self):
        w = [{"word": "juan", "start": 1.0, "end": 1.3, "conf": 0.9}, {"word": "tres", "start": 1.3, "end": 1.6, "conf": 0.9},
             {"word": "dieciséis", "start": 1.6, "end": 2.2, "conf": 0.9}]
        return json.dumps({"text": "juan tres dieciséis", "result": w})


class FakeStream:
    def __init__(self, cb): self.cb = cb
    def __enter__(self):
        for _ in range(6):
            self.cb(b"\x10\x00" * 4000)
        return self
    def __exit__(self, *a): return False


class FakeEngine:
    def __init__(self):
        self.bible, self.shown, self.hidden, self.srt_running = mini_bible(), [], 0, False

    def show_text(self, tool, text): self.shown.append((tool, text))
    def preview_text(self, text): self.previewed = getattr(self, "previewed", []) + [text]
    def hide_text(self, tool): self.hidden += 1
    def subs_running(self): return self.srt_running


def run_session(confirm=True, live=False):
    eng = FakeEngine()
    sp = speech.SpeechEngine(Path("."), recognizer_factory=FakeRec, stream_factory=FakeStream)
    v = VoiceSession(eng)
    v.confirm, v.live_subs = confirm, live
    v.start(sp)
    t = time.time()
    while not sp._audio.empty() and time.time() - t < 5:
        time.sleep(0.02)
    time.sleep(0.1)
    v.stop()
    sp._thread.join(5)
    changed = set()
    for _ in range(5):
        changed |= v.poll(now=time.monotonic())
    return v, eng, changed


class SpeechAndSessionTests(unittest.TestCase):
    def test_gain_and_peak(self):
        self.assertAlmostEqual(speech.gain_for(50), 1.0)
        self.assertGreater(speech.gain_for(90), 1.0)
        data, peak = speech.apply_gain((1000).to_bytes(2, "little", signed=True) * 4, 2.0)
        self.assertEqual(peak, 2000)

    def test_detection_waits_for_confirmation(self):
        v, eng, changed = run_session(confirm=True)
        self.assertIn("suggestions", changed)
        self.assertEqual([c.ref for c in v.suggestions.items], ["Juan 3:16"])
        self.assertEqual(eng.shown, [])                       # nada llega a Program sin confirmar
        self.assertEqual(len(v.transcript.segments), 1)       # el reconocedor repitió la frase y no se duplica
        self.assertTrue(v.confirm_index(0))
        self.assertEqual(eng.shown[-1][0], "bible")
        self.assertIn("Juan 3:16", eng.shown[-1][1])
        self.assertEqual(v.suggestions.items, [])

    def test_discard_and_auto_show_when_confirmation_off(self):
        with patch("core.voice.AUTO_SHOW_MIN", 0.5):
            v, eng, _ = run_session(confirm=False)
        self.assertEqual([t for t, _ in eng.shown], ["bible"])  # solo una vez aunque se repita la frase

    def test_live_subtitles_do_not_override_running_srt(self):
        v, eng, _ = run_session(live=True)
        self.assertTrue(any(t == "subs" for t, _ in eng.shown))
        eng2 = FakeEngine(); eng2.srt_running = True
        v2 = VoiceSession(eng2); v2.live_subs = True
        v2._live("hola", 100.0)
        self.assertEqual(eng2.shown, [])

    def test_tail_lines(self):
        s = tail_lines("uno dos tres cuatro cinco seis siete ocho nueve diez once doce", width=14, lines=2)
        self.assertEqual(len(s.splitlines()), 2)
        self.assertTrue(s.endswith("doce"))

    def test_missing_model_is_reported_not_raised(self):
        sp = speech.SpeechEngine(Path(tempfile.gettempdir()) / "no-existe-modelo")
        sp.start()
        sp._thread.join(5)
        evs = sp.poll()
        self.assertTrue(any(e[0] == "error" and "modelo" in e[1] for e in evs))


class ModelDownloadTests(unittest.TestCase):
    def test_download_extract_and_zip_slip(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            good = d / "good.zip"
            with zipfile.ZipFile(good, "w") as z:
                z.writestr(f"{speech.MODEL_NAME}/am/final.mdl", "x")
            seen = []
            out = speech.download_model(d / "models", seen.append, url=good.as_uri())
            self.assertTrue(speech.model_ready(out))
            self.assertTrue(seen and seen[-1] == 1.0)
            bad = d / "bad.zip"
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("../evil.txt", "x")
            with self.assertRaises(OSError):
                speech.download_model(d / "models2", url=bad.as_uri())
            self.assertFalse((d / "evil.txt").exists())


class ResamplerTests(unittest.TestCase):
    def test_44100_to_16000_keeps_length_and_tone(self):
        import array, math
        r = speech.Resampler(44100)
        sig = [math.sin(2 * math.pi * 440 * n / 44100) for n in range(44100)]
        out = b""
        for i in range(0, 44100, 441):  # en trozos, como llega de libobs
            a = array.array("f", sig[i:i + 441])
            out += r.process(speech.mix_to_mono([a.tobytes(), a.tobytes()]))
        self.assertEqual(len(out) // 2, 16000)
        pk = max(abs(x) for x in array.array("h", out))
        self.assertTrue(30000 < pk <= 32767)

    def test_source_feed_converts_in_worker_thread(self):
        import array
        a = array.array("f", [0.5] * 441).tobytes()
        got = []

        class Stream:
            def __init__(self, cb): self.cb = cb
            def __enter__(self):
                for _ in range(6): self.cb([a, a])
                return self
            def __exit__(self, *e): return False

        class Rec(FakeRec):
            def AcceptWaveform(self, data):
                got.append(len(data))
                return False
            def PartialResult(self): return json.dumps({"partial": ""})

        sp = speech.SpeechEngine(Path("."), recognizer_factory=Rec, stream_factory=Stream)
        sp._resampler = speech.Resampler(44100)
        sp.start()
        t = time.time()
        while len(got) < 1 and time.time() - t < 5:
            time.sleep(0.02)
        sp.stop(); sp._thread.join(5)
        self.assertGreaterEqual(len(got), 1)
        self.assertTrue(all(n > 0 for n in got))


class PhrasesTests(unittest.TestCase):
    def test_each_phrase_is_sent_alone_and_pins_subtitles(self):
        v, eng, _ = run_session(live=True)
        self.assertEqual(len(v.phrases), 1)
        self.assertEqual([r.ref for r in v.phrases[0].refs], ["Juan 3:16"])
        eng.shown.clear()
        self.assertTrue(v.send_phrase(v.phrases[0].uid))
        self.assertEqual(eng.shown, [("subs", "juan tres dieciséis")])
        self.assertTrue(v.pinned)
        v._live("otra cosa", 1e9)                       # los subtítulos automáticos esperan
        self.assertEqual(len(eng.shown), 1)
        v.unpin()
        self.assertEqual(eng.hidden >= 1, True)
        self.assertFalse(v.send_phrase(999))

    def test_preview_does_not_touch_program(self):
        v, eng, _ = run_session()
        self.assertTrue(v.phrase_to_preview(v.phrases[0].uid))
        v.ref_to_preview(v.phrases[0].refs[0])
        self.assertEqual(len(eng.previewed), 2)
        self.assertEqual(eng.shown, [])


class CreditsTests(unittest.TestCase):
    def test_plan_and_offset(self):
        from core import credits
        text = " ".join(f"palabra{i}" for i in range(120)) + "\nGénesis 1:1-12"
        self.assertTrue(credits.wants_credits(text))
        self.assertFalse(credits.wants_credits("Porque de tal manera amó Dios al mundo\nJuan 3:16"))
        p = credits.make_plan(text, win_h=400)
        self.assertEqual(p.lines[0], "Génesis 1:1-12")          # la referencia va primero
        self.assertTrue(p.scrolls)
        self.assertEqual(credits.offset(p, 0), 0)
        self.assertEqual(credits.offset(p, credits.HOLD_S), 0)  # se queda quieto al empezar
        mid = credits.offset(p, credits.HOLD_S + 3)
        self.assertGreater(mid, 0)
        self.assertEqual(credits.offset(p, 1e6), p.distance)    # se detiene en el final
        self.assertLessEqual(credits.offset(p, 1e6), p.text_h - p.win_h)

    def test_short_text_does_not_scroll(self):
        from core import credits
        p = credits.make_plan("Jehová es mi pastor\nSalmos 23:1", win_h=400)
        self.assertFalse(p.scrolls)
        self.assertEqual(credits.offset(p, 100), 0)


class RealBibleShapeTests(unittest.TestCase):
    def test_lookup_after_spoken(self):
        c = find_references(mini_bible(), "juan tres dieciséis al dieciocho")[0]
        self.assertEqual(c.passage.text, lookup(mini_bible(), "Juan 3:16-18").text)


if __name__ == "__main__":
    unittest.main()


class GateTests(unittest.TestCase):
    def test_gate_no_alimenta_a_vosk_en_silencio_y_si_con_voz(self):
        import array
        fed = []

        class Rec(FakeRec):
            def AcceptWaveform(self, data):
                fed.append(len(data))
                return False
            def PartialResult(self): return json.dumps({"partial": ""})
            def FinalResult(self): return json.dumps({"text": ""})

        quiet = array.array("h", [3] * 4000).tobytes()
        loud = array.array("h", [9000] * 4000).tobytes()

        class Stream:
            def __init__(self, cb): self.cb = cb
            def __enter__(self):
                for _ in range(8): self.cb(quiet)   # 4 s de silencio: no debe pasar nada
                self.cb(loud)
                return self
            def __exit__(self, *e): return False

        sp = speech.SpeechEngine(Path("."), recognizer_factory=Rec, stream_factory=Stream, gate=True)
        sp.start()
        t = time.time()
        while not sp._audio.empty() and time.time() - t < 5:
            time.sleep(0.02)
        time.sleep(0.3)
        sp.stop(); sp._thread.join(5)
        self.assertGreaterEqual(len(fed), 1)
        self.assertLessEqual(len(fed), 8)  # pre-roll (a lo más 6 bloques) + el bloque con voz, no los 9 completos
        self.assertEqual(sum(1 for n in fed), len(fed))
