"""Put text where the cursor was (Windows).

Default: paste through the clipboard, then restore the user's clipboard and
mark our temporary content as excluded from Win+V history and cloud sync.
If the target window lost focus, or runs as administrator, nothing is pasted: the text is left on the
clipboard so the user can paste it with Ctrl+V. Never sends Enter unless the
user enabled it. Nothing here logs text.
"""
import ctypes
import time
from ctypes import wintypes

import win32api
import win32clipboard as cb
import win32con
import win32gui
import win32process

import apps
from dictation import Input, Keyboard

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
k32.GetCurrentProcess.restype = wintypes.HANDLE
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                           ctypes.POINTER(wintypes.DWORD)]
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN, VK_RETURN, VK_C, VK_V = 16, 17, 18, 91, 92, 13, 0x43, 0x56
VK_INSERT, VK_Z = 0x2D, 0x5A
KEYEVENTF_EXTENDEDKEY = 1
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x800, 0x1000
PROCESS_QUERY_LIMITED_INFORMATION, TOKEN_QUERY, TOKEN_ELEVATION, ERROR_ACCESS_DENIED = 0x1000, 8, 20, 5
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 2, 4
# Only common, self-contained formats are saved and restored. Reading every
# format would force Office to render dozens of delayed formats and would
# restore stale OLE objects whose owner is gone.
KEEP_FORMATS = {13, 8}  # CF_UNICODETEXT, CF_DIB
KEEP_NAMES = ("HTML Format", "Rich Text Format", "PNG")
PRIVATE_FORMATS = (("ExcludeClipboardContentFromMonitorProcessing", b"\x00"),
                   ("CanIncludeInClipboardHistory", b"\x00\x00\x00\x00"),
                   ("CanUploadToCloudClipboard", b"\x00\x00\x00\x00"))


def _process_facts(pid):
    """(exe name, elevated). Windows blocks synthetic keys from a normal
    program into an elevated one without reporting any error."""
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return "", ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        ok = k32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
        return (buffer.value.rsplit("\\", 1)[-1].lower() if ok else ""), _elevated(handle)
    finally:
        k32.CloseHandle(handle)


def _elevated(process):
    """Only a clear answer counts: when in doubt we still try to paste."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        value, size = wintypes.DWORD(), wintypes.DWORD()
        ok = advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(value), ctypes.sizeof(value),
                                          ctypes.byref(size))
        return bool(ok and value.value)
    finally:
        k32.CloseHandle(token)


def _own_elevation():
    return _elevated(k32.GetCurrentProcess())


def blocked(target):
    """True when Windows would drop our keystrokes for this window."""
    return bool(target and target.get("elevated")) and not _own_elevation()


def foreground():
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return None
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    exe, elevated = _process_facts(pid)
    return dict(hwnd=hwnd, pid=pid, title=win32gui.GetWindowText(hwnd), exe=exe, elevated=elevated)


def label(target):
    if not target:
        return ""
    title = target.get("title") or ""
    return title if len(title) <= 40 else title[:39] + "…"


def same_window(target):
    return bool(target) and win32gui.GetForegroundWindow() == target["hwnd"]


def _open():
    for _ in range(25):
        try:
            cb.OpenClipboard(None)
            return True
        except Exception:
            time.sleep(0.02)
    return False


def snapshot():
    if not _open():
        return None
    try:
        wanted = set(KEEP_FORMATS)
        for name in KEEP_NAMES:
            try:
                wanted.add(cb.RegisterClipboardFormat(name))
            except Exception:
                pass
        data = []
        for f in sorted(wanted):
            try:
                if cb.IsClipboardFormatAvailable(f):
                    data.append((f, cb.GetClipboardData(f)))
            except Exception:
                pass
        return data
    except Exception:
        return None
    finally:
        cb.CloseClipboard()


def restore(snap):
    if snap is None or not _open():
        return
    try:
        cb.EmptyClipboard()
        for f, d in snap:
            try:
                cb.SetClipboardData(f, d)
            except Exception:
                pass
    except Exception:
        pass
    finally:
        cb.CloseClipboard()


def set_text(text, private=True):
    if not _open():
        raise OSError("剪贴板被占用")
    try:
        try:
            cb.EmptyClipboard()
            cb.SetClipboardData(win32con.CF_UNICODETEXT, text)
        except Exception as exc:
            raise OSError("剪贴板写入失败") from exc
        if private:
            for name, value in PRIVATE_FORMATS:
                try:
                    cb.SetClipboardData(cb.RegisterClipboardFormat(name), value)
                except Exception:
                    pass
    finally:
        cb.CloseClipboard()


def get_text():
    if not _open():
        return None
    try:
        if cb.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            return cb.GetClipboardData(win32con.CF_UNICODETEXT)
        return None
    finally:
        cb.CloseClipboard()


def _send(events):
    arr = (Input * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        arr[i].kind = 1
        arr[i].payload.key = Keyboard(vk, scan, flags, 0, 0)
    return user32.SendInput(len(events), arr, ctypes.sizeof(Input)) == len(events)


def _chord(vk_mod, vk):
    return _send([(vk_mod, 0, 0), (vk, 0, 0), (vk, 0, KEYEVENTF_KEYUP), (vk_mod, 0, KEYEVENTF_KEYUP)])


def _shift_insert():
    # Without the extended flag this is the numpad key and types a zero.
    return _send([(VK_SHIFT, 0, 0), (VK_INSERT, 0, KEYEVENTF_EXTENDEDKEY),
                  (VK_INSERT, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP), (VK_SHIFT, 0, KEYEVENTF_KEYUP)])


def scroll(step, horizontal=False):
    """One wheel notch at the mouse pointer."""
    if horizontal:
        win32api.mouse_event(MOUSEEVENTF_HWHEEL, 0, 0, 120 * step, 0)
    else:
        win32api.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, -120 * step, 0)


def modifiers_down():
    return any(user32.GetAsyncKeyState(k) & 0x8000 for k in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN))


def wait_modifiers(timeout=0.8):
    end = time.monotonic() + timeout
    while modifiers_down() and time.monotonic() < end:
        time.sleep(0.02)
    return not modifiers_down()


def type_text(text):
    """Unicode keystrokes; newlines become Shift+Enter so chat apps do not send."""
    events = []
    for ch in text:
        if ch == "\n":
            events += [(VK_SHIFT, 0, 0), (VK_RETURN, 0, 0), (VK_RETURN, 0, KEYEVENTF_KEYUP), (VK_SHIFT, 0, KEYEVENTF_KEYUP)]
            continue
        if not ch.isprintable():
            ch = " "
        raw = ch.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            unit = int.from_bytes(raw[i:i + 2], "little")
            events += [(0, unit, KEYEVENTF_UNICODE), (0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    for i in range(0, len(events), 400):
        if not _send(events[i:i + 400]):
            return False
    return True


def insert(text, target, mode="paste", enter=False):
    """Returns 'pasted', 'copied' (focus changed, text left on clipboard),
    'admin' (elevated window, text left on clipboard) or 'failed'."""
    if not text:
        return "failed"
    text = apps.fit(text, (target or {}).get("exe"))
    if same_window(target) and blocked(target):
        try:
            set_text(text, private=False)
            return "admin"
        except OSError:
            return "failed"
    if not same_window(target):
        try:
            set_text(text, private=False)
            return "copied"
        except OSError:
            return "failed"
    if not wait_modifiers():
        try:
            set_text(text, private=False)
            return "copied"
        except OSError:
            return "failed"
    if mode == "type":
        ok = type_text(text)
    else:
        snap = snapshot()
        try:
            set_text(text)
        except OSError:
            ok = type_text(text)
        else:
            ok = _shift_insert() if mode == "shift_insert" else _chord(VK_CONTROL, VK_V)
            time.sleep(0.35)  # let the target read the clipboard before restoring it
            restore(snap)
    if ok and enter:
        time.sleep(0.05)
        _send([(VK_RETURN, 0, 0), (VK_RETURN, 0, KEYEVENTF_KEYUP)])
    return "pasted" if ok else "failed"


def press_enter(target):
    """False when the window is an administrator's or a modifier is stuck."""
    if not same_window(target) or blocked(target) or not wait_modifiers():
        return False
    return bool(_send([(VK_RETURN, 0, 0), (VK_RETURN, 0, KEYEVENTF_KEYUP)]))


def replace_last(text, target, mode="paste"):
    """Undo the paste we just made and paste another version."""
    if not same_window(target) or blocked(target) or not wait_modifiers():
        return "failed"
    if not _chord(VK_CONTROL, VK_Z):
        return "failed"
    time.sleep(0.15)
    return insert(text, target, mode)


def _copied_line(exe, text):
    """Editors copy the whole line when nothing is selected."""
    names, chromium = [], b""
    if not _open():
        return False
    try:
        for name in apps.LINE_FORMATS:
            if cb.IsClipboardFormatAvailable(cb.RegisterClipboardFormat(name)):
                names.append(name)
        f = cb.RegisterClipboardFormat(apps.CHROMIUM_FORMAT)
        if cb.IsClipboardFormatAvailable(f):
            chromium = cb.GetClipboardData(f)
    except Exception:
        pass
    finally:
        cb.CloseClipboard()
    return apps.copied_whole_line(exe, text, names, chromium if isinstance(chromium, bytes) else b"")


def copy_selection(timeout=0.5, exe=""):
    """Copy the current selection of the focused app; the clipboard is restored."""
    if exe in apps.TERMINALS:
        return None  # Ctrl+C would interrupt the running program
    wait_modifiers(0.4)
    snap = snapshot()
    seq = user32.GetClipboardSequenceNumber()
    if not _chord(VK_CONTROL, VK_C):
        return None
    end = time.monotonic() + timeout
    while user32.GetClipboardSequenceNumber() == seq and time.monotonic() < end:
        time.sleep(0.02)
    text = get_text() if user32.GetClipboardSequenceNumber() != seq else None
    if text and _copied_line(exe, text):
        text = None
    restore(snap)
    return text or None
