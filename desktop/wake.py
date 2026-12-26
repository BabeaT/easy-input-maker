"""Ask a running Studio to show itself. Imports nothing heavy, so a second
double-click costs next to nothing."""
import sys

APP_KEY = "BabeaT-Studio-2"  # also the name of the pipe studio_app.py listens on


def wake_running():
    """True if Studio already runs and was asked to come to the front."""
    if sys.platform != "win32":
        return False
    import ctypes
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        with open("\\\\.\\pipe\\" + APP_KEY, "r+b", buffering=0) as pipe:
            pipe.write(b"show")
        return True
    except OSError:
        return False
