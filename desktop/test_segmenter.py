import threading
import time
import unittest

import numpy as np

import segmenter as sg
import terms

RATE = 16000
rng = np.random.default_rng(3)


def voice(seconds, level=0.1):
    t = np.arange(int(seconds * RATE)) / RATE
    return (level * np.sin(2 * np.pi * 180 * t) * (0.7 + 0.3 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def room(seconds, level=0.004):
    return (rng.normal(0, level, int(seconds * RATE))).astype(np.float32)


def chunks(audio, step=1600):
    return [audio[i:i + step] for i in range(0, len(audio), step)]


class SegmenterTests(unittest.TestCase):
    def cut(self, audio):
        seg, out = sg.Segmenter(), []
        for c in chunks(audio):
            out += seg.feed(c)
        rest = seg.flush()
        return out + ([rest] if rest is not None else [])

    def test_cuts_in_pauses_and_keeps_every_sample(self):
        audio = np.concatenate([room(.5), voice(7), room(1), voice(8), room(.9), voice(3)])
        parts = self.cut(audio)
        self.assertEqual(len(parts), 3)
        np.testing.assert_array_equal(np.concatenate(parts), audio)
        for end, lo, hi in ((len(parts[0]), 7.5, 8.5), (len(parts[0]) + len(parts[1]), 16.5, 17.4)):
            self.assertTrue(lo * RATE < end < hi * RATE)

    def test_noisy_room_still_finds_pauses(self):
        audio = np.concatenate([voice(8) + room(8, .012), room(1, .012), voice(5) + room(5, .012)])
        self.assertEqual(len(self.cut(audio)), 2)

    def test_short_sentences_are_not_chopped(self):
        audio = np.concatenate([voice(2), room(.8), voice(2), room(.3)])
        self.assertEqual(len(self.cut(audio)), 1)

    def test_nonstop_speech_is_cut_at_the_quietest_moment(self):
        audio = np.concatenate([voice(24), voice(.12, .01), voice(16)])
        parts = self.cut(audio)
        self.assertTrue(all(len(p) <= sg.MAX_S * RATE + 1600 for p in parts))
        self.assertAlmostEqual(len(parts[0]) / RATE, 24.06, delta=.1)
        np.testing.assert_array_equal(np.concatenate(parts), audio)

    def test_join(self):
        self.assertEqual(sg.join_pieces([("今天聊键盘。", 0), ("先说结论。", .7), ("它很快。", 1.4)]),
                         "今天聊键盘，先说结论。它很快。")
        self.assertEqual(sg.join_pieces([("Hello there.", 0), ("", 2), ("OK", 2)]), "Hello there. OK")

    def test_pieces_are_recognized_while_talking(self):
        seen, saved = [], []

        class Engine:
            live = None

            def sentence(self, a):
                seen.append((threading.current_thread().name, len(a)))
                return f"第{len(seen)}句。"
        audio = np.concatenate([voice(7), room(1.2), voice(7), room(1.2), voice(2)])

        def slowly():
            for c in chunks(audio):
                time.sleep(.001)
                yield c
        out = sg.transcribe(Engine(), slowly(), lambda _t: None, saved.append)
        self.assertEqual(out, "第1句。第2句。第3句。")
        self.assertEqual(saved[:2], ["第1句。", "第1句。第2句。"])
        self.assertTrue(seen[0][0].startswith("studio-asr"))

    def test_failed_piece_falls_back_to_preview(self):
        class Engine:
            live = None

            def create_stream(self): return object()
            def preview(self, s, c): return "预览"
            def sentence(self, a): raise RuntimeError("x")
        e = Engine()
        e.live = e
        self.assertEqual(sg.transcribe(e, chunks(voice(2)), lambda _t: None), "预览")
        e.live = None
        with self.assertRaises(RuntimeError):
            sg.transcribe(e, chunks(voice(2)), lambda _t: None)


class TermTests(unittest.TestCase):
    def test_latin(self):
        t = ["DeepSeek", "Codex", "F13", "VB-CABLE"]
        self.assertEqual(terms.apply("用deep seek和 codex 改f 13，装 vb cable", t), "用DeepSeek和 Codex 改F13，装 VB-CABLE")
        self.assertEqual(terms.apply("codexes deepseeker", t), "codexes deepseeker")

    @unittest.skipIf(terms.lazy_pinyin is None, "pypinyin missing")
    def test_chinese_homophones(self):
        self.assertEqual(terms.apply("我跟张珊说了", ["张姗"]), "我跟张姗说了")
        self.assertEqual(terms.apply("我跟张姗说了", ["张姗"]), "我跟张姗说了")
        self.assertEqual(terms.apply("今天天气不错", ["张姗"]), "今天天气不错")

    def test_parse_and_note(self):
        self.assertEqual(terms.parse(" A \n\nB\nA"), ["A", "B"])
        self.assertEqual(terms.prompt_note([]), "")
        self.assertIn("A、B", terms.prompt_note(["A", "B"]))


if __name__ == "__main__":
    unittest.main()
