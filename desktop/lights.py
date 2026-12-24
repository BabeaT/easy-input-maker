"""Keyboard status lights. Commands expire on the keyboard, so a crash of this
program can never leave a light on for long."""
import queue
import struct
import threading
import zlib

IDLE, RUNNING, WAITING, DONE, FAILED = range(5)
FLAG_RECORDING = 1  # red on firmware that knows it, blue on older firmware
SOURCE = zlib.crc32(b"BabeaT Studio")
# name: (state, flags, seconds on the keyboard, refresh while active)
LOOKS = {"rec": (RUNNING, FLAG_RECORDING, 30, True), "pause": (WAITING, 0, 30, True), "busy": (WAITING, 0, 30, True),
         "done": (DONE, 0, 1.5, False), "warn": (WAITING, 0, 2.5, False), "error": (FAILED, 0, 4, False),
         "off": (IDLE, 0, 0, False)}
REFRESH_S = 15


def packet(look, sequence):
    """16-byte payload of HID feature report 0x12 / the BLE status write."""
    state, flags, seconds, _ = LOOKS[look]
    return struct.pack("<BBBBIII", 1, state, flags, 0, sequence & 0xffffffff, int(seconds * 1000), SOURCE)


class Lights:
    """Sends looks on its own thread; the newest one wins."""

    def __init__(self, send, enabled=lambda: True):
        self.send = send
        self.enabled = enabled
        self.q = queue.Queue()
        self.sequence = 0
        self.thread = None

    def show(self, look):
        if look not in LOOKS or not self.enabled():
            return
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="studio-lights", daemon=True)
            self.thread.start()
        self.q.put(look)

    def close(self):
        if self.thread:
            self.q.put("off")
            self.q.put(None)
            self.thread.join(1.5)

    def _run(self):
        look = None
        while True:
            hold = look is not None and LOOKS[look][3]
            try:
                item = self.q.get(timeout=REFRESH_S if hold else None)
                if item is None:
                    return
                look = item
                while not self.q.empty() and self.q.queue[0] is not None:
                    look = self.q.get_nowait()
            except queue.Empty:
                pass
            self.sequence += 1
            try:
                self.send(packet(look, self.sequence))
            except Exception:
                pass  # lights are decoration; never disturb a dictation
