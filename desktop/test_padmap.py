import unittest

import padmap


class PadMapTests(unittest.TestCase):
    def test_roundtrip_for_every_fixed_action(self):
        for action, (_, _, wire) in padmap.ACTIONS.items():
            if wire is None:
                continue
            self.assertEqual(padmap.decode(padmap.encode(action))["action"], action)

    def test_voice_actions_use_dedicated_function_keys(self):
        self.assertEqual(padmap.encode("voice"), {"hotkey": "F13"})
        self.assertEqual(padmap.encode("mute"), {"hotkey": "F17"})

    def test_parameterised_actions(self):
        self.assertEqual(padmap.encode("hotkey", "Ctrl+Shift+A"), {"hotkey": "Ctrl+Shift+A"})
        self.assertEqual(padmap.decode({"hotkey": "Ctrl+Shift+A"})["param"], "Ctrl+Shift+A")
        self.assertEqual(padmap.encode("text", "你好"), {"text": "你好"})
        for bad in ("", "Ctrl+", "Hyper+A", "Ctrl+Ctrl+A", "F25"):
            with self.assertRaises(ValueError):
                padmap.encode("hotkey", bad)
        with self.assertRaises(ValueError):
            padmap.encode("text", "两行\n文字")
        with self.assertRaises(ValueError):
            padmap.encode("fly")

    def test_factory_and_unknown_values(self):
        self.assertEqual(padmap.decode("voice_ptt_hold")["kind"], "voice")
        self.assertEqual(padmap.decode("host_action:" + "0" * 36)["action"], "legacy")
        self.assertEqual(padmap.decode("scroll_axis_toggle")["action"], "other")

    def test_knob_setups_are_recognized(self):
        for name, k in padmap.KNOBS.items():
            encoder = {x: k[x] for x in ("left", "right", "press")} | {"scroll": {"mode": k["mode"]}}
            self.assertEqual(padmap.decode_knob(encoder), name)
        self.assertEqual(padmap.decode_knob({"press": "scroll_axis_toggle"}), "scroll")
        self.assertEqual(padmap.decode_knob({"press": "copy"}), "other")

    def test_trigger_bindings(self):
        b = padmap.bindings(padmap.DEFAULT_TRIGGERS)
        self.assertEqual(b[0x7C], "voice")   # F13
        self.assertEqual(b[0x80], "mute")    # F17
        self.assertEqual(b[0x5C], "voice")   # right Win from factory KEY1
        self.assertEqual(padmap.bindings({"F13": "none", "NOPE": "voice"}), {})
        self.assertEqual(padmap.TRIGGER_KEYS["F24"], 0x87)


if __name__ == "__main__":
    unittest.main()
