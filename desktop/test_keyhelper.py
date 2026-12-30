"""The keyboard hook in its own process: the talk between the two sides, and on
Windows the real hook with keys sent by this test."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import keyhelper
import wake

HERE = Path(__file__).resolve().parent
# A hook that plays a short scene instead of listening to the keyboard.
SCENE = """
import os, sys, threading, time
sys.path.insert(0, sys.argv[1])
import keyhelper
class Hook:
    def __init__(self, on_key, on_escape, escape_active, on_typed):
        self.on_key, self.on_escape, self.escape_active, self.on_typed = on_key, on_escape, escape_active, on_typed
    def set_bindings(self, b):
        if b.get(0x7C) == "die": self.on_key("voice", True, 0x7C); time.sleep(.3); os._exit(3)
        if b: self.on_typed(); self.on_key(b[0x7C], True, 0x7C); self.on_key(b[0x7C], False, 0x7C)
    def start(self):
        if MODE == "refused": raise OSError
        def run():
            while not self.escape_active(): time.sleep(.01)
            self.on_escape()
        threading.Thread(target=run, daemon=True).start()
    def stop(self): pass
MODE = sys.argv[2]
if MODE == "broken": sys.exit(1)
sys.exit(keyhelper.serve(sys.argv[-1], Hook))
"""


def wait(what, s=10):
    end = time.monotonic() + s
    while time.monotonic() < end and not what():
        time.sleep(0.01)
    return bool(what())


class Local:
    """Stands for hotkeys.KeyHook in this process."""
    made = []

    def __init__(self, *a):
        self.bindings, self.stopped = {}, False
        Local.made.append(self)

    def set_bindings(self, b): self.bindings = b
    def start(self): pass
    def stop(self): self.stopped = True


class HelperTests(unittest.TestCase):
    def make(self, mode="fine"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        scene = Path(tmp.name) / "scene.py"
        scene.write_text(SCENE, "utf-8")
        self.keys, self.escapes, self.starts, Local.made = [], [], [], []
        old, keyhelper.PAUSES = keyhelper.PAUSES, (0.01, 0.01, 0.01)
        self.addCleanup(setattr, keyhelper, "PAUSES", old)

        def command():
            self.starts.append(1)
            return [sys.executable, str(scene), str(HERE), mode]
        hook = keyhelper.RemoteHook(lambda *a: self.keys.append(a), lambda: self.escapes.append(1),
                                    start=command, local=Local)
        self.addCleanup(hook.stop)
        return hook

    def test_keys_escape_and_typing_arrive(self):
        hook = self.make()
        hook.set_bindings({0x7C: "voice"})      # before the helper is up
        before = time.monotonic()
        hook.start()
        self.assertLess(time.monotonic() - before, 0.2)
        self.assertTrue(hook.ready.wait(10))
        self.assertTrue(wait(lambda: len(self.keys) == 2))
        self.assertEqual(self.keys, [("voice", True, 0x7C), ("voice", False, 0x7C)])
        self.assertGreater(hook.last_typed, before)
        self.assertEqual(self.escapes, [])
        hook.set_escape(True)
        self.assertTrue(wait(lambda: self.escapes == [1]))
        process = hook.process
        hook.stop()
        self.assertTrue(wait(lambda: process.poll() is not None, 5))
        self.assertEqual((len(self.starts), Local.made), (1, []))

    def test_a_helper_that_dies_lets_go_of_the_key_and_comes_back(self):
        hook = self.make()
        hook.start()
        self.assertTrue(hook.ready.wait(10))
        hook.set_bindings({0x7C: "die"})
        self.assertTrue(wait(lambda: ("voice", False, 0x7C) in self.keys))
        hook.set_bindings({0x7C: "again"})
        self.assertTrue(wait(lambda: ("again", True, 0x7C) in self.keys))
        self.assertGreater(len(self.starts), 1)

    def test_falls_back_when_no_helper_can_run(self):
        for mode in ("broken", "refused"):
            hook = self.make(mode)
            hook.set_bindings({1: "voice"})
            hook.start()
            self.assertTrue(wait(lambda: hook.fallback is not None, 20), mode)
            self.assertEqual(hook.fallback.bindings, {1: "voice"})
            self.assertEqual(len(self.starts), 4)
            hook.set_bindings({2: "voice"})
            self.assertEqual(hook.fallback.bindings, {2: "voice"})
            hook.stop()
            self.assertTrue(hook.fallback.stopped)

    def test_versions(self):
        self.assertTrue(wake.older("", "3.4.0"))
        self.assertTrue(wake.older("3.9.2", "3.10.0"))
        self.assertFalse(wake.older("3.4.0", "3.4.0"))
        self.assertFalse(wake.older("4.0.0", "3.4.0"))
        self.assertFalse(wake.older(None, "3.4.0"))  # busy, not old


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class RealHook(unittest.TestCase):
    F20, F19 = 0x83, 0x82

    def press(self, vk):
        import ctypes
        for flags in (0, 2):
            ctypes.windll.user32.keybd_event(vk, 0, flags, 0)

    def test_real_keys_reach_us_even_while_python_is_busy(self):
        import ctypes
        keys = []
        hook = keyhelper.RemoteHook(lambda *a: keys.append(a), lambda: None)
        hook.injected = True
        hook.set_bindings({self.F20: "voice"})
        began = time.monotonic()
        hook.start()
        self.addCleanup(hook.stop)
        self.assertTrue(hook.ready.wait(20))
        print(f"\ntiming: the key helper was ready after {(time.monotonic() - began) * 1000:.0f} ms")
        self.assertIsNone(hook.fallback)
        self.press(self.F20)
        if not wait(lambda: len(keys) == 2, 5):
            self.skipTest("this session does not deliver keys")
        self.assertEqual(keys, [("voice", True, self.F20), ("voice", False, self.F20)])
        self.press(self.F19)
        self.assertTrue(wait(lambda: hook.last_typed > began, 5))
        ours = self.worst_key_press()
        process = hook.process
        hook.stop()
        self.assertTrue(wait(lambda: process.poll() is not None, 5))
        from hotkeys import KeyHook             # for comparison: the hook in the busy program
        local = KeyHook(lambda *a: None, lambda: None, lambda: False)
        local.injected = True
        local.start()
        inside = self.worst_key_press()
        local.stop()
        print(f"timing: while this program is busy a key press takes up to {ours:.0f} ms, with the hook inside it {inside:.0f} ms")
        self.assertLess(ours, 60)

    # Another program types; Python here is stuck for 100 ms at a time.
    TYPIST = """
import ctypes, time
print("up", flush=True)
worst, end = 0, time.perf_counter() + 1.5
while time.perf_counter() < end:
    for flags in (0, 2):
        t = time.perf_counter()
        ctypes.windll.user32.keybd_event(0x82, 0, flags, 0)
        worst = max(worst, time.perf_counter() - t)
    time.sleep(.01)
print(worst * 1000)
"""

    def worst_key_press(self):
        import ctypes
        import subprocess
        nap = ctypes.PyDLL("kernel32").Sleep    # PyDLL keeps the interpreter lock
        typist = subprocess.Popen([sys.executable, "-c", self.TYPIST], stdout=subprocess.PIPE, text=True)
        typist.stdout.readline()
        while typist.poll() is None:
            nap(100)
        return float(typist.communicate()[0])


if __name__ == "__main__":
    unittest.main()
