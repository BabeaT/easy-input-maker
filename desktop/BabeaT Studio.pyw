"""Start BabeaT Studio 2 (tray + BLACKBOOK window). No recording on startup.

The previous Tkinter client is still available: .venv/Scripts/python.exe client.py
"""
import subprocess
import sys
from pathlib import Path

folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder))
from wake import wake_running  # noqa: E402

if not wake_running():
    subprocess.Popen([str(folder / ".venv/Scripts/pythonw.exe"), str(folder / "studio_app.py")],
                     cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW)
