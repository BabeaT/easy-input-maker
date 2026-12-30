"""End-to-end tests of the Studio loop with fake microphone, model, clipboard and AI."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"] = _tmp.name  # keep settings away from the real profile

import numpy as np  # noqa: E402

import services  # noqa: E402
import sound_kit  # noqa: E402

CHUNK = np.full(1600, 0.1, dtype=np.float32)


class FakeEngine:
    live = None
    notice = ""

    def __init__(self, text="嗯，大家好，今天聊聊语音键盘"):
        self.text = text

    def warm(self):
        pass

    def sentence(self, samples):
        return self.text


class FakeDeps:
    def __init__(self, engine=None, key="sk-test", ai=None, insert_result="pasted", load_delay=0):
        self.engine = engine or FakeEngine()
        self.key = key
        self.ai = ai
        self.insert_result = insert_result
        self.load_delay = load_delay
        self.inserted, self.cues, self.clip = [], [], None
        self.lights, self.scrolled, self.replaced, self.wireless, self.docs = [], [], [], False, None
        self.capture_started = threading.Event()
        self.selection = "原来的句子"
        self.studio_fw, self.homes, self.models = True, [], Path(_tmp.name) / "no models"
        self.mic, self.found, self.looks = "EasyInput AI Microphone", None, []

    def recognizer(self, language="auto"):
        time.sleep(self.load_delay)
        return self.engine

    def message(self, exc, fallback):
        return str(exc) if isinstance(exc, services.StudioError) else fallback

    def capture(self, name, stop, opts, meter, meeting=False, on_air=None, gate=None, taps=None):
        self.capture_started.set()
        if on_air:
            on_air()
        while not stop.is_set():
            out = CHUNK
            for q in list(taps or []):
                for _ in range(10):
                    q.put_nowait(CHUNK[:160])
            meter(0.5)
            time.sleep(0.01)
            yield out

    def default_source(self, from_pad=False): return "EasyInput AI Microphone"
    def is_wireless(self, source): return self.wireless
    def usb_microphone(self): return self.mic
    def devices(self): return dict(mics=[self.mic] if self.mic else [], cables=[])

    def rescan(self):
        self.looks.append(self.found)
        if self.found == "busy":
            return False
        self.mic = self.found
        return True
    def light(self, payload): self.lights.append(payload[1])
    def battery(self, path=None): return None
    def keep_link(self, on): self.kept = on
    def link_state(self): return "off"
    def close(self): pass
    def blocked(self, target): return False
    def scroll(self, step, horizontal): self.scrolled.append(step)
    def decode_knob(self, data): return "scroll"
    def decode_sleep(self, data): return 30
    def kb_studio_firmware(self, path): return self.studio_fw
    def play(self, path): self.played = path
    def stop_play(self): pass

    def kb_sounds(self, path, manifest, payload, progress, journal, cancelled):
        self.sounds = (path, manifest, payload)
        progress(len(manifest) + len(payload), len(manifest) + len(payload))
        return sound_kit.bundle_digest(manifest, payload)
    def reveal(self, path): self.revealed = path
    def documents(self): return self.docs

    def replace_last(self, text, target, mode):
        self.replaced.append(text)
        return "pasted"
    def default_cable(self): return "CABLE Input (VB-Audio Virtual Cable)"
    def foreground(self): return {"hwnd": 1, "title": "文档"}
    def label(self, target): return (target or {}).get("title", "")
    def cue(self, name): self.cues.append(name)
    def copy_selection(self, target=None): return self.selection
    def read_key(self, url): return self.key
    def write_key(self, url, key): self.key = key
    def set_autostart(self, on): self.autostart = on
    def set_clipboard(self, text): self.clip = text
    def usb_keyboards(self): return []

    def insert(self, text, target, mode, enter):
        self.inserted.append(text)
        return self.insert_result

    def enter(self, target):
        self.entered = getattr(self, "entered", 0) + 1
        return True

    def model_root(self): return self.models
    def other_models(self): return [h / "Models" for h, _ in self.homes]
    def other_homes(self): return self.homes
    def inside(self): return ""
    def mend_autostart(self): return False
    def autostarts(self): return bool(getattr(self, "autostart", False))
    def speaker_is_cable(self): return False
    def open_link(self, url): self.links = getattr(self, "links", []) + [url]
    def signer(self, path): return self.signed
    def run_as_admin(self, path): self.ran = path; return True
    def fetch_json(self, url): return self.releases

    def cable_users(self, cable): return list(getattr(self, "listening", []))

    def stream_chat(self, url, key, model, prompt, on_delta=None):
        if self.ai is None:
            raise TimeoutError("slow")
        if on_delta:
            on_delta(self.ai[:2])
        return self.ai


class Recorder:
    def __init__(self):
        self.events = []
        self.ended = threading.Event()

    def __call__(self, kind, payload):
        self.events.append((kind, payload))
        if kind == "session_end":
            self.ended.set()

    def sessions(self):
        return [p for k, p in self.events if k == "session"]


class StudioLoopTests(unittest.TestCase):
    def make(self, **kw):
        self.dir = tempfile.TemporaryDirectory()
        self.rec = Recorder()
        self.deps = FakeDeps(**kw)
        studio = services.Studio(self.rec, self.deps, data_dir=self.dir.name)
        studio.cfg["sounds"] = True
        return studio

    def tearDown(self):
        self.studio.close()
        self.studio.history.close()
        self.dir.cleanup()

    def run_session(self, action="voice", hold=0.15, cancel=False):
        self.studio.start_session(action)
        time.sleep(hold)
        (self.studio.cancel if cancel else self.studio.stop_session)()
        self.assertTrue(self.rec.ended.wait(5))

    def test_raw_flow_strips_fillers_pastes_and_records(self):
        self.studio = self.make()
        self.studio.cfg["default_flow"] = "raw"
        self.studio.start()
        self.run_session()
        self.assertEqual(self.deps.inserted, ["大家好，今天聊聊语音键盘"])
        self.assertEqual(self.deps.cues, ["kick", "snare"])
        done = self.rec.sessions()[-1]
        self.assertEqual(done["state"], "done")
        e = self.studio.history.get(done["id"])
        self.assertEqual(e["raw"], "嗯，大家好，今天聊聊语音键盘")
        self.assertTrue(e["audio"])
        self.assertIsNone(self.studio.session)

    def test_audio_is_captured_while_model_loads(self):
        self.studio = self.make(load_delay=0.4)
        self.studio.cfg["default_flow"] = "raw"
        self.studio.start()
        self.studio.start_session("voice")
        self.assertTrue(self.deps.capture_started.wait(0.2), "mic must open before the model is ready")
        time.sleep(0.1)
        self.studio.stop_session()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(self.rec.sessions()[-1]["state"], "done")

    def test_ai_flow_uses_deepseek_result(self):
        self.studio = self.make(ai="大家好，\n今天聊聊语音键盘。")
        self.studio.start()
        self.run_session("bars")
        self.assertEqual(self.deps.inserted, ["大家好，\n今天聊聊语音键盘。"])
        self.assertIn(("ai_delta", {"text": "大家"}), self.rec.events)
        self.assertIsNone(self.rec.sessions()[-1]["warn"])

    def test_ai_failure_falls_back_to_raw_with_warning(self):
        self.studio = self.make(ai=None)
        self.studio.cfg["local_max_chars"] = 0
        self.studio.start()
        self.run_session("voice")
        self.assertEqual(self.deps.inserted, ["大家好，今天聊聊语音键盘"])
        self.assertIn("先贴原话", self.rec.sessions()[-1]["warn"])

    def test_missing_key_falls_back(self):
        self.studio = self.make(key=None, ai="不会用到")
        self.studio.start()
        self.run_session("bars")
        self.assertIn("Key", self.rec.sessions()[-1]["warn"])

    def test_cancel_records_but_does_not_paste(self):
        self.studio = self.make()
        self.studio.start()
        self.run_session(cancel=True)
        self.assertEqual(self.deps.inserted, [])
        self.assertEqual(self.rec.sessions()[-1]["state"], "cancelled")
        self.assertEqual(self.studio.history.list()[0]["status"], "cancel")

    def test_focus_change_reports_copied(self):
        self.studio = self.make(insert_result="copied")
        self.studio.cfg["default_flow"] = "raw"
        self.studio.start()
        self.run_session()
        self.assertEqual(self.rec.sessions()[-1]["state"], "warn")
        self.assertEqual(self.studio.history.list()[0]["status"], "copied")

    def test_edit_flow_sends_selection(self):
        self.studio = self.make(ai="改好的句子")
        prompts = []
        orig = self.deps.stream_chat
        self.deps.stream_chat = lambda u, k, m, p, on_delta=None: (prompts.append(p), orig(u, k, m, p, on_delta))[1]
        self.studio.start()
        self.run_session("edit")
        self.assertIn("原来的句子", prompts[0])
        self.assertEqual(self.deps.inserted, ["改好的句子"])

    def test_edit_without_selection_warns(self):
        self.studio = self.make(ai="不会用到")
        self.deps.selection = None
        self.studio.start()
        self.run_session("edit")
        self.assertIn("没选中", self.rec.sessions()[-1]["warn"])

    def test_meeting_is_muted_during_dictation_and_shares_stream(self):
        self.studio = self.make()
        self.studio.cfg["default_flow"] = "raw"
        self.studio.start()
        self.studio.set_meeting(True)
        time.sleep(0.05)
        self.assertTrue(self.studio.meeting.running)
        self.assertFalse(self.studio.meeting.gate())
        self.studio.start_session("voice")
        time.sleep(0.05)
        self.assertTrue(self.studio.meeting.gate())
        self.assertEqual(len(self.studio.meeting.taps), 1)
        time.sleep(0.15)
        self.studio.stop_session()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(self.rec.sessions()[-1]["state"], "done")
        self.assertFalse(self.studio.meeting.gate())
        self.studio.toggle_mute()
        self.assertTrue(self.studio.meeting.gate())
        self.studio.set_meeting(False)

    def test_paste_again_and_rewrite(self):
        self.studio = self.make(ai="重写后的")
        self.studio.cfg["default_flow"] = "raw"
        self.studio.start()
        self.run_session()
        self.studio.paste_again()
        self.assertEqual(self.deps.inserted[-1], "大家好，今天聊聊语音键盘")
        entry = self.studio.history.list()[0]["id"]
        self.assertEqual(self.studio.rewrite(entry, "clean")["text"], "重写后的")
        self.assertEqual(self.studio.history.get(entry)["flow"], "clean")

    def test_rewrite_does_not_drive_the_capsule(self):
        self.studio = self.make(ai="重写后的")
        self.studio.cfg["default_flow"] = "raw"
        self.studio.start()
        self.run_session()
        entry = self.studio.history.list()[0]["id"]
        before = len(self.rec.sessions())
        self.studio.rewrite(entry, "bars")
        self.assertEqual(len(self.rec.sessions()), before)
        self.assertNotIn("ai_delta", [k for k, _ in self.rec.events])

    def test_insert_exception_keeps_text_in_history(self):
        self.studio = self.make()
        self.studio.cfg["default_flow"] = "raw"

        def boom(*a):
            raise OSError("clipboard busy")
        self.deps.insert = boom
        self.studio.start()
        self.run_session()
        self.assertEqual(self.rec.sessions()[-1]["state"], "warn")
        e = self.studio.history.list()[0]
        self.assertEqual((e["status"], e["text"]), ("failed", "大家好，今天聊聊语音键盘"))

    def test_keyboard_read_returns_unlocked_state(self):
        self.studio = self.make()
        self.deps.usb_keyboards = lambda: [{"path": b"usb"}]
        self.deps.kb_export = lambda path: (b"{}", "macos", True)
        self.deps.kb_backup = lambda data: None
        self.deps.decode_keys = lambda data: [{"index": i, "label": "x", "kind": "native"} for i in range(8)]
        state = self.studio.keyboard_read()
        self.assertFalse(state["busy"])
        self.assertEqual(state["platform"], "macos")
        with self.assertRaises(services.StudioError):
            self.studio.keyboard_sync({})

    def test_usb_microphone_is_found_after_plugging_in(self):
        self.studio = self.make()
        s, d = self.studio, self.deps
        d.mic, s.kb["usb"], s.mic_looks = None, 1, 8     # plugged in, not in the list yet
        d.found = "busy"
        s._find_mic()
        self.assertEqual(s.mic_looks, 8)                 # a stream is open: try again later
        d.found = None
        s._find_mic()
        self.assertEqual(s.mic_looks, 7)                 # Windows is not ready yet
        d.found = "EasyInput AI Microphone"
        s._find_mic()
        self.assertEqual((s.mic_looks, len(d.looks)), (0, 3))
        self.assertIn(("devices", d.devices()), self.rec.events)
        s._find_mic()
        self.assertEqual(len(d.looks), 3)                # nothing left to do
        s.kb["usb"], s.mic_looks, d.found = 0, 8, None   # pulled out: the old name must go
        s._find_mic()
        self.assertEqual((d.mic, s.mic_looks), (None, 0))

    def test_starting_a_recording_never_looks_for_devices(self):
        self.studio = self.make()
        self.studio.start()
        self.run_session()
        self.assertEqual(self.deps.looks, [])
        self.assertIn(("source", {"via": "USB"}), self.rec.events)

    def test_bluetooth_that_goes_on_over_usb_is_shown(self):
        self.studio = self.make()
        d = self.deps
        d.wireless = True
        real = d.capture

        def capture(name, stop, opts, meter, **kw):
            chunks = real(name, stop, opts, meter, **kw)
            yield next(chunks)
            time.sleep(services.GAP_S + 0.4)             # Bluetooth is silent
            opts["on_source"](d.mic)
            yield from chunks
        d.capture = capture
        self.studio.start()
        self.run_session(hold=services.GAP_S + 0.8)
        self.assertEqual([p["via"] for k, p in self.rec.events if k == "source"], ["蓝牙", "USB"])
        self.assertEqual([p["on"] for k, p in self.rec.events if k == "waking"], [True, False])
        self.assertEqual(self.rec.sessions()[-1]["state"], "done")

    def test_models_wait_for_the_window_but_not_for_a_key(self):
        self.studio = self.make()
        self.studio.start(engine=False)
        self.assertFalse(self.studio.engine_ready.wait(0.2))
        self.run_session(hold=0.3)
        self.assertTrue(self.studio.engine_ready.is_set())
        self.assertEqual(self.rec.sessions()[-1]["state"], "done")

    def test_settings_validation(self):
        self.studio = self.make()
        with self.assertRaises(services.StudioError):
            self.studio.set_setting("unknown", 1)
        with self.assertRaises(ValueError):
            self.studio.set_setting("rules", "没有箭头")
        with self.assertRaises(services.StudioError):
            self.studio.set_setting("prompts", {"clean": "缺少占位符"})
        self.studio.set_setting("trigger_mode", "toggle")
        self.assertEqual(self.studio.public_settings()["trigger_mode"], "toggle")
        self.assertEqual(self.studio.triggers()["RWIN"], "voice")


if __name__ == "__main__":
    unittest.main()
