"""Checks that need real Windows APIs but no microphone, keyboard or models."""
import os
import subprocess
import sys
import unittest

import wake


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

    # What a running Studio does when another start knocks. "": as before 3.4.0.
    RUNNING = """
import sys
from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtNetwork import QLocalServer
app = QCoreApplication([])
server, guests = QLocalServer(), []
def come():
    guest = server.nextPendingConnection()
    guests.append(guest)
    if not sys.argv[2]:
        guest.close()
        return
    def read():
        word = bytes(guest.readAll()).decode()
        if word:
            guest.write(sys.argv[2].encode())
            guest.flush()
            if word == "quit":
                QTimer.singleShot(300, app.quit)
    guest.readyRead.connect(read)
    read()
server.newConnection.connect(come)
assert server.listen(sys.argv[1])
print("up", flush=True)
app.exec()
"""

    def running(self, version):
        process = subprocess.Popen([sys.executable, "-c", self.RUNNING, wake.APP_KEY, version], stdout=subprocess.PIPE)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(process.stdout.readline().strip(), b"up")
        return process

    def test_one_studio_at_a_time(self):
        self.addCleanup(setattr, wake, "APP_KEY", wake.APP_KEY)
        wake.APP_KEY = f"BabeaT-Studio-test-{os.getpid()}"
        asked = []

        def ask(answer, version):
            asked.append(answer)
            return True
        self.assertEqual(wake.talk("show"), (None, 0))
        same = self.running("3.4.0")
        self.assertEqual(wake.talk("hello"), ("3.4.0", same.pid))
        self.assertEqual(wake.claim("3.4.0", ask=ask), "")
        self.assertEqual(wake.claim("3.3.9", ask=ask), "")      # the running one is newer
        self.assertEqual(asked, [])
        self.assertEqual(wake.claim("3.5.0", ask=lambda *a: False), "")
        self.assertIsNone(same.poll())
        self.assertEqual(wake.claim("3.5.0", ask=ask), "replaced")
        self.assertEqual(same.wait(5), 0)                       # it left by itself
        silent = self.running("")
        self.assertEqual(wake.claim("3.5.0", tray=True, ask=ask), "")
        self.assertEqual(wake.talk("show")[0], "")
        wake.stop_running(5)
        self.assertEqual(silent.wait(5), 1)                     # it had to be ended
        self.assertEqual(asked, ["3.4.0"])

    def test_places(self):
        import places
        self.assertTrue(places.local_appdata().is_dir())
        self.assertEqual(places.inside(), "")
        self.assertIsInstance(places.homes(), list)

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"), "changes what Windows starts")
    def test_autostart_looks_where_this_run_does(self):
        import winreg
        import deps_win
        deps = deps_win.WinDeps()
        self.addCleanup(deps.close)
        self.addCleanup(deps.set_autostart, False)
        self.assertFalse(deps.mend_autostart())
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, deps_win.RUN_KEY) as key:
            script = os.path.join(os.path.dirname(os.path.abspath(deps_win.__file__)), "studio_app.py")
            old = f'"pythonw.exe" "{script}" --tray'
            os.environ["BABEAT_DATA_DIR"] = "D:\\some where"
            try:
                winreg.SetValueEx(key, deps_win.RUN_NAME, 0, winreg.REG_SZ, old)
                self.assertTrue(deps.mend_autostart())
                self.assertIn('--tray --data-dir "D:\\some where"', winreg.QueryValueEx(key, deps_win.RUN_NAME)[0])
                self.assertFalse(deps.mend_autostart())
                other = '"C:\\Programs\\BabeaTStudio.exe" --tray'    # the installed one stays in charge
                winreg.SetValueEx(key, deps_win.RUN_NAME, 0, winreg.REG_SZ, other)
                self.assertFalse(deps.mend_autostart())
                self.assertEqual(winreg.QueryValueEx(key, deps_win.RUN_NAME)[0], other)
            finally:
                del os.environ["BABEAT_DATA_DIR"]

    def test_key_hook_installs_and_stops(self):
        from hotkeys import KeyHook
        hook = KeyHook(lambda *a: None, lambda: None, lambda: False, lambda: None)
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
