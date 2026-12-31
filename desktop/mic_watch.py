"""Is a program using CABLE Output right now?

Over Bluetooth the keyboard is no Windows microphone, so meeting programs and
browsers listen to VB-CABLE and Studio has to feed it. This tells Studio when.
Windows is asked for the state of the audio sessions only; no sound is read.
"""
import ctypes
import os
import sys
from contextlib import contextmanager

QUIET_S = 10.0   # programs let go of the microphone for a moment: the call is not over at once
KEEP_S = 300.0   # stay on air this long after the last use, so that the next one has sound at once
RETRY_S = 6.0    # the keyboard was asleep or away: try again this often


def is_cable(name):
    """The playback end of VB-CABLE. A fresh installation may still call it
    "Speakers" in the language of Windows; the 16 channel end is another one."""
    low = name.lower()
    return low.startswith("cable input (vb-audio") or (low.endswith("(vb-audio virtual cable)") and "16" not in low)


def output_name(cable):
    """The microphone other programs see for the cable Studio plays into."""
    return "cable output " + cable[cable.index("("):].lower()


class Decide:
    """When to go on air by ourselves. Pure logic; ``now`` is in seconds."""

    def __init__(self):
        self.held = False      # the user switched it off during this call
        self.last_use = None
        self.over = True       # the last call has ended
        self.retry_at = 0.0

    def switched(self, on, in_use):
        """The user used the switch."""
        self.held = not on and in_use

    def failed(self, now):
        self.retry_at = now + RETRY_S

    def step(self, now, in_use, running, auto, keep=KEEP_S):
        """-> "start", "over" (the call ended), "stop" (nobody came back) or None"""
        if in_use:
            self.last_use, self.over = now, False
            return "start" if not running and not self.held and now >= self.retry_at else None
        self.retry_at = 0.0
        quiet = now - self.last_use if self.last_use is not None else keep
        if quiet < QUIET_S:
            return None
        self.held = False
        if running and not auto:
            return None
        if not self.over:
            self.over = True
            return "over"
        return "stop" if running and quiet >= keep else None


# ---------- Windows ----------
class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        import uuid
        super().__init__()
        ctypes.memmove(ctypes.byref(self), uuid.UUID(text).bytes_le, 16)


class _KEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_uint16), ("pad", ctypes.c_uint16 * 3), ("text", ctypes.c_wchar_p), ("more", ctypes.c_void_p)]


ENUMERATOR = "BCDE0395-E52F-467C-8E3D-C4579291692E"
I_ENUMERATOR = "A95664D2-9614-4F35-A746-DE8DB63617E6"
I_SESSIONS = "77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"    # IAudioSessionManager2
I_CONTROL2 = "BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"    # IAudioSessionControl2
FRIENDLY_NAME = ("A45C254E-DF1C-4EFD-8020-67D146A850E0", 14)
CAPTURE, ACTIVE_DEVICE, CLSCTX_ALL, SESSION_ACTIVE = 1, 1, 23, 1


class _Com:
    """A COM pointer called by position in its method table."""

    def __init__(self, pointer):
        self.p = pointer

    def __call__(self, index, *args):
        table = ctypes.cast(self.p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        kinds = [ctypes.c_void_p] + [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
        code = ctypes.WINFUNCTYPE(ctypes.c_int32, *kinds)(table[index])(self.p, *args)
        if code < 0:
            raise OSError(f"audio call {index} failed: {code & 0xFFFFFFFF:#010x}")
        return code

    @contextmanager
    def get(self, index, *args):
        out = ctypes.c_void_p()
        self(index, *args, ctypes.byref(out))
        child = _Com(out)
        try:
            yield child
        finally:
            child.release()

    def number(self, index, kind=ctypes.c_int32):
        out = kind()
        self(index, ctypes.byref(out))
        return out.value

    def release(self):
        table = ctypes.cast(self.p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)(table[2])(self.p)


def _name(device, ole32):
    with device.get(4, ctypes.c_uint32(0)) as store:
        key, value = _KEY(_GUID(FRIENDLY_NAME[0]), FRIENDLY_NAME[1]), _VARIANT()
        store(5, ctypes.byref(key), ctypes.byref(value))
        try:
            return (value.text or "") if value.vt == 31 else ""
        finally:
            ole32.PropVariantClear(ctypes.byref(value))


def users(name):
    """Process ids recording from the microphone ``name`` (lower case) now.
    None: there is no such microphone. Raises OSError if Windows refuses."""
    if sys.platform != "win32":
        return None
    ole32 = ctypes.WinDLL("ole32")
    started = ole32.CoInitializeEx(None, 0) >= 0
    try:
        pointer = ctypes.c_void_p()
        code = ole32.CoCreateInstance(ctypes.byref(_GUID(ENUMERATOR)), None, CLSCTX_ALL,
                                      ctypes.byref(_GUID(I_ENUMERATOR)), ctypes.byref(pointer))
        if code < 0:
            raise OSError(f"no audio service: {code & 0xFFFFFFFF:#010x}")
        root = _Com(pointer)
        try:
            with root.get(3, ctypes.c_uint32(CAPTURE), ctypes.c_uint32(ACTIVE_DEVICE)) as devices:
                for i in range(devices.number(3, ctypes.c_uint32)):
                    with devices.get(4, ctypes.c_uint32(i)) as device:
                        if _name(device, ole32).lower() == name:
                            return _recording(device)
        finally:
            root.release()
        return None
    finally:
        if started:
            ole32.CoUninitialize()


def _recording(device):
    found = []
    with device.get(3, ctypes.byref(_GUID(I_SESSIONS)), ctypes.c_uint32(CLSCTX_ALL), None) as manager:
        with manager.get(5) as sessions:
            for i in range(sessions.number(3)):
                with sessions.get(4, ctypes.c_int32(i)) as session:
                    if session.number(3) != SESSION_ACTIVE:
                        continue
                    with session.get(0, ctypes.byref(_GUID(I_CONTROL2))) as control:
                        pid = control.number(14, ctypes.c_uint32)
                    if pid != os.getpid():
                        found.append(pid)
    return found
