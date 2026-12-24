import unittest

from machine import DictationMachine, HOLD, SMART, TOGGLE


class SmartModeTests(unittest.TestCase):
    def test_long_hold_is_push_to_talk(self):
        m = DictationMachine(SMART)
        self.assertEqual(m.press("voice", 0), [("start", "voice")])
        self.assertEqual(m.release("voice", 900), [("stop",)])
        self.assertEqual(m.state, "processing")

    def test_short_tap_latches_and_next_press_stops(self):
        m = DictationMachine(SMART)
        m.press("voice", 0)
        self.assertEqual(m.release("voice", 120), [("latched",)])
        self.assertTrue(m.recording)
        self.assertEqual(m.press("voice", 5000), [("stop",)])
        self.assertEqual(m.release("voice", 5100), [])
        m.finished()
        self.assertEqual(m.state, "idle")

    def test_auto_repeat_is_ignored(self):
        m = DictationMachine(SMART)
        m.press("voice", 0)
        self.assertEqual(m.press("voice", 30), [])
        self.assertEqual(m.press("voice", 60), [])
        self.assertEqual(m.release("voice", 1000), [("stop",)])

    def test_presses_during_processing_are_ignored(self):
        m = DictationMachine(SMART)
        m.press("voice", 0)
        m.release("voice", 800)
        self.assertEqual(m.press("voice", 900), [])
        m.release("voice", 950)
        m.finished()
        self.assertEqual(m.press("voice", 2000), [("start", "voice")])

    def test_other_voice_key_does_not_stop_a_hold(self):
        m = DictationMachine(SMART)
        m.press("voice", 0)
        self.assertEqual(m.press("bars", 100), [])
        self.assertEqual(m.release("bars", 200), [])
        self.assertEqual(m.release("voice", 1000), [("stop",)])

    def test_any_voice_key_stops_latched_recording(self):
        m = DictationMachine(SMART)
        m.press("bars", 0)
        m.release("bars", 100)
        self.assertEqual(m.press("voice", 3000), [("stop",)])
        self.assertEqual(m.action, "bars")

    def test_non_voice_actions_are_ignored(self):
        m = DictationMachine(SMART)
        self.assertEqual(m.press("again", 0), [])
        self.assertEqual(m.state, "idle")


class PauseTests(unittest.TestCase):
    def test_pause_latches_a_held_recording(self):
        m = DictationMachine(HOLD)
        m.press("voice", 0)
        self.assertEqual(m.toggle_pause(), [("latched",), ("pause",)])
        self.assertEqual(m.release("voice", 900), [])
        self.assertEqual(m.toggle_pause(), [("resume",)])
        self.assertEqual(m.press("voice", 5000), [("stop",)])

    def test_pause_without_recording_does_nothing(self):
        self.assertEqual(DictationMachine(SMART).toggle_pause(), [])


class HoldAndToggleTests(unittest.TestCase):
    def test_hold_stops_on_release_even_when_short(self):
        m = DictationMachine(HOLD)
        m.press("voice", 0)
        self.assertEqual(m.release("voice", 50), [("stop",)])

    def test_toggle_needs_second_press(self):
        m = DictationMachine(TOGGLE)
        m.press("voice", 0)
        self.assertEqual(m.release("voice", 2000), [("latched",)])
        self.assertEqual(m.press("voice", 4000), [("stop",)])

    def test_cancel_and_force_stop(self):
        m = DictationMachine(SMART)
        self.assertEqual(m.cancel(), [])
        m.press("voice", 0)
        self.assertEqual(m.cancel(), [("cancel",)])
        self.assertEqual(m.release("voice", 100), [])
        m.finished()
        m.press("voice", 0)
        self.assertEqual(m.force_stop(), [("stop",)])
        self.assertEqual(m.force_stop(), [])

    def test_mode_change(self):
        m = DictationMachine("unknown")
        self.assertEqual(m.mode, SMART)
        m.set_mode(TOGGLE)
        self.assertEqual(m.mode, TOGGLE)
        m.set_mode("bad")
        self.assertEqual(m.mode, TOGGLE)


if __name__ == "__main__":
    unittest.main()
