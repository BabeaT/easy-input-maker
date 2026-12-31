"""The window's life with the real web engine and a pretended computer: kept
ready in the background, shown at once, rebuilt after a crash. Needs PySide6;
run it by itself: python test_window.py"""
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
os.environ["BABEAT_DATA_DIR"] = tempfile.mkdtemp(prefix="studio-window-")
import test_services as base  # noqa: E402

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
except ImportError:
    raise unittest.SkipTest("needs PySide6") from None


class Deps(base.FakeDeps):
    def __init__(self, on_link=None):
        super().__init__()

    def place(self, target): return None


class Hook:
    last_typed = 0.0

    def __init__(self, *a): self.escape, self.stopped = False, False
    def set_bindings(self, b): pass
    def set_escape(self, on): self.escape = on
    def start(self): pass
    def stop(self): self.stopped = True


for name, what in (("deps_win", dict(WinDeps=Deps)), ("keyhelper", dict(RemoteHook=Hook))):
    module = types.ModuleType(name)
    module.__dict__.update(what)
    sys.modules[name] = module
import studio_app  # noqa: E402

QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
qt = QApplication.instance() or QApplication(["studio"])
qt.setQuitOnLastWindowClosed(False)
studio_app.PREPARE_MS = 50


def wait(what, s=30):
    end = time.monotonic() + s
    while time.monotonic() < end and not what():
        qt.processEvents()
        time.sleep(0.005)
    return bool(what())


class WindowTests(unittest.TestCase):
    def make(self, show=False):
        studio_app.core.DATA = Path(tempfile.mkdtemp(prefix="studio-window-"))  # one database for one program
        app = studio_app.StudioApp(qt, show)
        self.addCleanup(lambda: (app.quit(), wait(lambda: app.window is None, 10)))
        return app

    def js(self, app, code):
        got = []
        app.view.page().runJavaScript(code, 0, got.append)
        self.assertTrue(wait(lambda: got, 10))
        return got[0]

    def test_ready_in_the_background_then_shown_at_once(self):
        app = self.make()
        self.assertIsNone(app.window)
        self.assertTrue(wait(lambda: app.page_up))
        self.assertFalse(app.window.isVisible())
        self.assertIsNone(app.splash)
        window, began = app.window, time.monotonic()
        app.show_window("rules")
        took = (time.monotonic() - began) * 1000
        self.assertTrue(window.isVisible())
        self.assertIsNone(app.splash)
        print(f"\ntiming: a prepared window took {took:.0f} ms to show")
        self.assertTrue(wait(lambda: self.js(app, "current") == "rules"))
        window.close()
        self.assertFalse(window.isVisible())
        wait(lambda: False, 0.3)
        app.show_window()
        self.assertIs(app.window, window)       # the same one, not a new one
        self.assertTrue(window.isVisible())

    def test_a_click_before_it_is_ready_gets_a_picture_and_then_the_page_asked_for(self):
        app = self.make()
        app.show_window("prep")
        self.assertIsNotNone(app.splash)
        self.assertTrue(app.splash.isVisible())
        self.assertFalse(app.window.isVisible())
        first = app.window
        app.show_window("prep")                 # an impatient second click
        self.assertIs(app.window, first)
        self.assertTrue(wait(lambda: app.window.isVisible()))
        self.assertTrue(app.page_up)
        self.assertIsNone(app.splash)
        self.assertTrue(wait(lambda: self.js(app, "current+PREP.page") == "rulestrue"))

    def test_a_page_that_never_comes_does_not_keep_the_window_away(self):
        old, studio_app.PAGE_WAIT_MS = studio_app.PAGE_WAIT_MS, 50
        try:
            app = self.make()
            app.page_ready = lambda: None
            app.show_window()
            self.assertTrue(wait(lambda: app.window.isVisible(), 10))
            self.assertIsNone(app.splash)
        finally:
            studio_app.PAGE_WAIT_MS = old

    def test_a_crashed_page_comes_back(self):
        app = self.make(show=True)
        self.assertTrue(wait(lambda: app.window.isVisible() and app.page_up))
        dead = app.window
        app.page_died()
        self.assertIsNot(app.window, dead)
        self.assertTrue(wait(lambda: app.window.isVisible() and app.page_up))
        app.window.close()
        app.page_died()                         # hidden: made again when it is needed
        self.assertIsNone(app.window)
        app.show_window()
        self.assertTrue(wait(lambda: app.window.isVisible() and app.page_up))

    def test_a_page_that_dies_while_the_user_waits(self):
        app = self.make()
        app.build_window = lambda: setattr(app, "window", None)
        told = []
        app.tell = lambda text, *a: told.append(text)
        app.show_window("rules")
        for n in range(3):
            self.assertIsNotNone(app.splash)
            self.assertEqual(told, [])
            app.page_died()
        self.assertIsNone(app.splash)           # it does not hang there forever
        self.assertEqual(len(told), 1)

    def test_short_of_memory_it_is_given_back(self):
        old, studio_app.roomy = studio_app.roomy, lambda: False
        wait_ms, studio_app.FREE_WEB_MS = studio_app.FREE_WEB_MS, 50
        try:
            app = self.make()
            self.assertTrue(wait(lambda: app.studio.engine_state == "ready"))
            wait(lambda: False, 0.5)
            self.assertIsNone(app.window)
            app.show_window()
            self.assertTrue(wait(lambda: app.window.isVisible()))
            app.window.close()
            self.assertTrue(wait(lambda: app.window is None, 5))
        finally:
            studio_app.roomy, studio_app.FREE_WEB_MS = old, wait_ms

    def test_esc_belongs_to_us_only_while_there_is_something_to_stop(self):
        app = self.make()
        self.assertTrue(wait(lambda: app.studio.engine_state == "ready"))
        app.on_key("voice", True, 0x7C)
        self.assertTrue(wait(lambda: app.hook.escape, 5))
        app.on_escape()
        self.assertTrue(wait(lambda: not app.hook.escape, 5))

    def test_the_bar_says_once_that_the_microphone_is_on(self):
        app = self.make()
        said = []
        app.capsule.done = said.append
        app.capsule.warn = lambda tag, msg, *a: said.append(msg)

        def news(users, on=True, muted=False):
            app.on_core("meeting", json.dumps(dict(on=on, on_air=on, auto=on, muted=muted, users=users)))
        for users in (["chrome"], [], ["chrome"], [], ["wemeetapp"]):
            news(users)
        self.assertEqual(said, ["会议麦克风已接通"])
        news([])
        news([], muted=True)
        news(["chrome"], muted=True)            # a call that starts silent is worth a word
        self.assertEqual(len(said), 2)
        self.assertIn("静音", said[1])
        news([], on=False)
        news(["chrome"])                        # it was off, so it is news again
        self.assertEqual(said[2:], ["会议麦克风已接通"])

    def test_quit_is_gone_from_the_screen_at_once(self):
        app = self.make(show=True)
        self.assertTrue(wait(lambda: app.window.isVisible()))
        real = app.studio.close
        app.studio.close = lambda: (time.sleep(1), real())
        began = time.monotonic()
        app.quit()
        self.assertLess(time.monotonic() - began, 0.3)
        self.assertFalse(app.window.isVisible() or app.tray.isVisible())
        self.assertTrue(app.hook.stopped)
        self.assertTrue(wait(lambda: app.window is None, 5))

    def test_knocks_at_the_door(self):
        door = studio_app.Door()
        seen = []
        for word in ("show", "hello"):
            door.act(word)                      # before the program is up
        door.open_for(types.SimpleNamespace(show_window=lambda: seen.append("show"), quit=lambda: seen.append("quit")))
        self.assertEqual(seen, ["show"])
        from PySide6.QtNetwork import QLocalSocket
        guest = QLocalSocket()
        guest.connectToServer(studio_app.APP_KEY)
        self.assertTrue(wait(lambda: guest.state() == QLocalSocket.ConnectedState, 5))
        guest.write(b"quit")
        self.assertTrue(wait(lambda: guest.bytesAvailable(), 5))
        self.assertEqual(bytes(guest.readAll()).decode(), studio_app.VERSION)
        self.assertEqual(seen, ["show", "quit"])
        door.server.close()


if __name__ == "__main__":
    done = unittest.main(exit=False, verbosity=2).result
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if done.wasSuccessful() else 1)  # the web engine may crash while Python clears up
