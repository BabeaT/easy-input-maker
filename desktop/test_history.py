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


if __name__ == "__main__":
    unittest.main()
