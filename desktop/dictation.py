"""Opt-in Windows hotkey and foreground-bound text delivery."""
import ctypes
from ctypes import wintypes
import win32gui
import win32process

USER = ctypes.WinDLL("user32",use_last_error=True)
HOTKEY_ID = 0x4256
WM_HOTKEY = 0x312
USER.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG),wintypes.HWND,wintypes.UINT,wintypes.UINT,wintypes.UINT]
USER.RegisterHotKey.argtypes = [wintypes.HWND,ctypes.c_int,wintypes.UINT,wintypes.UINT]
USER.UnregisterHotKey.argtypes = [wintypes.HWND,ctypes.c_int]


def register():
    return bool(USER.RegisterHotKey(None,HOTKEY_ID,0x4000|2|4,0x78))


def release():
    USER.UnregisterHotKey(None,HOTKEY_ID)


def pressed():
    msg=wintypes.MSG()
    return (USER.PeekMessageW(ctypes.byref(msg),None,WM_HOTKEY,WM_HOTKEY,1)
            and msg.wParam==HOTKEY_ID)


def listen(stop,events):
    if not register():
        events.put(("hotkey_error",None))
        return
    try:
        while not stop.wait(.035):
            if pressed(): events.put(("toggle",target()))
    finally:
        release()


def target():
    window=win32gui.GetForegroundWindow()
    if not window: return None
    thread,pid=win32process.GetWindowThreadProcessId(window)
    info=wintypes.GUITHREADINFO() if hasattr(wintypes,"GUITHREADINFO") else Focus()
    info.cbSize=ctypes.sizeof(info)
    if not USER.GetGUIThreadInfo(thread,ctypes.byref(info)) or not info.hwndFocus:
        return None
    return (window,pid,info.hwndFocus)


class Focus(ctypes.Structure):
    _fields_=[("cbSize",wintypes.DWORD),("flags",wintypes.DWORD)]+[
        (name,wintypes.HWND) for name in ("hwndActive","hwndFocus","hwndCapture","hwndMenuOwner","hwndMoveSize","hwndCaret")
    ]+[("rcCaret",wintypes.RECT)]


class Keyboard(ctypes.Structure):
    _fields_=[("vk",wintypes.WORD),("scan",wintypes.WORD),("flags",wintypes.DWORD),
              ("time",wintypes.DWORD),("extra",ctypes.c_size_t)]


class Payload(ctypes.Union):
    _fields_=[("key",Keyboard),("padding",ctypes.c_byte*(32 if ctypes.sizeof(ctypes.c_void_p)==8 else 24))]


class Input(ctypes.Structure):
    _fields_=[("kind",wintypes.DWORD),("payload",Payload)]


def deliver(text,original):
    if not text or not original or original != target(): return False
    if any(USER.GetAsyncKeyState(k)&0x8000 for k in (16,17,18,91,92)): return False
    # Avoid synthetic Enter, Tab and other control characters. Never submit.
    flat="".join(c if c.isprintable() else " " for c in text)
    raw=flat.encode("utf-16-le")
    if len(raw)>8192: return False
    events=(Input*len(raw))()
    for i in range(0,len(raw),2):
        for j in (0,1):
            events[i+j].kind=1
            events[i+j].payload.key=Keyboard(0,int.from_bytes(raw[i:i+2],"little"),4|2*j,0,0)
    if original != target(): return False
    return USER.SendInput(len(events),events,ctypes.sizeof(Input))==len(events)
