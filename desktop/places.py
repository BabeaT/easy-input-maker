"""Where Studio's own files can be on this computer.

Windows gives a Store app a private copy of the user's AppData folder, and
every program started from inside that app writes there too. Models fetched in
a terminal of such an app are therefore invisible to the same Studio started
by double-click. So the other places are searched as well.
"""
import os
import sys
from pathlib import Path

HOME = "BabeaVoice"             # our folder below the user's local AppData


def local_appdata():
    if sys.platform == "win32":
        import ctypes
        folder = ctypes.create_unicode_buffer(32768)
        # CSIDL_LOCAL_APPDATA is independent of the launcher's environment.
        if ctypes.WinDLL("shell32").SHGetFolderPathW(None, 0x1C, None, 0, folder) == 0 and folder.value:
            return Path(folder.value)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")


def model_root():
    """The place for the models: a folder that was asked for, or the normal one."""
    if os.environ.get("BABEAT_MODEL_DIR"):
        return Path(os.environ["BABEAT_MODEL_DIR"])
    if os.environ.get("BABEAT_DATA_DIR"):
        return Path(os.environ["BABEAT_DATA_DIR"]) / "Models"
    return local_appdata() / HOME / "Models"


def app_name(package):
    """OpenAI.Codex_2p2nqsd0c76g0 -> Codex"""
    name = package.split("_")[0]
    return "Python（微软商店版）" if ".Python." in name else name.split(".")[-1]


def homes(base=None):
    """[(folder, name of the app it belongs to or "")] of every Studio folder,
    the normal one first."""
    given = None if base else os.environ.get("LOCALAPPDATA")
    base = Path(base or local_appdata())
    found = [(base / HOME, "")]
    if given and Path(given) != base:
        found.append((Path(given) / HOME, ""))
    try:
        packages = sorted(p.name for p in (base / "Packages").iterdir())
    except OSError:
        packages = []
    found += [(base / "Packages" / p / "LocalCache" / "Local" / HOME, app_name(p)) for p in packages]
    return [(folder, who) for folder, who in found if folder.is_dir()]


def inside():
    """Name of the Store app this program was started from, or "". What we
    save then ends up in that app's private folder."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes
    try:
        ask = ctypes.WinDLL("kernel32").GetCurrentPackageFullName
    except AttributeError:
        return ""
    size = wintypes.UINT(0)
    if ask(ctypes.byref(size), None) != 122:  # ERROR_INSUFFICIENT_BUFFER: there is a name
        return ""
    name = ctypes.create_unicode_buffer(size.value)
    return app_name(name.value) if ask(ctypes.byref(size), name) == 0 else ""
