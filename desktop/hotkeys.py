"""Windows low-level keyboard hook for trigger keys.

Only keys present in ``bindings`` are claimed; they are swallowed so they never
reach other programs (for example right Win would otherwise open Start).
Esc is claimed only while ``escape_active()`` is true. Synthetic input
(our own paste keystrokes) is ignored. Callbacks run on the hook thread and
must return quickly: the caller should only queue/emit. Every key stroke on
the computer waits for this callback, so it runs in a small process of its own
(keyhelper.py).
"""
import ctypes
import threading
from ctypes import wintypes

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_QUIT, WM_TIMER = 0x100, 0x101, 0x104, 0x105, 0x12, 0x113
REHOOK_MS = 5000
LLKHF_INJECTED = 0x10
VK_ESCAPE = 0x1B
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


def _user32():
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    u.SetWindowsHookExW.restype = wintypes.HHOOK
    u.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    u.CallNextHookEx.restype = LRESULT
    u.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    u.SetTimer.restype = ctypes.c_size_t
    return u


class KeyHook:
    def __init__(self, on_key, on_escape, escape_active, on_typed=lambda: None):
        self.on_key = on_key            # (action, is_down, vk)
        self.on_escape = on_escape      # ()
        self.escape_active = escape_active
        self.bindings = {}
        self.held = set()
        self.on_typed = on_typed        # () the user pressed a key for another program
        self.injected = False           # tests only: also hear keys sent by programs
        self.thread = None
        self.thread_id = None
        self.ready = threading.Event()
        self.error = None
        self._proc = None
        self._u = None

    def set_bindings(self, bindings):
        self.held = set()
        self.bindings = dict(bindings)  # replaced atomically; read by the hook thread

    def start(self):
        self.thread = threading.Thread(target=self._run, name="studio-key-hook", daemon=True)
        self.thread.start()
        self.ready.wait(3)
        if self.error:
            raise self.error

    def stop(self):
        if self.thread_id and self._u:
            self._u.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)

    def _run(self):
        u = self._u = _user32()
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetModuleHandleW.restype = wintypes.HMODULE
        self.thread_id = k32.GetCurrentThreadId()
        self._proc = HOOKPROC(self._callback)  # keep a reference for the hook's lifetime
        module = k32.GetModuleHandleW(None)
        hook = u.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, module, 0)
        if not hook:
            self.error = OSError("无法安装键盘钩子")
            self.ready.set()
            return
        self.ready.set()
        # Windows silently drops a low-level hook whose callback once exceeds
        # LowLevelHooksTimeout (e.g. while native code holds the GIL). Re-install
        # it periodically while no claimed key is held, so triggers recover.
        u.SetTimer(None, 0, REHOOK_MS, None)
        msg = wintypes.MSG()
        try:
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_TIMER and msg.hWnd is None:
                    if not self.held:
                        fresh = u.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, module, 0)
                        if fresh:
                            u.UnhookWindowsHookEx(hook)
                            hook = fresh
                    continue
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
        finally:
            u.UnhookWindowsHookEx(hook)

    def _callback(self, code, wparam, lparam):
        try:
            if code == 0:
                kb = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if self.injected or not kb.flags & LLKHF_INJECTED:
                    vk = kb.vkCode
                    down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    action = self.bindings.get(vk)
                    if action:
                        if down:
                            if vk not in self.held:
                                self.held.add(vk)
                                self.on_key(action, True, vk)
                        else:
                            self.held.discard(vk)
                            self.on_key(action, False, vk)
                        return 1
                    if vk == VK_ESCAPE and down and self.escape_active():
                        self.on_escape()
                        return 1
                    if down:
                        self.on_typed()
        except Exception:
            pass  # never let an exception break system keyboard input
        return self._u.CallNextHookEx(None, code, wparam, lparam)
