"""Second-round behaviour of the Studio core: pause, knob, recovery, sources, AI fallbacks."""
import base64
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

import numpy as np

import test_services as base  # sets a private data folder first
import apps
import lights
import padmap
import services
import sound_kit


def wait(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class Extra(unittest.TestCase):
    make = base.StudioLoopTests.make
    tearDown = base.StudioLoopTests.tearDown
    run_session = base.StudioLoopTests.run_session

    def ready(self, **kw):
        self.studio = self.make(**kw)
        self.studio.start()
        self.assertTrue(self.studio.engine_ready.wait(5))
        return self.studio

    def last(self):
        return self.rec.sessions()[-1]

    def test_short_clean_stays_local_and_long_goes_to_ai(self):
        s = self.ready(ai="AI 改过的")
        self.run_session()
        self.assertEqual(self.deps.inserted, ["大家好，今天聊聊语音键盘"])
        self.assertIsNone(self.last()["warn"])
        s.set_setting("local_max_chars", 5)
        self.rec.ended.clear()
        self.run_session()
        self.assertEqual(self.deps.inserted[-1], "AI 改过的")
        s.set_setting("local_max_chars", 30)

    def test_own_clean_prompt_is_never_skipped(self):
        s = self.ready(ai="AI 改过的")
        s.cfg["prompts"] = {"clean": "变成诗\n{{voice}}"}
        self.run_session()
        self.assertEqual(self.deps.inserted, ["AI 改过的"])

    def test_esc_during_ai_pastes_own_words_at_once(self):
        self.ready()
        gate = threading.Event()
        self.deps.stream_chat = lambda *a, **k: gate.wait(10) and "太晚了"
        self.studio.start_session("bars")
        time.sleep(0.05)
        self.studio.stop_session()
        self.assertTrue(wait(lambda: self.studio.session and self.studio.session.phase == "ai"))
        began = time.monotonic()
        self.studio.cancel()
        self.assertTrue(self.rec.ended.wait(2))
        self.assertLess(time.monotonic() - began, 0.5)
        gate.set()
        self.assertEqual(self.deps.inserted, ["大家好，今天聊聊语音键盘"])

    def test_failed_edit_never_overwrites_the_selection(self):
        self.ready(ai=None)
        self.run_session("edit")
        self.assertEqual(self.deps.inserted, [])
        self.assertEqual(self.last()["result"], "kept")
        self.assertIn("没动", self.last()["warn"])

    def test_glossary_is_applied_and_sent_to_the_ai(self):
        s = self.ready(engine=base.FakeEngine("我用 deep seek 写稿"), ai="我用 deep-seek 写稿。")
        s.set_setting("terms", "DeepSeek\nDeepSeek\n")
        self.assertEqual(s.cfg["terms"], "DeepSeek")
        prompts, real = [], self.deps.stream_chat
        self.deps.stream_chat = lambda u, k, m, p, on_delta=None: (prompts.append(p), real(u, k, m, p, on_delta))[1]
        self.run_session("bars")
        self.assertIn("我用 DeepSeek 写稿", prompts[0])
        self.assertIn("专有名词", prompts[0])
        self.assertEqual(self.deps.inserted, ["我用 DeepSeek 写稿。"])
        s.set_setting("terms", "")

    def test_second_half_failure_keeps_the_first_half(self):
        long = "第一句话说完了。" * 500
        self.ready(engine=base.FakeEngine(long))
        calls = []

        def chat(url, key, model, prompt, on_delta=None):
            calls.append(prompt)
            if len(calls) > 1:
                raise TimeoutError
            return "前半段"
        self.deps.stream_chat = chat
        self.run_session("bars")
        self.assertTrue(self.deps.inserted[0].startswith("前半段\n第一句话"))
        self.assertIn("后半段", self.last()["warn"])

    def test_pause_drops_sound_and_resume_continues(self):
        s = self.ready()
        s.cfg["default_flow"] = "raw"
        s.start_session("voice")
        self.assertTrue(wait(lambda: s.session.seconds > 0.3))
        s.pause(True)
        self.assertTrue(self.last()["paused"])
        time.sleep(0.05)
        held = s.session.seconds
        time.sleep(0.15)
        self.assertEqual(s.session.seconds, held)
        s.pause(False)
        self.assertTrue(wait(lambda: s.session.seconds > held + 0.4))
        s.stop_session()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(self.last()["state"], "done")

    def test_microphone_failure_keeps_the_recording(self):
        s = self.ready()
        real = self.deps.capture

        def dies(*a, **k):
            for i, c in enumerate(real(*a, **k)):
                if i == 12:
                    raise services.StudioError("键盘蓝牙音频中断")
                yield c
        self.deps.capture = dies
        s.start_session("voice")
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(self.last()["state"], "error")
        self.assertIn("TAPES", self.last()["msg"])
        e = s.history.list()[0]
        self.assertEqual((e["status"], e["audio"]), ("failed", True))
        self.assertGreater(e["duration"], 1)
        s.retranscribe(e["id"])
        self.assertTrue(s.history.get(e["id"])["text"])

    def test_empty_dictation_leaves_nothing_behind(self):
        s = self.ready(engine=base.FakeEngine(""))
        self.run_session()
        self.assertEqual(self.last()["state"], "empty")
        self.assertEqual(s.history.list(), [])

    def test_crashed_recording_is_recognized_on_next_start(self):
        s = self.studio = self.make()
        tape = s.history.begin(app="文档")
        tape.write(b"\1\0" * 32000)
        tape.file.close()  # and then the program dies
        s.history.recovered = s.history.recover()
        s.start()
        self.assertTrue(wait(lambda: any(k == "toast" for k, _ in self.rec.events)))
        e = s.history.list()[0]
        self.assertEqual((e["status"], e["duration"]), ("recovered", 2.0))
        self.assertIn("语音键盘", e["text"])

    def test_model_load_is_retried_and_can_be_reloaded(self):
        s = self.studio = self.make()
        real, tries = self.deps.recognizer, []

        def flaky(language="auto"):
            tries.append(1)
            if len(tries) < 3:
                raise OSError("busy")
            return real(language)
        self.deps.recognizer = flaky
        old, services.LOAD_RETRY_S = services.LOAD_RETRY_S, (0.01, 0.01)
        try:
            s.start()
            self.assertTrue(s.engine_ready.wait(5))
            self.assertEqual((len(tries), s.engine_state), (3, "ready"))
            s.engine, tries[:] = None, [1, 1]
            s.reload_engine()
            self.assertTrue(wait(lambda: s.engine is not None))
        finally:
            services.LOAD_RETRY_S = old

    def test_wireless_wakeup_is_announced(self):
        s = self.ready()
        self.deps.wireless = True
        real, options = self.deps.capture, []

        def slow(name, stop, opts, meter, **k):
            options.append(opts)
            time.sleep(0.9)
            yield from real(name, stop, opts, meter, **k)
        self.deps.capture = slow
        s.start_session("voice", from_pad=True)
        self.assertTrue(wait(lambda: ("waking", {"on": True, "again": False}) in self.rec.events, 2))
        self.assertTrue(wait(lambda: ("waking", {"on": False, "again": True}) in self.rec.events, 2))
        s.stop_session()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertTrue(options[0]["preroll"])

    def test_knob_chooses_the_flow_while_recording(self):
        s = self.ready(ai="Hello")
        s.start_session("voice")
        s.turn(1)
        s.turn(1)
        self.assertEqual(self.last()["flow"], "remix")
        s.turn(-1)
        self.assertEqual(self.last()["flow"], "bars")
        time.sleep(0.05)
        s.stop_session()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(s.history.list()[0]["flow"], "bars")

    def test_knob_swaps_the_pasted_version_once_settled(self):
        s = self.ready(ai="Hello")
        old, services.SETTLE_S = services.SETTLE_S, 0.05
        try:
            self.run_session()
            s.turn(1)
            s.turn(1)
            self.assertTrue(wait(lambda: self.deps.replaced))
            self.assertEqual(self.deps.replaced, ["Hello"])
            self.assertTrue(wait(lambda: s.history.list()[0]["flow"] == "remix"))
            s.turn(-1)
            s.turn(-1)  # the first version needs no AI
            self.assertTrue(wait(lambda: len(self.deps.replaced) == 2))
            self.assertEqual(self.deps.replaced[1], "大家好，今天聊聊语音键盘")
            s.typed_at = time.monotonic  # the user went on writing
            s.turn(1)
            self.assertEqual(self.deps.scrolled, [1])
        finally:
            services.SETTLE_S = old

    def test_knob_scrolls_when_there_is_nothing_to_choose(self):
        self.ready().turn(-1)
        self.assertEqual(self.deps.scrolled, [-1])

    def test_app_rules_choose_flow_and_paste_mode(self):
        s = self.ready(ai="短回复")
        s.set_setting("apps", {"WeChat.exe": {"flow": "dm", "paste": "type"}})
        self.deps.foreground = lambda: {"hwnd": 1, "title": "微信", "exe": "wechat.exe"}
        modes = []
        self.deps.insert = lambda text, target, mode, enter: modes.append((text, mode)) or "pasted"
        self.run_session()
        self.assertEqual(modes, [("短回复", "type")])
        self.assertEqual(s.cfg["recent_apps"], ["wechat.exe"])
        with self.assertRaises(services.StudioError):
            s.set_setting("apps", {"x.exe": {"flow": "nope"}})
        s.set_setting("apps", {})

    def test_admin_window_leaves_the_text_on_the_clipboard(self):
        s = self.ready(insert_result="admin")
        self.run_session()
        self.assertEqual((self.last()["state"], self.last()["result"]), ("warn", "admin"))
        self.assertEqual(s.history.list()[0]["status"], "copied")

    def test_meeting_has_its_own_sound_settings_and_no_cues(self):
        s = self.ready()
        self.assertEqual((s.audio_options()["ns"], s.audio_options()["agc"]), (2, True))
        self.assertEqual((s.audio_options(True)["ns"], s.audio_options(True)["agc"]), (1, False))
        s.set_meeting(True)
        self.run_session()
        self.assertEqual(self.deps.cues, [])

    def test_lights_follow_the_session(self):
        s = self.ready(ai="稿子")
        self.run_session("bars", hold=0.2)
        self.assertTrue(wait(lambda: lights.DONE in self.deps.lights))
        self.assertEqual(self.deps.lights[0], lights.RUNNING)
        self.deps.lights.clear()
        s.cfg["lights"] = False
        self.rec.ended.clear()
        self.run_session()
        self.assertEqual(self.deps.lights, [])

    def test_low_battery_is_announced_once(self):
        s = self.ready()
        s.closed.set()  # no housekeeping in the background
        level = [14]
        self.deps.battery = lambda path=None: level[0]
        for value in (14, 13, 17, 12):
            level[0], s.battery_due = value, 0
            s._poll_battery()
        toasts = [p for k, p in self.rec.events if k == "toast"]
        self.assertEqual(len(toasts), 1)
        self.assertIn("14%", toasts[0]["msg"])

    def test_paste_entry_waits_for_the_previous_window(self):
        s = self.ready()
        entry = s.history.add(raw="旧稿", text="旧稿")
        hidden = threading.Event()
        emit = s._emit
        s._emit = lambda k, p: (hidden.set() if k == "hide_window" else None, emit(k, p))
        self.deps.foreground = lambda: {"hwnd": 2 if hidden.is_set() else 9, "title": ""}
        targets = []
        self.deps.insert = lambda text, target, mode, enter: targets.append(target["hwnd"]) or "pasted"
        self.assertEqual(s.paste_entry(entry)["result"], "pasted")
        self.assertEqual(targets, [2])

    def test_export_writes_a_file(self):
        s = self.ready()
        with tempfile.TemporaryDirectory() as folder:
            self.deps.docs = Path(folder)
            s.history.add(raw="旧稿", text="旧稿")
            day = s.today()["date"]
            name = s.export_day(day, "md")["name"]
            self.assertIn("旧稿", (Path(folder) / "BabeaT" / name).read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            s.export_day("../x", "md")

    def test_failed_rewrite_keeps_the_existing_version(self):
        s = self.ready(ai=None)
        entry = s.history.add(raw="原话", text="改好的稿", flow="bars")
        out = s.rewrite(entry, "remix")
        self.assertTrue(out["warn"])
        self.assertEqual(s.history.get(entry)["text"], "改好的稿")

    def test_knob_sync_explains_old_firmware(self):
        s = self.ready()
        s.closed.set()
        self.deps.usb_keyboards = lambda: [{"path": b"usb"}]
        s.kb["baseline"] = (b"{}", "windows", False)

        def refuse(path, base_, edits):
            self.assertEqual(edits, {"knob": padmap.KNOBS["studio"]})
            raise TimeoutError
        self.deps.kb_sync = refuse
        with self.assertRaisesRegex(services.StudioError, "新固件"):
            s.keyboard_sync({"knob": {"action": "studio"}})

    def test_sleep_time_needs_our_firmware(self):
        s = self.ready()
        s.closed.set()
        self.deps.usb_keyboards = lambda: [{"path": b"usb"}]
        s.kb["baseline"] = (b"{}", "windows", False)
        for known, message in ((False, "新固件"), (None, "重新读取")):
            s.kb["studio_fw"] = known
            with self.assertRaisesRegex(services.StudioError, message):
                s.keyboard_sync({"sleep": {"action": 60}})
        s.kb["studio_fw"] = True
        with self.assertRaises(services.StudioError):
            s.keyboard_sync({"sleep": {"action": 7}})
        seen = []
        self.deps.kb_sync = lambda path, base_, edits: seen.append(edits) or b"{}"
        self.deps.decode_keys = lambda data: []
        s.keyboard_sync({"sleep": {"action": 0}})
        self.assertEqual(seen, [{"sleep": 0}])

    def test_sounds_are_kept_and_written_as_one_set(self):
        s = self.ready()
        s.closed.set()
        self.deps.usb_keyboards = lambda: [{"path": b"usb"}]
        pcm = base64.b64encode((np.sin(np.arange(4800) / 10) * 9000).astype("<i2").tobytes()).decode()
        self.assertTrue(s.sound_put("key1", "鼓", pcm)["pending"])
        s.sound_play("key1")
        with wave.open(str(self.deps.played)) as heard:
            self.assertEqual((heard.getframerate(), heard.getnframes()), (48000, 4800))
        with self.assertRaises(services.StudioError):
            s.sound_play("key2")
        state = s.sound_write()
        self.assertFalse(state["pending"])
        self.assertIsNone(state["job"])
        self.assertFalse(s.kb["busy"])
        _, manifest, payload = self.deps.sounds
        self.assertEqual((manifest, payload), sound_kit.bundle(s.kit.sounds()))
        self.assertTrue(s.sound_boot("off")["pending"])

    def test_failed_sound_write_unlocks_and_explains(self):
        s = self.ready()
        s.closed.set()
        self.deps.usb_keyboards = lambda: [{"path": b"usb"}]
        for error, message in ((OSError("x"), "通信断了"), (TimeoutError("x"), "没有回应")):
            def fail(*args, error=error):
                self.assertRaises(services.StudioError, s.set_meeting, True)
                self.assertRaises(services.StudioError, s.sound_clear, "key1")
                raise error
            self.deps.kb_sounds = fail
            with self.assertRaisesRegex(services.StudioError, message):
                s.sound_write()
            self.assertFalse(s.kb["busy"])
            self.assertTrue(s.sound_state()["pending"])


class AppRules(unittest.TestCase):
    def test_terminals_get_one_line_and_shift_insert(self):
        self.assertEqual(apps.rule({}, "WindowsTerminal.exe")["paste"], "shift_insert")
        self.assertEqual(apps.fit("第一行\n 第二行\n", "windowsterminal.exe"), "第一行 第二行")
        self.assertEqual(apps.fit("第一行\n第二行", "notepad.exe"), "第一行\n第二行")

    def test_whole_line_copies_are_not_a_selection(self):
        marker = '{"version":1,"isFromEmptySelection":true}'
        for blob in (marker.encode("utf-16-le"), b"\0" + marker.encode("utf-16-le")):
            self.assertTrue(apps.copied_whole_line("code.exe", "x = 1\n", (), blob))
        self.assertFalse(apps.copied_whole_line("code.exe", "x", (), marker.replace("true", "false").encode("utf-16-le")))
        self.assertTrue(apps.copied_whole_line("devenv.exe", "x\n", ("MSDEVLineSelect",)))
        self.assertTrue(apps.copied_whole_line("idea64.exe", "x = 1\n"))
        self.assertFalse(apps.copied_whole_line("idea64.exe", "a\nb\n"))
        self.assertFalse(apps.copied_whole_line("notepad.exe", "x\n"))

    def test_recent_apps_are_unique_and_newest_first(self):
        self.assertEqual(apps.remember(["a.exe", "b.exe"], "B.exe"), ["b.exe", "a.exe"])


class LightPackets(unittest.TestCase):
    def test_packet_layout(self):
        data = lights.packet("rec", 7)
        self.assertEqual(len(data), 16)
        self.assertEqual(data[:4], bytes((1, lights.RUNNING, lights.FLAG_RECORDING, 0)))
        self.assertEqual(int.from_bytes(data[4:8], "little"), 7)
        self.assertEqual(int.from_bytes(data[8:12], "little"), 30000)


if __name__ == "__main__":
    unittest.main()
