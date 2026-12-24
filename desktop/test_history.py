import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from history import History


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.h = History(self.dir.name)

    def tearDown(self):
        self.h.close()
        self.dir.cleanup()

    def test_add_list_and_audio_roundtrip(self):
        pcm = b"\x01\x00" * 1600
        i = self.h.add(app="文档", duration=1.2, flow="bars", raw="嗯大家好", text="大家好", pcm=pcm, latency_ms=380)
        e = self.h.get(i)
        self.assertEqual(e["text"], "大家好")
        self.assertTrue(e["audio"])
        self.assertEqual(self.h.read_pcm(i), pcm)
        self.assertEqual(self.h.list(day=e["day"])[0]["id"], i)
        self.assertEqual(self.h.list(query="大家")[0]["id"], i)
        self.assertEqual(self.h.list(query="不存在"), [])

    def test_purge_removes_only_old_audio(self):
        now = time.time()
        old = self.h.add(text="旧", pcm=b"\0\0" * 10, ts=now - 25 * 3600)
        new = self.h.add(text="新", pcm=b"\0\0" * 10, ts=now - 3600)
        self.assertEqual(self.h.purge_audio(now), 1)
        self.assertFalse(self.h.get(old)["audio"])
        self.assertEqual(self.h.get(old)["text"], "旧")
        self.assertTrue(self.h.get(new)["audio"])
        self.assertFalse((Path(self.dir.name) / "History" / "audio" / f"{old}.wav").exists())

    def test_last_update_delete(self):
        self.h.add(text="一", status="done")
        i = self.h.add(text="二", status="copied")
        self.h.add(text="作废", status="cancel")
        self.assertEqual(self.h.last()["id"], i)
        self.h.update_text(i, "二改", "clean")
        self.assertEqual(self.h.get(i)["flow"], "clean")
        self.h.delete(i)
        self.assertIsNone(self.h.get(i))

    def test_days_and_stats_streak(self):
        today = date.today()
        for back in (0, 1, 2, 4):
            ts = datetime.combine(today - timedelta(days=back), datetime.min.time()).timestamp() + 3600
            self.h.add(text="你好 世界", ts=ts, duration=3, latency_ms=400)
        self.h.add(text="作废的不算", status="cancel")
        s = self.h.stats(today)
        self.assertEqual(s["chars"], 4)
        self.assertEqual(s["count"], 1)
        self.assertEqual(s["streak"], 3)
        self.assertEqual(s["latency_ms"], 400)
        self.assertIn(today.day, self.h.days(today.year, today.month))


class RecordingTests(unittest.TestCase):
    PCM = b"\x10\x00" * 16000

    def test_streamed_recording(self):
        with tempfile.TemporaryDirectory() as d:
            h = History(d)
            rec = h.begin(app="记事本", flow="clean")
            rec.write(self.PCM)
            rec.checkpoint("说到一半")
            self.assertEqual(h.list(), [])  # not shown until finished
            rec.finish(raw="原话", text="改好", status="done", flow="clean", latency_ms=5)
            e = h.get(rec.id)
            self.assertEqual((e["raw"], e["text"], e["status"], e["duration"]), ("原话", "改好", "done", 1.0))
            self.assertEqual(h.read_pcm(rec.id), self.PCM)
            other = h.begin()
            other.discard()
            self.assertIsNone(h.get(other.id))
            self.assertFalse(other.path.exists())
            h.close()

    def test_crash_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            h = History(d)
            rec, empty = h.begin(app="Word"), h.begin()
            rec.write(self.PCM * 3)
            rec.checkpoint("前两句")
            rec.file.flush()
            # The process dies here: no finish(), WAV header still says 0 bytes.
            rec.file.close(); empty.file.close()
            h.close()
            again = History(d)
            self.assertEqual(again.recovered, [rec.id])
            e = again.get(rec.id)
            self.assertEqual((e["status"], e["text"], e["duration"]), ("recovered", "前两句", 3.0))
            self.assertEqual(again.read_pcm(rec.id), self.PCM * 3)
            self.assertIsNone(again.get(empty.id))
            again.recovered_text(rec.id, "全部内容")
            self.assertEqual(again.get(rec.id)["text"], "全部内容")
            again.close()

    def test_a_file_in_use_does_not_stop_the_program(self):
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            h = History(d)
            rec = h.begin()
            rec.file.close()
            h.close()
            with patch.object(Path, "unlink", side_effect=PermissionError):
                h = History(d)
                self.assertIsNone(h.get(rec.id))
                h.purge_audio(now=time.time() + 1e6)
            h.purge_audio(now=time.time() + 1e6)  # free again: the orphan goes
            self.assertFalse(rec.path.exists())
            h.close()


class ExportTests(unittest.TestCase):
    def test_markdown_and_docx(self):
        import zipfile
        from pathlib import Path
        from xml.dom import minidom
        import exporter
        base = dict(raw="", status="done")
        entries = [dict(base, ts=2, time="10:02", app="A & <B>", text="第一行\n第二行\x07"),
                   dict(base, ts=1, time="10:01", app="", text="先说的"),
                   dict(base, ts=3, time="10:03", app="", text="不要", status="cancel")]
        with tempfile.TemporaryDirectory() as d:
            md = exporter.export(Path(d), "2026-12-24", entries, "md").read_text(encoding="utf-8")
            self.assertLess(md.index("先说的"), md.index("第一行  \n第二行"))
            self.assertNotIn("不要", md)
            first = exporter.export(Path(d), "2026-12-24", entries, "docx")
            second = exporter.export(Path(d), "2026-12-24", entries, "docx")
            self.assertNotEqual(first, second)
            with zipfile.ZipFile(first) as z:
                for name in z.namelist():
                    minidom.parseString(z.read(name))
                self.assertIn("A &amp; &lt;B&gt;", z.read("word/document.xml").decode())
            with self.assertRaises(ValueError):
                exporter.export(Path(d), "x", [], "md")


if __name__ == "__main__":
    unittest.main()
