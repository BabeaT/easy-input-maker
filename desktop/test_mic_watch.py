"""Going on air by itself when a program listens to VB-CABLE."""
import sys
import time
import unittest

import test_services as base  # first: it moves the settings folder away from the real profile
import mic_watch as mw


def wait(check, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class Decisions(unittest.TestCase):
    def test_follows_the_program(self):
        d = mw.Decide()
        self.assertIsNone(d.step(0, False, False, False))
        self.assertEqual(d.step(1, True, False, False), "start")
        self.assertIsNone(d.step(2, True, True, True))
        self.assertIsNone(d.step(8, False, True, True))      # a short gap
        self.assertIsNone(d.step(9, True, True, True))
        self.assertIsNone(d.step(18, False, True, True))
        self.assertEqual(d.step(19.5, False, True, True), "over")
        self.assertIsNone(d.step(20, False, True, True))     # kept ready for the next use
        self.assertIsNone(d.step(200, True, True, True))     # which finds it still on air
        self.assertEqual(d.step(211, False, True, True), "over")
        self.assertIsNone(d.step(199 + mw.KEEP_S, False, True, True))
        self.assertEqual(d.step(200 + mw.KEEP_S, False, True, True), "stop")
        self.assertEqual(d.step(201 + mw.KEEP_S, False, True, True), "stop")  # until it really stopped
        self.assertIsNone(d.step(202 + mw.KEEP_S, False, False, False))
        self.assertEqual(d.step(203 + mw.KEEP_S, True, False, False), "start")

    def test_stops_soon_when_the_automatic_is_switched_off(self):
        d = mw.Decide()
        d.step(0, True, False, True)
        self.assertEqual([d.step(t, False, True, True, 0) for t in (5, 11, 12)], [None, "over", "stop"])

    def test_switched_on_by_hand_is_never_switched_off(self):
        d = mw.Decide()
        d.step(0, True, True, False)
        self.assertIsNone(d.step(100, False, True, False))

    def test_switched_off_by_hand_stays_off_for_this_call(self):
        d = mw.Decide()
        d.step(0, True, True, True)
        d.switched(False, True)
        self.assertIsNone(d.step(1, True, False, False))
        self.assertIsNone(d.step(5, False, False, False))
        self.assertIsNone(d.step(6, True, False, False))
        self.assertEqual(d.step(17, False, False, False), "over")
        self.assertEqual(d.step(18, True, False, False), "start")

    def test_failure_is_tried_again_with_a_pause(self):
        d = mw.Decide()
        self.assertEqual(d.step(0, True, False, False), "start")
        d.failed(1)
        self.assertIsNone(d.step(3, True, False, False))
        self.assertEqual(d.step(1 + mw.RETRY_S, True, False, False), "start")

    def test_name_of_the_other_end(self):
        self.assertEqual(mw.output_name("CABLE Input (VB-Audio Virtual Cable)"), "cable output (vb-audio virtual cable)")

    @unittest.skipIf(sys.platform == "win32", "other systems")
    def test_other_systems_have_no_such_microphone(self):
        self.assertIsNone(mw.users("x"))


class OnAir(unittest.TestCase):
    make = base.StudioLoopTests.make
    tearDown = base.StudioLoopTests.tearDown

    def ready(self, **kw):
        self.studio = self.make(**kw)
        self.studio.cfg["auto_mic"] = True
        return self.studio

    def meetings(self):
        return [p for k, p in self.rec.events if k == "meeting"]

    def end_call(self, s, ago=mw.KEEP_S + 1):
        self.deps.listening = []
        s.mic_wish.last_use -= ago
        s._mic_step()       # the call is over
        s._mic_step()       # and nobody came back

    def test_a_call_starts_and_ends_the_meeting(self):
        s = self.ready()
        s._mic_step()
        self.assertFalse(s.meeting.running)
        self.deps.listening = ["wemeetapp"]
        s._mic_step()
        self.assertTrue(wait(lambda: s.meeting.on_air))
        self.assertTrue(s.meeting_state()["auto"])
        self.assertEqual(s.meeting_state()["users"], ["wemeetapp"])
        s.toggle_mute()
        self.end_call(s)
        self.assertTrue(wait(lambda: not s.meeting.running))
        self.assertFalse(s.meeting.muted)

    def on_air(self, **kw):
        """A call that ended a moment ago; the microphone is kept ready."""
        s = self.ready(**kw)
        self.deps.listening = ["chrome"]
        s._mic_step()
        self.assertTrue(wait(lambda: s.meeting.on_air))
        return s

    def test_used_again_within_minutes_it_was_never_off(self):
        s = self.on_air()
        s.toggle_mute()
        self.end_call(s, 60)
        self.assertTrue(s.meeting.on_air)
        self.assertFalse(s.meeting.muted)       # the next call must not start silent
        self.deps.listening = ["chrome"]
        s._mic_step()
        self.assertTrue(all(p["on_air"] for p in self.meetings()[2:]))
        self.end_call(s)
        self.assertTrue(wait(lambda: not s.meeting.running))

    def test_kept_ready_it_gives_way(self):
        s = self.on_air()
        s._let_go()
        self.assertTrue(s.meeting.running)      # somebody listens
        self.end_call(s, 60)
        s.start()
        self.assertTrue(s.engine_ready.wait(5))
        s.start_session("voice")
        self.assertEqual(self.deps.cues, ["kick"])  # nobody would hear it
        s._let_go()
        self.assertTrue(s.meeting.running)      # the dictation listens
        s.cancel()
        self.assertTrue(wait(lambda: s.session is None))
        s.set_setting("meeting_ns", 2)
        self.assertFalse(s.meeting.running)

    def test_the_keyboard_going_to_sleep_unused_is_no_error(self):
        s = self.ready()
        gone = base.threading.Event()

        def capture(*a, on_air=None, **k):
            on_air()
            gone.wait(5)
            raise base.services.StudioError("键盘蓝牙音频中断")
            yield
        self.deps.capture = capture
        self.deps.listening = ["chrome"]
        s._mic_step()
        self.assertTrue(wait(lambda: s.meeting.on_air))
        self.end_call(s, 60)
        gone.set()
        self.assertTrue(wait(lambda: not s.meeting.running))
        time.sleep(0.05)
        self.assertEqual([p for p in self.meetings() if p.get("error")], [])

    def test_a_dictation_goes_on_when_the_meeting_ends(self):
        s = self.ready()
        s.cfg["default_flow"] = "raw"
        s.start()
        self.assertTrue(s.engine_ready.wait(5))
        s.set_meeting(True)
        self.assertTrue(wait(lambda: s.meeting.on_air))
        s.start_session("voice")
        self.assertTrue(wait(lambda: s.session.seconds > 0.3))
        s.set_meeting(False)
        self.assertTrue(wait(lambda: not s.meeting.running))
        before = s.session.seconds
        self.assertTrue(wait(lambda: s.session and s.session.seconds > before + 0.5))
        s.stop_session()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(self.rec.sessions()[-1]["state"], "done")

    def test_the_battery_is_not_asked_while_bluetooth_carries_sound(self):
        s = self.on_air()
        asked = []
        self.deps.battery = lambda path=None: asked.append(path) or 50
        s._poll_battery()
        self.assertEqual(asked, [])
        self.end_call(s)
        self.assertTrue(wait(lambda: not s.meeting.running))
        s._poll_battery()
        self.assertEqual((asked, s.battery["percent"]), ([None], 50))

    def test_the_users_own_switch_wins(self):
        s = self.ready()
        self.deps.listening = ["chrome"]
        s._mic_step()
        s.set_meeting(False)
        self.assertTrue(wait(lambda: not s.meeting.running))
        s._mic_step()
        self.assertFalse(s.meeting.running)
        s.set_meeting(True)
        self.end_call(s)
        self.assertTrue(s.meeting.running)
        s.set_meeting(False)

    def test_dictation_keeps_the_microphone(self):
        s = self.ready()
        s.start()
        self.assertTrue(s.engine_ready.wait(5))
        s.start_session("clean")
        self.deps.listening = ["chrome"]
        s._mic_step()
        self.assertFalse(s.meeting.running)
        s.cancel()
        self.assertTrue(wait(lambda: s.session is None))
        s._mic_step()
        self.assertTrue(wait(lambda: s.meeting.on_air))
        s.start_session("clean")     # reads from the meeting now
        self.end_call(s)
        self.assertTrue(s.meeting.running)
        s.cancel()
        self.assertTrue(wait(lambda: s.session is None))
        s._mic_step()
        self.assertTrue(wait(lambda: not s.meeting.running))

    def test_a_sleeping_keyboard_is_reported_once_and_tried_again(self):
        s = self.ready()
        real = self.deps.capture

        def asleep(*a, **k):
            raise base.services.StudioError("等待键盘蓝牙音频超时")
        self.deps.capture = asleep
        self.deps.listening = ["chrome"]
        for _ in range(2):
            s.mic_wish.retry_at = 0
            s._mic_step()
            self.assertTrue(wait(lambda: not s.meeting.running))
            time.sleep(0.05)
        self.assertEqual(len([p for p in self.meetings() if p.get("error")]), 1)
        self.deps.capture = real
        s.mic_wish.retry_at = 0
        s._mic_step()
        self.assertTrue(wait(lambda: s.meeting.on_air))

    def test_can_be_switched_off(self):
        s = self.ready()
        s.set_setting("auto_mic", False)
        self.deps.listening = ["chrome"]
        s._mic_step()
        self.assertFalse(s.meeting.running)


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class RealWindows(unittest.TestCase):
    def test_sees_who_records_from_the_cable(self):
        import os
        import subprocess
        import sounddevice as sd
        name = next((d["name"] for d in sd.query_devices() if d["name"].lower().startswith("cable output (vb-audio")
                     and d["hostapi"] == next(i for i, a in enumerate(sd.query_hostapis()) if a["name"] == "Windows WASAPI")), None)
        if not name:
            try:
                self.assertIsNone(mw.users("no such microphone"))
            except OSError as exc:
                self.skipTest(f"no audio service here: {exc}")
            self.skipTest("VB-CABLE is not installed here")
        self.assertEqual(mw.users(name.lower()), [])
        code = ("import sounddevice as sd,sys,time\n"
                "i=[k for k,d in enumerate(sd.query_devices()) if d['name']==sys.argv[1] and 'WASAPI' in sd.query_hostapis(d['hostapi'])['name']][0]\n"
                "s=sd.InputStream(device=i,channels=1,samplerate=16000,extra_settings=sd.WasapiSettings(auto_convert=True));s.start();print('on',flush=True);sys.stdin.readline()")
        other = subprocess.Popen([sys.executable, "-c", code, name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            first = other.stdout.readline().strip()
            if first != "on":
                shown = [(d["name"], d["hostapi"], d["max_input_channels"], d["default_samplerate"]) for d in sd.query_devices()]
                self.fail(f"{other.communicate(timeout=10)[0][-300:]}\n{shown}")
            began = time.perf_counter()
            self.assertEqual(len(mw.users(name.lower())), 1)
            print(f"\ntiming: asking who uses the microphone took {(time.perf_counter() - began) * 1000:.0f} ms")
        finally:
            other.stdin.close()
            other.wait(10)
        self.assertTrue(wait(lambda: mw.users(name.lower()) == [], 5))


if __name__ == "__main__":
    unittest.main()
