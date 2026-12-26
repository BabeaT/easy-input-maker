"""Checks that need real Windows APIs but no microphone, keyboard or models."""
import os
import subprocess
import sys
import unittest


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsTests(unittest.TestCase):
    def test_every_windows_module_imports(self):
        import audio_engine, ble_link, deps_win, dictation, hotkeys, inserter, keyboard_link  # noqa: F401, E401
        import studio_app  # noqa: F401

    def test_process_facts(self):
        import ctypes
        import inserter
        exe, elevated = inserter._process_facts(os.getpid())
        self.assertIn("python", exe)
        self.assertEqual(elevated, bool(ctypes.windll.shell32.IsUserAnAdmin()))
        self.assertEqual(inserter._own_elevation(), elevated)
        self.assertFalse(inserter.blocked({"elevated": False}))
        self.assertEqual(inserter._process_facts(0xFFFFFFF0), ("", False))

    def test_clipboard_roundtrip_and_line_marker(self):
        import inserter
        import win32clipboard as cb
        try:
            inserter.set_text("原来的内容")
        except OSError:
            self.skipTest("no clipboard in this session")
        snap = inserter.snapshot()
        inserter.set_text("x = 1\n")
        self.assertEqual(inserter.get_text(), "x = 1\n")
        self.assertFalse(inserter._copied_line("code.exe", "x = 1\n"))
        cb.OpenClipboard(None)
        cb.SetClipboardData(cb.RegisterClipboardFormat("Chromium Web Custom MIME Data Format"),
                            '{"isFromEmptySelection":true}'.encode("utf-16-le"))
        cb.CloseClipboard()
        self.assertTrue(inserter._copied_line("code.exe", "x = 1\n"))
        inserter.restore(snap)
        self.assertEqual(inserter.get_text(), "原来的内容")

    def test_documents_folder_and_devices(self):
        from deps_win import WinDeps
        deps = WinDeps()
        self.assertTrue(deps.documents().is_absolute())
        self.assertIsInstance(deps.devices()["mics"], list)
        self.assertTrue(deps.default_source(False))
        self.assertEqual(deps.usb_keyboards(), deps.usb_keyboards())
        deps.close()

    def test_device_list_can_be_read_again(self):
        import time
        import audio_engine as audio
        before = [d["name"] for _, d in audio.wasapi_devices()]
        began = time.perf_counter()
        self.assertTrue(audio.rescan())
        print(f"\ntiming: reading the sound devices again took {(time.perf_counter() - began) * 1000:.0f} ms")
        self.assertEqual([d["name"] for _, d in audio.wasapi_devices()], before)

    def test_second_start_only_wakes_the_first(self):
        import threading
        import time
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtNetwork import QLocalServer
        import wake
        app = QCoreApplication.instance() or QCoreApplication([])
        name, wake.APP_KEY = wake.APP_KEY, "BabeaT-Studio-test"
        try:
            self.assertFalse(wake.wake_running())
            server = QLocalServer()
            self.assertTrue(server.listen(wake.APP_KEY))
            woken = []
            thread = threading.Thread(target=lambda: woken.append(wake.wake_running()))
            thread.start()
            end = time.monotonic() + 5
            while time.monotonic() < end and not server.hasPendingConnections():
                app.processEvents()
                time.sleep(0.01)  # lets the thread run; waitForNewConnection() would not
            self.assertTrue(server.hasPendingConnections())
            thread.join(3)
            self.assertEqual(woken, [True])
            server.close()
        finally:
            wake.APP_KEY = name
            app.processEvents()

    def test_key_hook_installs_and_stops(self):
        from hotkeys import KeyHook
        hook = KeyHook(lambda *a: None, lambda: None, lambda: False)
        hook.start()
        hook.stop()
        hook.thread.join(3)
        self.assertFalse(hook.thread.is_alive())

    def test_powershell_scripts_parse(self):
        here = os.path.dirname(os.path.abspath(__file__))
        for name in sorted(f for f in os.listdir(here) if f.endswith(".ps1")):
            code = ("$e=$null;[void][Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e);"
                    "if($e){$e|Out-String;exit 1}" % os.path.join(here, name).replace("'", "''"))
            out = subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, name + out.stdout)


if __name__ == "__main__":
    unittest.main()
