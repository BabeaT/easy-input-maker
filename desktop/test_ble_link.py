"""The persistent Bluetooth link against a simulated keyboard."""
import asyncio
import struct
import threading
import time
import unittest
from queue import Queue
from unittest.mock import patch

import ble_link
import wireless as w


class Keyboard:
    """Speaks the firmware's voice protocol. Each instance is one connection."""

    def __init__(self, preroll=True, die_after=None, mute_after=None, slow_beats=False, refuse=False):
        self.preroll, self.die_after, self.mute_after = preroll, die_after, mute_after
        self.slow_beats, self.refuse = slow_beats, refuse
        self.is_connected = True
        self.log, self.lights = [], []
        self.token, self.seq, self.sent, self.task = None, 0, 0, None
        self.services = self

    def get_service(self, uuid): return self if uuid in (w.SERVICE, ble_link.CONFIG) else None
    def get_characteristic(self, uuid): return uuid

    async def start_notify(self, uuid, cb):
        self.cb = cb

    async def stop_notify(self, uuid): pass

    async def disconnect(self):
        self.is_connected = False
        if self.task:
            self.task.cancel()

    async def read_gatt_char(self, uuid):
        return b'{"battery_percent":71}'

    async def write_gatt_char(self, uuid, data, response):
        if uuid == ble_link.AGENT_STATUS:
            self.lights.append(bytes(data))
            return
        code, token = struct.unpack("<BI", data)
        self.log.append(code)
        if code == 3 and not self.preroll or code in (1, 3) and self.refuse:
            raise RuntimeError("ATT 0x0E")
        if code in (1, 3):
            self.token, self.seq = token, 0
            for _ in range(50 if code == 3 else 0):
                self.packet()
            self.task = asyncio.ensure_future(self.talk())
        elif code == 2 and self.slow_beats:
            await asyncio.sleep(9)
        elif code == 0 and self.task:
            self.task.cancel()

    def packet(self):
        self.cb(None, struct.pack("<IHhB", self.token, self.seq, 0, 0) + bytes(80))
        self.seq += 1
        self.sent += 1

    async def talk(self):
        while self.is_connected:
            if self.die_after and self.sent >= self.die_after:
                self.is_connected = False
                return
            if not (self.mute_after and self.sent >= self.mute_after):
                self.packet()
            else:
                self.mute_after = None
                return
            await asyncio.sleep(0.004)


class LinkTests(unittest.TestCase):
    def setUp(self):
        for name, value in dict(BEAT_S=.05, SILENT_S=.2, WRITE_S=.15, WAIT_LINK_S=.8, RESUME_S=1,
                                RETRY_S=(.05,)).items():
            p = patch.object(ble_link, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.keyboards, self.states = [], []

    def link(self, *boards):
        queue = list(boards)

        async def connect():
            if not queue:
                raise w.AudioError("键盘不在")
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            self.keyboards.append(item)
            return item
        link = ble_link.Link(self.states.append, connect)
        self.addCleanup(link.close)
        return link

    def until(self, check, seconds=3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return
            time.sleep(.01)
        self.fail("timed out")

    def test_link_is_reused_between_recordings(self):
        board = Keyboard()
        link = self.link(board)
        link.set_keep(True)
        self.until(lambda: link.ready)
        for _ in range(3):
            fifo = Queue()
            with link.stream(fifo) as errors:
                self.until(lambda: fifo.qsize() > 5)
            self.assertEqual(errors, [])
        self.assertEqual([c for c in board.log if c != 2], [1, 0] * 3)
        self.assertEqual(len(self.keyboards), 1)
        self.assertEqual(self.states, ["connecting", "ready"])

    def test_preroll_is_requested_once_and_falls_back(self):
        board = Keyboard()
        fifo = Queue()
        with self.link(board).stream(fifo, preroll=True):
            self.until(lambda: fifo.qsize() >= 50)
        self.assertEqual(board.log[0], 3)
        old = Keyboard(preroll=False)
        fifo = Queue()
        with self.link(old).stream(fifo, preroll=True) as errors:
            self.until(lambda: fifo.qsize() > 5)
        self.assertEqual(old.log[:2], [3, 1])
        self.assertEqual(errors, [])

    def test_lost_connection_resumes_on_a_new_one(self):
        first, second = Keyboard(die_after=30), Keyboard()
        link = self.link(first, second)
        fifo = Queue()
        with link.stream(fifo, preroll=True) as errors:
            self.until(lambda: second.sent > 20)
        self.assertEqual(errors, [])
        self.assertGreaterEqual(fifo.qsize(), 50)
        self.assertEqual(second.log[0], 1)  # pre-roll is never replayed

    def test_silent_stream_restarts_on_the_same_link(self):
        board = Keyboard(mute_after=20)
        link = self.link(board)
        fifo = Queue()
        with link.stream(fifo) as errors:
            self.until(lambda: fifo.qsize() > 40)
        self.assertEqual(errors, [])
        self.assertEqual([c for c in board.log if c != 2], [1, 0, 1, 0])

    def test_slow_heartbeats_do_not_stop_live_audio(self):
        board = Keyboard(slow_beats=True)
        link = self.link(board)
        fifo = Queue()
        with link.stream(fifo) as errors:
            time.sleep(.6)
            self.assertEqual(errors, [])
            self.assertGreater(board.log.count(2), 1)
        self.assertEqual(board.log.count(1), 1)

    def test_missing_keyboard_reports_an_error(self):
        link = self.link()
        with link.stream(Queue()) as errors:
            self.until(lambda: errors)
        self.assertIn("键盘不在", str(errors[0]))

    def test_broken_forever_reports_an_error(self):
        link = self.link(Keyboard(die_after=10))
        with link.stream(Queue()) as errors:
            self.until(lambda: errors)
        self.assertIn("中断", str(errors[0]))

    def test_light_and_battery(self):
        board = Keyboard()
        link = self.link(board)
        link.set_keep(True)
        self.until(lambda: link.ready)
        self.assertEqual(link.read_status(), {"battery_percent": 71})
        link.show_light(b"a")
        self.until(lambda: board.lights == [b"a"])
        fifo = Queue()
        with link.stream(fifo):
            link.show_light(b"b")
            self.until(lambda: board.lights == [b"a", b"b"])
            self.assertIsNone(link.read_status())
        self.assertEqual(link.read_status(), {"battery_percent": 71})  # and again after a recording

    def test_second_user_is_refused(self):
        link = self.link(Keyboard())
        with link.stream(Queue()):
            with self.assertRaises(w.AudioError):
                with link.stream(Queue()):
                    pass


if __name__ == "__main__":
    unittest.main()
