"""The keyboard hook in a process of its own.

Windows holds back every key stroke, for every program, until the hook has
answered. Inside the main program the hook would have to wait while Python is
busy loading a model or opening the window, and typing would stutter
everywhere. This process does nothing else, so it always answers at once.

``RemoteHook`` is the side used by studio_app.py; ``serve()`` is the helper
itself (``studio_app.py --keys <address>``). They talk through a local pipe
with a one-time key. What the user types is never passed on, only that
something was typed. The helper ends when the pipe does.
"""
import logging
import os
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from multiprocessing.connection import Client, Listener
from pathlib import Path

log = logging.getLogger("studio.keys")
WINDOWS = sys.platform == "win32"
SECRET = "BABEAT_KEYS"          # environment variable with the one-time key
CONNECT_S = 20                  # a cold start right after logging in is slow
PAUSES = (0.2, 1, 3)            # before starting a helper again; then the hook runs in here
STEADY_S = 60                   # a helper that lasted this long was fine


def serve(address, hook=None):
    """The helper process. ``hook``: another class in tests."""
    if hook is None:
        from hotkeys import KeyHook as hook
    secret = bytes.fromhex(os.environ.pop(SECRET))
    alone = threading.Timer(CONNECT_S, os._exit, (1,))  # nobody came
    alone.daemon = True
    alone.start()
    with Listener(address, authkey=secret) as door:
        pipe = door.accept()
    alone.cancel()
    out, escape = queue.SimpleQueue(), [False]
    keys = hook(lambda action, down, vk: out.put(("key", action, down, vk)), lambda: out.put(("escape",)),
                lambda: escape[0], lambda: out.put(("typed", time.monotonic())))

    def send():
        try:
            while True:
                pipe.send(out.get())
        except OSError:
            pass
    try:
        keys.start()
        out.put(("ready",))
    except OSError:
        out.put(("failed",))
    threading.Thread(target=send, daemon=True).start()
    try:
        while True:
            what, value = pipe.recv()
            if what == "bindings":
                keys.set_bindings(value)
            elif what == "escape":
                escape[0] = value
            elif what == "injected":
                keys.injected = value
            elif what == "quit":
                break
    except (EOFError, OSError):
        pass
    keys.stop()
    return 0


def command():
    here = [] if getattr(sys, "frozen", False) else [str(Path(__file__).with_name("studio_app.py"))]
    return [sys.executable, *here, "--keys"]


class RemoteHook:
    """Same use as hotkeys.KeyHook. Starts the helper again if it ends, and
    falls back to a hook in this process if that does not work."""

    def __init__(self, on_key, on_escape, on_failed=lambda: None, start=command, local=None):
        self.on_key, self.on_escape, self.on_failed = on_key, on_escape, on_failed
        self.start_command, self.local = start, local
        self.bindings, self.escape, self.injected = {}, False, False
        self.last_typed = 0.0       # last key the user pressed for another program
        self.held = {}              # vk -> action, so that no key stays down when the helper dies
        self.pipe = self.fallback = self.process = None
        self.ready = threading.Event()
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.thread = None

    # ---------- used by the program ----------
    def start(self):
        """Returns at once; keys work as soon as the helper is up."""
        self.thread = threading.Thread(target=self._run, name="studio-keys", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self._tell("quit", None)    # closing the pipe while it is being read would not reach the helper
        if self.fallback:
            self.fallback.stop()

    def set_bindings(self, bindings):
        if dict(bindings) != self.bindings:
            self.bindings = dict(bindings)
            self._tell("bindings", self.bindings)

    def set_escape(self, on):
        """Whether Esc is ours right now."""
        if bool(on) != self.escape:
            self.escape = bool(on)
            self._tell("escape", self.escape)

    def _tell(self, what, value):
        if self.fallback and what == "bindings":
            self.fallback.set_bindings(value)
        with self.lock:
            if self.pipe:
                try:
                    self.pipe.send((what, value))
                except OSError:
                    pass  # it is gone; the next one is told everything

    # ---------- the helper's life ----------
    def _run(self):
        failed = 0
        while not self.stopping.is_set():
            began = time.monotonic()
            try:
                self._once()
            except Exception as exc:
                log.warning("key helper: %s", type(exc).__name__)
            self.ready.clear()
            self._let_go()
            if self.stopping.is_set():
                return
            failed = 1 if time.monotonic() - began > STEADY_S else failed + 1
            if failed > len(PAUSES):
                break
            log.warning("key helper ended, starting it again")
            self.stopping.wait(PAUSES[failed - 1])
        if not self.stopping.is_set():
            self._here()

    def _once(self):
        name = f"BabeaT-Keys-{os.getpid()}-{secrets.token_hex(8)}"
        address = "\\\\.\\pipe\\" + name if WINDOWS else os.path.join(tempfile.gettempdir(), name)
        secret = secrets.token_bytes(32)
        flags = dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.ABOVE_NORMAL_PRIORITY_CLASS) if WINDOWS else {}
        self.process = process = subprocess.Popen(
            [*self.start_command(), address], env=os.environ | {SECRET: secret.hex()}, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        pipe, end = None, time.monotonic() + CONNECT_S
        try:
            while pipe is None:
                try:
                    pipe = Client(address, authkey=secret)
                except (FileNotFoundError, ConnectionRefusedError):
                    if process.poll() is not None or time.monotonic() > end or self.stopping.wait(0.03):
                        raise
            with self.lock:
                if self.stopping.is_set():
                    return
                self.pipe = pipe
                for message in (("injected", self.injected), ("bindings", self.bindings), ("escape", self.escape)):
                    pipe.send(message)
            while True:
                self._heard(*pipe.recv())
        except (EOFError, OSError):
            if not self.stopping.is_set():
                raise
        finally:
            with self.lock:
                self.pipe = None
            if pipe:
                pipe.close()
            try:
                process.wait(3)
            except subprocess.TimeoutExpired:
                process.kill()

    def _heard(self, what, *values):
        if what == "key":
            action, down, vk = values
            if down:
                self.held[vk] = action
            else:
                self.held.pop(vk, None)
            self.on_key(action, down, vk)
        elif what == "typed":
            self.last_typed = values[0]
        elif what == "escape":
            self.on_escape()
        elif what == "ready":
            self.ready.set()
            log.info("key helper ready")
        elif what == "failed":
            raise OSError("no hook")

    def _let_go(self):
        held, self.held = self.held, {}
        for vk, action in held.items():
            self.on_key(action, False, vk)

    def _here(self):
        """Better a hook that may lag than keys that do nothing."""
        log.error("key helper does not start, using the hook in this process")
        local = self.local
        if local is None:
            from hotkeys import KeyHook as local
        hook = local(self.on_key, self.on_escape, lambda: self.escape, self._typed)
        hook.set_bindings(self.bindings)
        try:
            hook.start()
        except OSError:
            self.on_failed()
            return
        self.fallback = hook
        hook.set_bindings(self.bindings)
        self.ready.set()

    def _typed(self):
        self.last_typed = time.monotonic()
