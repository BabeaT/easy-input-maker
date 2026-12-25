"""娱乐模式: the store, and the keyboard's temporary key map."""
import base64
import json
import tempfile
import unittest
import wave
from pathlib import Path

import beats
import padmap
import services
from test_services import FakeDeps, Recorder

MINE = b'{"mine":1}'


def pcm(samples):
    return base64.b64encode(b"\1\0" * samples).decode()


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = beats.Store(self.dir.name)

    def again(self):
        return beats.Store(self.dir.name)

    def test_setup_survives(self):
        self.assertIsNone(self.store.state()["setup"])
        self.store.save({"kit": "street", "名": "字"})
        self.assertEqual(self.again().state()["setup"], {"kit": "street", "名": "字"})
        for bad in ({"x": "y" * 200_000}, [1]):
            with self.assertRaises(beats.BeatsError):
                self.store.save(bad)
        (Path(self.dir.name) / "setup.json").write_text("{broken")
        self.assertIsNone(self.again().state()["setup"])

    def test_samples(self):
        key = self.store.add("踢鼓", pcm(4800))
        self.assertEqual(self.again().samples, {key: {"name": "踢鼓", "ms": 100}})
        self.assertEqual(self.again().read(key), pcm(4800))
        self.store.remove(key)
        self.assertEqual(self.again().samples, {})
        self.assertFalse(list(Path(self.dir.name).glob("*.pcm")))
        for bad in ("***", "", pcm(10), pcm(48000 * 30 + 1), base64.b64encode(b"1" * 4801).decode()):
            with self.assertRaises(beats.BeatsError):
                self.store.add("x", bad)
        for bad in (key, "../setup", ""):
            with self.assertRaises(beats.BeatsError):
                self.store.read(bad)

    def test_limit(self):
        for _ in range(beats.MAX_SAMPLES):
            self.store.add("x", pcm(480))
        with self.assertRaises(beats.BeatsError):
            self.store.add("x", pcm(480))

    def test_key_codes_match_the_map(self):
        sent = [v["hotkey"] for v in beats.PADS.values()] + [beats.KNOB[k]["hotkey"] for k in ("left", "right", "press")]
        self.assertEqual([padmap.TRIGGER_KEYS[k] for k in sent], list(beats.KEYS))
        self.assertEqual(len(set(sent)), 11)

    def test_hitting_a_pad_never_opens_the_microphone(self):
        for key in [*beats.PADS.values(), beats.KNOB["press"]]:
            self.assertNotIn(key["hotkey"], ("F13", "F14", "F15"))  # is_voice_trigger in keymap.cpp


class SongTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name)
        self.file = self.home / "一首歌.mp3"
        self.file.write_bytes(bytes(range(256)) * 20000)  # two pieces
        self.songs = beats.Songs(self.home / "Beats")

    def test_added_once_and_kept(self):
        (self.home / "x.txt").write_text("no")
        fine, bad = self.songs.add([self.file, self.file, self.home / "x.txt", self.home / "gone.mp3"])
        self.assertEqual((len(set(fine)), bad), (1, 2))
        self.songs.learn(fine[0], dict(bpm=124, first=.5, sure=.8, ms=1000, cues=[0, 1, 2, 3, 4], path="/etc/passwd"))
        song = beats.Songs(self.home / "Beats").list()[0]
        self.assertEqual((song["name"], song["bpm"], song["cues"], song["here"]), ("一首歌", 124, [0, 1, 2, 3], True))
        self.assertEqual(self.songs.items[fine[0]]["path"], str(self.file))

    def test_read_in_pieces(self):
        key = self.songs.add([self.file])[0][0]
        parts = [self.songs.read(key, k) for k in (0, 1)]
        self.assertEqual([p["last"] for p in parts], [False, True])
        self.assertEqual(b"".join(base64.b64decode(p["data"]) for p in parts), self.file.read_bytes())

    def test_removing_keeps_the_file(self):
        key = self.songs.add([self.file])[0][0]
        self.songs.remove(key)
        self.assertTrue(self.file.exists())
        self.assertEqual(self.songs.list(), [])
        with self.assertRaises(beats.BeatsError):
            self.songs.read(key, 0)

    def test_a_moved_file_says_so(self):
        key = self.songs.add([self.file])[0][0]
        self.file.unlink()
        self.assertFalse(self.songs.list()[0]["here"])
        with self.assertRaisesRegex(beats.BeatsError, "移走"):
            self.songs.read(key, 0)

    def test_bad_facts_are_refused(self):
        key = self.songs.add([self.file])[0][0]
        self.songs.learn(key, dict(bpm=9999))
        self.assertEqual(self.songs.list()[0]["bpm"], 300)
        for bad in (dict(bpm="x"), dict(cues=[[]])):
            with self.assertRaises((ValueError, TypeError)):
                self.songs.learn(key, bad)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = beats.Sessions(self.dir.name)

    def test_saved_read_and_removed(self):
        key, one = self.store.start(), base64.b64encode(b"\1\0\2\0" * 1000000).decode()
        self.store.put(key, 2, one)
        self.assertEqual(self.store.list(), [])  # not before it is complete
        self.store.finish(key, dict(name="一局", bpm=92, tracks=[dict(i=2)]))
        again = beats.Sessions(self.dir.name)
        self.assertEqual([(s["name"], s["tracks"]) for s in again.list()], [("一局", 1)])
        parts = [again.read(key, 2, k) for k in (0, 1)]
        self.assertEqual([p["last"] for p in parts], [False, True])
        self.assertEqual(sum(len(base64.b64decode(p["data"])) for p in parts), 4000000)
        with self.assertRaises(beats.BeatsError):
            again.put(key, 2, one)
        again.remove(key)
        self.assertEqual(again.list(), [])

    def test_a_save_cut_short_leaves_nothing(self):
        self.store.put(self.store.start(), 0, base64.b64encode(b"\0" * 400).decode())
        again = beats.Sessions(self.dir.name)
        self.assertEqual((again.list(), list(again.folder.iterdir())), ([], []))

    def test_bad_input(self):
        key = self.store.start()
        for track, data in ((7, ""), (0, "***"), (0, base64.b64encode(b"123").decode())):
            with self.assertRaises(beats.BeatsError):
                self.store.put(key, track, data)
        for bad in ("../x", "", "nope"):
            with self.assertRaises(beats.BeatsError):
                self.store.remove(bad)


class WavTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.deps = FakeDeps()
        self.deps.docs = Path(self.dir.name) / "docs"
        self.studio = services.Studio(Recorder(), self.deps, data_dir=Path(self.dir.name) / "data")
        self.addCleanup(self.studio.history.close)

    def files(self):
        return sorted((self.deps.docs / "BabeaT").glob("*.wav"))

    def test_recorded_in_pieces(self):
        key = self.studio.beat_out_start(44100)
        part = base64.b64encode(b"\1\0\2\0" * 1000).decode()
        self.studio.beat_out_add(key, part, False)
        with wave.open(str(self.files()[0])) as f:  # already playable
            self.assertEqual(f.getnframes(), 1000)
        name = self.studio.beat_out_add(key, part, True)["name"]
        self.assertEqual(self.deps.revealed.name, name)
        with wave.open(str(self.deps.revealed)) as f:
            self.assertEqual((f.getnchannels(), f.getsampwidth(), f.getframerate(), f.getnframes()), (2, 2, 44100, 2000))
            self.assertEqual(f.readframes(1), b"\1\0\2\0")
        with self.assertRaises(services.StudioError):
            self.studio.beat_out_add(key, part, False)

    def test_abandoned_empty_and_bad(self):
        first = self.studio.beat_out_start(48000)
        self.studio.beat_out_add(first, base64.b64encode(b"\0" * 400).decode(), False)
        second = self.studio.beat_out_start(48000)  # same second: must not replace the first
        self.assertEqual(len(self.files()), 2)
        with self.assertRaises(services.StudioError):
            self.studio.beat_out_add(first, "", False)
        with self.assertRaises(services.StudioError):
            self.studio.beat_out_add(second, "", True)
        self.assertEqual(len(self.files()), 1)
        third = self.studio.beat_out_start(48000)
        with self.assertRaises(services.StudioError):
            self.studio.beat_out_add(third, "***", False)
        with self.assertRaises(ValueError):
            self.studio.beat_out_start(1)


class Keyboard(FakeDeps):
    """A keyboard whose key map stays while programs come and go."""
    def __init__(self):
        super().__init__()
        self.map, self.plugged, self.fail, self.writes = MINE, True, None, 0

    def usb_keyboards(self): return [{"path": b"x"}] if self.plugged else []
    def kb_export(self, path): return self.map, "windows", False
    def kb_backup(self, data): pass
    def decode_keys(self, data): return []
    def kb_patch(self, data, edits): return json.dumps([data.decode(), sorted(map(str, edits))]).encode()

    def kb_write(self, path, baseline, data):
        self.writes += 1
        if baseline[0] != self.map:
            raise ValueError("changed")
        if self.fail == "before":
            raise OSError("unplugged")
        self.map = data
        if self.fail == "after":
            raise TimeoutError("no answer")


class PlayTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.deps = Keyboard()
        self.studio = self.launch()

    def launch(self):
        studio = services.Studio(Recorder(), self.deps, data_dir=self.dir.name)
        self.addCleanup(studio.history.close)
        return studio

    def replug(self, studio):
        studio.play_retry = True
        studio._play_keys()

    def test_there_and_back(self):
        state = self.studio.set_play(True)
        self.assertEqual((state["on"], state["keys"], state["note"]), (True, "all", ""))
        self.assertIn("knob", self.deps.map.decode())
        self.studio._play_keys()
        self.assertEqual(self.deps.writes, 1)
        state = self.studio.set_play(False)
        self.assertEqual((state["on"], state["keys"], state["waiting"]), (False, "off", False))
        self.assertEqual(self.deps.map, MINE)

    def test_old_firmware_keeps_its_knob(self):
        self.deps.studio_fw = False
        self.assertEqual(self.studio.set_play(True)["keys"], "pads")
        self.assertNotIn("knob", self.deps.map.decode())

    def test_quitting_restores(self):
        self.studio.set_play(True)
        self.studio.close()
        self.assertEqual(self.deps.map, MINE)

    def test_crash_then_work(self):
        self.studio.set_play(True)
        after = self.launch()
        self.assertTrue(after.play_state()["waiting"])
        after._play_keys()
        self.assertEqual(self.deps.map, MINE)
        self.assertFalse(after.play_state()["waiting"])

    def test_crash_then_play_keeps_the_original(self):
        self.studio.set_play(True)
        after = self.launch()
        after.set_play(True)
        self.assertEqual(self.deps.writes, 1)
        after.set_play(False)
        self.assertEqual(self.deps.map, MINE)

    def test_unplugged_on_exit(self):
        self.studio.set_play(True)
        self.deps.plugged = False
        self.assertTrue(self.studio.set_play(False)["waiting"])
        self.deps.plugged = True
        self.replug(self.studio)
        self.assertEqual(self.deps.map, MINE)

    def test_without_keyboard_then_plugged(self):
        self.deps.plugged = False
        state = self.studio.set_play(True)
        self.assertTrue(state["on"] and state["note"])
        self.deps.plugged = True
        self.replug(self.studio)
        self.assertEqual(self.studio.play_state()["keys"], "all")

    def test_someone_else_changed_the_keys(self):
        self.studio.set_play(True)
        self.deps.map = b"theirs"
        self.studio.set_play(False)
        self.assertEqual(self.deps.map, b"theirs")
        self.assertFalse(self.studio.play_state()["waiting"])

    def test_failed_write(self):
        self.deps.fail = "before"
        state = self.studio.set_play(True)
        self.assertEqual((state["on"], state["keys"]), (True, "off"))
        self.assertTrue(state["note"])
        self.assertIsNone(self.studio.beats.borrowed())
        self.studio._play_keys()
        self.assertEqual(self.deps.writes, 1)  # not again until it is plugged in again

    def test_write_without_an_answer_is_still_undone(self):
        self.deps.fail = "after"
        self.studio.set_play(True)
        self.deps.fail = None
        self.studio.set_play(False)
        self.assertEqual(self.deps.map, MINE)

    def test_reading_the_keyboard_never_shows_play_keys(self):
        self.studio.set_play(True)
        with self.assertRaises(services.StudioError):
            self.studio.keyboard_read()
        after = self.launch()
        after.keyboard_read()
        self.assertEqual(after.kb["baseline"][0], MINE)
        self.studio.set_play(True)
        self.deps.fail = "before"
        with self.assertRaises(services.StudioError):
            self.launch().keyboard_read()

    def test_refused_while_dictating(self):
        self.studio.session = object()
        with self.assertRaises(services.StudioError):
            self.studio.set_play(True)
        self.studio.session = None
        self.assertEqual(self.deps.map, MINE)


if __name__ == "__main__":
    unittest.main()
