"""The link record, the exported log and the recording bars."""
import struct
import tempfile
import unittest
from pathlib import Path

import link_trace
import services
from meter import Meter
import test_studio_extra


def trace(*events, now=60_000):
    return b"KLT\x01" + struct.pack("<II", now, 300) + b"".join(struct.pack("<IBBH", *e) for e in events)


DROP = trace((25_076, 7, 1, 0), (58_779, 9, 6, 3100), (58_779, 8, 2, 0), (58_779, 3, 0, 531))


class LinkTraceTest(unittest.TestCase):
    def test_events_become_sentences(self):
        text = link_trace.render(DROP)
        self.assertIn("蓝牙断开：电脑主动断开，代码 531", text)
        self.assertIn("缓冲区最少剩 6 格", text)
        self.assertIn("1.2 秒前", text)
        self.assertIn("共 300 条", text)

    def test_every_event_and_future_ones_can_be_shown(self):
        for event in range(1, 20):
            self.assertTrue(link_trace.sentence(event, 1, 1))

    def test_damaged_record_is_refused(self):
        for bad in (b"", b"KLT\x02" + bytes(8), DROP[:-1]):
            with self.assertRaises(ValueError):
                link_trace.parse(bad)


class ExportTest(unittest.TestCase):
    make = test_studio_extra.Extra.make
    tearDown = test_studio_extra.Extra.tearDown
    ready = test_studio_extra.Extra.ready

    def export(self, usb, reply):
        s = self.ready()
        s.closed.set()
        self.deps.usb_keyboards = lambda: [{"path": b"usb"}] if usb else []

        def read(path):
            if isinstance(reply, Exception):
                raise reply
            return reply
        self.deps.link_trace = read
        with tempfile.TemporaryDirectory() as folder:
            self.deps.docs = Path(folder)
            out = s.export_log()
            self.assertFalse(s.kb["busy"])
            return out, (Path(folder) / "BabeaT" / out["name"]).read_text(encoding="utf-8")

    def test_holds_the_keyboards_record(self):
        out, text = self.export(True, DROP)
        self.assertTrue(out["keyboard"])
        self.assertIn("电脑主动断开", text)
        self.assertIn("== Studio ==", text)

    def test_says_why_the_keyboard_is_missing(self):
        for usb, reply, why in ((False, b"", "USB 线"), (True, TimeoutError(), "0.4.55"), (True, OSError("x"), "没有读出来")):
            out, text = self.export(usb, reply)
            self.assertFalse(out["keyboard"])
            self.assertIn(why, text)


def run(peaks, meter=None, at=0.0):
    """100 ms peaks, drawn 30 times a second -> tallest bar per picture."""
    m, out, tick = meter or Meter(), [], 0
    for i, peak in enumerate(peaks):
        m.feed(peak, at + i * 0.1)
        while tick / 30 < (i + 1) * 0.1:
            out.append(max(m.step(at + tick / 30)))
            tick += 1
    return out


class MeterTest(unittest.TestCase):
    def test_quiet_microphone_still_moves_the_bars(self):
        self.assertGreater(max(run([0.03] * 10)), 0.6)
        self.assertGreater(max(run([0.015] * 10)), 0.3)

    def test_room_noise_stays_flat(self):
        self.assertLess(max(run([0.004] * 20)), 0.01)

    def test_loud_microphone_is_not_stuck_at_the_top(self):
        talk = run([0.5, 0.1, 0.4, 0.06, 0.5, 0.1] * 5)[60:]
        self.assertGreater(max(talk) - min(talk), 0.15)

    def test_falls_when_the_sound_stops_coming(self):
        m = Meter()
        run([0.1] * 10, m)
        for i in range(60):
            bars = m.step(1.0 + i / 30)
        self.assertLess(max(bars), 0.02)
        self.assertEqual(len(bars), 18)

    def test_a_burst_counts_its_loudest_part(self):
        m = Meter()
        for peak in (0.2, 0.001):
            m.feed(peak, 0)
        self.assertGreater(max(m.step(0.0)), 0.2)


if __name__ == "__main__":
    unittest.main()
