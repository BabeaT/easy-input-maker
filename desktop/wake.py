"""One Studio at a time. Imports nothing heavy, so a second double-click costs
next to nothing.

A start first knocks at the pipe of the Studio that is already running:
"show" (come to the front), "hello" (autostart: just look) or "quit". It
answers with its version. Versions before 3.4.0 only hang up; then the user is
asked whether this newer one should take over.
"""
import sys
import threading
import time

APP_KEY = "BabeaT-Studio-2"     # also the name of the pipe studio_app.py listens on
OURS = ("babeatstudio.exe", "pythonw.exe", "python.exe")
_mutex = None                   # held while this process is the one Studio


def _number(version):
    return tuple(int(n) for n in version.split(".") if n.isdigit())


def older(answer, version):
    """The running one hung up without a word, or named a lower version."""
    return answer is not None and _number(answer) < _number(version)


def talk(word, wait_s=3.0):
    """(answer, process id) of the running Studio. The answer is "" if it only
    hangs up and None if it is too busy to answer. (None, 0): none is running."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        pipe = open("\\\\.\\pipe\\" + APP_KEY, "r+b", buffering=0)
    except OSError:
        return None, 0
    pid = wintypes.ULONG(0)
    ctypes.windll.kernel32.GetNamedPipeServerProcessId(wintypes.HANDLE(msvcrt.get_osfhandle(pipe.fileno())),
                                                       ctypes.byref(pid))
    heard = []

    def run():
        try:
            pipe.write(word.encode())
            heard.append(pipe.read(32).decode("ascii", "ignore").strip())
        except OSError:
            heard.append("")
    thread = threading.Thread(target=run, daemon=True)  # a busy Studio must not hold us up
    thread.start()
    thread.join(wait_s)
    if heard:
        pipe.close()
    return (heard[0] if heard else None), pid.value or 1


def _first():
    """Two starts at the same moment: only one gets this."""
    global _mutex
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, APP_KEY + "-running")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel.CloseHandle(handle)
        return False
    _mutex = handle
    return True


def _end(pid, wait_s):
    """Wait until it has ended by itself, then end it."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    for name in ("WaitForSingleObject", "TerminateProcess"):
        getattr(kernel, name).argtypes = [ctypes.c_void_p, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
    handle = kernel.OpenProcess(0x100000 | 0x1000 | 0x1, False, pid)  # wait, look, end
    if not handle:
        return
    try:
        if kernel.WaitForSingleObject(handle, int(wait_s * 1000)) == 0:
            return
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        if path.value.lower().rsplit("\\", 1)[-1] in OURS:
            kernel.TerminateProcess(handle, 1)
            kernel.WaitForSingleObject(handle, 5000)
    finally:
        kernel.CloseHandle(handle)


def _ask(answer, version):
    import ctypes
    text = (f"后台还开着旧版 BabeaT Studio{' ' + answer if answer else ''}。\n\n"
            f"关掉旧版，打开现在这一版（{version}）吗？\n设置和文字记录都会保留。")
    return ctypes.windll.user32.MessageBoxW(None, text, "BabeaT Studio", 0x4 | 0x20 | 0x10000 | 0x40000) == 6


def claim(version, tray=False, wait_s=60, ask=_ask):
    """"first" or "replaced": this process is the one Studio now.
    "": another one runs and was asked to show itself; leave."""
    if sys.platform != "win32":
        return "first"
    end, result = time.monotonic() + wait_s, "first"
    while True:
        answer, pid = talk("hello" if tray else "show")
        if not pid:
            if _first() or time.monotonic() > end:
                return result
            time.sleep(0.25)    # the other one has only just been started
        elif tray or result == "replaced" or not older(answer, version) or not ask(answer, version):
            return ""
        else:
            if answer:
                talk("quit")
            _end(pid, 15 if answer else 0)
            result, end = "replaced", time.monotonic() + 10


def stop_running(wait_s=20):
    """For the installer: end a running Studio before its files are replaced."""
    if sys.platform == "win32":
        answer, pid = talk("quit")
        if pid:
            _end(pid, wait_s if answer else 0)
