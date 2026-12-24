import base64
import subprocess
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path

import numpy as np

import sound_kit as kit

PROBE = Path(__file__).parent / ".venv/sound_probe.exe"


def tone(seconds, hz=440, level=9000):
    t = np.arange(int(kit.RATE * seconds)) / kit.RATE
    return (np.sin(2 * np.pi * hz * t) * level).astype("<i2")


class Keyboard:
    """hidapi-shaped access to sound_probe, the firmware's code in a process."""

    def __init__(self, folder, *options):
        self.report = Path(folder) / "report.txt"
        self.process = subprocess.Popen([str(PROBE), str(Path(folder) / "flash.bin"), str(self.report), *options],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.replies, self.ready = [], threading.Condition()
        self.sent, self.unplug_after = 0, None
        self.reader = threading.Thread(target=self.pump, daemon=True)
        self.reader.start()

    def pump(self):
        while len(report := self.process.stdout.read(64)) == 64:
            with self.ready:
                self.replies.append(report)
                self.ready.notify()

    def send_feature_report(self, data):
        self.sent += 1
        if self.unplug_after and self.sent > self.unplug_after:
            raise OSError("unplugged")
        self.process.stdin.write(data)
        self.process.stdin.flush()
        return len(data)

    def read(self, size, timeout):
        with self.ready:
            if not self.replies:
                self.ready.wait(timeout / 1000)
            return self.replies.pop(0) if self.replies else b""

    def close(self):
        """Power cycle; returns {"boot": (bytes, samples), index: (bytes, crc)}."""
        self.process.stdin.close()
        code = self.process.wait(30)
        self.reader.join()
        self.process.stdout.close()
        if code:
            raise AssertionError(f"probe failed: {code}")
        found = {}
        for line in self.report.read_text().splitlines():
            name, *rest = line.split()
            if name == "boot":
                found["boot"] = (int(rest[0]), int(rest[1]))
                found["blank"] = rest[2] == "blank=1"
            else:
                assert name == "cue", line
                found[int(rest[0])] = (int(rest[1]), int(rest[2]))
        return found


class CodecTest(unittest.TestCase):
    def test_round_trip_keeps_length_and_sound(self):
        for n in (1, 2, 479, 480, 481, 5000):
            samples = tone(1)[:n]
            back = kit.decode(kit.encode(samples))
            self.assertEqual(len(back), n)
        source = tone(0.5)
        error = kit.decode(kit.encode(source)).astype(float) - source
        self.assertLess(np.sqrt(np.mean(error[480:] ** 2)), 200)

    def test_loud_input_does_not_overflow(self):
        square = np.where(np.arange(4800) % 100 < 50, 32767, -32768).astype("<i2")
        self.assertEqual(len(kit.decode(kit.encode(square))), 4800)

    def test_damaged_files_are_rejected(self):
        data = kit.encode(tone(0.05))
        for bad in (b"", data[:10], data[:-1], data + b"\0", b"X" + data[1:]):
            with self.assertRaises(ValueError):
                kit.decode(bad)

    def test_factory_sound_ships_with_the_project(self):
        self.assertEqual(len(kit.decode(kit.factory_sound())), 82755)


class KitTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kit = kit.Kit(self.temp.name)

    def put(self, slot, samples, name="拍手.mp3"):
        self.kit.put(slot, name, base64.b64encode(samples.tobytes()).decode())

    def test_choices_survive_a_restart(self):
        self.put("key3", tone(0.2))
        self.put("boot", tone(1))
        again = kit.Kit(self.temp.name)
        self.assertEqual(again.slots["key3"], {"name": "拍手.mp3", "ms": 200})
        self.assertEqual(again.boot, "file")
        again.clear("boot")
        self.assertIsNone(kit.Kit(self.temp.name).sound("boot"))

    def test_defaults_to_the_factory_sound(self):
        self.assertEqual(self.kit.sounds(), {"boot": kit.factory_sound()})
        self.assertTrue(self.kit.state()["pending"])

    def test_limits(self):
        for slot, samples in (("key1", tone(2.01)), ("boot", tone(8.01)), ("key1", tone(1)[:10]),
                              ("key1", np.zeros(4800, "<i2")), ("nope", tone(1))):
            with self.assertRaises(kit.SoundError):
                self.put(slot, samples)
        with self.assertRaises(kit.SoundError):
            self.kit.put("key1", "x", "***")
        with self.assertRaises(kit.SoundError):
            self.kit.set_boot("file")
        self.assertEqual(self.kit.slots, {})

    def test_set_that_does_not_fit_says_so(self):
        for i, slot in enumerate(kit.SLOTS[1:]):
            self.put(slot, tone(2, 200 + 10 * i))
        self.assertIsNotNone(self.kit.state()["problem"])

    def test_broken_file_does_not_stop_the_app(self):
        (Path(self.temp.name) / "kit.json").write_text("[]")
        self.assertEqual(kit.Kit(self.temp.name).slots, {})


@unittest.skipUnless(PROBE.exists(), "build sound_probe first")
class FirmwareTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Path(self.temp.name) / "unfinished.plan"

    def write(self, sounds, *options, unplug_after=None, resend=0.02):
        board = Keyboard(self.temp.name, *options)
        board.unplug_after = unplug_after
        try:
            kit.Transfer(board, resend=resend).write(*kit.bundle(sounds), journal=self.journal)
        finally:
            self.found = board.close()
        return self.found

    def check(self, found, sounds):
        boot = sounds.get("boot", b"")
        self.assertEqual(found["boot"][0], len(boot))
        for i, slot in enumerate(kit.SLOTS[1:]):
            data = sounds.get(slot, b"")
            self.assertEqual(found[i], (len(data), zlib.crc32(data)), slot)

    def sounds(self, seed=0):
        return {"boot": kit.encode(tone(0.6, 300 + seed)), "key1": kit.encode(tone(0.1, 500 + seed)),
                "key8": kit.encode(tone(0.05, 700)), "left": kit.encode(tone(0.05, 700)),
                "press": kit.encode(tone(0.0101, 900))}

    def test_keyboard_plays_what_was_written(self):
        sounds = self.sounds()
        found = self.write(sounds)
        self.check(found, sounds)
        for index, slot in ((0, "key1"), (7, "key8"), (8, "left"), (10, "press")):
            pcm = np.fromfile(f"{self.temp.name}/report.txt.{index}.pcm", "<i2")
            np.testing.assert_array_equal(pcm, kit.decode(sounds[slot]))
        self.assertFalse(self.journal.exists())

    def test_rewriting_replaces_the_whole_set(self):
        self.write(self.sounds())
        second = {"boot": kit.factory_sound(), "right": kit.encode(tone(0.3))}
        self.check(self.write(second), second)
        self.check(self.write(second), second)  # already there

    def test_silent_set_turns_the_boot_sound_off(self):
        self.write(self.sounds())
        found = self.write({})
        self.check(found, {})
        self.assertFalse(found["blank"])  # blank would play the factory sound

    def test_lost_traffic_is_repeated(self):
        for seed, option in enumerate(("drop=7", "lose=7", "lose=1000003", "pause=40")):
            with self.subTest(option):
                sounds = self.sounds(seed)
                self.check(self.write(sounds, option), sounds)

    def test_unplugged_keeps_the_old_set_and_allows_another(self):
        first, second, third = self.sounds(1), self.sounds(2), self.sounds(3)
        self.write(first)
        for frames in (10, 25, 150):
            with self.subTest(frames=frames):
                with self.assertRaises(OSError):
                    self.write(second, unplug_after=frames)
                self.check(self.found, first)
                self.check(self.write(first), first)
        self.check(self.write(third), third)

    def test_interrupted_write_resumes(self):
        sounds = self.sounds()
        with self.assertRaises(OSError):
            self.write(sounds, unplug_after=400)
        self.check(self.write(sounds), sounds)

    def test_cancel_frees_the_space(self):
        first, second = self.sounds(1), self.sounds(2)
        self.write(first)
        board = Keyboard(self.temp.name)
        steps = []
        transfer = kit.Transfer(board, cancelled=lambda: len(steps) > 50)
        with self.assertRaisesRegex(kit.SoundError, "取消"):
            transfer.write(*kit.bundle(second), progress=lambda *a: steps.append(a), journal=self.journal)
        self.assertFalse(self.journal.exists())
        self.check(board.close(), first)
        third = self.sounds(3)
        self.check(self.write(third), third)

    def test_cancel_while_a_key_is_held(self):
        board = Keyboard(self.temp.name, "pause=150")
        waiting = []
        transfer = kit.Transfer(board, resend=0.02)
        parse = transfer.parse

        def spy(*args):
            reply = parse(*args)
            if reply and reply[0] == kit.PAUSED:
                waiting.append(1)
            return reply
        transfer.parse = spy
        transfer.cancelled = lambda: bool(waiting)
        with self.assertRaisesRegex(kit.SoundError, "取消"):
            transfer.write(*kit.bundle(self.sounds(2)), journal=self.journal)
        self.assertFalse(self.journal.exists())
        board.close()

    def test_foreign_unfinished_update_is_explained(self):
        with self.assertRaises(OSError):
            self.write(self.sounds(1), unplug_after=150)
        self.journal.unlink()
        board = Keyboard(self.temp.name)
        transfer = kit.Transfer(board)
        patient = transfer.patiently
        transfer.patiently = lambda call, seconds=15, **kw: patient(call, 0.2, **kw)
        with self.assertRaisesRegex(kit.SoundError, "没写完"):
            transfer.write(*kit.bundle(self.sounds(2)))
        board.close()

    def test_silent_keyboard_gives_up(self):
        class Mute:
            def send_feature_report(self, data): return 64
            def read(self, size, timeout): time.sleep(0.005); return b""
        with self.assertRaises(TimeoutError):
            kit.Transfer(Mute(), patience=0.2, resend=0.02).write(*kit.bundle({}))


if __name__ == "__main__":
    unittest.main()
